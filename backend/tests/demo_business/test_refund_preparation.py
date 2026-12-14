import asyncio
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.exceptions import NotFoundError
from app.db.models import Workflow, WorkflowRun
from app.demo_business import refund_preparation as preparation
from app.demo_business.domain import DEMO_WORKSPACE_ID
from app.demo_business.refund_authorization import definition_snapshot_digest
from app.demo_business.refund_policy import POLICY_VERSION, eligible_payment


@pytest.fixture
def setup(monkeypatch):
    workspace = DEMO_WORKSPACE_ID
    actor, workflow, run_id, step_id, customer, order_id, payment_id, request_id = (
        uuid4() for _ in range(8)
    )
    now = datetime(2026, 12, 13, tzinfo=UTC)
    order = SimpleNamespace(
        id=order_id,
        workspace_id=workspace,
        customer_id=customer,
        status="FULFILLED",
        total_minor=1000,
        currency="CNY",
    )
    payment = SimpleNamespace(
        id=payment_id,
        workspace_id=workspace,
        customer_id=customer,
        order_id=order_id,
        status="CAPTURED",
        captured_minor=900,
        currency="CNY",
    )
    run = SimpleNamespace(id=run_id, status="running", input={"order_id": "DEMO-003"})
    step = SimpleNamespace(run_id=run_id, node_id="decision", node_kind="agent", status="running")
    state = SimpleNamespace(order=order, payment=payment, now=now, requests=[], events=[])

    async def insert(_workspace, payload):
        state.events.append("flush")
        state.requests.append(
            SimpleNamespace(
                **asdict(payload), id=request_id, workspace_id=workspace, status="PREPARED"
            )
        )
        return request_id

    @asynccontextmanager
    async def transaction(_environment):
        original = state.requests.copy()
        try:
            yield session
        except BaseException:
            state.requests[:] = original
            state.events.append("rollback")
            raise
        else:
            state.events.append("commit")

    async def fence(_session, _lease):
        state.events.append("fence")
        return not getattr(state, "lose_after_flush", False) or "flush" not in state.events

    session = SimpleNamespace(
        get=AsyncMock(return_value=step),
        scalars=AsyncMock(return_value=SimpleNamespace(all=lambda: state.requests)),
    )
    business = SimpleNamespace(
        get_order=AsyncMock(return_value=order),
        list_payments=AsyncMock(return_value=[payment]),
        prepare_refund=AsyncMock(side_effect=insert),
    )
    refunds = SimpleNamespace(
        lock_payment=AsyncMock(return_value=payment),
        lock_ledger=AsyncMock(return_value=None),
        database_now=AsyncMock(side_effect=lambda _: state.now),
    )
    monkeypatch.setattr(preparation, "open_demo_session", transaction)
    monkeypatch.setattr(preparation, "require_bound_run", AsyncMock(return_value=run))
    monkeypatch.setattr(preparation, "lock_and_validate_execution_lease", fence)
    monkeypatch.setattr(preparation, "DemoBusinessRepository", lambda _: business)
    monkeypatch.setattr(preparation, "RefundRepository", lambda _: refunds)
    binding = preparation.DemoRunBinding(actor, workflow, 2, "a" * 64)
    lease = SimpleNamespace(run_id=run_id)
    state.call = lambda: asyncio.run(
        preparation.prepare_refund_request({}, binding, lease, step_id, "DEMO-003", payment_id)
    )
    state.request_id = request_id
    return state


@pytest.mark.parametrize(
    ("target", "field", "value"),
    [
        ("order", "status", "CANCELLED"),
        ("payment", "status", "REFUNDED"),
        ("payment", "currency", "USD"),
        ("payment", "captured_minor", 1100),
        ("payment", "captured_minor", True),
        ("payment", "captured_minor", 0),
        ("payment", "captured_minor", 1.5),
        ("payment", "customer_id", uuid4()),
        ("payment", "workspace_id", uuid4()),
    ],
)
def test_rejects_ineligible_persisted_facts(setup, target, field, value):
    setattr(getattr(setup, target), field, value)
    assert not eligible_payment(setup.order, setup.payment)
    assert setup.call()["code"] == "POLICY_REJECTED"
    assert not setup.requests


def test_prepared_retry_reuses_original_expiry_and_payload(setup):
    assert setup.call() == {
        "status": "PREPARED",
        "refund_request_id": str(setup.request_id),
        "policy_version": POLICY_VERSION,
    }
    assert setup.events == ["fence", "flush", "fence", "commit"]
    request = setup.requests[0]
    assert request.expires_at == setup.now + timedelta(minutes=15)
    assert request.amount_minor == setup.payment.captured_minor
    unchanged = vars(request).copy()
    setup.now += timedelta(minutes=2)
    setup.events.clear()
    assert setup.call()["refund_request_id"] == str(setup.request_id)
    assert setup.events == ["fence", "fence", "commit"]
    assert vars(request) == unchanged


@pytest.mark.parametrize("change", ["expired", "digest", "state", "amount", "multiple"])
def test_inconsistent_retry_does_not_replace_request(setup, change):
    setup.call()
    request = setup.requests[0]
    if change == "expired":
        setup.now = request.expires_at
    elif change == "digest":
        request.payload_digest = "b" * 64
    elif change == "state":
        request.status = "APPROVED"
    elif change == "amount":
        setup.payment.captured_minor += 1
    else:
        setup.requests.append(request)
    count = len(setup.requests)
    setup.events.clear()
    assert setup.call()["code"] == "REQUEST_CONFLICT"
    assert "flush" not in setup.events and len(setup.requests) == count


def test_lease_lost_after_flush_rolls_back_without_returning_reference(setup):
    setup.lose_after_flush = True
    assert setup.call()["code"] == "INVALID_EXECUTION"
    assert setup.events == ["fence", "flush", "fence", "rollback"]
    assert not setup.requests


@pytest.mark.parametrize("mismatch", ["workspace", "actor", "revision", "snapshot", "revoked"])
def test_persisted_run_binding_fails_closed(monkeypatch, mismatch):
    actor, workflow_id, run_id = (uuid4() for _ in range(3))
    snapshot = {"entry_node_id": "start"}
    run = SimpleNamespace(
        workflow_id=workflow_id,
        workflow_revision=1,
        actor_user_id=actor,
        definition_snapshot=snapshot,
    )
    workflow = SimpleNamespace(workspace_id=DEMO_WORKSPACE_ID)
    authorize = AsyncMock()
    monkeypatch.setattr(preparation, "require_verified_demo_session", lambda _: None)
    monkeypatch.setattr(
        preparation,
        "WorkspaceAuthorizationService",
        lambda _: SimpleNamespace(require_permission=authorize),
    )
    session = SimpleNamespace(
        get=AsyncMock(side_effect=lambda model, _: {WorkflowRun: run, Workflow: workflow}[model])
    )
    binding = preparation.DemoRunBinding(
        actor, workflow_id, 1, definition_snapshot_digest(snapshot)
    )
    assert asyncio.run(preparation.require_bound_run(session, run_id, binding)) is run
    authorize.reset_mock()
    if mismatch == "workspace":
        workflow.workspace_id = uuid4()
    elif mismatch == "actor":
        run.actor_user_id = uuid4()
    elif mismatch == "revision":
        run.workflow_revision = 2
    elif mismatch == "snapshot":
        run.definition_snapshot = {"entry_node_id": "another"}
    else:
        authorize.side_effect = NotFoundError(message="sentinel private detail")
    with pytest.raises(preparation.PreparationRejected, match=r"^INVALID_EXECUTION$"):
        asyncio.run(preparation.require_bound_run(session, run_id, binding))
    assert authorize.await_count == int(mismatch == "revoked")
