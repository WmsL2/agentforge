import asyncio
from dataclasses import asdict, fields, replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

import pytest
from sqlalchemy.dialects.postgresql import dialect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.demo_business import refund_authorization_repository as storage
from app.demo_business.domain import DEMO_WORKSPACE_ID
from app.demo_business.environment import DemoIsolationError
from app.demo_business.refund_authorization import (
    RefundPayload,
    definition_snapshot_digest,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)
SNAPSHOT = {"nodes": [{"id": "approval", "kind": "approval"}], "edges": []}
NO_ID = UUID(int=0)
METHODS = ("create_pending_binding", "lock_binding", "record_decision", "load_approved_binding")


@pytest.fixture
def state(monkeypatch):
    identifiers = [uuid4() for _ in range(7)]
    actor, run_id, workflow_id, customer, order, payment, approver = identifiers
    payload = RefundPayload(
        DEMO_WORKSPACE_ID,
        actor,
        run_id,
        workflow_id,
        1,
        definition_snapshot_digest(SNAPSHOT),
        customer,
        order,
        payment,
        29900,
        "CNY",
        "policy-test",
        NOW + timedelta(hours=1),
    )
    request_id, approval_id = uuid4(), uuid4()
    common = {**asdict(payload), "payload_digest": payload.digest()}
    request = SimpleNamespace(**common, id=request_id, status="PREPARED")
    approval = SimpleNamespace(
        id=approval_id,
        run_id=run_id,
        workflow_revision=1,
        node_id="approval",
        status="pending",
        decided_by=None,
        decided_at=None,
    )
    run = SimpleNamespace(definition_snapshot=SNAPSHOT)
    binding = SimpleNamespace(
        **common,
        refund_request_id=request_id,
        approval_id=approval_id,
        bound_at=NOW,
        decision="pending",
        decided_by=None,
        decided_at=None,
    )
    db = SimpleNamespace(
        scalar=AsyncMock(), add=Mock(), flush=AsyncMock(), commit=AsyncMock(), rollback=AsyncMock()
    )
    verified = Mock()
    monkeypatch.setattr(storage, "require_verified_demo_session", verified)
    repo = storage.RefundAuthorizationRepository(cast(AsyncSession, db))

    def call(method, **changes):
        args = {"workspace_id": DEMO_WORKSPACE_ID, "refund_request_id": request_id}
        if method == "load_approved_binding":
            args["run_id"] = run_id
        else:
            args["approval_id"] = approval_id
        if method == "record_decision":
            args["expected_payload_digest"] = payload.digest()
        return asyncio.run(getattr(repo, method)(**(args | changes)))

    def decide(status="approved"):
        approval.status, approval.decided_by, approval.decided_at = (
            status,
            approver,
            NOW + timedelta(minutes=1),
        )
        request.status = "PENDING_APPROVAL"
        db.scalar.side_effect = [request, binding, approval, run, NOW + timedelta(minutes=2)]

    def approved():
        decide()
        request.status = "APPROVED"
        binding.decision, binding.decided_by, binding.decided_at = (
            approval.status,
            approval.decided_by,
            approval.decided_at,
        )
        db.scalar.side_effect = [request, binding, approval, run]

    yield SimpleNamespace(**{key: value for key, value in locals().items() if key != "monkeypatch"})
    db.commit.assert_not_called()
    db.rollback.assert_not_called()


def reject(code):
    return pytest.raises(storage.AuthorizationStorageError, match=f"^{code}$")


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("invalid", ["session", "workspace", "request-id", "related-id"])
def test_validation_precedes_sql(state, method, invalid):
    changes = {}
    if invalid == "session":
        state.verified.side_effect = DemoIsolationError("unverified")
    elif invalid == "workspace":
        changes["workspace_id"] = uuid4()
    else:
        argument = "refund_request_id"
        if invalid == "related-id":
            argument = "run_id" if method == "load_approved_binding" else "approval_id"
        changes[argument] = NO_ID
    error = (
        pytest.raises(DemoIsolationError)
        if invalid in ("workspace", "session")
        else reject("INVALID_INPUT")
    )
    with error:
        state.call(method, **changes)
    state.verified.assert_called_once_with(state.db)
    state.db.scalar.assert_not_awaited()
    state.db.flush.assert_not_awaited()


def test_create_uses_independent_immutable_payload_and_verified_locks(state):
    state.db.scalar.side_effect = [state.request, None, state.approval, state.run, NOW]
    state.call("create_pending_binding")
    (record,), _ = state.db.add.call_args
    assert {key: getattr(record, key) for key in state.common} == state.common
    assert (record.refund_request_id, record.approval_id) == (state.request_id, state.approval_id)
    assert (record.decision, record.decided_by, record.decided_at, record.bound_at) == (
        "pending",
        None,
        None,
        NOW,
    )
    assert state.request.status == "PREPARED"
    state.db.flush.assert_awaited_once()
    for index in (0, 1, 2):
        assert "FOR UPDATE" in str(
            state.db.scalar.await_args_list[index].args[0].compile(dialect=dialect())
        )
    run_query = state.db.scalar.await_args_list[3].args[0]
    assert set(run_query.compile().params.values()) == {
        DEMO_WORKSPACE_ID,
        state.payload.actor_user_id,
        state.payload.workflow_id,
        state.payload.run_id,
        1,
    }
    assert run_query.get_execution_options()["populate_existing"]


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ("missing-request", "NOT_FOUND"),
        ("missing-approval", "NOT_FOUND"),
        ("cross-run", "IDENTITY_MISMATCH"),
        ("revision", "IDENTITY_MISMATCH"),
        ("node", "IDENTITY_MISMATCH"),
        ("invalid-digest", "PAYLOAD_MISMATCH"),
        ("duplicate", "DUPLICATE_BINDING"),
        ("wrong-run", "IDENTITY_MISMATCH"),
        ("snapshot", "IDENTITY_MISMATCH"),
        ("binding-expired", "EXPIRED"),
        ("old-request", "INVALID_STATE"),
        ("pending-with-actor", "INVALID_STATE"),
        ("pending-with-time", "INVALID_STATE"),
    ],
)
def test_pending_binding_rejects_invalid_persisted_facts(state, change, code):
    request, approval, run = state.request, state.approval, state.run
    existing, now = None, NOW
    if change == "missing-request":
        request = None
    elif change == "missing-approval":
        approval = None
    elif change == "cross-run":
        approval.run_id = uuid4()
    elif change == "revision":
        approval.workflow_revision = 2
    elif change == "node":
        approval.node_id = "other"
    elif change == "invalid-digest":
        request.payload_digest = "B" * 64
    elif change == "duplicate":
        existing = state.request_id
    elif change == "wrong-run":
        run = None
    elif change == "snapshot":
        run.definition_snapshot = {"nodes": []}
    elif change == "binding-expired":
        now = state.payload.expires_at
    elif change == "old-request":
        request.status = "PENDING_APPROVAL"
    elif change == "pending-with-actor":
        approval.decided_by = state.approver
    else:
        approval.decided_at = NOW
    state.db.scalar.side_effect = [request, existing, approval, run, now]
    with reject(code):
        state.call("create_pending_binding")
    state.db.add.assert_not_called()
    state.db.flush.assert_not_awaited()


def test_lock_binding_queries_full_scope_and_refreshes_under_lock(state):
    state.db.scalar.return_value = None
    assert state.call("lock_binding") is None
    statement = state.db.scalar.await_args.args[0]
    compiled = statement.compile(dialect=dialect())
    assert set(compiled.params.values()) == {DEMO_WORKSPACE_ID, state.request_id, state.approval_id}
    assert "FOR UPDATE" in str(compiled)
    assert statement.get_execution_options()["populate_existing"]
    state.db.flush.assert_not_awaited()


@pytest.mark.parametrize("decision", ["approved", "rejected"])
def test_decision_from_real_approval_fields_leaves_business_snapshot_unchanged(state, decision):
    state.decide(decision)
    if decision == "rejected":
        state.db.scalar.side_effect = [
            state.request,
            state.binding,
            state.approval,
            state.run,
            state.payload.expires_at,
        ]
    before = vars(state.binding).copy()
    state.call("record_decision")
    assert vars(state.binding) == {
        **before,
        "decision": decision,
        "decided_by": state.approver,
        "decided_at": state.approval.decided_at,
    }
    assert state.request.status == "PENDING_APPROVAL" and state.approval.status == decision
    assert state.db.flush.await_count == 2


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ("pending-approval", "INVALID_STATE"),
        ("approved-binding", "INVALID_STATE"),
        ("rejected-binding", "INVALID_STATE"),
        ("missing-actor", "IDENTITY_MISMATCH"),
        ("missing-time", "IDENTITY_MISMATCH"),
        ("naive-time", "IDENTITY_MISMATCH"),
        ("early-time", "IDENTITY_MISMATCH"),
        ("future-time", "IDENTITY_MISMATCH"),
        ("late-write", "EXPIRED"),
        ("late-approval", "EXPIRED"),
        ("snapshot-tamper", "PAYLOAD_MISMATCH"),
        ("request-and-digest", "PAYLOAD_MISMATCH"),
        ("wrong-expected", "PAYLOAD_MISMATCH"),
        ("invalid-expected", "INVALID_INPUT"),
    ],
)
def test_record_rejects_tampering_expiry_and_invalid_decisions(state, change, code):
    state.decide()
    args = {}
    if change == "pending-approval":
        state.approval.status = "pending"
    elif change in ("approved-binding", "rejected-binding"):
        state.binding.decision = change.split("-")[0]
    elif change == "missing-actor":
        state.approval.decided_by = None
    elif change == "missing-time":
        state.approval.decided_at = None
    elif change == "naive-time":
        state.approval.decided_at = NOW.replace(tzinfo=None)
    elif change == "early-time":
        state.approval.decided_at = NOW - timedelta(seconds=1)
    elif change == "future-time":
        state.approval.decided_at = NOW + timedelta(minutes=5)
    elif change in ("late-write", "late-approval"):
        state.db.scalar.side_effect = [
            state.request,
            state.binding,
            state.approval,
            state.run,
            state.payload.expires_at,
        ]
        if change == "late-approval":
            state.approval.decided_at = state.payload.expires_at
    elif change == "snapshot-tamper":
        state.binding.policy_version = "different"
    elif change == "request-and-digest":
        state.request.policy_version = "changed"
        state.request.payload_digest = replace(state.payload, policy_version="changed").digest()
    else:
        args["expected_payload_digest"] = "c" * 64 if change == "wrong-expected" else "not-a-digest"
    before = vars(state.binding).copy()
    with reject(code):
        state.call("record_decision", **args)
    assert vars(state.binding) == before
    assert state.db.flush.await_count == (0 if change == "invalid-expected" else 1)


@pytest.mark.parametrize("status", [None, "pending", "rejected"])
def test_missing_or_nonapproved_binding_returns_no_evidence(state, status):
    state.binding.decision = status
    state.db.scalar.side_effect = [state.request, state.binding if status else None]
    assert state.call("load_approved_binding") is None


def test_executed_expired_request_returns_original_evidence_without_using_current_time(state):
    state.approved()
    state.request.status = "EXECUTED"
    # The approved instant predates expiry. No current-time query gates replay evidence.
    expected = state.binding.decided_at
    binding = state.call("load_approved_binding")
    assert (binding.refund_request_id, binding.approval_id) == (state.request_id, state.approval_id)
    assert (binding.payload, binding.payload_digest, binding.decided_at) == (
        state.payload,
        state.payload.digest(),
        expected,
    )
    assert state.db.scalar.await_count == 4
    assert "FOR UPDATE" in str(state.db.scalar.await_args_list[1].args[0])


@pytest.mark.parametrize(
    "change",
    [
        "approval-actor",
        "approval-time",
        "request",
        "unapproved-request",
        "expired-approved-instant",
    ],
)
def test_load_cross_checks_approval_and_independent_snapshot(state, change):
    state.approved()
    if change == "approval-actor":
        state.approval.decided_by = uuid4()
    elif change == "approval-time":
        state.approval.decided_at += timedelta(seconds=1)
    elif change == "request":
        state.request.policy_version = "changed"
        state.request.payload_digest = replace(state.payload, policy_version="changed").digest()
    elif change == "unapproved-request":
        state.request.status = "PENDING_APPROVAL"
    else:
        state.approval.decided_at = state.binding.decided_at = state.payload.expires_at
    with pytest.raises(storage.AuthorizationStorageError):
        state.call("load_approved_binding")


def test_database_flush_failure_propagates_to_transaction_owner(state):
    state.db.scalar.side_effect = [state.request, None, state.approval, state.run, NOW]
    failure = IntegrityError("statement", {}, RuntimeError())
    state.db.flush.side_effect = failure
    with pytest.raises(IntegrityError) as error:
        state.call("create_pending_binding")
    assert error.value is failure
    assert state.db.scalar.await_count == 5
    assert {field.name for field in fields(RefundPayload)} <= set(state.common)
