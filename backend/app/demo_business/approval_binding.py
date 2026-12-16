"""Bind the fixed demo approval interruption to its immutable refund request."""

from collections.abc import Mapping
from dataclasses import fields
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.demo_business.domain import DEMO_WORKSPACE_ID, RefundRequestStatus
from app.demo_business.environment import open_demo_session, require_verified_demo_session
from app.demo_business.models import DemoRefundRequest
from app.demo_business.query_service import parse_order_reference
from app.demo_business.refund_authorization import RefundPayload
from app.demo_business.refund_authorization_repository import (
    AuthorizationStorageCode,
    AuthorizationStorageError,
    RefundAuthorizationRepository,
)
from app.demo_business.refund_policy import POLICY_VERSION, eligible_payment
from app.demo_business.refund_preparation import DemoRunBinding, require_bound_run, require_lease
from app.demo_business.refund_repository import RefundRepository
from app.demo_business.repository import DemoBusinessRepository
from app.services.workflow.application.background.domain import WorkflowExecutionLease
from app.services.workflow.application.background.durability import ApprovalInterruptionExtension

APPROVAL_NODE = "approval"
_DECISION_NODES = {"start", "intent", "knowledge", "decision"}
_DENIAL_CODES = {
    "INVALID_PROPOSAL",
    "INVALID_EXECUTION",
    "NOT_FOUND_OR_FORBIDDEN",
    "PAYMENT_SELECTION_REQUIRED",
    "POLICY_REJECTED",
    "REQUEST_CONFLICT",
}


class RefundApprovalError(RuntimeError):
    """A fixed business decision or integrity failure."""


async def lock_run_requests(db: AsyncSession, run_id: UUID) -> DemoRefundRequest | None:
    require_verified_demo_session(db)
    rows = (
        await db.scalars(
            select(DemoRefundRequest)
            .where(
                DemoRefundRequest.workspace_id == DEMO_WORKSPACE_ID,
                DemoRefundRequest.run_id == run_id,
            )
            .limit(2)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).all()
    if len(rows) > 1:
        raise RefundApprovalError("APPROVAL_BINDING_INVALID")
    return rows[0] if rows else None


def checked_payload(row, run, binding: DemoRunBinding) -> RefundPayload:
    try:
        payload = RefundPayload(
            **{field.name: getattr(row, field.name) for field in fields(RefundPayload)}
        )
        if (
            payload.workspace_id,
            payload.run_id,
            payload.actor_user_id,
            payload.workflow_id,
            payload.workflow_revision,
            payload.definition_digest,
            payload.policy_version,
        ) == (
            DEMO_WORKSPACE_ID,
            run.id,
            binding.actor_id,
            binding.workflow_id,
            binding.revision,
            binding.definition_digest,
            POLICY_VERSION,
        ) and payload.digest() == row.payload_digest:
            return payload
    except (TypeError, ValueError):
        pass
    raise RefundApprovalError("APPROVAL_BINDING_INVALID")


async def check_business_objects(
    db: AsyncSession, run, payload: RefundPayload, *, require_eligibility: bool
) -> None:
    workspace = DEMO_WORKSPACE_ID
    reference = parse_order_reference(run.input["order_id"])
    order = await DemoBusinessRepository(db).get_order(workspace, reference)
    refunds = RefundRepository(db)
    payment = await refunds.lock_payment(workspace, payload.order_id, payload.payment_id)
    if (
        order is None
        or payment is None
        or (order.id, order.customer_id, order.currency)
        != (payload.order_id, payload.customer_id, payload.currency)
        or (payment.customer_id, payment.captured_minor, payment.currency)
        != (payload.customer_id, payload.amount_minor, payload.currency)
    ):
        raise RefundApprovalError("APPROVAL_BINDING_INVALID")
    if require_eligibility and (
        not eligible_payment(order, payment)
        or await refunds.lock_ledger(workspace, payment.id) is not None
    ):
        raise RefundApprovalError("POLICY_REJECTED")


def check_interruption(run, checkpoint, approval) -> None:
    nodes = run.definition_snapshot.get("nodes", [])
    prompts = [
        node.get("config", {}).get("prompt")
        for node in nodes
        if node.get("id") == APPROVAL_NODE and node.get("kind") == "approval"
    ]
    completed = checkpoint.completed_node_ids
    if (
        run.status != "paused"
        or (checkpoint.run_id, checkpoint.workflow_revision, checkpoint.pending_node_id)
        != (run.id, run.workflow_revision, APPROVAL_NODE)
        or (approval.run_id, approval.workflow_revision, approval.node_id)
        != (run.id, run.workflow_revision, APPROVAL_NODE)
        or approval.status != "pending"
        or approval.decided_by is not None
        or approval.decided_at is not None
        or prompts != [approval.prompt]
        or checkpoint.interrupt
        != {
            "type": "approval_required",
            "payload": {"node_id": APPROVAL_NODE, "prompt": approval.prompt},
        }
        or len(completed) != len(_DECISION_NODES)
        or set(completed) != _DECISION_NODES
        or set(checkpoint.node_outputs) != _DECISION_NODES
        or checkpoint.node_outputs != run.node_outputs
    ):
        raise RefundApprovalError("APPROVAL_BINDING_INVALID")


def resolve_decision(checkpoint, request: DemoRefundRequest | None) -> None:
    decision = checkpoint.node_outputs["decision"]
    if isinstance(decision, Mapping) and decision.get("policy_version") == POLICY_VERSION:
        if (
            request is None
            and decision.get("status") == "DENIED"
            and set(decision) == {"status", "code", "policy_version"}
            and isinstance(decision["code"], str)
            and decision["code"] in _DENIAL_CODES
        ):
            return
        if (
            request is not None
            and decision.get("status") == "PREPARED"
            and set(decision) == {"status", "refund_request_id", "policy_version"}
            and request.id.int
            and decision["refund_request_id"] == str(request.id)
        ):
            return
    raise RefundApprovalError("APPROVAL_BINDING_INVALID")


def build_refund_approval_extension(
    environ: Mapping[str, str], binding: DemoRunBinding, lease: WorkflowExecutionLease
) -> ApprovalInterruptionExtension:
    settings = dict(environ)

    async def bind(db, row, checkpoint, previous, approval):
        require_verified_demo_session(db)
        await require_lease(db, lease)
        run = await require_bound_run(db, lease.run_id, binding)
        if row is not run or previous is None:
            raise RefundApprovalError("APPROVAL_BINDING_INVALID")
        check_interruption(run, checkpoint, approval)
        if (
            (previous.run_id, previous.workflow_revision, previous.sequence + 1)
            != (run.id, run.workflow_revision, checkpoint.sequence)
            or previous.pending_node_id != APPROVAL_NODE
            or previous.interrupt is not None
            or tuple(previous.completed_node_ids) != checkpoint.completed_node_ids
            or previous.node_outputs != checkpoint.node_outputs
        ):
            raise RefundApprovalError("APPROVAL_BINDING_INVALID")
        request = await lock_run_requests(db, run.id)
        resolve_decision(checkpoint, request)
        if request is None:
            return
        if request.status != RefundRequestStatus.PREPARED:
            raise RefundApprovalError("APPROVAL_BINDING_INVALID")
        payload = checked_payload(request, run, binding)
        await check_business_objects(db, run, payload, require_eligibility=False)
        refunds = RefundRepository(db)
        if await refunds.database_now(DEMO_WORKSPACE_ID) >= payload.expires_at:
            request.status = RefundRequestStatus.EXPIRED
        else:
            await check_business_objects(db, run, payload, require_eligibility=True)
            try:
                await RefundAuthorizationRepository(db).create_pending_binding(
                    DEMO_WORKSPACE_ID,
                    refund_request_id=request.id,
                    approval_id=approval.id,
                )
            except AuthorizationStorageError as error:
                if error.code is not AuthorizationStorageCode.EXPIRED:
                    raise
                request.status = RefundRequestStatus.EXPIRED
            else:
                request.status = RefundRequestStatus.PENDING_APPROVAL
        await db.flush()

    return ApprovalInterruptionExtension(lambda: open_demo_session(settings), bind)
