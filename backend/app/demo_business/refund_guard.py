"""Transaction-owning, default-deny guard for isolated synthetic refunds."""

from collections.abc import Mapping
from dataclasses import dataclass, fields
from enum import StrEnum
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AuthorizationError, NotFoundError
from app.db.models import Workflow, WorkflowRun
from app.db.models.workflow.approval.model import ApprovalRequest
from app.db.models.workflow.observability.run_step import WorkflowRunStep
from app.demo_business.domain import (
    DEMO_WORKSPACE_ID,
    OrderStatus,
    PaymentStatus,
    RefundRequestStatus,
    validate_money,
)
from app.demo_business.environment import open_demo_session, require_verified_demo_session
from app.demo_business.models import DemoPayment, DemoRefundLedger, DemoRefundRequest
from app.demo_business.refund_authorization import (
    DenyRefundAuthorization,
    DenyRefundEligibility,
    DenyRefundStage,
    RefundAuthorizationBinding,
    RefundAuthorizationProvider,
    RefundEligibilityPolicy,
    RefundExecutionContext,
    RefundPayload,
    RefundPolicyFacts,
    RefundStage,
    RefundStageVerifier,
    VerifiedRefundStage,
    definition_snapshot_digest,
    utc_datetime,
    valid_digest,
    valid_id,
    valid_node_id,
    valid_revision,
)
from app.demo_business.refund_repository import LEDGER_COMMITTED, RefundRepository
from app.repositories.workflow.run.claim import lock_and_validate_execution_lease
from app.services.workflow.application.background.domain import WorkflowExecutionLease
from app.services.workflow.definition.model.domain import WorkflowNodeKind
from app.services.workflow.execution.approval.domain import ApprovalRequestStatus
from app.services.workflow.execution.observability.domain import RunStepStatus
from app.services.workflow.execution.run.domain import WorkflowRunStatus
from app.services.workspace.authorization import WorkspaceAuthorizationService
from app.services.workspace.domain import WorkspacePermission


class RefundErrorCode(StrEnum):
    INVALID_INPUT = "INVALID_INPUT"
    AUTHORIZATION_REQUIRED = "AUTHORIZATION_REQUIRED"
    BINDING_MISMATCH = "BINDING_MISMATCH"
    POLICY_REJECTED = "POLICY_REJECTED"
    EXECUTOR_INVALID = "EXECUTOR_INVALID"
    REQUEST_EXPIRED = "REQUEST_EXPIRED"
    CONFLICT = "CONFLICT"
    UPSTREAM_UNAVAILABLE = "UPSTREAM_UNAVAILABLE"


_MESSAGES = {
    RefundErrorCode.INVALID_INPUT: "Invalid refund request input.",
    RefundErrorCode.AUTHORIZATION_REQUIRED: "Refund authorization is required.",
    RefundErrorCode.BINDING_MISMATCH: "Refund binding could not be verified.",
    RefundErrorCode.POLICY_REJECTED: "Refund is not eligible under the current policy.",
    RefundErrorCode.EXECUTOR_INVALID: "Refund execution is not authorized.",
    RefundErrorCode.REQUEST_EXPIRED: "Refund request has expired.",
    RefundErrorCode.CONFLICT: "Refund conflicts with an existing operation.",
    RefundErrorCode.UPSTREAM_UNAVAILABLE: "Refund service is unavailable.",
}


class RefundGuardError(RuntimeError):
    def __init__(self, code: RefundErrorCode) -> None:
        self.code = code
        super().__init__(_MESSAGES[code])


class RefundOutcome(StrEnum):
    COMMITTED = "COMMITTED"
    ALREADY_COMMITTED = "ALREADY_COMMITTED"


@dataclass(frozen=True, slots=True)
class RefundResult:
    status: RefundOutcome
    ledger_id: UUID
    amount_minor: int
    currency: str


def _require_context(context: RefundExecutionContext | None) -> RefundExecutionContext:
    if (
        not isinstance(context, RefundExecutionContext)
        or context.workspace_id != DEMO_WORKSPACE_ID
        or not all(
            map(
                valid_id,
                (context.actor_user_id, context.run_id, context.workflow_id, context.step_id),
            )
        )
        or not valid_revision(context.workflow_revision)
        or not valid_digest(context.definition_digest)
        or context.stage is not RefundStage.EXECUTE_REFUND
        or not valid_node_id(context.node_id)
        or not isinstance(context.lease, WorkflowExecutionLease)
        or context.lease.run_id != context.run_id
        or not valid_id(context.lease.claim_token)
        or not valid_revision(context.lease.generation)
    ):
        raise RefundGuardError(RefundErrorCode.EXECUTOR_INVALID)
    try:
        utc_datetime(context.lease.expires_at)
    except (ValueError, OverflowError):
        raise RefundGuardError(RefundErrorCode.EXECUTOR_INVALID) from None
    return context


def _has_node(snapshot: dict, node_id: str, kind: WorkflowNodeKind) -> bool:
    nodes = snapshot.get("nodes")
    if type(nodes) is not list:
        return False
    matches = [node for node in nodes if type(node) is dict and node.get("id") == node_id]
    return len(matches) == 1 and matches[0].get("kind") == kind.value


async def _require_permission(
    session: AsyncSession, actor_id: UUID, permission: WorkspacePermission, code: RefundErrorCode
) -> None:
    try:
        await WorkspaceAuthorizationService(session).require_permission(
            DEMO_WORKSPACE_ID, actor_id, permission
        )
    except (AuthorizationError, NotFoundError, ValueError):
        raise RefundGuardError(code) from None


async def _verify_lease(session: AsyncSession, lease: WorkflowExecutionLease) -> None:
    if not await lock_and_validate_execution_lease(session, lease):
        raise RefundGuardError(RefundErrorCode.EXECUTOR_INVALID)


def _request_payload(request: DemoRefundRequest, context: RefundExecutionContext) -> RefundPayload:
    try:
        payload = RefundPayload(
            **{field.name: getattr(request, field.name) for field in fields(RefundPayload)}
        )
        digest = payload.digest()
    except (ValueError, OverflowError):
        raise RefundGuardError(RefundErrorCode.BINDING_MISMATCH) from None
    if (
        payload.actor_user_id != context.actor_user_id
        or payload.run_id != context.run_id
        or payload.workflow_id != context.workflow_id
        or payload.workflow_revision != context.workflow_revision
        or payload.definition_digest != context.definition_digest
        or not valid_digest(request.payload_digest)
        or request.payload_digest != digest
    ):
        raise RefundGuardError(RefundErrorCode.BINDING_MISMATCH)
    return payload


def _payment_matches(payment: DemoPayment | None, payload: RefundPayload) -> bool:
    return (
        payment is not None
        and payment.workspace_id == payload.workspace_id
        and payment.customer_id == payload.customer_id
        and payment.order_id == payload.order_id
        and payment.id == payload.payment_id
        and payment.currency == payload.currency
        and type(payment.captured_minor) is int
        and payment.captured_minor == payload.amount_minor
    )


def _ledger_result(
    ledger: DemoRefundLedger,
    request: DemoRefundRequest,
    payment: DemoPayment,
    payload: RefundPayload,
    outcome: RefundOutcome,
) -> RefundResult:
    if (
        ledger.workspace_id != payload.workspace_id
        or ledger.payment_id != payload.payment_id
        or not valid_id(ledger.id)
        or not valid_id(ledger.refund_request_id)
    ):
        raise RefundGuardError(RefundErrorCode.BINDING_MISMATCH)
    if ledger.refund_request_id != request.id:
        raise RefundGuardError(RefundErrorCode.CONFLICT)
    try:
        utc_datetime(ledger.committed_at)
    except (ValueError, OverflowError):
        raise RefundGuardError(RefundErrorCode.BINDING_MISMATCH) from None
    if (
        ledger.run_id != payload.run_id
        or type(ledger.amount_minor) is not int
        or ledger.amount_minor != payload.amount_minor
        or ledger.currency != payload.currency
        or ledger.status != LEDGER_COMMITTED
        or request.status != RefundRequestStatus.EXECUTED
        or payment.status != PaymentStatus.REFUNDED
    ):
        raise RefundGuardError(RefundErrorCode.BINDING_MISMATCH)
    return RefundResult(outcome, ledger.id, ledger.amount_minor, ledger.currency)


def _known_ledger_conflict(error: IntegrityError) -> bool:
    original = error.orig
    cause = getattr(original, "__cause__", None)
    constraint = getattr(original, "constraint_name", None) or getattr(
        cause, "constraint_name", None
    )
    return getattr(original, "sqlstate", None) == "23505" and constraint in {
        "uq_demo_ledger_payment",
        "uq_demo_ledger_request",
    }


class RefundGuard:
    """Run an authorized synthetic refund in an Atomic 2 verified transaction."""

    def __init__(
        self,
        environ: Mapping[str, str],
        *,
        stage_verifier: RefundStageVerifier | None = None,
        authorization_provider: RefundAuthorizationProvider | None = None,
        policy: RefundEligibilityPolicy | None = None,
    ) -> None:
        self._environ = dict(environ)
        self._stage = DenyRefundStage() if stage_verifier is None else stage_verifier
        self._authorization = (
            DenyRefundAuthorization() if authorization_provider is None else authorization_provider
        )
        self._policy = DenyRefundEligibility() if policy is None else policy

    async def execute(
        self, refund_request_id: UUID, *, context: RefundExecutionContext | None
    ) -> RefundResult:
        if not valid_id(refund_request_id):
            raise RefundGuardError(RefundErrorCode.INVALID_INPUT)
        context = _require_context(context)
        try:
            async with open_demo_session(self._environ) as session:
                require_verified_demo_session(session)
                result = await self._execute(session, context, refund_request_id)
            return result
        except RefundGuardError:
            raise
        except IntegrityError as error:
            # The owning context has already unwound. A later caller must verify afresh.
            code = (
                RefundErrorCode.CONFLICT
                if _known_ledger_conflict(error)
                else RefundErrorCode.UPSTREAM_UNAVAILABLE
            )
            raise RefundGuardError(code) from None
        except Exception:
            raise RefundGuardError(RefundErrorCode.UPSTREAM_UNAVAILABLE) from None

    async def _verify_execution(
        self, session: AsyncSession, context: RefundExecutionContext
    ) -> VerifiedRefundStage:
        await _require_permission(
            session,
            context.actor_user_id,
            WorkspacePermission.WORKFLOW_RUN,
            RefundErrorCode.EXECUTOR_INVALID,
        )
        await _verify_lease(session, context.lease)
        run = await session.scalar(select(WorkflowRun).where(WorkflowRun.id == context.run_id))
        workflow = await session.scalar(
            select(Workflow).where(
                Workflow.id == context.workflow_id, Workflow.workspace_id == context.workspace_id
            )
        )
        if (
            run is None
            or workflow is None
            or run.id != context.run_id
            or run.actor_user_id != context.actor_user_id
            or run.workflow_id != context.workflow_id
            or run.workflow_revision != context.workflow_revision
            or run.status != WorkflowRunStatus.RUNNING
            or workflow.id != context.workflow_id
            or workflow.workspace_id != context.workspace_id
        ):
            raise RefundGuardError(RefundErrorCode.EXECUTOR_INVALID)
        try:
            digest = definition_snapshot_digest(run.definition_snapshot)
        except ValueError:
            raise RefundGuardError(RefundErrorCode.EXECUTOR_INVALID) from None
        if digest != context.definition_digest or not _has_node(
            run.definition_snapshot, context.node_id, WorkflowNodeKind.AGENT
        ):
            raise RefundGuardError(RefundErrorCode.EXECUTOR_INVALID)
        step = await session.scalar(
            select(WorkflowRunStep).where(
                WorkflowRunStep.id == context.step_id, WorkflowRunStep.run_id == context.run_id
            )
        )
        if (
            step is None
            or step.id != context.step_id
            or step.run_id != context.run_id
            or step.node_id != context.node_id
            or step.node_kind != WorkflowNodeKind.AGENT
            or step.status != RunStepStatus.RUNNING
            or step.finished_at is not None
        ):
            raise RefundGuardError(RefundErrorCode.EXECUTOR_INVALID)
        stage = await self._stage.verify_stage(session, context)
        if (
            not isinstance(stage, VerifiedRefundStage)
            or stage.stage is not context.stage
            or stage.node_id != context.node_id
            or stage.step_id != step.id
            or not valid_node_id(stage.approval_node_id)
            or not _has_node(
                run.definition_snapshot, stage.approval_node_id, WorkflowNodeKind.APPROVAL
            )
        ):
            raise RefundGuardError(RefundErrorCode.EXECUTOR_INVALID)
        return stage

    async def _authorize(
        self,
        session: AsyncSession,
        repository: RefundRepository,
        context: RefundExecutionContext,
        stage: VerifiedRefundStage,
        request: DemoRefundRequest,
        payload: RefundPayload,
    ) -> None:
        binding = await self._authorization.load_binding(session, context, request.id)
        if binding is None:
            raise RefundGuardError(RefundErrorCode.AUTHORIZATION_REQUIRED)
        if (
            not isinstance(binding, RefundAuthorizationBinding)
            or binding.refund_request_id != request.id
            or not valid_id(binding.approval_id)
            or binding.decision is not ApprovalRequestStatus.APPROVED
            or not valid_id(binding.decided_by)
            or binding.payload != payload
            or binding.payload_digest != request.payload_digest
        ):
            raise RefundGuardError(RefundErrorCode.BINDING_MISMATCH)
        approval = await session.scalar(
            select(ApprovalRequest).where(
                ApprovalRequest.id == binding.approval_id, ApprovalRequest.run_id == context.run_id
            )
        )
        if (
            approval is None
            or approval.id != binding.approval_id
            or approval.run_id != context.run_id
            or approval.workflow_revision != context.workflow_revision
            or approval.node_id != stage.approval_node_id
            or approval.status != ApprovalRequestStatus.APPROVED
            or approval.decided_by != binding.decided_by
        ):
            raise RefundGuardError(RefundErrorCode.BINDING_MISMATCH)
        try:
            decided_at = utc_datetime(approval.decided_at)
            binding_time = utc_datetime(binding.decided_at)
            created_at = utc_datetime(approval.created_at)
        except (ValueError, OverflowError):
            raise RefundGuardError(RefundErrorCode.BINDING_MISMATCH) from None
        if (
            decided_at != binding_time
            or not created_at <= decided_at <= await repository.database_now(context.workspace_id)
        ):
            raise RefundGuardError(RefundErrorCode.BINDING_MISMATCH)
        await _require_permission(
            session,
            binding.decided_by,
            WorkspacePermission.APPROVAL_DECIDE,
            RefundErrorCode.AUTHORIZATION_REQUIRED,
        )

    async def _execute(
        self, session: AsyncSession, context: RefundExecutionContext, request_id: UUID
    ) -> RefundResult:
        stage = await self._verify_execution(session, context)
        workspace = context.workspace_id
        repository = RefundRepository(session)
        request = await repository.lock_request(workspace, request_id)
        if (
            request is None
            or request.id != request_id
            or request.workspace_id != workspace
            or request.actor_user_id != context.actor_user_id
            or request.run_id != context.run_id
            or request.workflow_id != context.workflow_id
            or request.workflow_revision != context.workflow_revision
        ):
            raise RefundGuardError(RefundErrorCode.AUTHORIZATION_REQUIRED)
        payload = _request_payload(request, context)
        payment = await repository.lock_payment(workspace, payload.order_id, payload.payment_id)
        order = await repository.load_order(workspace, payload.order_id)
        if (
            payment is None
            or order is None
            or not _payment_matches(payment, payload)
            or (order.workspace_id, order.customer_id, order.id, order.currency)
            != (workspace, payload.customer_id, payload.order_id, payload.currency)
        ):
            raise RefundGuardError(RefundErrorCode.BINDING_MISMATCH)
        await self._authorize(session, repository, context, stage, request, payload)

        ledger = await repository.lock_ledger(workspace, payment.id)
        if ledger is not None:
            result = _ledger_result(
                ledger, request, payment, payload, RefundOutcome.ALREADY_COMMITTED
            )
        else:
            if (
                request.status != RefundRequestStatus.APPROVED
                or payment.status != PaymentStatus.CAPTURED
            ):
                raise RefundGuardError(RefundErrorCode.POLICY_REJECTED)
            now = await repository.database_now(workspace)
            if now >= payload.expires_at:
                raise RefundGuardError(RefundErrorCode.REQUEST_EXPIRED)
            try:
                validate_money(order.total_minor, order.currency)
                facts = RefundPolicyFacts(OrderStatus(order.status), order.total_minor)
            except ValueError:
                raise RefundGuardError(RefundErrorCode.BINDING_MISMATCH) from None
            if self._policy.allows(payload, facts) is not True:
                raise RefundGuardError(RefundErrorCode.POLICY_REJECTED)
            ledger = await repository.insert_committed_refund(workspace, request, payment, now)
            if (
                request.id != request_id
                or _request_payload(request, context) != payload
                or not _payment_matches(payment, payload)
                or ledger.committed_at != now
            ):
                raise RefundGuardError(RefundErrorCode.BINDING_MISMATCH)
            result = _ledger_result(ledger, request, payment, payload, RefundOutcome.COMMITTED)
        await _verify_lease(session, context.lease)
        return result
