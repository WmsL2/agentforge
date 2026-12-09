"""PostgreSQL models for the dedicated demonstration schema."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    MetaData,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.db.models import User, Workflow, WorkflowRun, Workspace
from app.demo_business.domain import CURRENCY, OrderStatus, PaymentStatus, RefundRequestStatus

DEMO_SCHEMA = "agentforge_demo"


class DemoBase(DeclarativeBase):
    metadata = MetaData(schema=DEMO_SCHEMA)


def _status_constraint(
    statuses: type[OrderStatus | PaymentStatus | RefundRequestStatus],
) -> CheckConstraint:
    values = ", ".join(f"'{status.value}'" for status in statuses)
    return CheckConstraint(f"status IN ({values})")


class DemoOrder(DemoBase):
    __tablename__ = "demo_orders"
    __table_args__ = (
        UniqueConstraint("workspace_id", "order_number", name="uq_demo_order_number"),
        UniqueConstraint(
            "workspace_id", "customer_id", "id", "currency", name="uq_demo_order_identity"
        ),
        _status_constraint(OrderStatus),
        CheckConstraint(f"total_minor > 0 AND currency = '{CURRENCY}'"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey(Workspace.__table__.c.id))
    customer_id: Mapped[UUID]
    order_number: Mapped[str] = mapped_column(String(40))
    order_lines: Mapped[list[dict[str, object]]] = mapped_column(JSONB)
    total_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[str] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DemoPayment(DemoBase):
    __tablename__ = "demo_payments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "customer_id", "order_id", "currency"],
            [
                f"{DEMO_SCHEMA}.demo_orders.{column}"
                for column in ("workspace_id", "customer_id", "id", "currency")
            ],
            name="fk_demo_payment_order",
        ),
        UniqueConstraint(
            "workspace_id",
            "customer_id",
            "order_id",
            "id",
            "captured_minor",
            "currency",
            name="uq_demo_payment_identity",
        ),
        _status_constraint(PaymentStatus),
        CheckConstraint(f"captured_minor > 0 AND currency = '{CURRENCY}'"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID]
    customer_id: Mapped[UUID]
    order_id: Mapped[UUID]
    captured_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[str] = mapped_column(String(24))
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class DemoRefundRequest(DemoBase):
    __tablename__ = "demo_refund_requests"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "customer_id", "order_id", "payment_id", "amount_minor", "currency"],
            [
                f"{DEMO_SCHEMA}.demo_payments.{column}"
                for column in (
                    "workspace_id",
                    "customer_id",
                    "order_id",
                    "id",
                    "captured_minor",
                    "currency",
                )
            ],
            name="fk_demo_request_payment",
        ),
        UniqueConstraint(
            "workspace_id",
            "payment_id",
            "id",
            "run_id",
            "amount_minor",
            "currency",
            name="uq_demo_request_identity",
        ),
        _status_constraint(RefundRequestStatus),
        CheckConstraint(f"amount_minor > 0 AND currency = '{CURRENCY}'"),
        CheckConstraint("workflow_revision > 0"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID]
    actor_user_id: Mapped[UUID] = mapped_column(ForeignKey(User.__table__.c.id))
    customer_id: Mapped[UUID]
    run_id: Mapped[UUID] = mapped_column(ForeignKey(WorkflowRun.__table__.c.id))
    workflow_id: Mapped[UUID] = mapped_column(ForeignKey(Workflow.__table__.c.id))
    workflow_revision: Mapped[int]
    definition_digest: Mapped[str] = mapped_column(String(64))
    order_id: Mapped[UUID]
    payment_id: Mapped[UUID]
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    policy_version: Mapped[str] = mapped_column(String(64))
    payload_digest: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(24))


class DemoRefundLedger(DemoBase):
    __tablename__ = "demo_refund_ledger"
    __table_args__ = (
        ForeignKeyConstraint(
            [
                "workspace_id",
                "payment_id",
                "refund_request_id",
                "run_id",
                "amount_minor",
                "currency",
            ],
            [
                f"{DEMO_SCHEMA}.demo_refund_requests.{column}"
                for column in (
                    "workspace_id",
                    "payment_id",
                    "id",
                    "run_id",
                    "amount_minor",
                    "currency",
                )
            ],
            name="fk_demo_ledger_request",
        ),
        UniqueConstraint("workspace_id", "payment_id", name="uq_demo_ledger_payment"),
        UniqueConstraint("refund_request_id", name="uq_demo_ledger_request"),
        CheckConstraint("status = 'COMMITTED'"),
        CheckConstraint(f"amount_minor > 0 AND currency = '{CURRENCY}'"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID]
    payment_id: Mapped[UUID]
    refund_request_id: Mapped[UUID]
    run_id: Mapped[UUID]
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[str] = mapped_column(String(16))
    committed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
