"""Verify the concrete dispatcher and decision transaction boundaries."""

from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.core.exceptions import ExternalServiceError
from app.demo_business import refund_approval_service as module
from app.demo_business import workflow_composition as composition
from app.demo_business.domain import DEMO_WORKSPACE_ID
from app.demo_business.environment import INSTALLATION_ID, OPT_IN, DemoIsolationError
from app.demo_business.refund_authorization import RefundPayload, definition_snapshot_digest
from app.demo_business.refund_preparation import DemoRunBinding
from app.integrations.celery.workflow_dispatcher import CeleryWorkflowDispatcher
from app.services.workflow.application.background.domain import WorkflowExecutionJob


@pytest.fixture
def state():
    actor, workflow, knowledge = uuid4(), uuid4(), uuid4()
    environ = {
        OPT_IN: "1",
        INSTALLATION_ID: str(uuid4()),
        "AGENTFORGE_ENV_FILE": "none",
        "ENVIRONMENT": "local",
        "POSTGRES_HOST": "127.0.0.1",
        "POSTGRES_PORT": "18804",
        "POSTGRES_DB": "agentforge_v014_demo_verify",
        "POSTGRES_USER": "agentforge_v014_demo",
        "POSTGRES_PASSWORD": "synthetic-only",
    }
    definition = composition.refund_workflow_definition(workflow, knowledge)
    binding = DemoRunBinding(
        actor,
        workflow,
        1,
        definition_snapshot_digest(composition.serialize_workflow_graph(definition)),
    )
    dispatcher = composition.DemoWorkflowDispatcher(
        environ, workflow, knowledge, actor, 1, MagicMock(), MagicMock()
    )
    service = module.DemoRefundApprovalService(environ, binding, dispatcher)
    return SimpleNamespace(**locals())


@pytest.mark.parametrize(
    "field",
    ["actor_id", "workflow_id", "revision", "definition_digest", "installation", "password"],
)
def test_dispatcher_rejects_target_mismatch(state, field):
    target = state.binding
    environ = dict(state.environ)
    if field == "installation":
        environ[INSTALLATION_ID] = str(uuid4())
    elif field == "password":
        environ["POSTGRES_PASSWORD"] = "another-secret"
    else:
        target = replace(
            target,
            **{
                field: {
                    "actor_id": uuid4(),
                    "workflow_id": uuid4(),
                    "revision": 2,
                    "definition_digest": "0" * 64,
                }[field]
            },
        )
    with pytest.raises(DemoIsolationError, match="target"):
        module.DemoRefundApprovalService(environ, target, state.dispatcher)


@pytest.mark.parametrize("kind", ["celery", "generic", "forged", "subclass"])
def test_only_concrete_dispatcher_is_accepted(state, kind):
    if kind == "celery":
        dispatcher = CeleryWorkflowDispatcher(MagicMock())
    elif kind == "generic":
        dispatcher = SimpleNamespace(dispatch=AsyncMock())
    elif kind == "forged":
        dispatcher = SimpleNamespace(dispatch=AsyncMock(), require_target=MagicMock())
    else:

        class Substitute(composition.DemoWorkflowDispatcher):
            pass

        dispatcher = object.__new__(Substitute)
    with pytest.raises(DemoIsolationError, match="bound demo dispatcher"):
        module.DemoRefundApprovalService(state.environ, state.binding, dispatcher)


@pytest.mark.anyio
async def test_process_queue_consumes_only_through_fixed_entry(state, monkeypatch):
    entry = AsyncMock(return_value="executed")
    monkeypatch.setattr(composition, "execute_demo_job", entry)
    original = dict(state.environ)
    state.environ["POSTGRES_PASSWORD"] = "mutated"
    state.dispatcher.require_target(original, state.binding)
    assert await state.dispatcher.execute_next() is None
    entry.assert_not_awaited()
    job = WorkflowExecutionJob(uuid4())
    await state.dispatcher.dispatch(job)
    entry.assert_not_awaited()
    assert await state.dispatcher.execute_next() == "executed"
    args, kwargs = entry.await_args
    assert dict(args[0]) == original and args[1] == job
    assert kwargs["business_approval"] is True and kwargs["workflow_id"] == state.workflow
    assert kwargs["actor_id"] == state.actor and kwargs["knowledge_base_id"] == state.knowledge
    assert await state.dispatcher.execute_next() is None


@pytest.fixture
def decision(state, monkeypatch):
    now = datetime.now(UTC)
    run_id, approval_id, request_id, approver = [uuid4() for _ in range(4)]
    payload = RefundPayload(
        DEMO_WORKSPACE_ID,
        state.actor,
        run_id,
        state.workflow,
        1,
        state.binding.definition_digest,
        uuid4(),
        uuid4(),
        uuid4(),
        200,
        "CNY",
        "refund-policy-v1",
        now + timedelta(minutes=1),
    )
    digest = payload.digest()
    review = module.RefundApprovalReview(approval_id, request_id, payload, digest, now)
    request = SimpleNamespace(status="PENDING_APPROVAL")
    snapshot = SimpleNamespace(decision="pending", decided_by=None, decided_at=None, bound_at=now)
    db = SimpleNamespace(flush=AsyncMock())
    checkpoint_id = uuid4()
    pending = SimpleNamespace(
        db_run=SimpleNamespace(status="paused"),
        checkpoint=SimpleNamespace(sequence=5, id=checkpoint_id),
    )
    latest = SimpleNamespace(sequence=5, id=checkpoint_id)
    events = []
    control = SimpleNamespace(exit_error=None)

    @asynccontextmanager
    async def session(_):
        events.append("begin")
        try:
            yield db
            if control.exit_error:
                raise control.exit_error
        except BaseException:
            events.append("rollback")
            raise
        else:
            events.append("commit")

    monkeypatch.setattr(module, "open_demo_session", session)
    monkeypatch.setattr(module, "checked_payload", lambda *args: payload)
    monkeypatch.setattr(module, "check_business_objects", AsyncMock())

    async def stage(*args, **kwargs):
        assert kwargs == {"actor_user_id": approver, "at": now}
        events.append("stage")
        return SimpleNamespace(status="approved", decided_by=approver, decided_at=now)

    async def reject(_pending, *, actor_user_id, at):
        pending.db_run.status = "cancelled"
        return SimpleNamespace(status="rejected", decided_by=actor_user_id, decided_at=at)

    generic = SimpleNamespace(
        stage_approval=AsyncMock(side_effect=stage), stage_rejection=AsyncMock(side_effect=reject)
    )
    state.service._pending = AsyncMock(return_value=(generic, pending, request, review))
    clock = AsyncMock(return_value=now)
    monkeypatch.setattr(module, "RefundRepository", lambda _: SimpleNamespace(database_now=clock))

    async def record(*args, **kwargs):
        assert request.status == "PENDING_APPROVAL"
        snapshot.decision = "rejected" if pending.db_run.status == "cancelled" else "approved"
        snapshot.decided_by, snapshot.decided_at = approver, clock.return_value
        latest.sequence = 6 if snapshot.decision == "approved" else 5
        events.append("authorization")

    repo = SimpleNamespace(
        record_decision=AsyncMock(side_effect=record),
        lock_binding=AsyncMock(return_value=snapshot),
        load_approved_binding=AsyncMock(return_value=object()),
    )
    monkeypatch.setattr(module, "RefundAuthorizationRepository", lambda _: repo)
    monkeypatch.setattr(
        module.checkpoint_repo, "get_latest_workflow_checkpoint", AsyncMock(return_value=latest)
    )

    async def dispatch(job):
        assert events[-1] == "commit" and job.run_id == run_id
        events.append("dispatch")

    queue = AsyncMock(side_effect=dispatch)
    monkeypatch.setattr(state.dispatcher, "dispatch", queue)
    arguments = {
        "run_id": run_id,
        "approval_id": approval_id,
        "refund_request_id": request_id,
        "expected_payload_digest": digest,
        "approver_user_id": approver,
    }
    return SimpleNamespace(**locals())


@pytest.mark.anyio
async def test_approval_dispatches_only_after_context_exit(decision):
    d = decision
    d.state.service._observer = SimpleNamespace(
        record_event=AsyncMock(side_effect=RuntimeError("unavailable"))
    )
    result = await d.state.service.approve_refund(**d.arguments)
    assert (
        result.dispatched and result.decided_by == d.approver and result.payload_digest == d.digest
    )
    assert d.events == ["begin", "stage", "authorization", "commit", "dispatch"]


@pytest.mark.anyio
async def test_rejection_after_expiry_does_not_dispatch(decision):
    decision_time = decision.payload.expires_at + timedelta(seconds=1)
    decision.clock.return_value = decision_time
    result = await decision.state.service.reject_refund(**decision.arguments)
    assert not result.dispatched and result.decision.value == "rejected"
    assert result.decided_at == decision_time > decision.payload.expires_at
    assert decision.request.status == "REJECTED"
    decision.queue.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "failure", ["authorization", "checkpoint", "exit", "expired", "request", "digest", "dispatch"]
)
async def test_decision_failure_does_not_dispatch_uncommitted_state(decision, failure):
    d = decision
    if failure == "authorization":
        d.repo.record_decision.side_effect = SQLAlchemyError("never expose")
    elif failure == "checkpoint":
        d.generic.stage_approval.side_effect = SQLAlchemyError("never expose")
    elif failure == "exit":
        d.control.exit_error = SQLAlchemyError("never expose")
    elif failure == "expired":
        d.clock.return_value = d.payload.expires_at
    elif failure == "request":
        d.arguments["refund_request_id"] = uuid4()
    elif failure == "digest":
        d.arguments["expected_payload_digest"] = "b" * 64
    else:
        d.queue.side_effect = RuntimeError("never expose")
        with pytest.raises(ExternalServiceError) as error:
            await d.state.service.approve_refund(**d.arguments)
        assert error.value.code == "WORKFLOW_DISPATCH_FAILED" and d.events[-1] == "commit"
        return
    with pytest.raises(module.RefundApprovalError) as error:
        await d.state.service.approve_refund(**d.arguments)
    assert "never expose" not in str(error.value)
    assert d.events[-1] == "rollback"
    d.queue.assert_not_awaited()
