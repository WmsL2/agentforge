"""Opt-in lifecycle and persistence checks for a pre-provisioned demo database."""

import asyncio
import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession
from sqlalchemy.schema import CreateSchema

from app.db.models import User, WorkflowRun, Workspace, WorkspaceMembership
from app.db.models.workflow.approval.model import ApprovalRequest
from app.demo_business import seed
from app.demo_business.domain import (
    DEMO_WORKSPACE_ID,
    PaymentStatus,
    RefundPreparation,
    RefundRequestStatus,
)
from app.demo_business.environment import (
    OPT_IN,
    SCHEMA_VERSION,
    DemoIsolationError,
    _demo_engine,
    open_demo_session,
    verify_database,
)
from app.demo_business.models import (
    DEMO_SCHEMA,
    DemoBase,
    DemoOrder,
    DemoPayment,
    DemoRefundLedger,
    DemoRefundRequest,
)
from app.demo_business.repository import DemoBusinessRepository
from app.demo_business.seed import HISTORICAL_RUN_ID, initialize_demo

_INTEGRATION_OPT_IN = "AGENTFORGE_RUN_V014_DEMO_POSTGRES"


async def _assert_rejected(
    connection: AsyncConnection, statement, sqlstate: str, *, constraint_name: str | None = None
) -> None:
    with pytest.raises(IntegrityError) as error:
        async with connection.begin_nested():
            await connection.execute(statement)
    original = error.value.orig
    assert original.sqlstate == sqlstate
    if constraint_name is not None:
        # SQLAlchemy preserves the asyncpg error as the translated error's cause.
        assert getattr(original.__cause__, "constraint_name", None) == constraint_name


async def _verify_constraints(connection: AsyncConnection) -> None:
    order = (
        (
            await connection.execute(
                select(DemoOrder.__table__).where(DemoOrder.order_number == "DEMO-001")
            )
        )
        .mappings()
        .one()
    )
    payment = (
        (
            await connection.execute(
                select(DemoPayment.__table__)
                .where(
                    DemoPayment.order_id == order["id"],
                    DemoPayment.status == PaymentStatus.CAPTURED.value,
                )
                .order_by(DemoPayment.captured_at, DemoPayment.id)
                .limit(1)
            )
        )
        .mappings()
        .one()
    )
    other_workspace = uuid4()
    await connection.execute(
        Workspace.__table__.insert().values(id=other_workspace, name="synthetic probe")
    )
    for overrides in ({"workspace_id": other_workspace}, {"customer_id": uuid4()}):
        await _assert_rejected(
            connection,
            DemoPayment.__table__.insert().values({**payment, "id": uuid4(), **overrides}),
            "23503",
            constraint_name="fk_demo_payment_order",
        )

    for overrides in ({"total_minor": 0}, {"status": "UNKNOWN"}, {"currency": "USD"}):
        await _assert_rejected(
            connection,
            DemoOrder.__table__.insert().values(
                {**order, "id": uuid4(), "order_number": "DEMO-PROBE", **overrides}
            ),
            "23514",
        )

    request = (await connection.execute(select(DemoRefundRequest.__table__))).mappings().one()
    ledger = (await connection.execute(select(DemoRefundLedger.__table__))).mappings().one()
    await _assert_rejected(
        connection,
        DemoRefundRequest.__table__.insert().values(
            {**request, "id": uuid4(), "amount_minor": request["amount_minor"] - 1}
        ),
        "23503",
        constraint_name="fk_demo_request_payment",
    )

    probe_request_id = uuid4()
    await connection.execute(
        DemoRefundRequest.__table__.insert().values(
            {
                **request,
                "id": probe_request_id,
                "workspace_id": payment["workspace_id"],
                "customer_id": payment["customer_id"],
                "order_id": payment["order_id"],
                "payment_id": payment["id"],
                "amount_minor": payment["captured_minor"],
                "currency": payment["currency"],
                "payload_digest": sha256(probe_request_id.bytes).hexdigest(),
                "expires_at": datetime.now(UTC) + timedelta(hours=1),
                "status": RefundRequestStatus.PREPARED.value,
            }
        )
    )
    conflicting_ledgers = await connection.scalar(
        select(func.count())
        .select_from(DemoRefundLedger)
        .where(
            (DemoRefundLedger.payment_id == payment["id"])
            | (DemoRefundLedger.refund_request_id == probe_request_id)
        )
    )
    assert conflicting_ledgers == 0

    probe_ledger = {
        "id": uuid4(),
        "workspace_id": payment["workspace_id"],
        "payment_id": payment["id"],
        "refund_request_id": probe_request_id,
        "run_id": request["run_id"],
        "amount_minor": payment["captured_minor"],
        "currency": payment["currency"],
        "status": "COMMITTED",
        "committed_at": datetime.now(UTC),
    }
    # The same ledger, with the full amount, must satisfy every constraint.
    async with connection.begin_nested() as control:
        await connection.execute(DemoRefundLedger.__table__.insert().values(probe_ledger))
        await control.rollback()

    mismatched_amount = payment["captured_minor"] - 1
    assert mismatched_amount > 0
    await _assert_rejected(
        connection,
        DemoRefundLedger.__table__.insert().values(
            {**probe_ledger, "amount_minor": mismatched_amount}
        ),
        "23503",
        constraint_name="fk_demo_ledger_request",
    )

    # The historical duplicate hits both unique keys. Check each definition in the catalog.
    unique_constraints = await connection.execute(
        text(
            """
            SELECT conname, pg_catalog.pg_get_constraintdef(oid)
            FROM pg_catalog.pg_constraint
            WHERE conrelid = pg_catalog.to_regclass(:table_name) AND contype = 'u'
            """
        ),
        {"table_name": DemoRefundLedger.__table__.fullname},
    )
    assert dict(unique_constraints.tuples().all()) == {
        "uq_demo_ledger_payment": "UNIQUE (workspace_id, payment_id)",
        "uq_demo_ledger_request": "UNIQUE (refund_request_id)",
    }
    await _assert_rejected(
        connection, DemoRefundLedger.__table__.insert().values({**ledger, "id": uuid4()}), "23505"
    )
    alternate_request = uuid4()
    await connection.execute(
        DemoRefundRequest.__table__.insert().values(
            {
                **request,
                "id": alternate_request,
                "payload_digest": sha256(alternate_request.bytes).hexdigest(),
                "expires_at": datetime.now(UTC) + timedelta(hours=1),
                "status": RefundRequestStatus.PREPARED.value,
            }
        )
    )
    await _assert_rejected(
        connection,
        DemoRefundLedger.__table__.insert().values(
            {**ledger, "id": uuid4(), "refund_request_id": alternate_request}
        ),
        "23505",
        constraint_name="uq_demo_ledger_payment",
    )


async def _require_empty_database(connection: AsyncConnection, ownership: str) -> None:
    if await verify_database(connection, ownership):
        pytest.fail("PostgreSQL lifecycle requires an uninitialized dedicated database")
    await seed._verify_rows(connection, installed=False)


async def _check_repository_boundaries(engine: AsyncEngine) -> None:
    other_workspace = uuid4()
    values = {
        "customer_id": uuid4(),
        "order_number": "DEMO-PROBE",
        "order_lines": [],
        "total_minor": 100,
        "currency": "CNY",
    }
    async with AsyncSession(bind=engine) as unverified:
        repo = DemoBusinessRepository(unverified)
        with pytest.raises(DemoIsolationError, match="verified demo transaction"):
            await repo.get_order(DEMO_WORKSPACE_ID, "DEMO-001")
        with pytest.raises(DemoIsolationError, match="verified demo transaction"):
            await repo.create_order(DEMO_WORKSPACE_ID, **values)
        assert not unverified.in_transaction()

    async with open_demo_session() as verified:
        repo = DemoBusinessRepository(verified)
        first = await repo.get_order(DEMO_WORKSPACE_ID, "DEMO-001")
        assert first is not None
        assert await repo.get_order(DEMO_WORKSPACE_ID, first.id) is first
        async with verified.begin_nested():
            assert await repo.get_order(DEMO_WORKSPACE_ID, "DEMO-001") is first
        assert len(await repo.list_payments(DEMO_WORKSPACE_ID, first.id)) == 2
        duplicate = await repo.get_order(DEMO_WORKSPACE_ID, "DEMO-002")
        assert duplicate is not None
        assert len(await repo.list_payments(DEMO_WORKSPACE_ID, duplicate.id)) == 2
        assert await repo.get_order(DEMO_WORKSPACE_ID, "DEMO-005") is None
        for reference in (first.id, "DEMO-001"):
            with pytest.raises(DemoIsolationError, match="fixed demo workspace"):
                await repo.get_order(other_workspace, reference)
        with pytest.raises(DemoIsolationError, match="fixed demo workspace"):
            await repo.list_payments(other_workspace, first.id)
        with pytest.raises(DemoIsolationError, match="fixed demo workspace"):
            await repo.create_order(other_workspace, **values)
        await verified.rollback()
        with pytest.raises(DemoIsolationError, match="verified demo transaction"):
            await repo.get_order(DEMO_WORKSPACE_ID, "DEMO-001")
        with pytest.raises(DemoIsolationError, match="verified demo transaction"):
            await repo.create_order(DEMO_WORKSPACE_ID, **values)


async def _verify_repository_commit(engine: AsyncEngine) -> None:
    async with AsyncSession(bind=engine, expire_on_commit=False) as evidence:
        run = await evidence.get(WorkflowRun, HISTORICAL_RUN_ID)
        assert run is not None and run.actor_user_id is not None
        history = (await evidence.scalars(select(DemoRefundRequest))).one()
        definition_digest = history.definition_digest
        actor = run.actor_user_id
        workflow = run.workflow_id
        revision = run.workflow_revision

    moment = datetime.now(UTC)
    customer = uuid4()
    async with open_demo_session() as session:
        repo = DemoBusinessRepository(session)
        order = await repo.create_order(
            DEMO_WORKSPACE_ID,
            customer_id=customer,
            order_number="DEMO-REPOSITORY-COMMIT",
            order_lines=[{"sku": "SYNTH-PERSISTENCE", "quantity": 1, "unit_minor": 12500}],
            total_minor=12500,
            currency="CNY",
        )
        payment = await repo.create_payment(
            DEMO_WORKSPACE_ID,
            customer_id=customer,
            order_id=order.id,
            captured_minor=12500,
            currency="CNY",
            captured_at=moment,
        )
        order_id, payment_id = order.id, payment.id
        payload = RefundPreparation(
            actor_user_id=actor,
            run_id=HISTORICAL_RUN_ID,
            workflow_id=workflow,
            workflow_revision=revision,
            definition_digest=definition_digest,
            customer_id=customer,
            order_id=order_id,
            payment_id=payment_id,
            amount_minor=12500,
            currency="CNY",
            policy_version="synthetic-repository-test",
            payload_digest=sha256(payment_id.bytes).hexdigest(),
            expires_at=moment + timedelta(hours=1),
        )
        for mismatched in (
            replace(payload, run_id=uuid4()),
            replace(payload, workflow_id=uuid4()),
            replace(payload, workflow_revision=revision + 1),
            replace(payload, actor_user_id=uuid4()),
        ):
            with pytest.raises(ValueError, match="workspace run"):
                await repo.prepare_refund(DEMO_WORKSPACE_ID, mismatched)
        request_id = await repo.prepare_refund(DEMO_WORKSPACE_ID, payload)

    async with AsyncSession(bind=engine) as evidence:
        order = await evidence.get(DemoOrder, order_id)
        payment = await evidence.get(DemoPayment, payment_id)
        request = await evidence.get(DemoRefundRequest, request_id)
        assert order is not None and order.order_number == "DEMO-REPOSITORY-COMMIT"
        assert order.workspace_id == DEMO_WORKSPACE_ID and order.customer_id == customer
        assert payment is not None and payment.order_id == order.id
        assert payment.workspace_id == DEMO_WORKSPACE_ID and payment.customer_id == customer
        assert payment.captured_minor == order.total_minor == 12500
        assert request is not None and request.status == "PREPARED"
        assert request.workspace_id == DEMO_WORKSPACE_ID and request.customer_id == customer
        assert request.order_id == order_id and request.payment_id == payment_id
        assert request.run_id == HISTORICAL_RUN_ID and request.workflow_id == workflow
        assert request.workflow_revision == revision and request.actor_user_id == actor
        assert await evidence.scalar(select(func.count()).select_from(DemoRefundRequest)) == 2
        assert await evidence.scalar(select(func.count()).select_from(ApprovalRequest)) == 0
        assert await evidence.scalar(select(func.count()).select_from(DemoRefundLedger)) == 1


async def _run_lifecycle(monkeypatch: pytest.MonkeyPatch) -> None:
    if os.environ.get(OPT_IN) != "1":
        pytest.fail(f"{OPT_IN}=1 is required when the integration suite is enabled")

    async with _demo_engine() as (engine, ownership):
        # Provisioning is external. This lifecycle requires a fresh migrated database.
        async with engine.connect() as connection, connection.begin() as transaction:
            await _require_empty_database(connection, ownership)
            relations = (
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
            ).all()
            assert relations and all(isinstance(row.relkind, str) for row in relations)
            await connection.execute(
                User.__table__.insert().values(
                    email="unknown-demo-probe@example.invalid",
                )
            )
            with pytest.raises(DemoIsolationError, match="Unexpected data"):
                await seed._initialize_transaction(connection, ownership)
            await transaction.rollback()

        async with engine.connect() as connection, connection.begin() as transaction:
            await _require_empty_database(connection, ownership)
            await connection.execute(CreateSchema(DEMO_SCHEMA))
            await connection.execute(text(f"COMMENT ON SCHEMA {DEMO_SCHEMA} IS '{SCHEMA_VERSION}'"))
            with pytest.raises(DemoIsolationError, match="partially initialized"):
                await seed._initialize_transaction(connection, ownership)
            await transaction.rollback()

        real_verify_rows = seed._verify_rows

        async def fail_after_inserts(connection: AsyncConnection, *, installed: bool) -> None:
            await real_verify_rows(connection, installed=installed)
            if installed:
                raise RuntimeError("injected transaction failure after seeding")

        with monkeypatch.context() as patch:
            patch.setattr(seed, "_verify_rows", fail_after_inserts)
            with pytest.raises(RuntimeError, match="injected transaction failure"):
                await initialize_demo()

        async with engine.begin() as connection:
            await _require_empty_database(connection, ownership)
            assert await connection.scalar(select(func.count()).select_from(User)) == 0

        assert await initialize_demo()
        assert not await initialize_demo()

        with pytest.raises(RuntimeError, match="rollback repository probe"):
            async with open_demo_session() as session:
                repo = DemoBusinessRepository(session)
                added = await repo.create_order(
                    DEMO_WORKSPACE_ID,
                    customer_id=uuid4(),
                    order_number="DEMO-PROBE",
                    order_lines=[],
                    total_minor=100,
                    currency="CNY",
                )
                assert await repo.get_order(DEMO_WORKSPACE_ID, added.id) is added
                raise RuntimeError("rollback repository probe")

        fixture_counts = (
            (Workspace, 1),
            (DemoOrder, 5),
            (DemoPayment, 7),
            (DemoRefundRequest, 1),
            (DemoRefundLedger, 1),
            (ApprovalRequest, 0),
        )
        # Independent sessions observe the committed bootstrap and deterministic identities.
        async with AsyncSession(bind=engine) as session:
            assert (await session.get(Workspace, DEMO_WORKSPACE_ID)) is not None
            memberships = (
                await session.scalars(
                    select(WorkspaceMembership).where(
                        WorkspaceMembership.workspace_id == DEMO_WORKSPACE_ID
                    )
                )
            ).all()
            assert {membership.role for membership in memberships} == {"owner", "admin", "member"}
            users = (await session.scalars(select(User))).all()
            assert len(users) == 3 and all(
                not user.is_active
                and not user.is_app_admin
                and user.role == "user"
                and user.hashed_password is None
                for user in users
            )
            for model, count in fixture_counts:
                assert await session.scalar(select(func.count()).select_from(model)) == count
            run = await session.get(WorkflowRun, HISTORICAL_RUN_ID)
            assert run.status == "completed" and run.execution_claim_token is None
        await _check_repository_boundaries(engine)

        async with engine.connect() as connection, connection.begin() as transaction:
            assert await verify_database(connection, ownership)
            await _verify_constraints(connection)
            with pytest.raises(DemoIsolationError, match="Unexpected data"):
                await seed._initialize_transaction(connection, ownership)
            await transaction.rollback()
        async with AsyncSession(bind=engine) as session:
            for model, count in fixture_counts:
                assert await session.scalar(select(func.count()).select_from(model)) == count
        assert not await initialize_demo()
        assert len(DemoBase.metadata.sorted_tables) == 4
        await _verify_repository_commit(engine)


def test_dedicated_demo_postgres_lifecycle(monkeypatch: pytest.MonkeyPatch) -> None:
    opt_in = os.environ.get(_INTEGRATION_OPT_IN)
    if opt_in is None or opt_in == "0":
        pytest.skip(f"Set {_INTEGRATION_OPT_IN}=1 for the dedicated acceptance test")
    if opt_in != "1":
        pytest.fail(f"Invalid {_INTEGRATION_OPT_IN} value")
    asyncio.run(_run_lifecycle(monkeypatch))
