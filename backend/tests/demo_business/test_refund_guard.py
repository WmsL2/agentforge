import asyncio
from contextlib import asynccontextmanager
from dataclasses import asdict, replace
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from app.db.models import Workflow, WorkflowRun, WorkspaceMembership
from app.db.models.workflow.approval.model import ApprovalRequest
from app.db.models.workflow.observability.run_step import WorkflowRunStep
from app.demo_business import refund_guard, refund_repository
from app.demo_business.domain import DEMO_WORKSPACE_ID, MAX_MINOR
from app.demo_business.models import DemoOrder, DemoPayment, DemoRefundLedger, DemoRefundRequest
from app.demo_business.refund_authorization import (
    RefundAuthorizationBinding,
    RefundExecutionContext,
    RefundStage,
    VerifiedRefundStage,
)
from app.demo_business.refund_guard import RefundGuard, RefundGuardError
from app.services.workflow.application.background.domain import WorkflowExecutionLease
from app.services.workflow.execution.approval.domain import ApprovalRequestStatus
from tests.demo_business.test_refund_authorization import NOW, SNAPSHOT, make_payload


@pytest.fixture
def scenario(monkeypatch):
    payload = make_payload()
    expires = NOW + timedelta(minutes=10)
    lease = WorkflowExecutionLease(payload.run_id, uuid4(), 2, expires)
    context = RefundExecutionContext(
        DEMO_WORKSPACE_ID,
        payload.actor_user_id,
        payload.run_id,
        payload.workflow_id,
        payload.workflow_revision,
        payload.definition_digest,
        RefundStage.EXECUTE_REFUND,
        "refund",
        uuid4(),
        lease,
    )
    request = DemoRefundRequest(
        id=uuid4(), **asdict(payload), payload_digest=payload.digest(), status="APPROVED"
    )
    order = DemoOrder(
        id=payload.order_id,
        workspace_id=DEMO_WORKSPACE_ID,
        customer_id=payload.customer_id,
        total_minor=100,
        currency="CNY",
        status="FULFILLED",
    )
    payment = DemoPayment(
        id=payload.payment_id,
        order_id=order.id,
        workspace_id=DEMO_WORKSPACE_ID,
        customer_id=payload.customer_id,
        captured_minor=100,
        currency="CNY",
        status="CAPTURED",
    )
    run = WorkflowRun(
        id=payload.run_id,
        workflow_id=payload.workflow_id,
        actor_user_id=payload.actor_user_id,
        workflow_revision=payload.workflow_revision,
        status="running",
        definition_snapshot=SNAPSHOT,
        execution_claim_token=lease.claim_token,
        execution_claim_generation=lease.generation,
        execution_lease_expires_at=expires,
    )
    workflow = Workflow(id=payload.workflow_id, workspace_id=DEMO_WORKSPACE_ID, revision=2)
    step = WorkflowRunStep(
        id=context.step_id, run_id=run.id, node_id="refund", node_kind="agent", status="running"
    )
    approver = uuid4()
    approval = ApprovalRequest(
        id=uuid4(),
        run_id=run.id,
        workflow_revision=run.workflow_revision,
        node_id="approval",
        status="approved",
        decided_by=approver,
        created_at=NOW - timedelta(minutes=5),
        decided_at=NOW,
    )
    binding = RefundAuthorizationBinding(
        request.id,
        approval.id,
        ApprovalRequestStatus.APPROVED,
        approver,
        NOW,
        payload,
        payload.digest(),
    )
    events = []
    rows = {
        WorkflowRun: run,
        Workflow: workflow,
        WorkflowRunStep: step,
        ApprovalRequest: approval,
        DemoRefundRequest: request,
        DemoPayment: payment,
        DemoOrder: order,
        DemoRefundLedger: None,
    }
    role = {context.actor_user_id: "member", approver: "admin"}
    session = AsyncMock()
    session.add = Mock()
    controls = SimpleNamespace(now=NOW, commit_error=None, flush_error=None, lose_lease=False)

    async def scalar(statement):
        sql = str(statement)
        params = statement.compile().params
        if sql.startswith("SELECT workflow_runs.id "):
            if "FOR UPDATE" in sql:
                events.append("lock-run")
                return run.id
            events.append("check-lease")
            assert "clock_timestamp()" in sql
            assert "execution_claim_token" in sql and "execution_claim_generation" in sql
            hit = (
                run.execution_claim_token in params.values()
                and run.execution_claim_generation in params.values()
                and run.execution_lease_expires_at > controls.now
                and not (controls.lose_lease and events.count("check-lease") > 1)
            )
            return run.id if hit else None
        entity = statement.column_descriptions[0].get("entity")
        if entity is None:
            assert "clock_timestamp()" in sql
            events.append("clock")
            return controls.now
        events.append(entity.__name__)
        return rows[entity]

    async def membership(model, key):
        workspace, actor = key
        assert model is WorkspaceMembership and workspace == DEMO_WORKSPACE_ID
        events.append(
            "actor-membership" if actor == context.actor_user_id else "approver-membership"
        )
        return (
            WorkspaceMembership(workspace_id=workspace, user_id=actor, role=role[actor])
            if actor in role
            else None
        )

    def add(row):
        events.append("insert")
        rows[DemoRefundLedger] = row

    async def flush():
        events.append("flush")
        if controls.flush_error is not None:
            raise controls.flush_error

    async def refresh(_row):
        events.append("refresh")

    session.scalar.side_effect = scalar
    session.get.side_effect = membership
    session.add.side_effect = add
    session.flush.side_effect = flush
    session.refresh.side_effect = refresh

    @asynccontextmanager
    async def open_session(_environ):
        events.append("begin")
        before = (request.status, payment.status, rows[DemoRefundLedger])
        try:
            yield session
            if controls.commit_error is not None:
                raise controls.commit_error
        except BaseException:
            request.status, payment.status, rows[DemoRefundLedger] = before
            events.append("rollback")
            raise
        else:
            events.append("commit")

    async def verify_stage(actual_session, _context):
        assert actual_session is session
        events.append("trusted-stage")
        return VerifiedRefundStage(
            context.stage, context.node_id, context.step_id, approval_node_id="approval"
        )

    async def authorize(actual_session, actual_context, actual_request_id):
        assert actual_session is session
        assert actual_context.run_id == context.run_id and actual_request_id == request.id
        events.append("business-binding")
        return controls.binding

    def allows(actual_payload, facts):
        assert actual_payload == controls.binding.payload and facts.order_total_minor == 100
        events.append("policy")
        return controls.eligible

    controls.binding = binding
    controls.eligible = True
    stage = SimpleNamespace(verify_stage=AsyncMock(side_effect=verify_stage))
    provider = SimpleNamespace(load_binding=AsyncMock(side_effect=authorize))
    policy = SimpleNamespace(allows=Mock(side_effect=allows))
    monkeypatch.setattr(refund_guard, "open_demo_session", open_session)
    for module in (refund_guard, refund_repository):
        monkeypatch.setattr(module, "require_verified_demo_session", Mock())

    def make_guard(**overrides):
        return RefundGuard(
            {},
            **{
                "stage_verifier": stage,
                "authorization_provider": provider,
                "policy": policy,
                **overrides,
            },
        )

    return SimpleNamespace(
        context=context,
        request=request,
        payment=payment,
        order=order,
        approval=approval,
        run=run,
        workflow=workflow,
        step=step,
        payload=payload,
        binding=binding,
        events=events,
        rows=rows,
        role=role,
        controls=controls,
        session=session,
        make_guard=make_guard,
        stage=stage,
        provider=provider,
        policy=policy,
    )


def execute(s, guard=None):
    return asyncio.run((guard or s.make_guard()).execute(s.request.id, context=s.context))


def rejects(s, code, guard=None):
    with pytest.raises(RefundGuardError) as error:
        execute(s, guard)
    assert error.value.code == code
    assert "secret" not in str(error.value)
    s.session.commit.assert_not_awaited()
    s.session.rollback.assert_not_awaited()
    return error.value


def test_controlled_first_execution_orders_checks_and_returns_after_commit(scenario):
    s = scenario
    result = execute(s)
    assert not hasattr(result, "customer_id")
    assert (result.status, result.amount_minor, result.currency) == ("COMMITTED", 100, "CNY")
    assert result.ledger_id == s.rows[DemoRefundLedger].id
    assert s.events == [
        "begin",
        "actor-membership",
        "lock-run",
        "check-lease",
        "WorkflowRun",
        "Workflow",
        "WorkflowRunStep",
        "trusted-stage",
        "DemoRefundRequest",
        "DemoPayment",
        "DemoOrder",
        "business-binding",
        "ApprovalRequest",
        "clock",
        "approver-membership",
        "DemoRefundLedger",
        "clock",
        "policy",
        "insert",
        "flush",
        "refresh",
        "refresh",
        "refresh",
        "lock-run",
        "check-lease",
        "commit",
    ]
    assert s.request.status == "EXECUTED" and s.payment.status == "REFUNDED"
    s.session.commit.assert_not_awaited()
    s.session.rollback.assert_not_awaited()


def test_replay_after_request_expiry_returns_original_ledger_and_rechecks_authority(scenario):
    s = scenario
    first = execute(s)
    s.controls.now = s.payload.expires_at + timedelta(seconds=1)
    s.run.execution_lease_expires_at = s.controls.now + timedelta(minutes=10)
    s.context = replace(
        s.context, lease=replace(s.context.lease, expires_at=s.run.execution_lease_expires_at)
    )
    s.events.clear()
    replay = execute(s)
    assert replay == replace(first, status=refund_guard.RefundOutcome.ALREADY_COMMITTED)
    assert "policy" not in s.events and "insert" not in s.events
    assert s.events.index("approver-membership") < s.events.index("DemoRefundLedger")
    assert s.events.count("check-lease") == 2 and s.events[-1] == "commit"
    s.role.pop(s.context.actor_user_id)
    s.events.clear()
    rejects(s, "EXECUTOR_INVALID")
    assert "DemoRefundLedger" not in s.events
    s.session.add.assert_called_once()


@pytest.mark.parametrize(
    ("case", "code"),
    [
        ("default-stage", "EXECUTOR_INVALID"),
        ("default-authorization", "AUTHORIZATION_REQUIRED"),
        ("default-policy", "POLICY_REJECTED"),
        ("no-business-binding", "AUTHORIZATION_REQUIRED"),
        ("expired", "REQUEST_EXPIRED"),
        ("policy", "POLICY_REJECTED"),
        ("wrong-state", "POLICY_REJECTED"),
        ("refunded-without-ledger", "POLICY_REJECTED"),
    ],
)
def test_default_denials_and_first_execution_checks(scenario, case, code):
    s = scenario
    overrides = {}
    if case.startswith("default-"):
        overrides[
            {
                "default-stage": "stage_verifier",
                "default-authorization": "authorization_provider",
                "default-policy": "policy",
            }[case]
        ] = None
    elif case == "no-business-binding":
        s.controls.binding = None
    elif case == "expired":
        payload = replace(s.payload, expires_at=NOW)
        s.request.expires_at, s.request.payload_digest = payload.expires_at, payload.digest()
        s.controls.binding = replace(s.binding, payload=payload, payload_digest=payload.digest())
    elif case == "policy":
        s.controls.eligible = False
    elif case == "wrong-state":
        s.request.status = "PREPARED"
    else:
        s.payment.status = "REFUNDED"
    rejects(s, code, s.make_guard(**overrides))
    assert "insert" not in s.events
    if case in {"default-stage", "default-authorization", "no-business-binding"}:
        assert "DemoRefundLedger" not in s.events


@pytest.mark.parametrize(
    "case", ["missing", "foreign", "zero-actor", "wrong-lease-run", "wrong-stage", "input"]
)
def test_untrusted_context_or_request_is_rejected_before_opening_transaction(scenario, case):
    s = scenario
    s.context = {
        "missing": None,
        "foreign": replace(s.context, workspace_id=uuid4()),
        "zero-actor": replace(s.context, actor_user_id=UUID(int=0)),
        "wrong-lease-run": replace(s.context, lease=replace(s.context.lease, run_id=uuid4())),
        "wrong-stage": replace(s.context, stage="execute_refund"),
        "input": s.context,
    }[case]
    if case == "input":
        s.request.id = UUID(int=0)
    rejects(s, "INVALID_INPUT" if case == "input" else "EXECUTOR_INVALID")
    assert s.events == []


@pytest.mark.parametrize(
    "case",
    [
        "non-member",
        "invalid-role",
        "wrong-actor",
        "wrong-workflow",
        "foreign-workflow",
        "wrong-revision",
        "missing-step",
        "wrong-step",
        "wrong-node",
        "early-stage",
        "wrong-approval-node",
        "snapshot",
        "invalid-snapshot",
        "paused",
        "expired-lease",
        "replaced-token",
        "replaced-generation",
    ],
)
def test_execution_failures_are_rejected_before_business_records(scenario, case):
    s = scenario
    if case in {"non-member", "invalid-role"}:
        s.role[s.context.actor_user_id] = "invalid"
        if case == "non-member":
            s.role.clear()
    elif case == "wrong-actor":
        s.run.actor_user_id = uuid4()
    elif case == "wrong-workflow":
        s.run.workflow_id = uuid4()
    elif case == "foreign-workflow":
        s.workflow.workspace_id = uuid4()
    elif case == "wrong-revision":
        s.run.workflow_revision = 3
    elif case == "missing-step":
        s.rows[WorkflowRunStep] = None
    elif case == "wrong-step":
        s.step.run_id = uuid4()
    elif case == "wrong-node":
        s.step.node_id = "approval"
    elif case == "early-stage":
        s.stage.verify_stage.side_effect = None
        s.stage.verify_stage.return_value = None
    elif case == "wrong-approval-node":
        s.stage.verify_stage.side_effect = None
        s.stage.verify_stage.return_value = VerifiedRefundStage(
            s.context.stage, "refund", s.step.id, "refund"
        )
    elif case in {"snapshot", "invalid-snapshot"}:
        s.run.definition_snapshot = {"nodes": []} if case == "snapshot" else {"bad": float("inf")}
    elif case == "paused":
        s.run.status = "paused"
    elif case == "expired-lease":
        s.run.execution_lease_expires_at = NOW
    elif case == "replaced-token":
        s.run.execution_claim_token = uuid4()
    else:
        s.run.execution_claim_generation += 1
    rejects(s, "EXECUTOR_INVALID")
    assert "DemoRefundRequest" not in s.events and s.events[-1] == "rollback"


@pytest.mark.parametrize(
    "case",
    [
        "missing-approval",
        "rejected-approval",
        "wrong-approval-run",
        "wrong-approval-revision",
        "wrong-approval-node",
        "wrong-approver",
        "missing-timestamp",
        "different-timestamp",
        "future-timestamp",
        "wrong-request",
        "wrong-binding-decision",
        "member-approver",
        "revoked-approver",
        "tampered-digest",
        "wrong-customer",
        "wrong-order",
        "wrong-payment",
        "wrong-amount",
        "wrong-currency",
    ],
)
def test_authorization_and_binding_fail_before_ledger_lookup(scenario, case):
    s = scenario
    approval_values = {
        "rejected-approval": ("status", "rejected"),
        "wrong-approval-run": ("run_id", uuid4()),
        "wrong-approval-revision": ("workflow_revision", 9),
        "wrong-approval-node": ("node_id", "refund"),
        "wrong-approver": ("decided_by", uuid4()),
        "missing-timestamp": ("decided_at", None),
        "different-timestamp": ("decided_at", NOW - timedelta(seconds=1)),
        "future-timestamp": ("decided_at", NOW + timedelta(seconds=1)),
    }
    payment_values = {
        "wrong-customer": ("customer_id", uuid4()),
        "wrong-order": ("order_id", uuid4()),
        "wrong-payment": ("id", uuid4()),
        "wrong-amount": ("captured_minor", 99),
        "wrong-currency": ("currency", "USD"),
    }
    code = "BINDING_MISMATCH"
    if case in approval_values:
        name, value = approval_values[case]
        setattr(s.approval, name, value)
        if case == "future-timestamp":
            s.controls.binding = replace(s.binding, decided_at=value)
    elif case in payment_values:
        setattr(s.payment, *payment_values[case])
    elif case == "missing-approval":
        s.rows[ApprovalRequest] = None
    elif case == "wrong-request":
        s.controls.binding = replace(s.binding, refund_request_id=uuid4())
    elif case == "wrong-binding-decision":
        s.controls.binding = replace(s.binding, decision=ApprovalRequestStatus.REJECTED)
    elif case == "tampered-digest":
        s.request.payload_digest = "0" * 64
    else:
        code = "AUTHORIZATION_REQUIRED"
        if case == "member-approver":
            s.role[s.binding.decided_by] = "member"
        else:
            s.role.pop(s.binding.decided_by)
    rejects(s, code)
    assert "DemoRefundLedger" not in s.events and "insert" not in s.events


@pytest.mark.parametrize("amount", [-1, 0, True, 1.0, MAX_MINOR + 1])
def test_bad_persisted_amount_is_rejected(scenario, amount):
    scenario.request.amount_minor = amount
    rejects(scenario, "BINDING_MISMATCH")
    scenario.session.add.assert_not_called()


def test_existing_other_request_is_safe_conflict_and_inconsistent_replay_is_rejected(scenario):
    s = scenario
    result = execute(s)
    ledger = s.rows[DemoRefundLedger]
    ledger.refund_request_id = uuid4()
    error = rejects(s, "CONFLICT")
    assert str(result.ledger_id) not in str(error)
    ledger.refund_request_id = s.request.id
    s.payment.status = "CAPTURED"
    rejects(s, "BINDING_MISMATCH")
    s.session.add.assert_called_once()


class _DriverError(Exception):
    pass


def _integrity(sqlstate, constraint):
    driver = _DriverError("secret driver detail")
    driver.constraint_name = constraint
    original = _DriverError("secret adapter detail")
    original.sqlstate = sqlstate
    original.__cause__ = driver
    return IntegrityError("secret SQL", {"secret": "parameter"}, original)


@pytest.mark.parametrize(
    ("case", "code"),
    [
        ("flush", "UPSTREAM_UNAVAILABLE"),
        ("commit", "UPSTREAM_UNAVAILABLE"),
        ("revoked-lease", "EXECUTOR_INVALID"),
        ("refresh-mismatch", "BINDING_MISMATCH"),
        ("commit-unique", "CONFLICT"),
        ("payment-unique", "CONFLICT"),
        ("request-unique", "CONFLICT"),
        ("different-unique", "UPSTREAM_UNAVAILABLE"),
        ("different-sqlstate", "UPSTREAM_UNAVAILABLE"),
    ],
)
def test_failures_roll_back_before_return_without_rereading(scenario, case, code):
    s = scenario
    if case == "flush":
        s.controls.flush_error = RuntimeError("secret failure")
    elif case == "commit":
        s.controls.commit_error = RuntimeError("secret failure")
    elif case == "revoked-lease":
        s.controls.lose_lease = True
    elif case == "refresh-mismatch":

        async def refresh(row):
            if row is s.payment:
                row.status = "CAPTURED"

        s.session.refresh.side_effect = refresh
    elif case == "commit-unique":
        s.controls.commit_error = _integrity("23505", "uq_demo_ledger_payment")
    else:
        state, constraint = {
            "payment-unique": ("23505", "uq_demo_ledger_payment"),
            "request-unique": ("23505", "uq_demo_ledger_request"),
            "different-unique": ("23505", "other_constraint"),
            "different-sqlstate": ("23503", "uq_demo_ledger_payment"),
        }[case]
        s.controls.flush_error = _integrity(state, constraint)
    rejects(s, code)
    assert s.events[-1] == "rollback" and s.events.count("begin") == 1
    assert s.events.count("DemoRefundLedger") == 1 and "commit" not in s.events
    assert s.rows[DemoRefundLedger] is None
    assert s.request.status == "APPROVED" and s.payment.status == "CAPTURED"


def test_cancellation_is_not_wrapped_and_transaction_unwinds(scenario):
    s = scenario
    s.controls.flush_error = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        execute(s)
    assert s.events[-1] == "rollback" and s.rows[DemoRefundLedger] is None


@pytest.mark.parametrize(
    "field", [None, "workspace_id", "actor_user_id", "run_id", "workflow_id", "workflow_revision"]
)
def test_missing_and_foreign_requests_have_identical_denial_before_business_reads(scenario, field):
    s = scenario
    if field is None:
        s.rows[DemoRefundRequest] = None
    else:
        setattr(s.request, field, 42 if field == "workflow_revision" else uuid4())
    error = rejects(s, "AUTHORIZATION_REQUIRED")
    assert str(error) == "Refund authorization is required."
    assert s.events[-2:] == ["DemoRefundRequest", "rollback"]
    s.provider.load_binding.assert_not_awaited()
    s.session.add.assert_not_called()
