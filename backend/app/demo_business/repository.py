"""Workspace-scoped data access with application-owned transactions."""

from dataclasses import asdict
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Workflow, WorkflowRun
from app.demo_business.domain import (
    DEMO_WORKSPACE_ID,
    OrderStatus,
    PaymentStatus,
    RefundPreparation,
    RefundRequestStatus,
    validate_money,
)
from app.demo_business.environment import DemoIsolationError, require_verified_demo_session
from app.demo_business.models import DemoOrder, DemoPayment, DemoRefundRequest


class DemoBusinessRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def _require_demo_access(self, workspace_id: UUID) -> None:
        require_verified_demo_session(self._session)
        if workspace_id != DEMO_WORKSPACE_ID:
            raise DemoIsolationError("Repository access is restricted to the fixed demo workspace")

    async def get_order(self, workspace_id: UUID, reference: UUID | str) -> DemoOrder | None:
        self._require_demo_access(workspace_id)
        match = (
            DemoOrder.id == reference
            if isinstance(reference, UUID)
            else DemoOrder.order_number == reference
        )
        return await self._session.scalar(
            select(DemoOrder).where(DemoOrder.workspace_id == workspace_id, match)
        )

    async def list_payments(self, workspace_id: UUID, order_id: UUID) -> list[DemoPayment]:
        self._require_demo_access(workspace_id)
        payments = await self._session.scalars(
            select(DemoPayment)
            .where(DemoPayment.workspace_id == workspace_id, DemoPayment.order_id == order_id)
            .order_by(DemoPayment.captured_at, DemoPayment.id)
        )
        return list(payments)

    async def create_order(
        self,
        workspace_id: UUID,
        *,
        customer_id: UUID,
        order_number: str,
        order_lines: list[dict[str, object]],
        total_minor: int,
        currency: str,
    ) -> DemoOrder:
        self._require_demo_access(workspace_id)
        validate_money(total_minor, currency)
        order = DemoOrder(
            workspace_id=workspace_id,
            customer_id=customer_id,
            order_number=order_number,
            order_lines=order_lines,
            total_minor=total_minor,
            currency=currency,
            status=OrderStatus.PAID,
        )
        self._session.add(order)
        await self._session.flush()
        return order

    async def create_payment(
        self,
        workspace_id: UUID,
        *,
        customer_id: UUID,
        order_id: UUID,
        captured_minor: int,
        currency: str,
        captured_at: datetime,
    ) -> DemoPayment:
        self._require_demo_access(workspace_id)
        validate_money(captured_minor, currency)
        if captured_at.utcoffset() is None:
            raise ValueError("captured_at requires a timezone")
        payment = DemoPayment(
            workspace_id=workspace_id,
            customer_id=customer_id,
            order_id=order_id,
            captured_minor=captured_minor,
            currency=currency,
            captured_at=captured_at,
            status=PaymentStatus.CAPTURED,
        )
        self._session.add(payment)
        await self._session.flush()
        return payment

    async def prepare_refund(self, workspace_id: UUID, payload: RefundPreparation) -> UUID:
        self._require_demo_access(workspace_id)
        binding = await self._session.scalar(
            select(WorkflowRun.id)
            .join(Workflow, Workflow.id == WorkflowRun.workflow_id)
            .where(
                Workflow.workspace_id == workspace_id,
                WorkflowRun.id == payload.run_id,
                WorkflowRun.workflow_id == payload.workflow_id,
                WorkflowRun.workflow_revision == payload.workflow_revision,
                WorkflowRun.actor_user_id == payload.actor_user_id,
            )
        )
        if binding is None:
            raise ValueError("refund preparation does not match the workspace run")
        request = DemoRefundRequest(
            workspace_id=workspace_id,
            **asdict(payload),
            status=RefundRequestStatus.PREPARED,
        )
        self._session.add(request)
        await self._session.flush()
        return request.id
