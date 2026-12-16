"""Exercise fixed-graph checks and the real hook around a transaction double."""

from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.demo_business import approval_binding as module
from app.demo_business.domain import DEMO_WORKSPACE_ID
from app.demo_business.refund_authorization import RefundPayload, definition_snapshot_digest
from app.demo_business.refund_authorization_repository import (
    AuthorizationStorageCode,
    AuthorizationStorageError,
)
from app.demo_business.refund_policy import POLICY_VERSION
from app.demo_business.refund_preparation import DemoRunBinding
from app.demo_business.workflow_composition import refund_workflow_definition
from app.services.workflow.definition.serialization import serialize_workflow_graph
from app.services.workflow.execution.checkpoint import WorkflowCheckpoint


@pytest.fixture
def state(monkeypatch):
    actor, workflow, run_id, request_id = (uuid4() for _ in range(4))
    graph = serialize_workflow_graph(refund_workflow_definition(workflow, uuid4()))
    binding = DemoRunBinding(actor, workflow, 1, definition_snapshot_digest(graph))
    now = datetime.now(UTC)
    payload = RefundPayload(
        DEMO_WORKSPACE_ID,
        actor,
        run_id,
        workflow,
        1,
        binding.definition_digest,
        uuid4(),
        uuid4(),
        uuid4(),
        100,
        "CNY",
        POLICY_VERSION,
        now + timedelta(minutes=1),
    )
    from dataclasses import asdict

    request = SimpleNamespace(
        **asdict(payload), id=request_id, status="PREPARED", payload_digest=payload.digest()
    )
    outputs = {
        "start": {},
        "intent": {},
        "knowledge": {},
        "decision": {
            "status": "PREPARED",
            "refund_request_id": str(request_id),
            "policy_version": POLICY_VERSION,
        },
    }
    run = SimpleNamespace(
        id=run_id,
        status="paused",
        workflow_revision=1,
        definition_snapshot=graph,
        node_outputs=outputs,
    )
    prompt = next(node["config"]["prompt"] for node in graph["nodes"] if node["id"] == "approval")
    approval = SimpleNamespace(
        id=uuid4(),
        run_id=run_id,
        workflow_revision=1,
        node_id="approval",
        status="pending",
        decided_by=None,
        decided_at=None,
        prompt=prompt,
    )
    checkpoint = WorkflowCheckpoint(
        uuid4(),
        run_id,
        1,
        5,
        tuple(outputs),
        outputs,
        "approval",
        {"type": "approval_required", "payload": {"node_id": "approval", "prompt": prompt}},
    )
    previous = replace(checkpoint, id=uuid4(), sequence=4, interrupt=None)
    db = SimpleNamespace(flush=AsyncMock())
    entered = []

    @asynccontextmanager
    async def session(environ):
        entered.append(dict(environ))
        yield db

    configure = {"installation": "original"}
    monkeypatch.setattr(module, "open_demo_session", session)
    monkeypatch.setattr(module, "require_verified_demo_session", lambda current: None)
    monkeypatch.setattr(module, "require_lease", AsyncMock())
    monkeypatch.setattr(module, "require_bound_run", AsyncMock(return_value=run))
    lock = AsyncMock(return_value=request)
    monkeypatch.setattr(module, "lock_run_requests", lock)
    monkeypatch.setattr(module, "check_business_objects", AsyncMock())
    clock = AsyncMock(return_value=now)
    monkeypatch.setattr(module, "RefundRepository", lambda _: SimpleNamespace(database_now=clock))

    async def create(*args, **kwargs):
        assert request.status == "PREPARED" and kwargs == {
            "approval_id": approval.id,
            "refund_request_id": request.id,
        }

    insert = AsyncMock(side_effect=create)
    monkeypatch.setattr(
        module,
        "RefundAuthorizationRepository",
        lambda _: SimpleNamespace(create_pending_binding=insert),
    )
    extension = module.build_refund_approval_extension(
        configure, binding, SimpleNamespace(run_id=run_id)
    )
    configure["installation"] = "changed"
    return SimpleNamespace(**locals())


async def invoke(state):
    async with state.extension.transaction_factory() as db:
        await state.extension.after_approval_created(
            db, state.run, state.checkpoint, state.previous, state.approval
        )


@pytest.mark.anyio
async def test_pending_binding_preserves_payload_and_uses_original_configuration(state):
    await invoke(state)
    assert state.entered == [{"installation": "original"}]
    assert state.request.status == "PENDING_APPROVAL"
    assert state.request.payload_digest == state.payload.digest()
    state.db.flush.assert_awaited_once()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "invalid",
    [
        "missing",
        "sequence",
        "completed",
        "outputs",
        "node",
        "reference",
        "policy",
        "digest",
        "denied-request",
        "lease",
        "isolation",
        "actor",
    ],
)
async def test_binding_fails_closed(state, invalid, monkeypatch):
    if invalid == "missing":
        state.previous = None
    elif invalid == "sequence":
        state.previous = replace(state.previous, sequence=2)
    elif invalid == "completed":
        state.previous = SimpleNamespace(
            run_id=state.previous.run_id,
            workflow_revision=state.previous.workflow_revision,
            sequence=state.previous.sequence,
            pending_node_id=state.previous.pending_node_id,
            interrupt=None,
            completed_node_ids=("start", "start", "knowledge", "decision"),
            node_outputs=state.previous.node_outputs,
        )
    elif invalid == "outputs":
        state.previous = replace(state.previous, node_outputs={})
    elif invalid == "node":
        state.approval.node_id = "refund"
    elif invalid == "reference":
        state.outputs["decision"]["refund_request_id"] = str(uuid4())
    elif invalid == "policy":
        state.request.policy_version = "other"
    elif invalid == "digest":
        state.request.payload_digest = "0" * 64
    elif invalid == "denied-request":
        state.outputs["decision"] = {
            "status": "DENIED",
            "code": "POLICY_REJECTED",
            "policy_version": POLICY_VERSION,
        }
    else:
        name = {
            "lease": "require_lease",
            "actor": "require_bound_run",
            "isolation": "require_verified_demo_session",
        }[invalid]

        def fail(*args):
            raise module.RefundApprovalError("boundary")

        monkeypatch.setattr(module, name, fail)
    with pytest.raises(module.RefundApprovalError):
        await invoke(state)
    assert state.request.status == "PREPARED"
    state.insert.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize("race", [False, True])
async def test_policy_expiry_preserves_generic_pause(state, race):
    if race:
        state.insert.side_effect = AuthorizationStorageError(AuthorizationStorageCode.EXPIRED)
    else:
        state.clock.return_value = state.payload.expires_at
    await invoke(state)
    assert state.request.status == "EXPIRED"


@pytest.mark.anyio
async def test_denial_without_request_preserves_generic_pause(state):
    state.lock.return_value = None
    state.outputs["decision"] = {
        "status": "DENIED",
        "code": "POLICY_REJECTED",
        "policy_version": POLICY_VERSION,
    }
    state.previous = replace(state.previous, node_outputs=state.outputs)
    state.checkpoint = replace(state.checkpoint, node_outputs=state.outputs)
    await invoke(state)
    state.insert.assert_not_awaited()


@pytest.mark.anyio
async def test_binding_write_failure_propagates(state):
    state.insert.side_effect = AuthorizationStorageError(AuthorizationStorageCode.DUPLICATE_BINDING)
    with pytest.raises(AuthorizationStorageError):
        await invoke(state)
    assert state.request.status == "PREPARED"
    state.db.flush.assert_not_awaited()
