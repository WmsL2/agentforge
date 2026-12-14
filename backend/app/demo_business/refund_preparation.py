"""Prepare immutable synthetic refunds inside a fenced demo transaction."""

from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AuthorizationError, NotFoundError
from app.db.models import Workflow, WorkflowRun
from app.db.models.workflow.observability.run_step import WorkflowRunStep
from app.demo_business.domain import DEMO_WORKSPACE_ID, RefundPreparation, RefundRequestStatus
from app.demo_business.environment import open_demo_session, require_verified_demo_session
from app.demo_business.models import DemoRefundRequest
from app.demo_business.query_service import BusinessQueryError, parse_order_reference
from app.demo_business.refund_authorization import RefundPayload, definition_snapshot_digest
from app.demo_business.refund_policy import POLICY_VERSION, REQUEST_TTL, eligible_payment
from app.demo_business.refund_repository import RefundRepository
from app.demo_business.repository import DemoBusinessRepository
from app.repositories.workflow.run.claim import lock_and_validate_execution_lease
from app.services.workflow.application.background.domain import WorkflowExecutionLease
from app.services.workspace.authorization import WorkspaceAuthorizationService
from app.services.workspace.domain import WorkspacePermission

DECISION_NODE = "decision"
PREPARATION_FAILED = "Demo refund preparation failed."


class PreparationRejected(RuntimeError):
    """A fixed refusal code suitable for a workflow output."""


@dataclass(frozen=True, slots=True)
class DemoRunBinding:
    actor_id: UUID
    workflow_id: UUID
    revision: int
    definition_digest: str


async def require_bound_run(
    session: AsyncSession, run_id: UUID, binding: DemoRunBinding
) -> WorkflowRun:
    require_verified_demo_session(session)
    run = await session.get(WorkflowRun, run_id)
    workflow = await session.get(Workflow, binding.workflow_id)
    if (
        workflow is None
        or workflow.workspace_id != DEMO_WORKSPACE_ID
        or run is None
        or run.workflow_id != binding.workflow_id
        or run.workflow_revision != binding.revision
        or run.actor_user_id != binding.actor_id
        or definition_snapshot_digest(run.definition_snapshot) != binding.definition_digest
    ):
        raise PreparationRejected("INVALID_EXECUTION")
    try:
        await WorkspaceAuthorizationService(session).require_permission(
            DEMO_WORKSPACE_ID, binding.actor_id, WorkspacePermission.WORKFLOW_RUN
        )
    except (AuthorizationError, NotFoundError, ValueError):
        raise PreparationRejected("INVALID_EXECUTION") from None
    return run


async def require_lease(session: AsyncSession, lease: WorkflowExecutionLease) -> None:
    if not await lock_and_validate_execution_lease(session, lease):
        raise PreparationRejected("INVALID_EXECUTION")


def _reusable(request: DemoRefundRequest, expected: RefundPayload, now: datetime) -> bool:
    try:
        previous = RefundPayload(
            **{field.name: getattr(request, field.name) for field in fields(RefundPayload)}
        )
    except (TypeError, ValueError):
        return False
    return (
        request.status == RefundRequestStatus.PREPARED
        and now < previous.expires_at
        and previous.digest() == request.payload_digest
        and all(
            getattr(previous, field.name) == getattr(expected, field.name)
            for field in fields(RefundPayload)
            if field.name != "expires_at"
        )
    )


async def prepare_refund_request(
    environ: Mapping[str, str],
    binding: DemoRunBinding,
    lease: WorkflowExecutionLease,
    step_id: UUID,
    order_reference: str,
    payment_id: UUID | None,
) -> dict[str, str]:
    """Return a bounded decision only after the owning transaction exits."""
    try:
        try:
            reference = parse_order_reference(order_reference)
        except BusinessQueryError:
            raise PreparationRejected("INVALID_PROPOSAL") from None
        async with open_demo_session(environ) as session:
            await require_lease(session, lease)
            run = await require_bound_run(session, lease.run_id, binding)
            step = await session.get(WorkflowRunStep, step_id)
            if (
                run.status != "running"
                or step is None
                or (step.run_id, step.node_id, step.node_kind, step.status)
                != (run.id, DECISION_NODE, "agent", "running")
                or run.input.get("order_id") != order_reference
            ):
                raise PreparationRejected("INVALID_EXECUTION")
            workspace = DEMO_WORKSPACE_ID
            business = DemoBusinessRepository(session)
            refunds = RefundRepository(session)
            order = await business.get_order(workspace, reference)
            if order is None:
                raise PreparationRejected("NOT_FOUND_OR_FORBIDDEN")
            if payment_id is None:
                payments = await business.list_payments(workspace, order.id)
                if len(payments) != 1:
                    raise PreparationRejected("PAYMENT_SELECTION_REQUIRED")
                payment_id = payments[0].id
            payment = await refunds.lock_payment(workspace, order.id, payment_id)
            if payment is None or not eligible_payment(order, payment):
                raise PreparationRejected("POLICY_REJECTED")
            if await refunds.lock_ledger(workspace, payment.id) is not None:
                raise PreparationRejected("POLICY_REJECTED")
            now = await refunds.database_now(workspace)
            payload = RefundPayload(
                workspace,
                binding.actor_id,
                run.id,
                binding.workflow_id,
                binding.revision,
                binding.definition_digest,
                order.customer_id,
                order.id,
                payment.id,
                payment.captured_minor,
                payment.currency,
                POLICY_VERSION,
                now + REQUEST_TTL,
            )
            existing = (
                await session.scalars(
                    select(DemoRefundRequest)
                    .where(
                        DemoRefundRequest.workspace_id == workspace,
                        DemoRefundRequest.run_id == run.id,
                    )
                    .limit(2)
                    .with_for_update()
                )
            ).all()
            if existing:
                if len(existing) != 1 or not _reusable(existing[0], payload, now):
                    raise PreparationRejected("REQUEST_CONFLICT")
                request_id = existing[0].id
            else:
                values = asdict(payload)
                values.pop("workspace_id")
                request_id = await business.prepare_refund(
                    workspace, RefundPreparation(**values, payload_digest=payload.digest())
                )
            await require_lease(session, lease)
    except PreparationRejected as error:
        return {"status": "DENIED", "code": str(error), "policy_version": POLICY_VERSION}
    except Exception:
        raise RuntimeError(PREPARATION_FAILED) from None
    return {
        "status": "PREPARED",
        "refund_request_id": str(request_id),
        "policy_version": POLICY_VERSION,
    }
