from dataclasses import FrozenInstanceError
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from app.demo_business.domain import (
    DEMO_WORKSPACE_ID,
    MAX_MINOR,
    OrderStatus,
    PaymentStatus,
    RefundPreparation,
    RefundRequestStatus,
    demo_fixture_id,
    validate_money,
)


def test_fixed_workspace_id_matches_original_fixture():
    assert demo_fixture_id("workspace") == DEMO_WORKSPACE_ID
    assert UUID("6d841f50-b37c-52c2-922a-da44bc1a2a0e") == DEMO_WORKSPACE_ID


def test_domain_states():
    assert set(OrderStatus) == {"PAID", "FULFILLED", "CANCELLED"}
    assert set(PaymentStatus) == {"CAPTURED", "REFUNDED"}
    assert set(RefundRequestStatus) == {
        "PREPARED",
        "PENDING_APPROVAL",
        "APPROVED",
        "REJECTED",
        "EXPIRED",
        "EXECUTED",
    }


@pytest.mark.parametrize("amount", [False, True, None, 1.0, "1", 0, -1, MAX_MINOR + 1])
def test_strict_money_rejects_invalid_amounts(amount):
    with pytest.raises(ValueError, match="BIGINT"):
        validate_money(amount, "CNY")


@pytest.mark.parametrize("amount", [1, MAX_MINOR])
def test_accepts_bigint_boundaries(amount):
    validate_money(amount, "CNY")


@pytest.mark.parametrize("currency", ["USD", "cny", "", None])
def test_rejects_invalid_currency(currency):
    with pytest.raises(ValueError, match="only CNY"):
        validate_money(1, currency)


def test_refund_preparation_is_immutable_and_requires_aware_expiry():
    values = [
        uuid4(),
        uuid4(),
        uuid4(),
        1,
        "definition",
        uuid4(),
        uuid4(),
        uuid4(),
        100,
        "CNY",
        "v1",
        "payload",
    ]
    expiry = datetime(2026, 1, 1, tzinfo=UTC)
    preparation = RefundPreparation(*values, expiry)
    with pytest.raises(FrozenInstanceError):
        preparation.amount_minor = 700
    with pytest.raises(ValueError, match="timezone"):
        RefundPreparation(*values, expiry.replace(tzinfo=None))
