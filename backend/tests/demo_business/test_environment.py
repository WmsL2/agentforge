import asyncio
import subprocess
import sys
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from sqlalchemy.engine import Connection, RootTransaction
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.demo_business import environment, seed
from app.demo_business.domain import DEMO_WORKSPACE_ID
from app.demo_business.models import DEMO_SCHEMA, DemoBase

INSTALLATION = "b7eb43cf-2a95-422f-b8b1-df14d846010c"
OWNERSHIP = f"agentforge-v014-demo:{INSTALLATION}"
SETTINGS = {
    "AGENTFORGE_V014_DEMO": "1",
    "AGENTFORGE_ENV_FILE": "none",
    "AGENTFORGE_V014_DEMO_INSTALLATION_ID": INSTALLATION,
    "ENVIRONMENT": "local",
    "POSTGRES_HOST": "127.0.0.1",
    "POSTGRES_PORT": "18804",
    "POSTGRES_DB": "agentforge_v014_demo_verify",
    "POSTGRES_USER": "agentforge_v014_demo",
    "POSTGRES_PASSWORD": uuid4().hex,
}


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("AGENTFORGE_V014_DEMO", None),
        ("AGENTFORGE_ENV_FILE", ".env"),
        ("AGENTFORGE_V014_DEMO_INSTALLATION_ID", None),
        ("ENVIRONMENT", "production"),
        ("ENVIRONMENT", "staging"),
        ("POSTGRES_HOST", "localhost"),
        ("POSTGRES_HOST", "10.0.0.1"),
        ("POSTGRES_PORT", "5432"),
        ("POSTGRES_DB", "other"),
        ("POSTGRES_USER", "postgres"),
        ("POSTGRES_PASSWORD", None),
        ("DATABASE_URL", "postgresql://example.invalid/db?host=other"),
        ("PGOPTIONS", "-c search_path=other"),
    ],
)
def test_static_rejection_before_engine_creation(monkeypatch, key, value):
    config = {**SETTINGS, key: value}
    engine = Mock()
    monkeypatch.setattr(environment, "create_async_engine", engine)

    async def open_demo():
        async with environment._demo_engine(config):
            pytest.fail("invalid settings yielded an engine")

    with pytest.raises(environment.DemoIsolationError):
        asyncio.run(open_demo())
    engine.assert_not_called()


def test_valid_configuration_returns_only_marker():
    assert environment.verify_configuration(SETTINGS) == OWNERSHIP


@pytest.mark.parametrize("workspace", [DEMO_WORKSPACE_ID, None])
def test_open_demo_session_checks_workspace_and_clears_scope(monkeypatch, workspace):
    root = Mock(spec=RootTransaction, is_active=True)
    sync_connection = Mock(spec=Connection)
    sync_connection.get_transaction.return_value = root
    connection = AsyncConnection(Mock(spec=AsyncEngine, sync_engine=Mock()), sync_connection)
    workspace_query = AsyncMock(return_value=workspace)
    monkeypatch.setattr(AsyncConnection, "scalar", workspace_query)
    verify = AsyncMock(return_value=True)
    monkeypatch.setattr(environment, "verify_database", verify)

    @asynccontextmanager
    async def begin():
        yield connection

    @asynccontextmanager
    async def engine(_):
        yield SimpleNamespace(begin=begin), OWNERSHIP

    monkeypatch.setattr(environment, "_demo_engine", engine)

    async def check():
        async with environment.open_demo_session({}) as session:
            environment.require_verified_demo_session(session)
            async with session.begin_nested():
                environment.require_verified_demo_session(session)
            assert session.get_transaction().is_active
        assert environment._VERIFIED_DEMO_SESSION not in session.info
        with pytest.raises(environment.DemoIsolationError, match="verified demo transaction"):
            environment.require_verified_demo_session(session)

    if workspace is None:
        with pytest.raises(environment.DemoIsolationError, match="fixed demo workspace"):
            asyncio.run(check())
    else:
        asyncio.run(check())
    verify.assert_awaited_once_with(connection, OWNERSHIP)
    assert workspace_query.call_args.args[0].compile().params == {"id_1": DEMO_WORKSPACE_ID}


def _result(value):
    return SimpleNamespace(
        tuples=lambda: SimpleNamespace(all=lambda: value), one_or_none=lambda: value
    )


@pytest.mark.parametrize(
    "identity",
    [
        None,
        ("other", environment.ROLE, environment.ROLE, environment.ROLE, OWNERSHIP),
        (environment.DATABASE, environment.ROLE, "postgres", environment.ROLE, OWNERSHIP),
        (environment.DATABASE, environment.ROLE, environment.ROLE, "postgres", OWNERSHIP),
        (environment.DATABASE, environment.ROLE, environment.ROLE, environment.ROLE, None),
    ],
)
def test_wrong_server_identity_or_ownership_stops_before_locks_or_writes(identity):
    connection = AsyncMock()
    connection.execute.return_value = _result(identity)
    with pytest.raises(environment.DemoIsolationError, match="ownership"):
        asyncio.run(environment.verify_database(connection, OWNERSHIP))
    connection.execute.assert_awaited_once()


@pytest.mark.parametrize(
    ("installed", "missing", "unexpected", "revision"),
    [
        pytest.param(False, None, None, environment.HEAD_REVISION, id="fresh"),
        pytest.param(True, None, None, environment.HEAD_REVISION, id="installed"),
        pytest.param(
            True, (DEMO_SCHEMA, "demo_orders", "r"), None, environment.HEAD_REVISION, id="missing"
        ),
        pytest.param(
            False, None, ("public", "unknown_view", "v"), environment.HEAD_REVISION, id="unexpected"
        ),
        pytest.param(
            False,
            ("public", "users", "r"),
            ("public", "users", "v"),
            environment.HEAD_REVISION,
            id="wrong-kind",
        ),
        pytest.param(False, None, None, "wrong", id="wrong-revision"),
    ],
)
def test_database_inventory_and_revision(monkeypatch, installed, missing, unexpected, revision):
    schemas = [("public", None)]
    relations = [("public", table, "r") for table in environment.PLATFORM_TABLES]
    if installed:
        schemas.append((DEMO_SCHEMA, environment.SCHEMA_VERSION))
        relations.extend(
            (DEMO_SCHEMA, table.name, "r") for table in DemoBase.metadata.sorted_tables
        )
    if missing:
        relations.remove(missing)
    if unexpected:
        relations.append(unexpected)
    connection = AsyncMock()
    connection.execute.side_effect = [
        _result(
            (environment.DATABASE, environment.ROLE, environment.ROLE, environment.ROLE, OWNERSHIP)
        ),
        None,
        _result(schemas),
        _result(relations),
        None,
    ]
    connection.scalar.return_value = environment.ROLE
    connection.scalars.return_value = SimpleNamespace(all=lambda: [revision])
    if missing or unexpected:
        verify_rows = AsyncMock()
        monkeypatch.setattr(seed, "_verify_rows", verify_rows)
        with pytest.raises(
            environment.DemoIsolationError,
            match=r"^Unknown or partially initialized relation inventory",
        ) as rejection:
            asyncio.run(seed._initialize_transaction(connection, OWNERSHIP))
        expected_missing = [missing] if missing else []
        expected_unexpected = [unexpected] if unexpected else []
        assert (
            f"missing ({len(expected_missing)}) {expected_missing}; "
            f"unexpected ({len(expected_unexpected)}) {expected_unexpected}"
        ) in str(rejection.value)
        # Identity, advisory lock, schema inventory and relation inventory only.
        assert connection.execute.await_count == 4
        connection.scalars.assert_not_awaited()
        connection.run_sync.assert_not_awaited()
        verify_rows.assert_not_awaited()
    elif revision != environment.HEAD_REVISION:
        with pytest.raises(environment.DemoIsolationError, match="required migration head"):
            asyncio.run(environment.verify_database(connection, OWNERSHIP))
    else:
        assert asyncio.run(environment.verify_database(connection, OWNERSHIP)) is installed
        if installed:
            assert environment.SCHEMA_VERSION == "agentforge-v014-demo:v2"
            for version, change, message in (
                ("agentforge-v014-demo:v1", None, "schema version or owner"),
                (
                    environment.SCHEMA_VERSION,
                    (DEMO_SCHEMA, "demo_refund_authorizations", "r"),
                    "Unknown or partially initialized relation inventory",
                ),
            ):
                probe = AsyncMock()
                probe.scalar.return_value = environment.ROLE
                probe.execute.side_effect = [
                    _result(
                        (
                            environment.DATABASE,
                            environment.ROLE,
                            environment.ROLE,
                            environment.ROLE,
                            OWNERSHIP,
                        )
                    ),
                    None,
                    _result([("public", None), (DEMO_SCHEMA, version)]),
                    _result([entry for entry in relations if entry != change]),
                ]
                with pytest.raises(environment.DemoIsolationError, match=message):
                    asyncio.run(environment.verify_database(probe, OWNERSHIP))
                probe.scalars.assert_not_awaited()
    inventory_query = " ".join(str(connection.execute.await_args_list[3].args[0]).split())
    assert inventory_query.startswith(
        "SELECT nspname, relname, CAST(relkind AS TEXT) AS relkind FROM "
    )


def test_import_creates_no_engine_or_runtime_registration():
    script = """
import sys
from unittest.mock import patch
with patch("sqlalchemy.ext.asyncio.create_async_engine", side_effect=AssertionError("engine")):
    import app.demo_business
    from app.demo_business import domain, environment, models, refund_authorization_repository, repository, seed
assert "app.main" not in sys.modules
assert "app.db.session" not in sys.modules
assert "app.worker" not in sys.modules
"""
    subprocess.run([sys.executable, "-B", "-c", script], check=True)
