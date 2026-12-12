import asyncio
from dataclasses import asdict
from unittest.mock import AsyncMock, Mock, call
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql

from app.demo_business import refund_repository
from app.demo_business.domain import DEMO_WORKSPACE_ID
from app.demo_business.environment import DemoIsolationError
from app.demo_business.models import DemoPayment, DemoRefundLedger, DemoRefundRequest
from app.demo_business.refund_repository import RefundRepository
from tests.demo_business.test_refund_authorization import NOW, make_payload


@pytest.fixture
def store(monkeypatch):
    session = AsyncMock()
    session.add = Mock()
    verified = Mock()
    monkeypatch.setattr(refund_repository, "require_verified_demo_session", verified)
    return session, verified, RefundRepository(session)


@pytest.mark.parametrize(
    ("method", "table", "has_lock", "keys"),
    [
        ("lock_request", "demo_refund_requests", True, ("id",)),
        ("lock_payment", "demo_payments", True, ("order_id", "id")),
        ("load_order", "demo_orders", False, ("id",)),
        ("lock_ledger", "demo_refund_ledger", True, ("payment_id",)),
    ],
)
def test_queries_use_workspace_and_exact_row_keys(store, method, table, has_lock, keys):
    session, verified, repository = store
    ids = tuple(uuid4() for _ in keys)
    asyncio.run(getattr(repository, method)(DEMO_WORKSPACE_ID, *ids))
    statement = session.scalar.await_args.args[0].compile(dialect=postgresql.dialect())
    assert set(statement.params.values()) == {DEMO_WORKSPACE_ID, *ids}
    for key in ("workspace_id", *keys):
        assert f"agentforge_demo.{table}.{key} = " in str(statement)
    assert ("FOR UPDATE" in str(statement)) is has_lock
    verified.assert_called_once_with(session)


@pytest.mark.parametrize("operation", ["request", "order", "payment", "ledger", "clock", "insert"])
@pytest.mark.parametrize("verified_session", [True, False])
def test_all_operations_reject_foreign_workspace_or_unverified_session(
    store, operation, verified_session
):
    session, verified, repository = store
    if not verified_session:
        verified.side_effect = DemoIsolationError("unverified")
    workspace = uuid4() if verified_session else DEMO_WORKSPACE_ID
    row_id = uuid4()
    action, args = {
        "request": (repository.lock_request, (row_id,)),
        "order": (repository.load_order, (row_id,)),
        "payment": (repository.lock_payment, (row_id, uuid4())),
        "ledger": (repository.lock_ledger, (row_id,)),
        "clock": (repository.database_now, ()),
        "insert": (repository.insert_committed_refund, (None, None, NOW)),
    }[operation]
    with pytest.raises(DemoIsolationError):
        asyncio.run(action(workspace, *args))
    verified.assert_called_once_with(session)
    assert session.mock_calls == []


def test_clock_is_database_wall_clock(store):
    session, verified, repository = store
    session.scalar.return_value = NOW
    assert asyncio.run(repository.database_now(DEMO_WORKSPACE_ID)) == NOW
    assert str(session.scalar.await_args.args[0]) == "SELECT clock_timestamp() AS clock_timestamp_1"
    verified.assert_called_once_with(session)


def test_authorized_persistence_groups_insert_and_states_without_owning_transaction(store):
    session, verified, repository = store
    payload = make_payload()
    request = DemoRefundRequest(
        id=uuid4(), **asdict(payload), payload_digest=payload.digest(), status="APPROVED"
    )
    payment = DemoPayment(
        id=payload.payment_id,
        workspace_id=payload.workspace_id,
        customer_id=payload.customer_id,
        order_id=payload.order_id,
        captured_minor=payload.amount_minor,
        currency=payload.currency,
        status="CAPTURED",
    )

    async def flush():
        assert request.status == "EXECUTED"
        assert payment.status == "REFUNDED"
        assert isinstance(session.add.call_args.args[0], DemoRefundLedger)

    session.flush.side_effect = flush
    ledger = asyncio.run(
        repository.insert_committed_refund(DEMO_WORKSPACE_ID, request, payment, NOW)
    )
    assert (ledger.refund_request_id, ledger.payment_id, ledger.run_id) == (
        request.id,
        payment.id,
        request.run_id,
    )
    assert (ledger.status, ledger.amount_minor, ledger.currency, ledger.committed_at) == (
        "COMMITTED",
        100,
        "CNY",
        NOW,
    )
    assert session.refresh.await_args_list == [call(ledger), call(payment), call(request)]
    session.flush.assert_awaited_once()
    session.commit.assert_not_awaited()
    session.rollback.assert_not_awaited()
    verified.assert_called_once_with(session)
