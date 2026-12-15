"""Persist refund approval evidence within a caller-owned verified demo transaction."""

from __future__ import annotations

from dataclasses import asdict, fields
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Workflow, WorkflowRun
from app.db.models.workflow.approval.model import ApprovalRequest
from app.demo_business.domain import DEMO_WORKSPACE_ID, RefundRequestStatus
from app.demo_business.environment import DemoIsolationError, require_verified_demo_session
from app.demo_business.models import DemoRefundAuthorization, DemoRefundRequest

if TYPE_CHECKING:
    from app.demo_business.refund_authorization import RefundAuthorizationBinding, RefundPayload
    from app.services.workflow.execution.approval.domain import ApprovalRequestStatus


class AuthorizationStorageCode(StrEnum):
    INVALID_INPUT = "INVALID_INPUT"
    NOT_FOUND = "NOT_FOUND"
    INVALID_STATE = "INVALID_STATE"
    IDENTITY_MISMATCH = "IDENTITY_MISMATCH"
    PAYLOAD_MISMATCH = "PAYLOAD_MISMATCH"
    DUPLICATE_BINDING = "DUPLICATE_BINDING"
    EXPIRED = "EXPIRED"


class AuthorizationStorageError(ValueError):
    def __init__(self, code: AuthorizationStorageCode) -> None:
        self.code = code
        super().__init__(code.value)


def _payload(row: DemoRefundRequest | DemoRefundAuthorization) -> RefundPayload:
    from app.demo_business.refund_authorization import RefundPayload

    try:
        payload = RefundPayload(
            **{field.name: getattr(row, field.name) for field in fields(RefundPayload)}
        )
        if payload.digest() == row.payload_digest:
            return payload
    except ValueError:
        pass
    raise AuthorizationStorageError(AuthorizationStorageCode.PAYLOAD_MISMATCH)


def _decision(
    approval: ApprovalRequest, binding: DemoRefundAuthorization
) -> tuple[ApprovalRequestStatus, UUID, datetime]:
    from app.demo_business.refund_authorization import utc_datetime, valid_id
    from app.services.workflow.execution.approval.domain import ApprovalRequestStatus

    actor = approval.decided_by
    instant = approval.decided_at
    if approval.status not in (ApprovalRequestStatus.APPROVED, ApprovalRequestStatus.REJECTED):
        raise AuthorizationStorageError(AuthorizationStorageCode.INVALID_STATE)
    if actor is None or not valid_id(actor) or instant is None:
        raise AuthorizationStorageError(AuthorizationStorageCode.IDENTITY_MISMATCH)
    try:
        time = utc_datetime(instant)
        if time < utc_datetime(binding.bound_at):
            raise ValueError
    except ValueError:
        raise AuthorizationStorageError(AuthorizationStorageCode.IDENTITY_MISMATCH) from None
    return ApprovalRequestStatus(approval.status), actor, time


class RefundAuthorizationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def _require_access(self, workspace_id: UUID, *identifiers: UUID) -> None:
        require_verified_demo_session(self._session)
        if workspace_id != DEMO_WORKSPACE_ID:
            raise DemoIsolationError(
                "Refund authorization storage requires the fixed demo workspace"
            )
        # The existing contract imports workflow services. Keep module discovery isolated.
        from app.demo_business.refund_authorization import valid_id

        if not all(map(valid_id, identifiers)):
            raise AuthorizationStorageError(AuthorizationStorageCode.INVALID_INPUT)

    async def _lock_request(self, workspace_id: UUID, request_id: UUID) -> DemoRefundRequest | None:
        return await self._session.scalar(
            select(DemoRefundRequest)
            .where(
                DemoRefundRequest.workspace_id == workspace_id, DemoRefundRequest.id == request_id
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def _verify_approval(self, approval_id: UUID, payload: RefundPayload) -> ApprovalRequest:
        from app.demo_business.refund_authorization import (
            definition_snapshot_digest,
            valid_revision,
        )

        approval = await self._session.scalar(
            select(ApprovalRequest)
            .where(ApprovalRequest.id == approval_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if approval is None:
            raise AuthorizationStorageError(AuthorizationStorageCode.NOT_FOUND)
        if (
            approval.run_id != payload.run_id
            or not valid_revision(approval.workflow_revision)
            or approval.workflow_revision != payload.workflow_revision
            or approval.node_id != "approval"
        ):
            raise AuthorizationStorageError(AuthorizationStorageCode.IDENTITY_MISMATCH)
        run = await self._session.scalar(
            select(WorkflowRun)
            .join(Workflow, Workflow.id == WorkflowRun.workflow_id)
            .where(
                WorkflowRun.id == payload.run_id,
                WorkflowRun.workflow_id == payload.workflow_id,
                WorkflowRun.workflow_revision == payload.workflow_revision,
                WorkflowRun.actor_user_id == payload.actor_user_id,
                Workflow.workspace_id == payload.workspace_id,
            )
            .execution_options(populate_existing=True)
        )
        if run is None:
            raise AuthorizationStorageError(AuthorizationStorageCode.IDENTITY_MISMATCH)
        try:
            snapshot = run.definition_snapshot
            digest = definition_snapshot_digest(snapshot)
        except ValueError:
            raise AuthorizationStorageError(AuthorizationStorageCode.IDENTITY_MISMATCH) from None
        nodes = snapshot.get("nodes")
        if (
            digest != payload.definition_digest
            or not isinstance(nodes, list)
            or [
                node.get("kind")
                for node in nodes
                if isinstance(node, dict) and node.get("id") == "approval"
            ]
            != ["approval"]
        ):
            raise AuthorizationStorageError(AuthorizationStorageCode.IDENTITY_MISMATCH)
        return approval

    async def _now(self) -> datetime:
        from app.demo_business.refund_authorization import utc_datetime

        value = await self._session.scalar(select(func.clock_timestamp()))
        if value is None:
            raise RuntimeError("Demo database clock is unavailable")
        return utc_datetime(value)

    async def create_pending_binding(
        self, workspace_id: UUID, *, refund_request_id: UUID, approval_id: UUID
    ) -> None:
        self._require_access(workspace_id, refund_request_id, approval_id)
        from app.services.workflow.execution.approval.domain import ApprovalRequestStatus

        request = await self._lock_request(workspace_id, refund_request_id)
        if request is None:
            raise AuthorizationStorageError(AuthorizationStorageCode.NOT_FOUND)
        duplicate = await self._session.scalar(
            select(DemoRefundAuthorization.refund_request_id)
            .where(
                DemoRefundAuthorization.workspace_id == workspace_id,
                or_(
                    DemoRefundAuthorization.refund_request_id == refund_request_id,
                    DemoRefundAuthorization.approval_id == approval_id,
                ),
            )
            .limit(1)
            .with_for_update()
        )
        if duplicate is not None:
            raise AuthorizationStorageError(AuthorizationStorageCode.DUPLICATE_BINDING)
        if request.status != RefundRequestStatus.PREPARED:
            raise AuthorizationStorageError(AuthorizationStorageCode.INVALID_STATE)
        payload = _payload(request)
        approval = await self._verify_approval(approval_id, payload)
        if (
            approval.status != ApprovalRequestStatus.PENDING
            or approval.decided_by is not None
            or approval.decided_at is not None
        ):
            raise AuthorizationStorageError(AuthorizationStorageCode.INVALID_STATE)
        now = await self._now()
        if now >= payload.expires_at:
            raise AuthorizationStorageError(AuthorizationStorageCode.EXPIRED)
        self._session.add(
            DemoRefundAuthorization(
                refund_request_id=refund_request_id,
                approval_id=approval_id,
                decision=ApprovalRequestStatus.PENDING.value,
                bound_at=now,
                payload_digest=request.payload_digest,
                **asdict(payload),
            )
        )
        await self._session.flush()

    async def lock_binding(
        self, workspace_id: UUID, *, refund_request_id: UUID, approval_id: UUID
    ) -> DemoRefundAuthorization | None:
        self._require_access(workspace_id, refund_request_id, approval_id)
        return await self._session.scalar(
            select(DemoRefundAuthorization)
            .where(
                DemoRefundAuthorization.workspace_id == workspace_id,
                DemoRefundAuthorization.refund_request_id == refund_request_id,
                DemoRefundAuthorization.approval_id == approval_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def record_decision(
        self,
        workspace_id: UUID,
        *,
        refund_request_id: UUID,
        approval_id: UUID,
        expected_payload_digest: str,
    ) -> None:
        self._require_access(workspace_id, refund_request_id, approval_id)
        from app.demo_business.refund_authorization import valid_digest
        from app.services.workflow.execution.approval.domain import ApprovalRequestStatus

        if not valid_digest(expected_payload_digest):
            raise AuthorizationStorageError(AuthorizationStorageCode.INVALID_INPUT)
        # Include the caller's in-transaction approval and request updates before refreshing.
        await self._session.flush()
        request = await self._lock_request(workspace_id, refund_request_id)
        binding = await self.lock_binding(
            workspace_id, refund_request_id=refund_request_id, approval_id=approval_id
        )
        if request is None or binding is None:
            raise AuthorizationStorageError(AuthorizationStorageCode.NOT_FOUND)
        if (
            binding.decision != ApprovalRequestStatus.PENDING
            or request.status != RefundRequestStatus.PENDING_APPROVAL
        ):
            raise AuthorizationStorageError(AuthorizationStorageCode.INVALID_STATE)
        payload = _payload(binding)
        if binding.payload_digest != expected_payload_digest or _payload(request) != payload:
            raise AuthorizationStorageError(AuthorizationStorageCode.PAYLOAD_MISMATCH)
        approval = await self._verify_approval(approval_id, payload)
        decision, actor, decided_at = _decision(approval, binding)
        now = await self._now()
        if decided_at > now:
            raise AuthorizationStorageError(AuthorizationStorageCode.IDENTITY_MISMATCH)
        if (
            decision is ApprovalRequestStatus.APPROVED
            and max(decided_at, now) >= payload.expires_at
        ):
            raise AuthorizationStorageError(AuthorizationStorageCode.EXPIRED)
        binding.decision = decision.value
        binding.decided_by = actor
        binding.decided_at = decided_at
        await self._session.flush()

    async def load_approved_binding(
        self, workspace_id: UUID, *, run_id: UUID, refund_request_id: UUID
    ) -> RefundAuthorizationBinding | None:
        self._require_access(workspace_id, run_id, refund_request_id)
        from app.demo_business.refund_authorization import RefundAuthorizationBinding
        from app.services.workflow.execution.approval.domain import ApprovalRequestStatus

        request = await self._lock_request(workspace_id, refund_request_id)
        binding = await self._session.scalar(
            select(DemoRefundAuthorization)
            .where(
                DemoRefundAuthorization.workspace_id == workspace_id,
                DemoRefundAuthorization.run_id == run_id,
                DemoRefundAuthorization.refund_request_id == refund_request_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if binding is None or binding.decision != ApprovalRequestStatus.APPROVED:
            return None
        if request is None:
            raise AuthorizationStorageError(AuthorizationStorageCode.NOT_FOUND)
        if request.status not in (RefundRequestStatus.APPROVED, RefundRequestStatus.EXECUTED):
            raise AuthorizationStorageError(AuthorizationStorageCode.INVALID_STATE)
        payload = _payload(binding)
        if _payload(request) != payload:
            raise AuthorizationStorageError(AuthorizationStorageCode.PAYLOAD_MISMATCH)
        approval = await self._verify_approval(binding.approval_id, payload)
        decision, actor, instant = _decision(approval, binding)
        if (
            decision is not ApprovalRequestStatus.APPROVED
            or actor != binding.decided_by
            or instant != binding.decided_at
            or instant >= payload.expires_at
        ):
            raise AuthorizationStorageError(AuthorizationStorageCode.IDENTITY_MISMATCH)
        return RefundAuthorizationBinding(
            refund_request_id,
            binding.approval_id,
            decision,
            actor,
            instant,
            payload,
            binding.payload_digest,
        )
