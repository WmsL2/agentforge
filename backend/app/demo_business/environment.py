"""Explicit connection and ownership checks for the v0.14 demo database."""

import os
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import URL, select, text
from sqlalchemy.engine import RootTransaction
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    create_async_engine,
)
from sqlalchemy.orm import SessionTransaction
from sqlalchemy.pool import NullPool

from app.db.models import Workspace
from app.demo_business.domain import DEMO_WORKSPACE_ID
from app.demo_business.models import DEMO_SCHEMA, DemoBase

OPT_IN = "AGENTFORGE_V014_DEMO"
INSTALLATION_ID = "AGENTFORGE_V014_DEMO_INSTALLATION_ID"
HEAD_REVISION = "0046_add_workflow_run_actor_identity"
HOST = "127.0.0.1"
PORT = 18804
DATABASE = "agentforge_v014_demo_verify"
ROLE = "agentforge_v014_demo"
SCHEMA_VERSION = "agentforge-v014-demo:v1"
_VERIFIED_DEMO_SESSION = object()

_EXPECTED_ENV = {
    OPT_IN: "1",
    "AGENTFORGE_ENV_FILE": "none",
    "ENVIRONMENT": "local",
    "POSTGRES_HOST": HOST,
    "POSTGRES_PORT": str(PORT),
    "POSTGRES_DB": DATABASE,
    "POSTGRES_USER": ROLE,
}
_URL_OVERRIDES = (
    "DATABASE_URL",
    "DATABASE_URL_SYNC",
    "POSTGRES_URL",
    "PGHOSTADDR",
    "PGSERVICE",
    "PGSERVICEFILE",
    "PGOPTIONS",
    "PGSSLMODE",
    "PGTARGETSESSIONATTRS",
)
PLATFORM_TABLES = (
    "alembic_version",
    "approval_requests",
    "chat_files",
    "conversations",
    "knowledge_bases",
    "knowledge_document_chunks",
    "knowledge_documents",
    "knowledge_index_jobs",
    "messages",
    "sessions",
    "tool_calls",
    "users",
    "workflow_checkpoints",
    "workflow_run_steps",
    "workflow_runs",
    "workflow_trace_events",
    "workflows",
    "workspace_memberships",
    "workspaces",
)


class DemoIsolationError(RuntimeError):
    """Isolation or ownership could not be established."""


@dataclass(frozen=True, slots=True)
class _VerifiedDemoSession:
    session: AsyncSession
    connection: AsyncConnection
    root_transaction: RootTransaction
    session_transaction: SessionTransaction


def verify_configuration(environ: Mapping[str, str]) -> str:
    """Check static settings without parsing arbitrary URLs or returning credentials."""
    for key, expected in _EXPECTED_ENV.items():
        if environ.get(key) != expected:
            raise DemoIsolationError(f"Invalid or missing demo setting: {key}")
    if any(environ.get(key) for key in _URL_OVERRIDES):
        raise DemoIsolationError("Database URL and driver overrides are unsupported")
    if not environ.get("POSTGRES_PASSWORD"):
        raise DemoIsolationError("A demo database password must be supplied explicitly")
    value = environ.get(INSTALLATION_ID)
    if not isinstance(value, str):
        raise DemoIsolationError("A provisioned demo installation UUID is required")
    try:
        installation_id = UUID(value)
    except ValueError:
        raise DemoIsolationError("A provisioned demo installation UUID is required") from None
    if not installation_id.int:
        raise DemoIsolationError("The demo installation UUID must be nonzero")
    return f"agentforge-v014-demo:{installation_id}"


@asynccontextmanager
async def _demo_engine(
    environ: Mapping[str, str] | None = None,
) -> AsyncIterator[tuple[AsyncEngine, str]]:
    # Snapshot the explicit environment so validation and connection use the same inputs.
    settings = dict(os.environ if environ is None else environ)
    ownership = verify_configuration(settings)
    engine = create_async_engine(
        URL.create("postgresql+asyncpg", username=ROLE, host=HOST, port=PORT, database=DATABASE),
        connect_args={
            "password": settings["POSTGRES_PASSWORD"],
            "ssl": False,
            "server_settings": {"search_path": "pg_catalog,public"},
            "timeout": 5,
        },
        poolclass=NullPool,
        hide_parameters=True,
        isolation_level="READ COMMITTED",
    )
    try:
        yield engine, ownership
    finally:
        await engine.dispose()


async def verify_database(connection: AsyncConnection, ownership: str) -> bool:
    """Check identity, owner, version and inventory. Return true for an installed schema."""
    identity = (
        await connection.execute(
            text(
                """
            SELECT pg_catalog.current_database(), current_user, session_user,
                   pg_catalog.pg_get_userbyid(datdba),
                   pg_catalog.shobj_description(oid, 'pg_database')
            FROM pg_catalog.pg_database
            WHERE datname = pg_catalog.current_database()
            """
            )
        )
    ).one_or_none()
    if identity != (DATABASE, ROLE, ROLE, ROLE, ownership):
        raise DemoIsolationError(
            "Connected database identity or provisioned ownership does not match"
        )

    # Serialize repeated initialization across connections in this database.
    await connection.execute(text("SELECT pg_catalog.pg_advisory_xact_lock(1402, 18804)"))
    schemas = dict(
        (
            await connection.execute(
                text(
                    """
            SELECT nspname, pg_catalog.obj_description(oid, 'pg_namespace')
            FROM pg_catalog.pg_namespace
            WHERE left(nspname, 3) <> 'pg_' AND nspname <> 'information_schema'
            """
                )
            )
        )
        .tuples()
        .all()
    )
    installed = DEMO_SCHEMA in schemas
    if set(schemas) != ({"public", DEMO_SCHEMA} if installed else {"public"}):
        raise DemoIsolationError("Unexpected schemas in the dedicated database")
    if installed:
        schema_owner = await connection.scalar(
            text(
                """
            SELECT pg_catalog.pg_get_userbyid(nspowner) FROM pg_catalog.pg_namespace
            WHERE nspname = :schema
            """
            ),
            {"schema": DEMO_SCHEMA},
        )
        if schemas[DEMO_SCHEMA] != SCHEMA_VERSION or schema_owner != ROLE:
            raise DemoIsolationError("Demo schema version or owner does not match")

    relations = set(
        (
            await connection.execute(
                text(
                    """
            SELECT nspname, relname, CAST(relkind AS TEXT) AS relkind
            FROM pg_catalog.pg_class JOIN pg_catalog.pg_namespace
                 ON pg_namespace.oid = pg_class.relnamespace
            WHERE nspname IN ('public', :schema) AND relkind NOT IN ('i', 'I')
            """
                ),
                {"schema": DEMO_SCHEMA},
            )
        )
        .tuples()
        .all()
    )
    expected = {("public", table, "r") for table in PLATFORM_TABLES}
    if installed:
        expected.update(
            (DEMO_SCHEMA, table.name, "r") for table in DemoBase.metadata.tables.values()
        )
    if relations != expected:
        missing = expected - relations
        unexpected = relations - expected
        limit = 10
        raise DemoIsolationError(
            "Unknown or partially initialized relation inventory "
            f"(showing up to {limit} per set): "
            f"missing ({len(missing)}) {sorted(missing, key=repr)[:limit]!r}; "
            f"unexpected ({len(unexpected)}) {sorted(unexpected, key=repr)[:limit]!r}"
        )

    locked = [f'public."{table}"' for table in PLATFORM_TABLES]
    if installed:
        locked.extend(f'{DEMO_SCHEMA}."{table.name}"' for table in DemoBase.metadata.sorted_tables)
    await connection.execute(text(f"LOCK TABLE {', '.join(locked)} IN SHARE ROW EXCLUSIVE MODE"))
    versions = (
        await connection.scalars(text("SELECT version_num FROM public.alembic_version"))
    ).all()
    if versions != [HEAD_REVISION]:
        raise DemoIsolationError("The dedicated database is not at the required migration head")
    return installed


@asynccontextmanager
async def open_demo_session(
    environ: Mapping[str, str] | None = None,
) -> AsyncIterator[AsyncSession]:
    """Verify the environment and own the outer commit or rollback."""
    async with _demo_engine(environ) as (engine, ownership), engine.begin() as connection:
        if not await verify_database(connection, ownership):
            raise DemoIsolationError("The dedicated demo database must be initialized first")
        workspace = await connection.scalar(
            select(Workspace.id).where(Workspace.id == DEMO_WORKSPACE_ID)
        )
        if workspace != DEMO_WORKSPACE_ID:
            raise DemoIsolationError("The fixed demo workspace is missing")
        root_transaction = connection.sync_connection.get_transaction()
        if root_transaction is None or not root_transaction.is_active:
            raise DemoIsolationError("The verified demo connection has no active root transaction")
        async with (
            AsyncSession(
                bind=connection,
                expire_on_commit=False,
                join_transaction_mode="rollback_only",
                close_resets_only=False,
            ) as session,
            session.begin(),
        ):
            session_transaction = session.sync_session.get_transaction()
            if session_transaction is None:
                raise DemoIsolationError("The demo session has no active transaction")
            session.info[_VERIFIED_DEMO_SESSION] = _VerifiedDemoSession(
                session, connection, root_transaction, session_transaction
            )
            try:
                yield session
            finally:
                session.info.pop(_VERIFIED_DEMO_SESSION, None)


def require_verified_demo_session(session: AsyncSession) -> None:
    """Enforce the in-process repository contract without issuing SQL."""
    verified = session.info.get(_VERIFIED_DEMO_SESSION)
    if (
        not isinstance(verified, _VerifiedDemoSession)
        or verified.session is not session
        or session.bind is not verified.connection
        or session.sync_session.bind is not verified.connection.sync_connection
        or verified.connection.sync_connection.get_transaction() is not verified.root_transaction
        or not verified.root_transaction.is_active
        or session.sync_session.get_transaction() is not verified.session_transaction
        or not verified.session_transaction.is_active
    ):
        raise DemoIsolationError("Demo repository access requires a verified demo transaction")
