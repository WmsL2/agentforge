"""Hosted-only acceptance of real stdio and disposable PostgreSQL business tools."""

import asyncio
import json
import os
import sys
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, replace
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from threading import get_native_id
from uuid import UUID, uuid4

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import Base
from app.db.models import Workflow, WorkflowRun, WorkspaceMembership
from app.db.models.workflow.approval.model import ApprovalRequest
from app.db.models.workflow.observability.run_step import WorkflowRunStep
from app.demo_business import mcp_composition, refund_guard, seed
from app.demo_business.domain import DEMO_WORKSPACE_ID, OrderStatus, demo_fixture_id
from app.demo_business.environment import (
    PLATFORM_TABLES,
    open_demo_session,
    require_verified_demo_session,
    verify_configuration,
)
from app.demo_business.mcp_server import ACTOR_SETTING, demo_configuration
from app.demo_business.models import (
    DemoBase,
    DemoOrder,
    DemoPayment,
    DemoRefundLedger,
    DemoRefundRequest,
)
from app.demo_business.query_service import (
    BusinessQueryError,
    BusinessQueryService,
    DemoReadIdentity,
)
from app.demo_business.refund_authorization import (
    RefundAuthorizationBinding,
    RefundExecutionContext,
    RefundPayload,
    RefundPolicyFacts,
    RefundStage,
    VerifiedRefundStage,
    definition_snapshot_digest,
)
from app.demo_business.refund_guard import RefundGuard, RefundGuardError, RefundOutcome
from app.demo_business.refund_tool import REFUND_TOOL_NAME
from app.integrations.mcp.transport import open_stdio_mcp_client
from app.repositories.workflow.run.claim import claim_execution
from app.services.agent_runtime import AgentExecutionRequest
from app.services.agent_runtime.runner.implementations import LangGraphAgentRunner
from app.services.agent_runtime.runner.implementations.langgraph_tool import LangGraphToolAdapter
from app.services.tool import ToolExecutionError, ToolExecutionRequest
from app.services.workflow.execution.approval.domain import ApprovalRequestStatus

_OPT_IN = "AGENTFORGE_RUN_V014_DEMO_POSTGRES"
_ACTOR = demo_fixture_id("member")
_APPROVER = demo_fixture_id("admin")
_ORDER = "demo_business__get_order"
_PAYMENTS = "demo_business__get_payment_records"
_REFUND_NODE = "refund"
_APPROVAL_NODE = "approve"
_PAYMENT_ID = demo_fixture_id("payment:DEMO-001:0")
_LEASE_DURATION = timedelta(minutes=3)
_PUBLIC_ORDER = ToolExecutionRequest(_ORDER, {"order_id": "DEMO-001"})


async def _verify_atomic2_checkpoint() -> UUID:
    fixture = seed._fixture_rows()
    extra_tables = {DemoOrder.__table__, DemoPayment.__table__, DemoRefundRequest.__table__}
    tables = [
        Base.metadata.tables[name] for name in PLATFORM_TABLES if name != "alembic_version"
    ] + list(DemoBase.metadata.sorted_tables)
    extras = {}
    async with open_demo_session() as session:
        for table in tables:
            expected = fixture.get(table, [])
            total = len(expected) + (table in extra_tables)
            rows = (await session.execute(select(table).limit(total + 1))).mappings().all()
            assert len(rows) == total, table.name
            keys = tuple(column.name for column in table.primary_key)
            actual = {tuple(row[key] for key in keys): row for row in rows}
            for expected_row in expected:
                row = actual.pop(tuple(expected_row[key] for key in keys))
                assert all(
                    row[column.name] == expected_row.get(column.name) for column in table.columns
                ), table.name
            if table in extra_tables:
                (extras[table],) = actual.values()

        order, payment, request = (
            extras[model.__table__] for model in (DemoOrder, DemoPayment, DemoRefundRequest)
        )
        assert order["order_number"] == "DEMO-REPOSITORY-COMMIT"
        assert order["order_lines"] == [
            {"sku": "SYNTH-PERSISTENCE", "quantity": 1, "unit_minor": 12500}
        ]
        assert (
            order["workspace_id"]
            == payment["workspace_id"]
            == request["workspace_id"]
            == DEMO_WORKSPACE_ID
        )
        assert order["customer_id"] == payment["customer_id"] == request["customer_id"]
        assert order["id"] == payment["order_id"] == request["order_id"]
        assert payment["id"] == request["payment_id"]
        assert order["total_minor"] == payment["captured_minor"] == request["amount_minor"] == 12500
        assert order["currency"] == payment["currency"] == request["currency"] == "CNY"
        assert (order["status"], payment["status"], request["status"]) == (
            "PAID",
            "CAPTURED",
            "PREPARED",
        )
        assert (
            request["run_id"] == seed.HISTORICAL_RUN_ID
            and request["workflow_id"] == seed.HISTORICAL_WORKFLOW_ID
            and request["workflow_revision"] == 1
            and request["actor_user_id"] == demo_fixture_id("owner")
            and request["policy_version"] == "synthetic-repository-test"
        )
        (history,) = fixture[DemoRefundRequest.__table__]
        assert request["definition_digest"] == history["definition_digest"]
        assert request["payload_digest"] == sha256(payment["id"].bytes).hexdigest()
        assert request["expires_at"] == payment["captured_at"] + timedelta(hours=1)
        return request["id"]


def _server_children() -> set[int]:
    # The hosted Linux launcher owns the direct stdio child. Read command lines, never env.
    children = Path(f"/proc/self/task/{get_native_id()}/children").read_text().split()
    result = set()
    for pid in children:
        try:
            argv = Path(f"/proc/{pid}/cmdline").read_bytes()
        except FileNotFoundError:
            continue
        if b"app.demo_business.mcp_server" in argv:
            result.add(int(pid))
    return result


@asynccontextmanager
async def _revoked(actor: UUID):
    async with open_demo_session() as session:
        membership = await session.get(WorkspaceMembership, (DEMO_WORKSPACE_ID, actor))
        assert membership is not None
        snapshot = {
            column.name: getattr(membership, column.name)
            for column in WorkspaceMembership.__table__.columns
        }
        await session.delete(membership)
    try:
        yield
    finally:
        async with open_demo_session() as session:
            session.add(WorkspaceMembership(**snapshot))


class _ReadModel:
    def __init__(self) -> None:
        self.messages = []

    def bind_tools(self, tools):
        assert tuple(tool.name for tool in tools) == (_ORDER, _PAYMENTS, REFUND_TOOL_NAME)
        return self

    async def ainvoke(self, messages):
        self.messages = [message for message in messages if isinstance(message, ToolMessage)]
        if self.messages:
            status = json.loads(self.messages[0].content)["status"]
            return AIMessage(content=f"Order status: {status}.")
        return AIMessage(
            content="",
            tool_calls=[
                {"name": _ORDER, "args": {"order_id": "DEMO-001"}, "id": "real-stdio-order"},
            ],
        )


async def _verify_real_mcp(settings: dict[str, str], prepared_request_id: UUID) -> None:
    baseline = _server_children()
    launch_env = {**demo_configuration(settings), ACTOR_SETTING: str(_ACTOR)}
    async with open_stdio_mcp_client(
        sys.executable, mcp_composition._SERVER_ARGS, env=launch_env
    ) as client:
        assert len(_server_children() - baseline) == 1
        assert [tool.name for tool in await client.list_tools()] == [
            "get_order",
            "get_payment_records",
        ]
        hidden = await client.call_tool(REFUND_TOOL_NAME, {"refund_request_id": str(uuid4())})
        forged = await client.call_tool(
            "get_order", {"order_id": "DEMO-001", "actor_user_id": str(_APPROVER)}
        )
        assert hidden.is_error and hidden.output == {"code": "INVALID_INPUT"}
        assert forged.is_error and forged.output == {"code": "INVALID_INPUT"}
    assert _server_children() == baseline

    # A different actor setting supplied in the environment must not replace the launcher identity.
    async with mcp_composition.open_scoped_business_tools(
        actor_user_id=_ACTOR, environ={**settings, ACTOR_SETTING: str(_APPROVER)}
    ) as scoped:
        assert len(_server_children() - baseline) == 1
        order = (await scoped.execute(_PUBLIC_ORDER)).output
        assert order == {
            "order_id": str(demo_fixture_id("DEMO-001")),
            "status": "FULFILLED",
            "total_minor": 29900,
            "currency": "CNY",
            "order_lines": [{"sku": "SYNTH-001", "quantity": 1, "unit_minor": 29900}],
        }
        payments = (
            await scoped.execute(ToolExecutionRequest(_PAYMENTS, {"order_id": order["order_id"]}))
        ).output
        assert payments == {
            "payments": [
                {
                    "payment_id": str(demo_fixture_id(f"payment:DEMO-001:{i}")),
                    "captured_minor": 29900,
                    "currency": "CNY",
                    "status": "CAPTURED",
                }
                for i in range(2)
            ]
        }
        with pytest.raises(ToolExecutionError) as missing:
            await scoped.execute(ToolExecutionRequest(_ORDER, {"order_id": "DEMO-005"}))
        assert missing.value.code == "NOT_FOUND_OR_FORBIDDEN"
        with pytest.raises(ToolExecutionError) as invalid:
            await scoped.execute(ToolExecutionRequest(_ORDER, {"order_id": "invalid-label"}))
        assert invalid.value.code == "INVALID_INPUT"
        async with _revoked(_ACTOR):
            with pytest.raises(ToolExecutionError) as revoked:
                await scoped.execute(
                    ToolExecutionRequest(
                        _ORDER, {"order_id": "DEMO-001"}, {"actor_user_id": _APPROVER}
                    )
                )
            assert (revoked.value.code, str(revoked.value)) == (
                missing.value.code,
                str(missing.value),
            )
        # The parent holds the verified database locks, so the real stdio query cannot proceed.
        async with open_demo_session():
            with pytest.raises(ToolExecutionError) as unavailable:
                await scoped.execute(_PUBLIC_ORDER)
            assert unavailable.value.code == "UPSTREAM_UNAVAILABLE"
            assert str(unavailable.value) == "Business query is unavailable."
        model = _ReadModel()
        adapter = LangGraphToolAdapter(scoped)
        runner = LangGraphAgentRunner(
            model_factory=lambda _: model,
            tools=[adapter.adapt(definition) for definition in scoped.definitions()],
        )
        try:
            result = await runner.run(
                AgentExecutionRequest(
                    instruction="Read the synthetic order.",
                    input="DEMO-001",
                    model="offline-deterministic",
                )
            )
        finally:
            await runner.aclose()
        assert result.output == "Order status: FULFILLED."
        (message,) = model.messages
        assert message.tool_call_id == "real-stdio-order" and json.loads(message.content) == order
        denied = await scoped.execute(
            ToolExecutionRequest(REFUND_TOOL_NAME, {"refund_request_id": str(prepared_request_id)})
        )
        assert denied.output == {"status": "DENIED", "code": "EXECUTOR_INVALID"}
    assert _server_children() == baseline
    async with open_demo_session() as evidence:
        assert (
            await evidence.scalar(
                select(DemoRefundRequest.status).where(DemoRefundRequest.id == prepared_request_id)
            )
            == "PREPARED"
        )
        assert await evidence.scalar(select(func.count()).select_from(DemoRefundLedger)) == 1
    with pytest.raises(BusinessQueryError) as foreign:
        await BusinessQueryService(settings).get_order(
            DemoReadIdentity(uuid4(), _ACTOR), "DEMO-001"
        )
    assert foreign.value.code == "NOT_FOUND_OR_FORBIDDEN"

    entered = asyncio.Event()

    async def own_client() -> None:
        async with mcp_composition.open_scoped_business_tools(
            actor_user_id=_ACTOR, environ=settings
        ):
            entered.set()
            await asyncio.Event().wait()

    owner = asyncio.create_task(own_client())
    try:
        await asyncio.wait_for(entered.wait(), 20)
        assert len(_server_children() - baseline) == 1
    finally:
        owner.cancel()
        with pytest.raises(asyncio.CancelledError):
            await owner
    assert _server_children() == baseline


@dataclass(frozen=True, slots=True)
class _ControlledRefund:
    context: RefundExecutionContext
    binding: RefundAuthorizationBinding

    async def verify_stage(self, session: AsyncSession, context: RefundExecutionContext):
        require_verified_demo_session(session)
        if context == self.context:
            return VerifiedRefundStage(
                context.stage, context.node_id, context.step_id, _APPROVAL_NODE
            )
        return None

    async def load_binding(
        self, session: AsyncSession, context: RefundExecutionContext, refund_request_id: UUID
    ):
        require_verified_demo_session(session)
        if context == self.context and refund_request_id == self.binding.refund_request_id:
            return self.binding
        return None

    def allows(self, payload: RefundPayload, facts: RefundPolicyFacts) -> bool:
        return payload == self.binding.payload and facts == RefundPolicyFacts(
            OrderStatus.FULFILLED, 29900
        )

    def guard(self, settings: dict[str, str]) -> RefundGuard:
        return RefundGuard(settings, stage_verifier=self, authorization_provider=self, policy=self)


async def _prepare_refund() -> _ControlledRefund:
    workflow_id, run_id, step_id, approval_id, request_id = (uuid4() for _ in range(5))
    snapshot = {
        "schema_version": 1,
        "entry_node_id": _APPROVAL_NODE,
        "nodes": [
            {"id": _APPROVAL_NODE, "kind": "approval", "config": {}, "metadata": {}},
            {"id": _REFUND_NODE, "kind": "agent", "config": {}, "metadata": {}},
        ],
        "edges": [
            {
                "id": "approval-to-refund",
                "source": _APPROVAL_NODE,
                "target": _REFUND_NODE,
                "condition": None,
                "metadata": {},
            }
        ],
        "metadata": {},
    }
    async with open_demo_session() as session:
        payment = await session.get(DemoPayment, _PAYMENT_ID)
        assert payment is not None and payment.status == "CAPTURED"
        now = await session.scalar(select(func.clock_timestamp()))
        await session.execute(
            Workflow.__table__.insert().values(
                id=workflow_id,
                user_id=_ACTOR,
                workspace_id=DEMO_WORKSPACE_ID,
                name="A3 synthetic acceptance",
                definition=snapshot,
                revision=1,
            )
        )
        await session.execute(
            WorkflowRun.__table__.insert().values(
                id=run_id,
                workflow_id=workflow_id,
                actor_user_id=_ACTOR,
                workflow_revision=1,
                definition_snapshot=snapshot,
                status="pending",
                input={},
                node_outputs={},
            )
        )
        lease = await claim_execution(session, run_id, _LEASE_DURATION)
        assert lease is not None
        await session.execute(
            update(WorkflowRun)
            .where(WorkflowRun.id == run_id)
            .values(status="running", started_at=now)
        )
        await session.execute(
            WorkflowRunStep.__table__.insert().values(
                id=step_id,
                run_id=run_id,
                sequence=1,
                node_id=_REFUND_NODE,
                node_kind="agent",
                status="running",
                input={},
                metadata={},
                started_at=now,
            )
        )
        await session.execute(
            ApprovalRequest.__table__.insert().values(
                id=approval_id,
                run_id=run_id,
                workflow_revision=1,
                node_id=_APPROVAL_NODE,
                prompt="Synthetic acceptance only",
                status="approved",
                decided_by=_APPROVER,
                created_at=now,
                decided_at=now,
            )
        )
        payload = RefundPayload(
            DEMO_WORKSPACE_ID,
            _ACTOR,
            run_id,
            workflow_id,
            1,
            definition_snapshot_digest(snapshot),
            payment.customer_id,
            payment.order_id,
            payment.id,
            payment.captured_minor,
            payment.currency,
            "a3-synthetic-test",
            now + timedelta(minutes=3),
        )
        await session.execute(
            DemoRefundRequest.__table__.insert().values(
                id=request_id,
                **asdict(payload),
                payload_digest=payload.digest(),
                status="APPROVED",
            )
        )
    context = RefundExecutionContext(
        DEMO_WORKSPACE_ID,
        _ACTOR,
        run_id,
        workflow_id,
        1,
        payload.definition_digest,
        RefundStage.EXECUTE_REFUND,
        _REFUND_NODE,
        step_id,
        lease,
    )
    binding = RefundAuthorizationBinding(
        request_id,
        approval_id,
        ApprovalRequestStatus.APPROVED,
        _APPROVER,
        now,
        payload,
        payload.digest(),
    )
    return _ControlledRefund(context, binding)


async def _observe(
    session: AsyncSession, fixture: _ControlledRefund, *, ledger_id: UUID | None = None
) -> None:
    request_id = fixture.binding.refund_request_id
    statuses = (
        await session.scalar(
            select(DemoRefundRequest.status).where(DemoRefundRequest.id == request_id)
        ),
        await session.scalar(select(DemoPayment.status).where(DemoPayment.id == _PAYMENT_ID)),
    )
    ledger = (
        await session.scalars(
            select(DemoRefundLedger).where(
                DemoRefundLedger.workspace_id == DEMO_WORKSPACE_ID,
                DemoRefundLedger.payment_id == _PAYMENT_ID,
            )
        )
    ).all()
    if ledger_id is None:
        assert statuses == ("APPROVED", "CAPTURED") and not ledger
    else:
        assert statuses == ("EXECUTED", "REFUNDED")
        (entry,) = ledger
        assert (entry.id, entry.refund_request_id, entry.run_id) == (
            ledger_id,
            request_id,
            fixture.context.run_id,
        )
        assert (entry.amount_minor, entry.currency, entry.status) == (29900, "CNY", "COMMITTED")


async def _reject(guard: RefundGuard, fixture: _ControlledRefund, code: str) -> None:
    with pytest.raises(RefundGuardError) as error:
        await guard.execute(fixture.binding.refund_request_id, context=fixture.context)
    assert error.value.code == code


async def _verify_real_refund(settings: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> None:
    first = await _prepare_refund()
    other = await _prepare_refund()
    await _reject(RefundGuard(settings), first, "EXECUTOR_INVALID")
    await _reject(
        RefundGuard(settings, stage_verifier=first, policy=first), first, "AUTHORIZATION_REQUIRED"
    )
    await _reject(
        first.guard(settings),
        replace(first, context=replace(first.context, workspace_id=uuid4())),
        "EXECUTOR_INVALID",
    )
    async with open_demo_session() as evidence:
        await _observe(evidence, first)
        await _observe(evidence, other)

    async with _revoked(_ACTOR):
        await _reject(first.guard(settings), first, "EXECUTOR_INVALID")
    async with _revoked(_APPROVER):
        await _reject(first.guard(settings), first, "AUTHORIZATION_REQUIRED")
    foreign = replace(first, binding=replace(first.binding, approval_id=other.binding.approval_id))
    await _reject(foreign.guard(settings), foreign, "BINDING_MISMATCH")
    for field, value in (
        ("amount_minor", 1),
        ("order_id", uuid4()),
        ("payment_id", uuid4()),
        ("definition_digest", "0" * 64),
    ):
        tampered = replace(
            first,
            binding=replace(
                first.binding, payload=replace(first.binding.payload, **{field: value})
            ),
        )
        await _reject(tampered.guard(settings), tampered, "BINDING_MISMATCH")

    async with open_demo_session() as session:
        await session.execute(
            update(WorkflowRun)
            .where(WorkflowRun.id == first.context.run_id)
            .values(execution_lease_expires_at=func.clock_timestamp())
        )
        lease = await claim_execution(session, first.context.run_id, _LEASE_DURATION)
        assert lease is not None and lease.generation > first.context.lease.generation
    await _reject(first.guard(settings), first, "EXECUTOR_INVALID")
    first = replace(first, context=replace(first.context, lease=lease))
    async with open_demo_session() as evidence:
        await _observe(evidence, first)

    verify_lease = refund_guard._verify_lease
    fence_checks = 0
    writes_seen = False

    async def fail_after_writes(session, actual_lease):
        nonlocal fence_checks, writes_seen
        await verify_lease(session, actual_lease)
        fence_checks += 1
        if fence_checks == 2:
            ledger_id = await session.scalar(
                select(DemoRefundLedger.id).where(DemoRefundLedger.payment_id == _PAYMENT_ID)
            )
            assert ledger_id is not None
            await _observe(session, first, ledger_id=ledger_id)
            writes_seen = True
            raise RuntimeError("Injected acceptance failure before transaction completion")

    with monkeypatch.context() as patch:
        patch.setattr(refund_guard, "_verify_lease", fail_after_writes)
        await _reject(first.guard(settings), first, "UPSTREAM_UNAVAILABLE")
    assert fence_checks == 2 and writes_seen
    async with open_demo_session() as evidence:
        await _observe(evidence, first)

    async def execute():
        return await first.guard(settings).execute(
            first.binding.refund_request_id, context=first.context
        )

    # Each Guard call owns its own connection and verified transaction.
    one, two = await asyncio.gather(execute(), execute())
    assert {one.status, two.status} == {RefundOutcome.COMMITTED, RefundOutcome.ALREADY_COMMITTED}
    assert (one.ledger_id, one.amount_minor, one.currency) == (two.ledger_id, 29900, "CNY")
    assert (two.amount_minor, two.currency) == (29900, "CNY")
    replay = await execute()
    assert replay.status is RefundOutcome.ALREADY_COMMITTED and replay.ledger_id == one.ledger_id
    await _reject(other.guard(settings), other, "CONFLICT")
    async with open_demo_session() as evidence:
        await _observe(evidence, first, ledger_id=one.ledger_id)
        assert (
            await evidence.scalar(
                select(DemoRefundRequest.status).where(
                    DemoRefundRequest.id == other.binding.refund_request_id
                )
            )
            == "APPROVED"
        )
        assert await evidence.scalar(select(func.count()).select_from(DemoRefundLedger)) == 2


def test_dedicated_demo_business_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    opt_in = os.environ.get(_OPT_IN)
    if opt_in is None or opt_in == "0":
        pytest.skip(f"Set {_OPT_IN}=1 for the dedicated acceptance test")
    if opt_in != "1":
        pytest.fail(f"Invalid {_OPT_IN} value")
    if sys.platform != "linux":
        pytest.fail("Hosted Linux is required for stdio child-process verification")
    settings = dict(os.environ)
    verify_configuration(settings)

    async def run():
        async with asyncio.timeout(120):
            prepared_request = await _verify_atomic2_checkpoint()
            await _verify_real_mcp(settings, prepared_request)
            await _verify_real_refund(settings, monkeypatch)

    asyncio.run(run())
