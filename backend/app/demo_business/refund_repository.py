"""Persistence primitives for Refund Guard's caller-owned demo transaction."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.demo_business.domain import (
    DEMO_WORKSPACE_ID,
    PaymentStatus,
    RefundRequestStatus,
    validate_money,
)
from app.demo_business.environment import DemoIsolationError, require_verified_demo_session
from app.demo_business.models import DemoOrder, DemoPayment, DemoRefundLedger, DemoRefundRequest
from app.demo_business.refund_authorization import utc_datetime

LEDGER_COMMITTED = "COMMITTED"


class RefundRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def _require_access(self, workspace_id: UUID) -> None:
        require_verified_demo_session(self._session)
        if workspace_id != DEMO_WORKSPACE_ID:
            raise DemoIsolationError("Refund storage requires the fixed demo workspace")

    async def lock_request(self, workspace_id: UUID, request_id: UUID) -> DemoRefundRequest | None:
        self._require_access(workspace_id)
        return await self._session.scalar(
            select(DemoRefundRequest)
            .where(
                DemoRefundRequest.workspace_id == workspace_id, DemoRefundRequest.id == request_id
            )
            .with_for_update()
        )

    async def lock_payment(
        self, workspace_id: UUID, order_id: UUID, payment_id: UUID
    ) -> DemoPayment | None:
        self._require_access(workspace_id)
        return await self._session.scalar(
            select(DemoPayment)
            .where(
                DemoPayment.workspace_id == workspace_id,
                DemoPayment.order_id == order_id,
                DemoPayment.id == payment_id,
            )
            .with_for_update()
        )

    async def load_order(self, workspace_id: UUID, order_id: UUID) -> DemoOrder | None:
        self._require_access(workspace_id)
        return await self._session.scalar(
            select(DemoOrder).where(
                DemoOrder.workspace_id == workspace_id, DemoOrder.id == order_id
            )
        )

    async def lock_ledger(self, workspace_id: UUID, payment_id: UUID) -> DemoRefundLedger | None:
        self._require_access(workspace_id)
        return await self._session.scalar(
            select(DemoRefundLedger)
            .where(
                DemoRefundLedger.workspace_id == workspace_id,
                DemoRefundLedger.payment_id == payment_id,
            )
            .with_for_update()
        )

    async def database_now(self, workspace_id: UUID) -> datetime:
        self._require_access(workspace_id)
        return utc_datetime(await self._session.scalar(select(func.clock_timestamp())))

    async def insert_committed_refund(
        self,
        workspace_id: UUID,
        request: DemoRefundRequest,
        payment: DemoPayment,
        committed_at: datetime,
    ) -> DemoRefundLedger:
        """Write the already authorized operation, leaving transaction control to the caller."""
        self._require_access(workspace_id)
        if (
            request.workspace_id != workspace_id
            or payment.workspace_id != workspace_id
            or request.payment_id != payment.id
            or request.customer_id != payment.customer_id
            or request.order_id != payment.order_id
            or request.status != RefundRequestStatus.APPROVED
            or payment.status != PaymentStatus.CAPTURED
            or request.amount_minor != payment.captured_minor
            or request.currency != payment.currency
        ):
            raise ValueError("Inconsistent refund persistence input")
        validate_money(request.amount_minor, request.currency)
        validate_money(payment.captured_minor, payment.currency)
        ledger = DemoRefundLedger(
            id=uuid4(),
            workspace_id=workspace_id,
            payment_id=payment.id,
            refund_request_id=request.id,
            run_id=request.run_id,
            amount_minor=request.amount_minor,
            currency=request.currency,
            status=LEDGER_COMMITTED,
            committed_at=utc_datetime(committed_at),
        )
        self._session.add(ledger)
        payment.status = PaymentStatus.REFUNDED.value
        request.status = RefundRequestStatus.EXECUTED.value
        await self._session.flush()
        for row in (ledger, payment, request):
            await self._session.refresh(row)
        return ledger
