"""Approval decisions that safely continue or cancel paused workflow runs."""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import SessionTransaction

from app.core.config import settings
from app.core.exceptions import AppException, ExternalServiceError, NotFoundError
from app.db.models.workflow.approval.model import ApprovalRequest as DBApprovalRequest
from app.db.models.workflow.run.model import WorkflowRun as DBWorkflowRun
from app.db.session import async_session_maker
from app.repositories.workflow.approval import repository as approval_repo
from app.repositories.workflow.checkpoint import repository as checkpoint_repo
from app.repositories.workflow.run import claim as claim_repo
from app.repositories.workflow.run import repository as run_repo
from app.services.workflow.application.background.contract import WorkflowExecutionDispatcher
from app.services.workflow.application.background.domain import WorkflowExecutionJob
from app.services.workflow.application.background.executor import BackgroundRunExecutor
from app.services.workflow.application.definition.service import WorkflowService
from app.services.workflow.application.run.durability import DurableWorkflowExecutionPersistence
from app.services.workflow.definition.model.domain import WorkflowDefinition
from app.services.workflow.definition.serialization import deserialize_workflow_graph
from app.services.workflow.execution.approval import ApprovalRequest, deserialize_approval_request
from app.services.workflow.execution.checkpoint import (
    WorkflowCheckpoint,
    deserialize_workflow_checkpoint,
)
from app.services.workflow.execution.engine import WorkflowEngine
from app.services.workflow.execution.observability.domain import TraceEventKind
from app.services.workflow.execution.observability.observer import (
    NoOpWorkflowExecutionObserver,
    WorkflowExecutionObserver,
    WorkflowObservationContext,
)
from app.services.workflow.execution.run import WorkflowRunStatus, deserialize_workflow_run
from app.services.workflow.execution.run.domain import WorkflowRun
from app.services.workspace.domain import WorkspacePermission


class WorkflowApprovalConflictError(AppException):
    status_code = 409
    code = "APPROVAL_CONFLICT"
    message = "Approval request cannot be decided."


@dataclass(frozen=True, slots=True)
class PendingApprovalDecision:
    db_run: DBWorkflowRun
    db_approval: DBApprovalRequest
    run: WorkflowRun
    approval: ApprovalRequest
    definition: WorkflowDefinition
    checkpoint: WorkflowCheckpoint
    authorized_actor_user_id: UUID
    _service: WorkflowApprovalService = field(repr=False, compare=False)
    _session: AsyncSession = field(repr=False, compare=False)
    _transaction: SessionTransaction = field(repr=False, compare=False)


class WorkflowApprovalService:
    def __init__(
        self,
        db: AsyncSession,
        workflow_service: WorkflowService,
        engine: WorkflowEngine,
        *,
        observer: WorkflowExecutionObserver | None = None,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
        lease_duration: timedelta | None = None,
    ):
        self.db, self.workflow_service, self.engine = db, workflow_service, engine
        self._observer = observer or NoOpWorkflowExecutionObserver()
        self._session_factory = session_factory or async_session_maker
        self._lease_duration = lease_duration or timedelta(
            seconds=settings.WORKFLOW_BACKGROUND_LEASE_SECONDS
        )

    async def get_pending_approval(self, workflow_id: UUID, run_id: UUID, actor_user_id: UUID):
        await self._authorized_run(
            workflow_id, run_id, actor_user_id, WorkspacePermission.APPROVAL_DECIDE
        )
        approval = await approval_repo.get_pending_approval_by_run(self.db, run_id)
        if approval is None:
            raise NotFoundError(message="Pending approval request not found")
        return approval

    async def prepare_decision(
        self, workflow_id: UUID, run_id: UUID, approval_id: UUID, actor_user_id: UUID
    ) -> PendingApprovalDecision:
        workflow, db_run = await self._authorized_run(
            workflow_id, run_id, actor_user_id, WorkspacePermission.APPROVAL_DECIDE
        )
        await self.db.refresh(db_run, with_for_update=True)
        db_approval, approval = await self._locked_pending(db_run, approval_id, run_id)
        run, definition, checkpoint = await self._state(workflow, db_run, approval)
        transaction = self.db.sync_session.get_transaction()
        if transaction is None or not transaction.is_active:
            raise WorkflowApprovalConflictError()
        return PendingApprovalDecision(
            db_run,
            db_approval,
            run,
            approval,
            definition,
            checkpoint,
            actor_user_id,
            self,
            self.db,
            transaction,
        )

    async def _check_context(self, pending: PendingApprovalDecision, actor_user_id: UUID) -> None:
        if (
            pending._service is not self
            or pending._session is not self.db
            or pending._transaction is not self.db.sync_session.get_transaction()
            or not pending._transaction.is_active
            or self.db.in_nested_transaction()
            or pending.authorized_actor_user_id != actor_user_id
        ):
            raise WorkflowApprovalConflictError()
        workflow = await self.workflow_service.get_authorized_workflow(
            pending.db_run.workflow_id, actor_user_id, WorkspacePermission.APPROVAL_DECIDE
        )
        _, actual = await self._locked_pending(
            pending.db_run, pending.db_approval.id, pending.db_run.id
        )
        if actual != pending.approval:
            raise WorkflowApprovalConflictError()
        run, definition, checkpoint = await self._state(workflow, pending.db_run, actual)
        if (
            checkpoint != pending.checkpoint
            or definition != pending.definition
            or run != pending.run
        ):
            raise WorkflowApprovalConflictError()

    async def stage_approval(
        self,
        pending: PendingApprovalDecision,
        *,
        actor_user_id: UUID,
        note: str | None = None,
        at: datetime | None = None,
    ) -> DBApprovalRequest:
        await self._check_context(pending, actor_user_id)
        db_run, db_approval = pending.db_run, pending.db_approval
        run, approval = pending.run, pending.approval
        definition, checkpoint = pending.definition, pending.checkpoint
        approval.approve(decided_by=actor_user_id, note=note, at=at)
        resolved = _resolved(definition, checkpoint, approval)
        try:
            self.engine.validate_resume(definition, run, resolved)
        except ValueError as exc:
            raise _invalid(exc) from exc
        run.node_outputs = dict(resolved.node_outputs)
        updated = await approval_repo.update_approval_request_state(
            self.db, db_approval=db_approval, approval=approval
        )
        persistence = DurableWorkflowExecutionPersistence(
            self.db, db_run, next_sequence=checkpoint.sequence + 1
        )
        await persistence.persist_node_completion(
            run,
            completed_node_ids=resolved.completed_node_ids,
            pending_node_id=None,
            commit=False,
        )
        latest = await checkpoint_repo.get_latest_workflow_checkpoint(self.db, run.id)
        if latest is None:
            raise _invalid("Approval completion checkpoint was not persisted.")
        persisted = _checkpoint(latest)
        if (
            persisted.run_id != resolved.run_id
            or persisted.workflow_revision != resolved.workflow_revision
            or persisted.sequence != resolved.sequence
            or persisted.completed_node_ids != resolved.completed_node_ids
            or persisted.node_outputs != resolved.node_outputs
            or persisted.pending_node_id is not None
            or persisted.interrupt is not None
        ):
            raise _invalid("Approval completion checkpoint was not persisted.")
        return updated

    async def stage_rejection(
        self,
        pending: PendingApprovalDecision,
        *,
        actor_user_id: UUID,
        note: str | None = None,
        at: datetime | None = None,
    ) -> DBApprovalRequest:
        await self._check_context(pending, actor_user_id)
        approval, run = pending.approval, pending.run
        approval.reject(decided_by=actor_user_id, note=note, at=at)
        run.cancel(at=approval.decided_at)
        updated = await approval_repo.update_approval_request_state(
            self.db, db_approval=pending.db_approval, approval=approval
        )
        await run_repo.update_workflow_run_state(self.db, db_run=pending.db_run, run=run)
        return updated

    async def approve(
        self,
        workflow_id: UUID,
        run_id: UUID,
        approval_id: UUID,
        actor_user_id: UUID,
        *,
        note: str | None = None,
    ):
        pending = await self.prepare_decision(workflow_id, run_id, approval_id, actor_user_id)
        updated = await self.stage_approval(pending, actor_user_id=actor_user_id, note=note)
        run, approval = pending.run, pending.approval
        lease = await claim_repo.claim_execution(self.db, run.id, self._lease_duration)
        if lease is None:
            raise WorkflowApprovalConflictError(
                message="Workflow run could not be claimed for approved continuation.",
                code="WORKFLOW_RUN_CLAIM_CONFLICT",
            )
        await self.db.commit()
        await self._record_decision(TraceEventKind.APPROVAL_APPROVED, run.id, approval)
        await BackgroundRunExecutor(
            self._session_factory,
            self.engine,
            lease_duration=self._lease_duration,
        ).execute_claimed(WorkflowExecutionJob(run.id), lease)
        return updated

    async def approve_async(
        self,
        workflow_id: UUID,
        run_id: UUID,
        approval_id: UUID,
        actor_user_id: UUID,
        dispatcher: WorkflowExecutionDispatcher,
        *,
        note: str | None = None,
    ):
        """Durably decide an approval before publishing a worker resume job.

        The durable decision/checkpoint commit is intentionally complete before
        touching the broker.  A failed publish leaves a scanner-recoverable
        PAUSED run and never invents a successful HTTP response.
        """
        pending = await self.prepare_decision(workflow_id, run_id, approval_id, actor_user_id)
        updated = await self.stage_approval(pending, actor_user_id=actor_user_id, note=note)
        run, approval = pending.run, pending.approval
        await self.db.commit()
        await self._record_decision(TraceEventKind.APPROVAL_APPROVED, run.id, approval)
        try:
            await dispatcher.dispatch(WorkflowExecutionJob(run.id))
        except Exception as exc:
            raise ExternalServiceError(
                message="Workflow approval was committed but background dispatch failed.",
                code="WORKFLOW_DISPATCH_FAILED",
                details={"run_id": str(run.id)},
            ) from exc
        return updated

    async def reject(
        self,
        workflow_id: UUID,
        run_id: UUID,
        approval_id: UUID,
        actor_user_id: UUID,
        *,
        note: str | None = None,
    ):
        pending = await self.prepare_decision(workflow_id, run_id, approval_id, actor_user_id)
        updated = await self.stage_rejection(pending, actor_user_id=actor_user_id, note=note)
        run, approval = pending.run, pending.approval
        await self.db.commit()
        await self._record_decision(TraceEventKind.APPROVAL_REJECTED, run.id, approval)
        return updated

    async def _record_decision(self, kind: TraceEventKind, run_id: UUID, approval) -> None:
        with suppress(Exception):
            await self._observer.record_event(
                WorkflowObservationContext(run_id=run_id),
                kind=kind,
                payload={
                    "approval_id": str(approval.id),
                    "node_id": approval.node_id,
                    "decided_by": str(approval.decided_by),
                    "decided_at": approval.decided_at.isoformat(),
                    "decision_note": approval.decision_note,
                },
            )

    async def _authorized_run(self, workflow_id, run_id, actor_user_id, permission):
        workflow = await self.workflow_service.get_authorized_workflow(
            workflow_id, actor_user_id, permission
        )
        db_run = await run_repo.get_workflow_run_by_id(self.db, run_id)
        if db_run is None or db_run.workflow_id != workflow_id:
            raise NotFoundError(message="Workflow run not found")
        return workflow, db_run

    async def _locked_pending(self, db_run, approval_id, run_id):
        row = await approval_repo.get_approval_request_by_id_for_update(self.db, approval_id)
        if row is None or row.run_id != run_id:
            raise NotFoundError(message="Approval request not found")
        await self.db.refresh(row)
        approval = _approval(row)
        if approval.status.value != "pending":
            raise WorkflowApprovalConflictError(
                message="Approval request has already been decided.",
                code="APPROVAL_ALREADY_DECIDED",
            )
        if db_run.status != WorkflowRunStatus.PAUSED.value:
            raise WorkflowApprovalConflictError(
                message="Workflow run must be paused before deciding approval.",
                code="WORKFLOW_RUN_NOT_PAUSED",
            )
        return row, approval

    async def _state(self, workflow, db_run, approval):
        run = _run(db_run, workflow.workspace_id)
        definition = deserialize_workflow_graph(
            db_run.definition_snapshot,
            workflow_id=db_run.workflow_id,
            name=workflow.name,
            description=workflow.description,
            revision=db_run.workflow_revision,
        )
        row = await checkpoint_repo.get_latest_workflow_checkpoint(self.db, run.id)
        if row is None:
            raise WorkflowApprovalConflictError(
                message="Workflow checkpoint not found.", code="WORKFLOW_CHECKPOINT_NOT_FOUND"
            )
        checkpoint = _checkpoint(row)
        try:
            _validate(definition, run, checkpoint, approval)
        except (KeyError, TypeError, ValueError) as exc:
            raise _invalid(exc) from exc
        return run, definition, checkpoint


def _run(row, workspace_id):
    return deserialize_workflow_run(
        run_id=row.id,
        workflow_id=row.workflow_id,
        workflow_revision=row.workflow_revision,
        workspace_id=workspace_id,
        actor_user_id=row.actor_user_id,
        status=row.status,
        input=row.input,
        node_outputs=row.node_outputs,
        output=row.output,
        error=row.error,
        started_at=row.started_at,
        finished_at=row.finished_at,
    )


def _checkpoint(row):
    return deserialize_workflow_checkpoint(
        checkpoint_id=row.id,
        run_id=row.run_id,
        workflow_revision=row.workflow_revision,
        sequence=row.sequence,
        completed_node_ids=row.completed_node_ids,
        node_outputs=row.node_outputs,
        pending_node_id=row.pending_node_id,
        interrupt=row.interrupt,
        created_at=row.created_at,
    )


def _approval(row):
    return deserialize_approval_request(
        {
            "id": row.id,
            "run_id": row.run_id,
            "workflow_revision": row.workflow_revision,
            "node_id": row.node_id,
            "prompt": row.prompt,
            "status": row.status,
            "created_at": row.created_at,
            "decided_at": row.decided_at,
            "decided_by": row.decided_by,
            "decision_note": row.decision_note,
        }
    )


def _validate(definition, run, checkpoint, approval):
    if (
        checkpoint.run_id != run.id
        or checkpoint.workflow_revision != run.workflow_revision
        or approval.workflow_revision != run.workflow_revision
    ):
        raise ValueError("Revision mismatch.")
    interrupt = checkpoint.interrupt
    if (
        checkpoint.pending_node_id != approval.node_id
        or not isinstance(interrupt, Mapping)
        or interrupt.get("type") != "approval_required"
    ):
        raise ValueError("Pending approval interruption mismatch.")
    payload = interrupt.get("payload")
    if (
        not isinstance(payload, Mapping)
        or payload.get("node_id") != approval.node_id
        or payload.get("prompt") != approval.prompt
    ):
        raise ValueError("Approval payload mismatch.")
    node = next((n for n in definition.nodes if n.id == approval.node_id), None)
    if node is None or node.kind.value != "approval":
        raise ValueError("Approval node mismatch.")


def _resolved(definition, checkpoint, approval):
    completed = set(checkpoint.completed_node_ids)
    completed.add(approval.node_id)
    outputs = dict(checkpoint.node_outputs)
    outputs[approval.node_id] = {
        "decision": "approved",
        "approval_id": str(approval.id),
        "decided_by": str(approval.decided_by),
        "decided_at": approval.decided_at.isoformat(),
        "decision_note": approval.decision_note,
    }
    from uuid import UUID as Uuid

    from app.services.workflow.execution.checkpoint import WorkflowCheckpoint

    return WorkflowCheckpoint(
        id=Uuid(int=0),
        run_id=checkpoint.run_id,
        workflow_revision=checkpoint.workflow_revision,
        sequence=checkpoint.sequence + 1,
        completed_node_ids=tuple(n.id for n in definition.nodes if n.id in completed),
        node_outputs=outputs,
        pending_node_id=None,
        interrupt=None,
    )


def _invalid(reason):
    return WorkflowApprovalConflictError(
        message=f"Approval resume state is invalid: {reason}", code="APPROVAL_RESUME_STATE_INVALID"
    )
