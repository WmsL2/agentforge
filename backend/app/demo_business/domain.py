"""Business data types independent of persistence and workflow execution."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import NAMESPACE_URL, UUID, uuid5

CURRENCY = "CNY"
MAX_MINOR = 2**63 - 1


def demo_fixture_id(label: str) -> UUID:
    """Compute the stable identity of a v0.14 synthetic fixture."""
    return uuid5(NAMESPACE_URL, f"agentforge:v0.14:demo:v1:{label}")


DEMO_WORKSPACE_ID = demo_fixture_id("workspace")


class OrderStatus(StrEnum):
    PAID = "PAID"
    FULFILLED = "FULFILLED"
    CANCELLED = "CANCELLED"


class PaymentStatus(StrEnum):
    CAPTURED = "CAPTURED"
    REFUNDED = "REFUNDED"


class RefundRequestStatus(StrEnum):
    PREPARED = "PREPARED"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    EXECUTED = "EXECUTED"


def validate_money(amount_minor: int, currency: str) -> None:
    """Reject conversions and values outside a positive signed PostgreSQL BIGINT."""
    if type(amount_minor) is not int or not 1 <= amount_minor <= MAX_MINOR:
        raise ValueError("amount_minor must be a positive BIGINT integer")
    if currency != CURRENCY:
        raise ValueError("only CNY is supported")


@dataclass(frozen=True, slots=True)
class RefundPreparation:
    """Immutable refund data supplied by a future trusted application service."""

    actor_user_id: UUID
    run_id: UUID
    workflow_id: UUID
    workflow_revision: int
    definition_digest: str
    customer_id: UUID
    order_id: UUID
    payment_id: UUID
    amount_minor: int
    currency: str
    policy_version: str
    payload_digest: str
    expires_at: datetime

    def __post_init__(self) -> None:
        validate_money(self.amount_minor, self.currency)
        if type(self.workflow_revision) is not int or self.workflow_revision < 1:
            raise ValueError("workflow_revision must be a positive integer")
        if self.expires_at.utcoffset() is None:
            raise ValueError("expires_at requires a timezone")
