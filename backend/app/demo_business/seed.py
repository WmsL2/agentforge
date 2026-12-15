"""Stable, non-executable synthetic history and guarded transactional initialization."""

import hashlib
import json
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta

from sqlalchemy import Table, select, text
from sqlalchemy.ext.asyncio import AsyncConnection
from sqlalchemy.schema import CreateSchema

from app.db.base import Base
from app.db.models import User, Workflow, WorkflowRun, Workspace, WorkspaceMembership
from app.db.models.user import UserRole
from app.db.models.workflow.approval.model import ApprovalRequest
from app.db.models.workspace import WorkspaceRole
from app.demo_business.domain import (
    CURRENCY,
    DEMO_WORKSPACE_ID,
    OrderStatus,
    PaymentStatus,
    RefundRequestStatus,
    demo_fixture_id,
)
from app.demo_business.environment import (
    PLATFORM_TABLES,
    SCHEMA_VERSION,
    DemoIsolationError,
    _demo_engine,
    verify_database,
)
from app.demo_business.models import (
    DEMO_SCHEMA,
    DemoBase,
    DemoOrder,
    DemoPayment,
    DemoRefundAuthorization,
    DemoRefundLedger,
    DemoRefundRequest,
)

_FIXTURE_TIME = datetime(2026, 1, 1, tzinfo=UTC)
_SCENARIOS = ((1, 29900, 2), (2, 89900, 2), (3, 19900, 1), (4, 39900, 1), (6, 59900, 1))
_ROLES = (WorkspaceRole.OWNER, WorkspaceRole.ADMIN, WorkspaceRole.MEMBER)
_NAMES = ("Demo Owner", "Demo Supervisor", "Demo Support Agent")


HISTORICAL_RUN_ID = demo_fixture_id("historical-run")
HISTORICAL_WORKFLOW_ID = demo_fixture_id("historical-workflow")
_HISTORICAL_PAYMENT_ID = demo_fixture_id("payment:DEMO-004:0")


def _digest(value: dict[str, object]) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


def _fixture_rows() -> dict[Table, list[dict[str, object]]]:
    """Generate fresh values on each call; table order follows foreign-key dependencies."""
    users = [
        {
            "id": demo_fixture_id(role.value),
            "email": f"demo-{role.value}@example.invalid",
            "full_name": name,
            "role": UserRole.USER.value,
            "is_active": False,
            "is_app_admin": False,
            "created_at": _FIXTURE_TIME,
        }
        for role, name in zip(_ROLES, _NAMES, strict=True)
    ]
    owner_id = demo_fixture_id(WorkspaceRole.OWNER.value)
    definition: dict[str, object] = {"nodes": [], "edges": []}
    rows: dict[Table, list[dict[str, object]]] = {
        User.__table__: users,
        Workspace.__table__: [
            {
                "id": DEMO_WORKSPACE_ID,
                "name": "AgentForge v0.14 Synthetic Demo",
                "created_by_user_id": owner_id,
                "created_at": _FIXTURE_TIME,
            }
        ],
        WorkspaceMembership.__table__: [
            {
                "workspace_id": DEMO_WORKSPACE_ID,
                "user_id": user["id"],
                "role": role.value,
                "created_at": _FIXTURE_TIME,
            }
            for user, role in zip(users, _ROLES, strict=True)
        ],
        Workflow.__table__: [
            {
                "id": HISTORICAL_WORKFLOW_ID,
                "workspace_id": DEMO_WORKSPACE_ID,
                "user_id": owner_id,
                "name": "Synthetic refund history (inert)",
                "definition": definition,
                "revision": 1,
                "created_at": _FIXTURE_TIME,
            }
        ],
        WorkflowRun.__table__: [
            {
                "id": HISTORICAL_RUN_ID,
                "workflow_id": HISTORICAL_WORKFLOW_ID,
                "actor_user_id": owner_id,
                "workflow_revision": 1,
                "definition_snapshot": definition,
                "status": "completed",
                "input": {"synthetic_history": True},
                "node_outputs": {},
                "execution_claim_generation": 0,
                "created_at": _FIXTURE_TIME,
                "started_at": _FIXTURE_TIME,
                "finished_at": _FIXTURE_TIME,
            }
        ],
        ApprovalRequest.__table__: [],
        DemoOrder.__table__: [],
        DemoPayment.__table__: [],
        DemoRefundRequest.__table__: [],
        DemoRefundAuthorization.__table__: [],
        DemoRefundLedger.__table__: [],
    }
    for number, minor, count in _SCENARIOS:
        order_number = f"DEMO-{number:03}"
        order_id = demo_fixture_id(order_number)
        customer_id = demo_fixture_id(f"customer:{order_number}")
        rows[DemoOrder.__table__].append(
            {
                "id": order_id,
                "workspace_id": DEMO_WORKSPACE_ID,
                "customer_id": customer_id,
                "order_number": order_number,
                "order_lines": [{"sku": f"SYNTH-{number:03}", "quantity": 1, "unit_minor": minor}],
                "status": OrderStatus.FULFILLED.value,
                "total_minor": minor,
                "currency": CURRENCY,
                "created_at": _FIXTURE_TIME,
            }
        )
        for index in range(count):
            rows[DemoPayment.__table__].append(
                {
                    "id": demo_fixture_id(f"payment:{order_number}:{index}"),
                    "workspace_id": DEMO_WORKSPACE_ID,
                    "customer_id": customer_id,
                    "order_id": order_id,
                    "captured_minor": minor,
                    "currency": CURRENCY,
                    "captured_at": _FIXTURE_TIME + timedelta(minutes=index),
                    "status": (
                        PaymentStatus.REFUNDED if number == 4 else PaymentStatus.CAPTURED
                    ).value,
                }
            )

    payment = next(
        row for row in rows[DemoPayment.__table__] if row["id"] == _HISTORICAL_PAYMENT_ID
    )
    request_id = demo_fixture_id("historical-request")
    request = {
        "id": request_id,
        "workspace_id": DEMO_WORKSPACE_ID,
        "actor_user_id": owner_id,
        "customer_id": payment["customer_id"],
        "run_id": HISTORICAL_RUN_ID,
        "workflow_id": HISTORICAL_WORKFLOW_ID,
        "workflow_revision": 1,
        "definition_digest": _digest(definition),
        "order_id": payment["order_id"],
        "payment_id": payment["id"],
        "amount_minor": payment["captured_minor"],
        "currency": CURRENCY,
        "policy_version": "synthetic-history-v1",
        "expires_at": _FIXTURE_TIME + timedelta(hours=1),
    }
    rows[DemoRefundRequest.__table__].append(
        {
            **request,
            "payload_digest": _digest(request),
            "status": RefundRequestStatus.EXECUTED.value,
        }
    )
    rows[DemoRefundLedger.__table__].append(
        {
            "id": demo_fixture_id("historical-ledger"),
            "workspace_id": DEMO_WORKSPACE_ID,
            "payment_id": payment["id"],
            "refund_request_id": request_id,
            "run_id": HISTORICAL_RUN_ID,
            "amount_minor": payment["captured_minor"],
            "currency": CURRENCY,
            "status": "COMMITTED",
            "committed_at": _FIXTURE_TIME + timedelta(minutes=1),
        }
    )
    return rows


async def _verify_rows(connection: AsyncConnection, *, installed: bool) -> None:
    fixture = _fixture_rows()
    tables = [Base.metadata.tables[name] for name in PLATFORM_TABLES if name != "alembic_version"]
    if installed:
        tables.extend(DemoBase.metadata.sorted_tables)
    for table in tables:
        expected = fixture.get(table, []) if installed else []
        # One extra row detects mismatches without scanning unknown data into memory.
        actual = (await connection.execute(select(table).limit(len(expected) + 1))).mappings().all()
        primary_key = tuple(column.name for column in table.primary_key)
        wanted = {
            tuple(row[key] for key in primary_key): {
                column.name: row.get(column.name) for column in table.columns
            }
            for row in expected
        }
        found = {tuple(row[key] for key in primary_key): dict(row) for row in actual}
        if found != wanted:
            raise DemoIsolationError(f"Unexpected data in {table.fullname}")


async def initialize_demo(environ: Mapping[str, str] | None = None) -> bool:
    """Initialize an explicitly provisioned database. Return false for an exact repeat."""
    async with _demo_engine(environ) as (engine, ownership), engine.begin() as connection:
        return await _initialize_transaction(connection, ownership)


async def _initialize_transaction(connection: AsyncConnection, ownership: str) -> bool:
    installed = await verify_database(connection, ownership)
    await _verify_rows(connection, installed=installed)
    if installed:
        return False

    await connection.execute(CreateSchema(DEMO_SCHEMA))
    await connection.run_sync(DemoBase.metadata.create_all, checkfirst=False)
    for table, rows in _fixture_rows().items():
        if rows:
            await connection.execute(table.insert(), rows)
    await connection.execute(text(f"COMMENT ON SCHEMA {DEMO_SCHEMA} IS '{SCHEMA_VERSION}'"))
    await _verify_rows(connection, installed=True)
    return True
