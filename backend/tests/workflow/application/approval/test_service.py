"""Approval continuation and cancellation application tests."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.core.exceptions import AuthorizationError, NotFoundError
from app.services.workflow.application.approval.service import (
    WorkflowApprovalConflictError,
    WorkflowApprovalService,
)
from app.services.workflow.execution.observability import TraceEventKind
from app.services.workflow.execution.run import WorkflowRunStatus
from app.services.workspace.domain import WorkspacePermission


def graph(value="old"):
    return {
        "schema_version": 1,
        "entry_node_id": "start",
        "metadata": {},
        "nodes": [
            {"id": "start", "kind": "start", "config": {}, "metadata": {}},
            {
                "id": "approval",
                "kind": "approval",
                "config": {"prompt": "Continue?"},
                "metadata": {},
            },
            {"id": "value", "kind": "value", "config": {"value": value}, "metadata": {}},
            {"id": "end", "kind": "end", "config": {}, "metadata": {}},
        ],
        "edges": [
            {"id": "a", "source": "start", "target": "approval", "condition": None, "metadata": {}},
            {"id": "b", "source": "approval", "target": "value", "condition": None, "metadata": {}},
            {"id": "c", "source": "value", "target": "end", "condition": None, "metadata": {}},
        ],
    }


def rows(status="pending"):
    now, workflow_id, run_id, approval_id = (
        datetime(2026, 9, 15, tzinfo=UTC),
        uuid4(),
        uuid4(),
        uuid4(),
    )
    workspace_id = uuid4()
    actor_user_id = uuid4()
    workflow = SimpleNamespace(
        id=workflow_id,
        workspace_id=workspace_id,
        name="Current",
        description=None,
        definition=graph("new"),
        revision=2,
    )
    run = SimpleNamespace(
        id=run_id,
        workflow_id=workflow_id,
        workflow_revision=1,
        actor_user_id=actor_user_id,
        definition_snapshot=graph("old"),
        status="paused",
        input={},
        node_outputs={"stale": True},
        output=None,
        error=None,
        started_at=now,
        finished_at=None,
    )
    approval = SimpleNamespace(
        id=approval_id,
        run_id=run_id,
        workflow_revision=1,
        node_id="approval",
        prompt="Continue?",
        status=status,
        created_at=now,
        decided_at=None,
        decided_by=None,
        decision_note=None,
    )
    checkpoint = SimpleNamespace(
        id=uuid4(),
        run_id=run_id,
        workflow_revision=1,
        sequence=2,
        completed_node_ids=["start"],
        node_outputs={"start": {}},
        pending_node_id="approval",
        interrupt={
            "type": "approval_required",
            "payload": {"node_id": "approval", "prompt": "Continue?"},
        },
        created_at=now,
    )
    return workflow, run, approval, checkpoint


class RecordingObserver:
    def __init__(self, events, *, error: Exception | None = None) -> None:
        self.events = events
        self.error = error
        self.recorded = []

    async def record_event(self, context, *, kind, payload) -> None:
        self.events.append(kind)
        self.recorded.append((context, kind, payload))
        if self.error is not None:
            raise self.error


def resolved_checkpoint(engine, original, resolved):
    if not engine.validate_resume.called:
        return original
    resolved.node_outputs = dict(engine.validate_resume.call_args.args[2].node_outputs)
    return resolved


def service(*, observer=None):
    db, workflow_service, engine = AsyncMock(), AsyncMock(), MagicMock()
    db.sync_session = MagicMock()
    db.in_nested_transaction = MagicMock(return_value=False)
    engine.validate_resume = MagicMock()
    engine.resume = AsyncMock()
    return (
        WorkflowApprovalService(db, workflow_service, engine, observer=observer),
        db,
        workflow_service,
        engine,
    )


@pytest.mark.anyio
async def test_approve_claims_and_commits_resolution_before_fenced_background_execution():
    events = []
    observer = RecordingObserver(events)
    svc, db, workflow_service, engine = service(observer=observer)
    workflow, run, approval, checkpoint = rows()
    resolved = SimpleNamespace(
        **{
            **checkpoint.__dict__,
            "sequence": 3,
            "completed_node_ids": ["start", "approval"],
            "node_outputs": {"start": {}, "approval": {"decision": "approved"}},
            "pending_node_id": None,
            "interrupt": None,
        }
    )
    workflow_service.get_authorized_workflow = AsyncMock(return_value=workflow)
    decided = {}
    resolution_outputs = {}
    with (
        patch("app.services.workflow.application.approval.service.run_repo") as run_repo,
        patch("app.services.workflow.application.approval.service.claim_repo") as claim_repo,
        patch("app.services.workflow.application.approval.service.approval_repo") as approval_repo,
        patch(
            "app.services.workflow.application.approval.service.checkpoint_repo"
        ) as checkpoint_repo,
        patch(
            "app.services.workflow.application.approval.service.DurableWorkflowExecutionPersistence"
        ) as durability,
        patch(
            "app.services.workflow.application.approval.service.BackgroundRunExecutor"
        ) as executor_type,
    ):
        run_repo.get_workflow_run_by_id = AsyncMock(return_value=run)
        approval_repo.get_approval_request_by_id_for_update = AsyncMock(return_value=approval)

        async def update_approval(*_args, **kwargs):
            decided["approval"] = kwargs["approval"]
            return approval

        approval_repo.update_approval_request_state = AsyncMock(side_effect=update_approval)
        checkpoint_repo.get_latest_workflow_checkpoint = AsyncMock(
            side_effect=lambda *_: resolved_checkpoint(engine, checkpoint, resolved)
        )
        persistence = MagicMock()

        async def persist_node_completion(decision_run, **kwargs):
            assert decision_run.status is WorkflowRunStatus.PAUSED
            assert kwargs == {
                "completed_node_ids": ("start", "approval"),
                "pending_node_id": None,
                "commit": False,
            }
            resolution_outputs.update(decision_run.node_outputs)
            events.append("persist_node_completion")

        persistence.persist_node_completion = AsyncMock(side_effect=persist_node_completion)
        durability.return_value = persistence
        lease = SimpleNamespace(run_id=run.id)
        claim_repo.claim_execution = AsyncMock(return_value=lease)
        executor = MagicMock()
        executor.execute_claimed = AsyncMock(
            side_effect=lambda *_, **__: events.append("execute_claimed")
        )
        executor_type.return_value = executor
        decided_by = uuid4()
        result = await svc.approve(workflow.id, run.id, approval.id, decided_by, note="ok")

    assert result is approval
    assert events == [
        "persist_node_completion",
        TraceEventKind.APPROVAL_APPROVED,
        "execute_claimed",
    ]
    decided_approval = decided["approval"]
    observation_context, kind, payload = observer.recorded[0]
    assert kind is TraceEventKind.APPROVAL_APPROVED
    assert observation_context.run_id == run.id
    assert observation_context.step_id is None
    assert payload == {
        "approval_id": str(approval.id),
        "node_id": "approval",
        "decided_by": str(decided_by),
        "decided_at": decided_approval.decided_at.isoformat(),
        "decision_note": "ok",
    }
    assert approval_repo.get_approval_request_by_id_for_update.await_count == 2
    durability.assert_called_once_with(db, run, next_sequence=3)
    engine.resume.assert_not_awaited()
    claim_repo.claim_execution.assert_awaited_once_with(db, run.id, ANY)
    executor.execute_claimed.assert_awaited_once_with(ANY, lease)
    assert resolution_outputs["approval"] == {
        "decision": "approved",
        "approval_id": str(approval.id),
        "decided_by": str(decided_approval.decided_by),
        "decided_at": decided_approval.decided_at.isoformat(),
        "decision_note": "ok",
    }
    assert workflow_service.get_authorized_workflow.await_count == 2
    workflow_service.get_authorized_workflow.assert_awaited_with(
        workflow.id, decided_by, WorkspacePermission.APPROVAL_DECIDE
    )


@pytest.mark.anyio
async def test_reject_cancels_without_resume_or_checkpoint():
    events = []
    observer = RecordingObserver(events)
    svc, db, workflow_service, engine = service(observer=observer)
    workflow, run, approval, checkpoint = rows()
    workflow_service.get_authorized_workflow = AsyncMock(return_value=workflow)
    with (
        patch("app.services.workflow.application.approval.service.run_repo") as run_repo,
        patch("app.services.workflow.application.approval.service.approval_repo") as approval_repo,
        patch(
            "app.services.workflow.application.approval.service.checkpoint_repo"
        ) as checkpoint_repo,
    ):
        run_repo.get_workflow_run_by_id = AsyncMock(return_value=run)
        run_repo.update_workflow_run_state = AsyncMock()
        approval_repo.get_approval_request_by_id_for_update = AsyncMock(return_value=approval)
        approval_repo.update_approval_request_state = AsyncMock(return_value=approval)
        checkpoint_repo.get_latest_workflow_checkpoint = AsyncMock(return_value=checkpoint)
        db.commit.side_effect = lambda: events.append("db.commit")
        result = await svc.reject(workflow.id, run.id, approval.id, uuid4(), note="stop")

    assert approval.status == "pending"
    persisted = run_repo.update_workflow_run_state.await_args.kwargs["run"]
    assert persisted.status.value == "cancelled" and persisted.finished_at is not None
    engine.resume.assert_not_awaited()
    db.commit.assert_awaited_once()
    assert result is approval
    assert events == ["db.commit", TraceEventKind.APPROVAL_REJECTED]
    observation_context, kind, payload = observer.recorded[0]
    assert kind is TraceEventKind.APPROVAL_REJECTED
    assert observation_context.run_id == run.id
    assert observation_context.step_id is None
    assert payload["approval_id"] == str(approval.id)
    assert payload["node_id"] == "approval"
    assert payload["decision_note"] == "stop"
    assert workflow_service.get_authorized_workflow.await_count == 2
    workflow_service.get_authorized_workflow.assert_awaited_with(
        workflow.id, ANY, WorkspacePermission.APPROVAL_DECIDE
    )


@pytest.mark.anyio
@pytest.mark.parametrize("operation", ["get", "approve", "reject"])
async def test_member_without_approval_permission_is_rejected_before_repository_access(operation):
    svc, db, workflow_service, engine = service()
    workflow, run, approval, _ = rows()
    actor = uuid4()
    workflow_service.get_authorized_workflow.side_effect = AuthorizationError(
        code="WORKSPACE_PERMISSION_DENIED"
    )
    with (
        patch("app.services.workflow.application.approval.service.run_repo") as run_repo,
        patch("app.services.workflow.application.approval.service.approval_repo") as approval_repo,
        pytest.raises(AuthorizationError) as denied,
    ):
        if operation == "get":
            await svc.get_pending_approval(workflow.id, run.id, actor)
        elif operation == "approve":
            await svc.approve(workflow.id, run.id, approval.id, actor)
        else:
            await svc.reject(workflow.id, run.id, approval.id, actor)

    assert (denied.value.status_code, denied.value.code) == (403, "WORKSPACE_PERMISSION_DENIED")
    workflow_service.get_authorized_workflow.assert_awaited_once_with(
        workflow.id, actor, WorkspacePermission.APPROVAL_DECIDE
    )
    run_repo.get_workflow_run_by_id.assert_not_called()
    approval_repo.get_pending_approval_by_run.assert_not_called()
    approval_repo.get_approval_request_by_id_for_update.assert_not_called()
    db.commit.assert_not_awaited()
    engine.resume.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize("actor_kind", ["outsider", "cross_workspace"])
async def test_workflow_not_found_from_authorization_hides_approval_hierarchy(actor_kind):
    svc, _, workflow_service, _ = service()
    workflow, run, _, _ = rows()
    workflow_service.get_authorized_workflow.side_effect = NotFoundError(
        message="Workflow not found"
    )
    with (
        patch("app.services.workflow.application.approval.service.run_repo") as run_repo,
        pytest.raises(NotFoundError, match="Workflow not found"),
    ):
        await svc.get_pending_approval(workflow.id, run.id, uuid4())
    run_repo.get_workflow_run_by_id.assert_not_called()


@pytest.mark.anyio
async def test_approve_observer_failure_does_not_prevent_background_execution():
    events = []
    svc, _, workflow_service, engine = service(
        observer=RecordingObserver(events, error=RuntimeError("trace unavailable"))
    )
    workflow, run, approval, checkpoint = rows()
    resolved = SimpleNamespace(
        **{
            **checkpoint.__dict__,
            "sequence": 3,
            "completed_node_ids": ["start", "approval"],
            "node_outputs": {"start": {}, "approval": {"decision": "approved"}},
            "pending_node_id": None,
            "interrupt": None,
        }
    )
    workflow_service.get_authorized_workflow = AsyncMock(return_value=workflow)
    with (
        patch("app.services.workflow.application.approval.service.run_repo") as run_repo,
        patch("app.services.workflow.application.approval.service.claim_repo") as claim_repo,
        patch("app.services.workflow.application.approval.service.approval_repo") as approval_repo,
        patch(
            "app.services.workflow.application.approval.service.checkpoint_repo"
        ) as checkpoint_repo,
        patch(
            "app.services.workflow.application.approval.service.DurableWorkflowExecutionPersistence"
        ) as durability,
        patch(
            "app.services.workflow.application.approval.service.BackgroundRunExecutor"
        ) as executor_type,
    ):
        run_repo.get_workflow_run_by_id = AsyncMock(return_value=run)
        approval_repo.get_approval_request_by_id_for_update = AsyncMock(return_value=approval)
        approval_repo.update_approval_request_state = AsyncMock(return_value=approval)
        checkpoint_repo.get_latest_workflow_checkpoint = AsyncMock(
            side_effect=lambda *_: resolved_checkpoint(engine, checkpoint, resolved)
        )
        persistence = MagicMock()
        persistence.persist_node_completion = AsyncMock(
            side_effect=lambda *_args, **_kwargs: events.append("persist")
        )
        durability.return_value = persistence
        claim_repo.claim_execution = AsyncMock(return_value=SimpleNamespace(run_id=run.id))
        executor = MagicMock()
        executor.execute_claimed = AsyncMock(
            side_effect=lambda *_args, **_kwargs: events.append("execute")
        )
        executor_type.return_value = executor

        assert await svc.approve(workflow.id, run.id, approval.id, uuid4()) is approval

    assert events == ["persist", TraceEventKind.APPROVAL_APPROVED, "execute"]
    engine.resume.assert_not_awaited()
    executor.execute_claimed.assert_awaited_once()


@pytest.mark.anyio
async def test_reject_observer_failure_keeps_run_cancelled_and_returns_resolution():
    events = []
    svc, db, workflow_service, _ = service(
        observer=RecordingObserver(events, error=RuntimeError("trace unavailable"))
    )
    workflow, run, approval, checkpoint = rows()
    workflow_service.get_authorized_workflow = AsyncMock(return_value=workflow)
    with (
        patch("app.services.workflow.application.approval.service.run_repo") as run_repo,
        patch("app.services.workflow.application.approval.service.approval_repo") as approval_repo,
        patch(
            "app.services.workflow.application.approval.service.checkpoint_repo"
        ) as checkpoint_repo,
    ):
        run_repo.get_workflow_run_by_id = AsyncMock(return_value=run)
        run_repo.update_workflow_run_state = AsyncMock()
        approval_repo.get_approval_request_by_id_for_update = AsyncMock(return_value=approval)
        approval_repo.update_approval_request_state = AsyncMock(return_value=approval)
        checkpoint_repo.get_latest_workflow_checkpoint = AsyncMock(return_value=checkpoint)
        db.commit.side_effect = lambda: events.append("commit")

        assert await svc.reject(workflow.id, run.id, approval.id, uuid4()) is approval

    assert events == ["commit", TraceEventKind.APPROVAL_REJECTED]
    assert (
        run_repo.update_workflow_run_state.await_args.kwargs["run"].status
        is WorkflowRunStatus.CANCELLED
    )


@pytest.mark.anyio
@pytest.mark.parametrize("status", ["approved", "rejected"])
async def test_repeated_decision_is_locked_conflict(status):
    svc, _, workflow_service, engine = service()
    workflow, run, approval, _ = rows(status)
    workflow_service.get_authorized_workflow = AsyncMock(return_value=workflow)
    with (
        patch("app.services.workflow.application.approval.service.run_repo") as run_repo,
        patch("app.services.workflow.application.approval.service.approval_repo") as approval_repo,
    ):
        run_repo.get_workflow_run_by_id = AsyncMock(return_value=run)
        approval_repo.get_approval_request_by_id_for_update = AsyncMock(return_value=approval)
        with pytest.raises(WorkflowApprovalConflictError) as exc:
            await svc.approve(workflow.id, run.id, approval.id, uuid4())
    assert exc.value.code == "APPROVAL_ALREADY_DECIDED"
    engine.resume.assert_not_awaited()


@pytest.mark.anyio
async def test_invalid_checkpoint_is_resume_state_conflict():
    svc, _, workflow_service, _ = service()
    workflow, run, approval, checkpoint = rows()
    checkpoint.pending_node_id = "wrong"
    workflow_service.get_authorized_workflow = AsyncMock(return_value=workflow)
    with (
        patch("app.services.workflow.application.approval.service.run_repo") as run_repo,
        patch("app.services.workflow.application.approval.service.approval_repo") as approval_repo,
        patch(
            "app.services.workflow.application.approval.service.checkpoint_repo"
        ) as checkpoint_repo,
    ):
        run_repo.get_workflow_run_by_id = AsyncMock(return_value=run)
        approval_repo.get_approval_request_by_id_for_update = AsyncMock(return_value=approval)
        checkpoint_repo.get_latest_workflow_checkpoint = AsyncMock(return_value=checkpoint)
        with pytest.raises(WorkflowApprovalConflictError) as exc:
            await svc.approve(workflow.id, run.id, approval.id, uuid4())
    assert exc.value.code == "APPROVAL_RESUME_STATE_INVALID"


@pytest.mark.anyio
async def test_get_pending_checks_workflow_authorization_first():
    svc, _, workflow_service, _ = service()
    workflow, run, approval, _ = rows()
    workflow_service.get_authorized_workflow = AsyncMock(return_value=workflow)
    with (
        patch("app.services.workflow.application.approval.service.run_repo") as run_repo,
        patch("app.services.workflow.application.approval.service.approval_repo") as approval_repo,
    ):
        run_repo.get_workflow_run_by_id = AsyncMock(return_value=run)
        approval_repo.get_pending_approval_by_run = AsyncMock(return_value=approval)
        result = await svc.get_pending_approval(workflow.id, run.id, uuid4())

    assert result is approval
    workflow_service.get_authorized_workflow.assert_awaited_once_with(
        workflow.id, ANY, WorkspacePermission.APPROVAL_DECIDE
    )


@pytest.mark.anyio
async def test_run_from_another_workflow_is_not_found():
    svc, _, workflow_service, _ = service()
    workflow, run, _, _ = rows()
    run.workflow_id = uuid4()
    workflow_service.get_authorized_workflow = AsyncMock(return_value=workflow)
    with patch("app.services.workflow.application.approval.service.run_repo") as run_repo:
        run_repo.get_workflow_run_by_id = AsyncMock(return_value=run)
        with pytest.raises(NotFoundError, match="Workflow run not found"):
            await svc.get_pending_approval(workflow.id, run.id, uuid4())


@pytest.mark.anyio
async def test_approval_from_another_run_is_not_found():
    svc, _, workflow_service, _ = service()
    workflow, run, approval, _ = rows()
    approval.run_id = uuid4()
    workflow_service.get_authorized_workflow = AsyncMock(return_value=workflow)
    with (
        patch("app.services.workflow.application.approval.service.run_repo") as run_repo,
        patch("app.services.workflow.application.approval.service.approval_repo") as approval_repo,
    ):
        run_repo.get_workflow_run_by_id = AsyncMock(return_value=run)
        approval_repo.get_approval_request_by_id_for_update = AsyncMock(return_value=approval)
        with pytest.raises(NotFoundError, match="Approval request not found"):
            await svc.approve(workflow.id, run.id, approval.id, uuid4())


@pytest.mark.anyio
async def test_non_paused_run_is_conflict_without_resume_or_commit():
    svc, db, workflow_service, engine = service()
    workflow, run, approval, _ = rows()
    run.status = "running"
    workflow_service.get_authorized_workflow = AsyncMock(return_value=workflow)
    with (
        patch("app.services.workflow.application.approval.service.run_repo") as run_repo,
        patch("app.services.workflow.application.approval.service.approval_repo") as approval_repo,
    ):
        run_repo.get_workflow_run_by_id = AsyncMock(return_value=run)
        approval_repo.get_approval_request_by_id_for_update = AsyncMock(return_value=approval)
        with pytest.raises(WorkflowApprovalConflictError) as exc:
            await svc.approve(workflow.id, run.id, approval.id, uuid4())
    assert exc.value.code == "WORKFLOW_RUN_NOT_PAUSED"
    engine.resume.assert_not_awaited()
    db.commit.assert_not_awaited()


@pytest.mark.anyio
async def test_missing_checkpoint_is_conflict_without_changes_or_resume():
    svc, _, workflow_service, engine = service()
    workflow, run, approval, _ = rows()
    workflow_service.get_authorized_workflow = AsyncMock(return_value=workflow)
    with (
        patch("app.services.workflow.application.approval.service.run_repo") as run_repo,
        patch("app.services.workflow.application.approval.service.approval_repo") as approval_repo,
        patch(
            "app.services.workflow.application.approval.service.checkpoint_repo"
        ) as checkpoint_repo,
    ):
        run_repo.get_workflow_run_by_id = AsyncMock(return_value=run)
        approval_repo.get_approval_request_by_id_for_update = AsyncMock(return_value=approval)
        checkpoint_repo.get_latest_workflow_checkpoint = AsyncMock(return_value=None)
        with pytest.raises(WorkflowApprovalConflictError) as exc:
            await svc.approve(workflow.id, run.id, approval.id, uuid4())
    assert exc.value.code == "WORKFLOW_CHECKPOINT_NOT_FOUND"
    assert approval.status == "pending"
    assert run.status == "paused"
    engine.resume.assert_not_awaited()


@pytest.mark.anyio
async def test_approval_commit_precedes_fenced_background_execution():
    svc, db, workflow_service, engine = service()
    workflow, run, approval, checkpoint = rows()
    resolved = SimpleNamespace(
        **{
            **checkpoint.__dict__,
            "sequence": 3,
            "completed_node_ids": ["start", "approval"],
            "node_outputs": {"start": {}, "approval": {"decision": "approved"}},
            "pending_node_id": None,
            "interrupt": None,
        }
    )
    workflow_service.get_authorized_workflow = AsyncMock(return_value=workflow)
    with (
        patch("app.services.workflow.application.approval.service.run_repo") as run_repo,
        patch("app.services.workflow.application.approval.service.claim_repo") as claim_repo,
        patch("app.services.workflow.application.approval.service.approval_repo") as approval_repo,
        patch(
            "app.services.workflow.application.approval.service.checkpoint_repo"
        ) as checkpoint_repo,
        patch(
            "app.services.workflow.application.approval.service.DurableWorkflowExecutionPersistence"
        ) as durability,
        patch(
            "app.services.workflow.application.approval.service.BackgroundRunExecutor"
        ) as executor_type,
    ):
        run_repo.get_workflow_run_by_id = AsyncMock(return_value=run)
        run_repo.update_workflow_run_state = AsyncMock()
        approval_repo.get_approval_request_by_id_for_update = AsyncMock(return_value=approval)
        decided = {}

        async def update_approval(*_args, **kwargs):
            decided["approval"] = kwargs["approval"]
            return approval

        approval_repo.update_approval_request_state = AsyncMock(side_effect=update_approval)
        checkpoint_repo.get_latest_workflow_checkpoint = AsyncMock(
            side_effect=lambda *_: resolved_checkpoint(engine, checkpoint, resolved)
        )
        persistence = MagicMock()
        persistence.persist_node_completion = AsyncMock()
        durability.return_value = persistence

        lease = SimpleNamespace(run_id=run.id)
        claim_repo.claim_execution = AsyncMock(return_value=lease)
        executor = MagicMock()
        executor.execute_claimed = AsyncMock()
        executor_type.return_value = executor
        await svc.approve(workflow.id, run.id, approval.id, uuid4())

    assert decided["approval"].status.value == "approved"
    engine.resume.assert_not_awaited()
    executor.execute_claimed.assert_awaited_once_with(ANY, lease)
    db.commit.assert_awaited_once()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "case", ["actor", "transaction", "service", "session", "nested", "duplicate", "success"]
)
async def test_transaction_neutral_rejection_context(case):
    svc, db, workflow_service, _ = service()
    workflow, run, approval, checkpoint = rows()
    actor = uuid4()
    workflow_service.get_authorized_workflow.return_value = workflow
    with (
        patch("app.services.workflow.application.approval.service.run_repo") as run_repo,
        patch("app.services.workflow.application.approval.service.approval_repo") as approvals,
        patch("app.services.workflow.application.approval.service.checkpoint_repo") as checkpoints,
    ):
        run_repo.get_workflow_run_by_id = AsyncMock(return_value=run)
        run_repo.update_workflow_run_state = AsyncMock()
        approvals.get_approval_request_by_id_for_update = AsyncMock(return_value=approval)
        approvals.update_approval_request_state = AsyncMock(return_value=approval)
        checkpoints.get_latest_workflow_checkpoint = AsyncMock(return_value=checkpoint)
        pending = await svc.prepare_decision(workflow.id, run.id, approval.id, actor)
        approvals.update_approval_request_state.assert_not_awaited()
        target = svc
        if case == "actor":
            actor = uuid4()
        elif case == "transaction":
            db.sync_session.get_transaction.return_value = MagicMock()
        elif case == "service":
            target = WorkflowApprovalService(db, workflow_service, MagicMock())
        elif case == "session":
            svc.db = AsyncMock()
        elif case == "nested":
            db.in_nested_transaction.return_value = True

        at = datetime.now(UTC)
        if case in {"success", "duplicate"}:
            await target.stage_rejection(pending, actor_user_id=actor, at=at)
            assert pending.run.finished_at == pending.approval.decided_at == at
        if case != "success":
            with pytest.raises(WorkflowApprovalConflictError):
                await target.stage_rejection(pending, actor_user_id=actor)
        assert approvals.update_approval_request_state.await_count == int(
            case in {"success", "duplicate"}
        )
        db.commit.assert_not_awaited()
        db.rollback.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize("path", ["stage", "async", "invalid_sequence"])
async def test_generic_async_approval_and_neutral_stage_commit_boundary(path, monkeypatch):
    from app.services.workflow.application.approval import service as approval_module

    svc, db, workflow_service, engine = service()
    workflow, run, approval, checkpoint = rows()
    workflow_service.get_authorized_workflow.return_value = workflow
    monkeypatch.setattr(
        approval_module.run_repo, "get_workflow_run_by_id", AsyncMock(return_value=run)
    )
    monkeypatch.setattr(
        approval_module.approval_repo,
        "get_approval_request_by_id_for_update",
        AsyncMock(return_value=approval),
    )
    monkeypatch.setattr(
        approval_module.approval_repo,
        "update_approval_request_state",
        AsyncMock(return_value=approval),
    )
    latest = checkpoint

    async def persist(current, **arguments):
        nonlocal latest
        assert arguments["commit"] is False
        assert current.status is WorkflowRunStatus.PAUSED
        db.commit.assert_not_awaited()
        latest = SimpleNamespace(
            **vars(checkpoint)
            | {
                "sequence": 4 if path == "invalid_sequence" else 3,
                "completed_node_ids": arguments["completed_node_ids"],
                "node_outputs": current.node_outputs,
                "pending_node_id": None,
                "interrupt": None,
            }
        )

    monkeypatch.setattr(
        approval_module,
        "DurableWorkflowExecutionPersistence",
        MagicMock(return_value=SimpleNamespace(persist_node_completion=persist)),
    )
    monkeypatch.setattr(
        approval_module.checkpoint_repo,
        "get_latest_workflow_checkpoint",
        AsyncMock(side_effect=lambda *_: latest),
    )
    claim = AsyncMock()
    monkeypatch.setattr(approval_module.claim_repo, "claim_execution", claim)

    async def dispatch(job):
        db.commit.assert_awaited_once()
        assert job.run_id == run.id and latest.node_outputs["approval"]["approval_id"] == str(
            approval.id
        )

    dispatcher = SimpleNamespace(dispatch=AsyncMock(side_effect=dispatch))
    actor = uuid4()
    if path == "stage":
        pending = await svc.prepare_decision(workflow.id, run.id, approval.id, actor)
        await svc.stage_approval(pending, actor_user_id=actor)
        db.commit.assert_not_awaited()
        dispatcher.dispatch.assert_not_awaited()
    elif path == "invalid_sequence":
        with pytest.raises(WorkflowApprovalConflictError, match="completion checkpoint"):
            await svc.approve_async(workflow.id, run.id, approval.id, actor, dispatcher)
        db.commit.assert_not_awaited()
        dispatcher.dispatch.assert_not_awaited()
    else:
        await svc.approve_async(workflow.id, run.id, approval.id, actor, dispatcher)
        dispatcher.dispatch.assert_awaited_once()
    claim.assert_not_awaited()
