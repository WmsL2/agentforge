import asyncio
import json
from dataclasses import FrozenInstanceError, asdict, replace
from datetime import UTC, datetime, timedelta, timezone
from hashlib import sha256
from uuid import UUID, uuid4

import pytest

from app.demo_business.domain import DEMO_WORKSPACE_ID, MAX_MINOR, OrderStatus, RefundPreparation
from app.demo_business.refund_authorization import (
    DenyRefundAuthorization,
    DenyRefundEligibility,
    DenyRefundStage,
    RefundPayload,
    RefundPolicyFacts,
    definition_snapshot_digest,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)
SNAPSHOT = {
    "schema_version": 1,
    "entry_node_id": "approval",
    "nodes": [
        {"id": "approval", "kind": "approval", "config": {}, "metadata": {}},
        {"id": "refund", "kind": "agent", "config": {}, "metadata": {}},
    ],
    "edges": [
        {"id": "next", "source": "approval", "target": "refund", "metadata": {}, "condition": None}
    ],
    "metadata": {"label": "合成演示"},
}


def make_payload():
    return RefundPayload(
        workspace_id=DEMO_WORKSPACE_ID,
        actor_user_id=uuid4(),
        run_id=uuid4(),
        workflow_id=uuid4(),
        workflow_revision=1,
        definition_digest=definition_snapshot_digest(SNAPSHOT),
        customer_id=uuid4(),
        order_id=uuid4(),
        payment_id=uuid4(),
        amount_minor=100,
        currency="CNY",
        policy_version="demo-v1",
        expires_at=NOW + timedelta(hours=1),
    )


def test_definition_digest_encodes_exact_canonical_json():
    expected = {
        "contract": "agentforge.demo.workflow-definition.v1",
        "value": SNAPSHOT,
    }
    encoded = json.dumps(
        expected, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    assert definition_snapshot_digest(SNAPSHOT) == sha256(encoded).hexdigest()
    assert (
        definition_snapshot_digest(dict(reversed(list(SNAPSHOT.items()))))
        == sha256(encoded).hexdigest()
    )
    assert (
        definition_snapshot_digest({**SNAPSHOT, "nodes": list(reversed(SNAPSHOT["nodes"]))})
        != sha256(encoded).hexdigest()
    )


@pytest.mark.parametrize(
    "value",
    [
        [],
        None,
        {2: "invalid"},
        {"x": float("nan")},
        {"x": float("inf")},
        {"x": (1, 2)},
        {"x": b"bytes"},
        {"x": "\ud800"},
    ],
)
def test_definition_rejects_non_json_data(value):
    with pytest.raises(ValueError):
        definition_snapshot_digest(value)


def test_payload_digest_normalizes_expiry_and_can_be_used_before_insertion():
    payload = make_payload()
    shifted = replace(
        payload, expires_at=payload.expires_at.astimezone(timezone(timedelta(hours=5)))
    )
    assert shifted == payload and shifted.expires_at.tzinfo is UTC
    value = {k: str(v) if isinstance(v, UUID) else v for k, v in asdict(payload).items()}
    value["expires_at"] = "2026-01-01T01:00:00.000000Z"
    encoded = json.dumps(
        {"contract": "agentforge.demo.refund-payload.v1", "value": value},
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    assert shifted.digest() == payload.digest() == sha256(encoded).hexdigest()
    preparation = asdict(payload)
    preparation.pop("workspace_id")
    assert (
        RefundPreparation(**preparation, payload_digest=payload.digest()).payload_digest
        == payload.digest()
    )
    with pytest.raises(FrozenInstanceError):
        payload.amount_minor = 1


@pytest.mark.parametrize(
    "field",
    [
        "actor_user_id",
        "run_id",
        "workflow_id",
        "workflow_revision",
        "definition_digest",
        "customer_id",
        "order_id",
        "payment_id",
        "amount_minor",
        "policy_version",
        "expires_at",
    ],
)
def test_each_mutable_example_of_an_immutable_field_changes_the_digest(field):
    payload = make_payload()
    changes = {
        "workflow_revision": 2,
        "definition_digest": "0" * 64,
        "amount_minor": 101,
        "policy_version": "demo-v2",
        "expires_at": payload.expires_at + timedelta(microseconds=1),
    }
    other = replace(payload, **{field: changes.get(field, uuid4())})
    assert payload.digest() != other.digest()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("amount_minor", -1),
        ("amount_minor", 0),
        ("amount_minor", True),
        ("amount_minor", 1.0),
        ("amount_minor", MAX_MINOR + 1),
        ("currency", "USD"),
        ("workflow_revision", True),
        ("definition_digest", "A" * 64),
        ("actor_user_id", UUID(int=0)),
        ("workspace_id", uuid4()),
        ("policy_version", " "),
        ("expires_at", datetime(2026, 1, 1)),
    ],
)
def test_invalid_payload_is_rejected(field, value):
    with pytest.raises(ValueError):
        replace(make_payload(), **{field: value})


def test_defaults_deny_without_touching_the_session():
    async def invoke():
        assert await DenyRefundStage().verify_stage(None, None) is None
        assert await DenyRefundAuthorization().load_binding(None, None, uuid4()) is None

    asyncio.run(invoke())
    assert (
        DenyRefundEligibility().allows(make_payload(), RefundPolicyFacts(OrderStatus.PAID, 100))
        is False
    )
