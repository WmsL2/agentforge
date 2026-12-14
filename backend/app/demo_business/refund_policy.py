"""Deterministic eligibility for the synthetic refund workflow."""

from datetime import timedelta

from app.demo_business.domain import OrderStatus, PaymentStatus, validate_money
from app.demo_business.models import DemoOrder, DemoPayment

POLICY_VERSION = "refund-policy-v1"
REQUEST_TTL = timedelta(minutes=15)


def eligible_payment(order: DemoOrder, payment: DemoPayment) -> bool:
    try:
        validate_money(order.total_minor, order.currency)
        validate_money(payment.captured_minor, payment.currency)
    except ValueError:
        return False
    return (
        order.status in (OrderStatus.PAID, OrderStatus.FULFILLED)
        and payment.status == PaymentStatus.CAPTURED
        and payment.workspace_id == order.workspace_id
        and payment.customer_id == order.customer_id
        and payment.order_id == order.id
        and payment.captured_minor <= order.total_minor
    )
