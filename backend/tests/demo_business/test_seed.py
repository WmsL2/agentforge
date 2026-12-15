import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import Table

from app.db.models import User, WorkflowRun, Workspace, WorkspaceMembership
from app.db.models.workflow.approval.model import ApprovalRequest
from app.demo_business import seed
from app.demo_business.domain import DEMO_WORKSPACE_ID
from app.demo_business.environment import DemoIsolationError
from app.demo_business.models import (
    DemoOrder,
    DemoPayment,
    DemoRefundAuthorization,
    DemoRefundLedger,
    DemoRefundRequest,
)


def test_stable_fixture_inventory_and_inert_refund_history():
    rows = seed._fixture_rows()
    assert rows == seed._fixture_rows()
    assert [row["id"] for row in rows[Workspace.__table__]] == [DEMO_WORKSPACE_ID]
    assert {
        row["workspace_id"] for records in rows.values() for row in records if "workspace_id" in row
    } == {
        DEMO_WORKSPACE_ID,
    }
    orders = rows[DemoOrder.__table__]
    payments = rows[DemoPayment.__table__]
    assert {
        order["order_number"]: (
            order["total_minor"],
            sum(payment["order_id"] == order["id"] for payment in payments),
        )
        for order in orders
    } == {
        "DEMO-001": (29900, 2),
        "DEMO-002": (89900, 2),
        "DEMO-003": (19900, 1),
        "DEMO-004": (39900, 1),
        "DEMO-006": (59900, 1),
    }
    assert {user["id"] for user in rows[User.__table__]}.isdisjoint(
        {order["customer_id"] for order in orders}
    )
    assert all(
        user["email"].endswith("@example.invalid")
        and user["role"] == "user"
        and not user["is_app_admin"]
        and not user["is_active"]
        and "hashed_password" not in user
        for user in rows[User.__table__]
    )
    assert {row["role"] for row in rows[WorkspaceMembership.__table__]} == {
        "owner",
        "admin",
        "member",
    }
    (request,) = rows[DemoRefundRequest.__table__]
    (ledger,) = rows[DemoRefundLedger.__table__]
    (run,) = rows[WorkflowRun.__table__]
    payment = next(payment for payment in payments if payment["id"] == request["payment_id"])
    assert payment["status"] == "REFUNDED" and request["status"] == "EXECUTED"
    assert ledger["refund_request_id"] == request["id"] and ledger["run_id"] == run["id"]
    assert ledger["amount_minor"] == request["amount_minor"] == payment["captured_minor"] == 39900
    assert run["status"] == "completed" and run["input"] == {"synthetic_history": True}
    assert rows[ApprovalRequest.__table__] == []
    assert rows[cast(Table, DemoRefundAuthorization.__table__)] == []


def test_unknown_rows_rejected_before_initialization():
    connection = AsyncMock()
    connection.execute.return_value = SimpleNamespace(
        mappings=lambda: SimpleNamespace(all=lambda: [{"id": object()}])
    )
    with pytest.raises(DemoIsolationError, match="Unexpected data"):
        # The first platform table is empty in the seed and is expected to have no rows.
        asyncio.run(seed._verify_rows(connection, installed=False))
    connection.execute.assert_awaited_once()


@pytest.mark.parametrize("case", ["new", "repeat", "ownership", "data_conflict", "write_error"])
def test_initialization_transaction_boundaries(monkeypatch, case):
    calls = []
    connection = AsyncMock()
    if case == "write_error":
        connection.run_sync.side_effect = RuntimeError("injected DDL error")

    @asynccontextmanager
    async def begin():
        try:
            yield connection
        except Exception:
            calls.append("rollback")
            raise
        else:
            calls.append("commit")

    @asynccontextmanager
    async def engine(_):
        yield SimpleNamespace(begin=begin), "ownership"

    verification = AsyncMock(return_value=case == "repeat")
    verify_rows = AsyncMock()
    if case == "ownership":
        verification.side_effect = DemoIsolationError("ownership")
    if case == "data_conflict":
        verify_rows.side_effect = DemoIsolationError("data_conflict")
    monkeypatch.setattr(seed, "_demo_engine", engine)
    monkeypatch.setattr(seed, "verify_database", verification)
    monkeypatch.setattr(seed, "_verify_rows", verify_rows)
    if case in {"new", "repeat"}:
        assert asyncio.run(seed.initialize_demo({})) is (case == "new")
        assert calls == ["commit"]
    else:
        with pytest.raises((DemoIsolationError, RuntimeError)):
            asyncio.run(seed.initialize_demo({}))
        assert calls == ["rollback"]
    if case in {"repeat", "ownership", "data_conflict"}:
        connection.execute.assert_not_called()
        connection.run_sync.assert_not_called()
