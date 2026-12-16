"""Apply a verified demo refund decision in one caller-owned transaction."""

from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass, replace
from datetime import datetime
from types import MappingProxyType
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ExternalServiceError
from app.db.models.workflow.run.model import WorkflowRun
from app.demo_business.approval_binding import (
    RefundApprovalError,
    check_business_objects,
    check_interruption,
    checked_payload,
    lock_run_requests,
    resolve_decision,
)
from app.demo_business.domain import DEMO_WORKSPACE_ID, RefundRequestStatus
from app.demo_business.environment import DemoIsolationError, open_demo_session
from app.demo_business.models import DemoRefundAuthorization
from app.demo_business.refund_authorization import RefundPayload, valid_digest, valid_id
from app.demo_business.refund_authorization_repository import RefundAuthorizationRepository
from app.demo_business.refund_preparation import DemoRunBinding, require_bound_run
from app.demo_business.refund_repository import RefundRepository
from app.demo_business.workflow_composition import DemoWorkflowDispatcher
from app.repositories.workflow.checkpoint import repository as checkpoint_repo
from app.services.workflow.application.approval.service import (
    WorkflowApprovalConflictError,
    WorkflowApprovalService,
)
from app.services.workflow.application.background.domain import WorkflowExecutionJob
from app.services.workflow.application.definition.service import WorkflowService
from app.services.workflow.execution.approval.domain import ApprovalRequestStatus
from app.services.workflow.execution.engine.engine import WorkflowEngine
from app.services.workflow.execution.observability.domain import TraceEventKind
from app.services.workflow.execution.observability.observer import (
    WorkflowExecutionObserver,
    WorkflowObservationContext,
)
from app.services.workspace.authorization import WorkspaceAuthorizationService
from app.services.workspace.domain import WorkspacePermission


@dataclass(frozen=True, slots=True)
class RefundApprovalReview:
    approval_id: UUID
    refund_request_id: UUID
    payload: RefundPayload
    payload_digest: str
    bound_at: datetime


@dataclass(frozen=True, slots=True)
class RefundApprovalResult:
    run_id: UUID
    approval_id: UUID
    refund_request_id: UUID
    decision: ApprovalRequestStatus
    decided_by: UUID
    decided_at: datetime
    payload_digest: str
    dispatched: bool


class _ValidationOnly:
    async def execute(self, node, context):
        raise RuntimeError("The approval service does not execute workflow nodes")


def _validate_ids(*identifiers: UUID) -> None:
    if not all(map(valid_id, identifiers)):
        raise RefundApprovalError("APPROVAL_INPUT_INVALID")


class DemoRefundApprovalService:
    def __init__(
        self,
        environ: Mapping[str, str],
        binding: DemoRunBinding,
        dispatcher: DemoWorkflowDispatcher,
        *,
        observer: WorkflowExecutionObserver | None = None,
    ) -> None:
        if type(dispatcher) is not DemoWorkflowDispatcher:
            raise DemoIsolationError("The demo approval service requires a bound demo dispatcher")
        self._environ = MappingProxyType(dict(environ))
        self._binding = binding
        self._dispatcher = dispatcher
        self._observer = observer
        self._dispatcher.require_target(self._environ, self._binding)

    async def _pending(self, db: AsyncSession, run_id: UUID, approval_id: UUID, actor: UUID):
        workspace = DEMO_WORKSPACE_ID
        auth = WorkspaceAuthorizationService(db)
        await auth.require_permission(workspace, actor, WorkspacePermission.APPROVAL_DECIDE)
        try:
            # A generic decision may hold this row while waiting to write to a Demo-locked table.
            row = await db.scalar(
                select(WorkflowRun)
                .where(WorkflowRun.id == run_id)
                .with_for_update(nowait=True)
                .execution_options(populate_existing=True)
            )
        except DBAPIError as error:
            if getattr(error.orig, "sqlstate", None) != "55P03":  # lock_not_available
                raise
            raise WorkflowApprovalConflictError(
                message="Workflow run is locked by another transaction."
            ) from None
        if row is None:
            raise RefundApprovalError("APPROVAL_BINDING_INVALID")
        run = await require_bound_run(db, run_id, self._binding)
        request = await lock_run_requests(db, run_id)
        snapshots = (
            await db.scalars(
                select(DemoRefundAuthorization)
                .where(
                    DemoRefundAuthorization.workspace_id == workspace,
                    DemoRefundAuthorization.run_id == run_id,
                )
                .limit(2)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).all()
        if len(snapshots) > 1:
            raise RefundApprovalError("APPROVAL_BINDING_INVALID")
        snapshot = snapshots[0] if snapshots else None
        service = WorkflowApprovalService(
            db, WorkflowService(db, auth), WorkflowEngine(_ValidationOnly())
        )
        pending = await service.prepare_decision(
            self._binding.workflow_id, run_id, approval_id, actor
        )
        check_interruption(run, pending.checkpoint, pending.db_approval)
        resolve_decision(pending.checkpoint, request)
        if request is None:
            if snapshot is not None:
                raise RefundApprovalError("APPROVAL_BINDING_INVALID")
            return service, pending, request, None

        payload = checked_payload(request, run, self._binding)
        if (
            snapshot is None
            and request.status == RefundRequestStatus.EXPIRED
            and await RefundRepository(db).database_now(workspace) >= payload.expires_at
        ):
            return service, pending, request, None
        if (
            snapshot is None
            or snapshot.refund_request_id != request.id
            or snapshot.approval_id != approval_id
            or snapshot.decision != "pending"
            or snapshot.decided_by is not None
            or snapshot.decided_at is not None
            or request.status != RefundRequestStatus.PENDING_APPROVAL
            or checked_payload(snapshot, run, self._binding) != payload
        ):
            raise RefundApprovalError("APPROVAL_BINDING_INVALID")
        return (
            service,
            pending,
            request,
            RefundApprovalReview(
                approval_id, request.id, payload, snapshot.payload_digest, snapshot.bound_at
            ),
        )

    async def get_pending_review(
        self, *, run_id: UUID, approval_id: UUID, approver_user_id: UUID
    ) -> RefundApprovalReview | None:
        _validate_ids(run_id, approval_id, approver_user_id)
        try:
            async with open_demo_session(self._environ) as db:
                _, _, _, review = await self._pending(db, run_id, approval_id, approver_user_id)
        except SQLAlchemyError:
            raise RefundApprovalError("APPROVAL_STORAGE_UNAVAILABLE") from None
        return review

    async def approve_refund(
        self,
        *,
        run_id: UUID,
        approval_id: UUID,
        refund_request_id: UUID,
        expected_payload_digest: str,
        approver_user_id: UUID,
    ) -> RefundApprovalResult:
        return await self._decide(
            run_id,
            approval_id,
            refund_request_id,
            expected_payload_digest,
            approver_user_id,
            approved=True,
        )

    async def reject_refund(
        self,
        *,
        run_id: UUID,
        approval_id: UUID,
        refund_request_id: UUID,
        expected_payload_digest: str,
        approver_user_id: UUID,
    ) -> RefundApprovalResult:
        return await self._decide(
            run_id,
            approval_id,
            refund_request_id,
            expected_payload_digest,
            approver_user_id,
            approved=False,
        )

    async def _decide(
        self,
        run_id: UUID,
        approval_id: UUID,
        request_id: UUID,
        digest: str,
        actor: UUID,
        *,
        approved: bool,
    ) -> RefundApprovalResult:
        self._dispatcher.require_target(self._environ, self._binding)
        _validate_ids(run_id, approval_id, request_id, actor)
        if not valid_digest(digest):
            raise RefundApprovalError("APPROVAL_INPUT_INVALID")
        workspace = DEMO_WORKSPACE_ID
        try:
            async with open_demo_session(self._environ) as db:
                service, pending, request, review = await self._pending(
                    db, run_id, approval_id, actor
                )
                if (
                    review is None
                    or request is None
                    or (review.refund_request_id, review.payload_digest) != (request_id, digest)
                ):
                    raise RefundApprovalError("APPROVAL_BINDING_INVALID")
                await check_business_objects(
                    db, pending.db_run, review.payload, require_eligibility=approved
                )
                now = await RefundRepository(db).database_now(workspace)
                if approved and now >= review.payload.expires_at:
                    raise RefundApprovalError("EXPIRED")
                stage = service.stage_approval if approved else service.stage_rejection
                actual = await stage(pending, actor_user_id=actor, at=now)
                repo = RefundAuthorizationRepository(db)
                await repo.record_decision(
                    workspace,
                    refund_request_id=request_id,
                    approval_id=approval_id,
                    expected_payload_digest=digest,
                )
                request.status = (
                    RefundRequestStatus.APPROVED if approved else RefundRequestStatus.REJECTED
                )
                await db.flush()
                decision = (
                    ApprovalRequestStatus.APPROVED if approved else ApprovalRequestStatus.REJECTED
                )
                latest = await checkpoint_repo.get_latest_workflow_checkpoint(db, run_id)
                snapshot = await repo.lock_binding(
                    workspace, refund_request_id=request_id, approval_id=approval_id
                )
                if (
                    snapshot is None
                    or latest is None
                    or (actual.status, actual.decided_by, actual.decided_at)
                    != (decision.value, actor, now)
                    or (snapshot.decision, snapshot.decided_by, snapshot.decided_at)
                    != (decision.value, actor, now)
                    or checked_payload(snapshot, pending.db_run, self._binding) != review.payload
                    or checked_payload(request, pending.db_run, self._binding) != review.payload
                    or snapshot.bound_at != review.bound_at
                    or pending.db_run.status != ("paused" if approved else "cancelled")
                    or latest.sequence != pending.checkpoint.sequence + int(approved)
                    or (not approved and latest.id != pending.checkpoint.id)
                ):
                    raise RefundApprovalError("APPROVAL_BINDING_INVALID")
                if (
                    approved
                    and await repo.load_approved_binding(
                        workspace, run_id=run_id, refund_request_id=request_id
                    )
                    is None
                ):
                    raise RefundApprovalError("APPROVAL_BINDING_INVALID")
                result = RefundApprovalResult(
                    run_id, approval_id, request_id, decision, actor, now, digest, False
                )
        except SQLAlchemyError:
            raise RefundApprovalError("APPROVAL_STORAGE_UNAVAILABLE") from None

        if self._observer is not None:
            with suppress(Exception):
                await self._observer.record_event(
                    WorkflowObservationContext(run_id=run_id),
                    kind=TraceEventKind.APPROVAL_APPROVED
                    if approved
                    else TraceEventKind.APPROVAL_REJECTED,
                    payload={
                        "approval_id": str(approval_id),
                        "node_id": "approval",
                        "decided_by": str(actor),
                        "decided_at": now.isoformat(),
                        "decision_note": None,
                    },
                )
        if not approved:
            return result
        try:
            await self._dispatcher.dispatch(WorkflowExecutionJob(run_id))
        except Exception:
            raise ExternalServiceError(
                message="Workflow approval was committed but background dispatch failed.",
                code="WORKFLOW_DISPATCH_FAILED",
                details={"run_id": str(run_id)},
            ) from None
        return replace(result, dispatched=True)
