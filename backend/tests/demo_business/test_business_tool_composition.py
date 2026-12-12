import asyncio
import json
from contextlib import asynccontextmanager
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from mcp import Client

from app.composition.tool_platform import open_tool_platform
from app.demo_business import mcp_composition, mcp_server
from app.demo_business.domain import DEMO_WORKSPACE_ID
from app.demo_business.models import DemoRefundLedger
from app.demo_business.query_service import DemoReadIdentity, OrderOutput, PaymentsOutput
from app.demo_business.refund_tool import REFUND_TOOL_NAME
from app.integrations.mcp.client import MCPSDKClientAdapter
from app.services.agent_runtime import AgentExecutionRequest
from app.services.agent_runtime.runner.implementations import LangGraphAgentRunner
from app.services.agent_runtime.runner.implementations.langgraph_tool import LangGraphToolAdapter
from app.services.tool import ToolExecutionError, ToolExecutionRequest
from app.services.workflow.application.observability.tool_observer import (
    WorkflowToolExecutionObserver,
)
from tests.demo_business.test_environment import SETTINGS
from tests.demo_business.test_mcp_composition import _PAYMENTS
from tests.demo_business.test_mcp_composition import fake_transport as fake_transport
from tests.demo_business.test_mcp_server import ORDER
from tests.demo_business.test_refund_guard import scenario as scenario

_ORDER_TOOL = "demo_business__get_order"
_PAYMENTS_TOOL = "demo_business__get_payment_records"


class _BusinessModel:
    def __init__(self, request_id):
        self._refund = {"refund_request_id": str(request_id)}
        self.messages = []
        self.tool_names = ()

    def bind_tools(self, tools):
        self.tool_names = tuple(tool.name for tool in tools)
        return self

    async def ainvoke(self, messages):
        self.messages.append(messages)
        if len(self.messages) == 1:
            return AIMessage(
                content="",
                tool_calls=[
                    {"name": _ORDER_TOOL, "args": {"order_id": "DEMO-001"}, "id": "order"},
                    {"name": _PAYMENTS_TOOL, "args": {"order_id": "DEMO-001"}, "id": "payments"},
                    {"name": REFUND_TOOL_NAME, "args": self._refund, "id": "refund"},
                ],
            )
        if len(self.messages) == 2:
            return AIMessage(
                content="",
                tool_calls=[
                    {"name": REFUND_TOOL_NAME, "args": self._refund, "id": "replay"},
                ],
            )
        result = next(
            json.loads(message.content)
            for message in messages
            if isinstance(message, ToolMessage) and message.tool_call_id == "replay"
        )
        return AIMessage(content=f"Refund outcome: {result['status']}.")


@pytest.mark.parametrize(
    "controlled", [False, True], ids=["default-deny", "controlled-commit-and-replay"]
)
def test_langgraph_mcp_and_native_refund_share_only_the_authorized_scope(
    monkeypatch, scenario, controlled
):
    s = scenario
    if controlled:
        monkeypatch.setattr(mcp_composition, "RefundGuard", lambda _settings: s.make_guard())
    queries = SimpleNamespace(
        get_order=AsyncMock(return_value=OrderOutput.model_validate(ORDER)),
        get_payment_records=AsyncMock(return_value=PaymentsOutput.model_validate(_PAYMENTS)),
    )
    monkeypatch.setattr(mcp_server, "BusinessQueryService", lambda _settings: queries)
    opened, closed = [], []

    @asynccontextmanager
    async def in_memory_client(_command, _args, env):
        identity = mcp_server._launch_identity(env)
        server = mcp_server.create_business_server(identity, env)
        opened.append(asyncio.current_task())
        async with Client(server) as client:
            assert [tool.name for tool in (await client.list_tools()).tools] == [
                "get_order",
                "get_payment_records",
            ]
            yield MCPSDKClientAdapter(client)
        closed.append(asyncio.current_task())

    monkeypatch.setattr(mcp_composition, "open_stdio_mcp_client", in_memory_client)
    events = SimpleNamespace(record_event=AsyncMock())
    pair = (s.context.run_id, s.context.step_id)
    model = _BusinessModel(s.request.id)

    async def invoke():
        async with asyncio.timeout(8), open_tool_platform(()) as global_registry:
            assert [tool.name for tool in global_registry.definitions()] == ["current_datetime"]
            async with mcp_composition.open_scoped_business_tools(
                actor_user_id=s.context.actor_user_id,
                environ=SETTINGS,
                refund_context=s.context,
                observer=WorkflowToolExecutionObserver(events),
                trusted_trace=pair,
            ) as scoped:
                adapter = LangGraphToolAdapter(scoped)
                runner = LangGraphAgentRunner(
                    model_factory=lambda _name: model,
                    tools=[adapter.adapt(definition) for definition in scoped.definitions()],
                )
                try:
                    result = await runner.run(
                        AgentExecutionRequest(
                            instruction="Use the isolated synthetic business tools.",
                            input=str(s.request.id),
                            model="offline",
                            trace_run_id=pair[0],
                            trace_step_id=pair[1],
                        )
                    )
                finally:
                    await runner.aclose()
                expected = "ALREADY_COMMITTED" if controlled else "DENIED"
                assert result.output == f"Refund outcome: {expected}."
            with pytest.raises(ToolExecutionError, match="unavailable"):
                await scoped.execute(
                    ToolExecutionRequest(REFUND_TOOL_NAME, {"refund_request_id": str(s.request.id)})
                )
            async with mcp_composition.open_scoped_demo_tools(
                actor_user_id=s.context.actor_user_id, environ=SETTINGS
            ) as read_only:
                assert [tool.name for tool in read_only.definitions()] == [
                    _ORDER_TOOL,
                    _PAYMENTS_TOOL,
                ]
                with pytest.raises(ToolExecutionError) as rejected:
                    await read_only.execute(
                        ToolExecutionRequest(
                            REFUND_TOOL_NAME, {"refund_request_id": str(s.request.id)}
                        )
                    )
                assert rejected.value.code == "INVALID_INPUT"
            assert [tool.name for tool in global_registry.definitions()] == ["current_datetime"]

    asyncio.run(invoke())
    assert model.tool_names == (_ORDER_TOOL, _PAYMENTS_TOOL, REFUND_TOOL_NAME)
    messages = [m for m in model.messages[-1] if isinstance(m, ToolMessage)]
    assert [(m.name, m.tool_call_id) for m in messages] == [
        (_ORDER_TOOL, "order"),
        (_PAYMENTS_TOOL, "payments"),
        (REFUND_TOOL_NAME, "refund"),
        (REFUND_TOOL_NAME, "replay"),
    ]
    order, payments, refund, replay = [json.loads(message.content) for message in messages]
    assert order == ORDER and payments == _PAYMENTS
    if controlled:
        ledger = s.rows[DemoRefundLedger]
        assert refund == {
            "status": "COMMITTED",
            "ledger_id": str(ledger.id),
            "amount_minor": 100,
            "currency": "CNY",
        }
        assert replay == {**refund, "status": "ALREADY_COMMITTED"}
        assert s.events.count("insert") == 1 and s.events.count("commit") == 2
        assert s.request.status == "EXECUTED" and s.payment.status == "REFUNDED"
    else:
        assert refund == replay == {"status": "DENIED", "code": "EXECUTOR_INVALID"}
        assert s.events.count("rollback") == 2
        assert "insert" not in s.events and "DemoRefundLedger" not in s.events
    identity = DemoReadIdentity(DEMO_WORKSPACE_ID, s.context.actor_user_id)
    queries.get_order.assert_awaited_once_with(identity, "DEMO-001")
    queries.get_payment_records.assert_awaited_once_with(identity, "DEMO-001")
    assert closed == opened and len(closed) == 2
    assert events.record_event.await_count == 8
    for event in events.record_event.await_args_list:
        assert (event.args[0].run_id, event.args[0].step_id) == pair
        payload = event.kwargs["payload"]
        assert payload in (
            {"tool_name": payload["tool_name"], "arguments": {}},
            {"tool_name": payload["tool_name"], "metadata": {}},
        )
    assert (
        sum(
            event.kwargs["payload"]["tool_name"] == REFUND_TOOL_NAME
            for event in events.record_event.await_args_list
        )
        == 4
    )


@pytest.mark.parametrize("field", ["actor_user_id", "workspace_id", "trace"])
def test_business_scope_rejects_mismatched_trusted_context_before_mcp_launch(
    monkeypatch, scenario, field
):
    launch = Mock(side_effect=AssertionError("unexpected MCP launch"))
    monkeypatch.setattr(mcp_composition, "open_stdio_mcp_client", launch)

    async def invoke():
        async with mcp_composition.open_scoped_business_tools(
            actor_user_id=scenario.context.actor_user_id,
            environ=SETTINGS,
            refund_context=(
                scenario.context
                if field == "trace"
                else replace(scenario.context, **{field: uuid4()})
            ),
            trusted_trace=(uuid4(), scenario.context.step_id) if field == "trace" else None,
        ):
            pytest.fail("mismatched trusted context opened a business scope")

    with pytest.raises(ToolExecutionError) as rejected:
        asyncio.run(invoke())
    assert rejected.value.code == ("INVALID_INPUT" if field == "trace" else "EXECUTOR_INVALID")
    launch.assert_not_called()
    assert scenario.events == []


@pytest.mark.parametrize("phase", ["call", "completion", "slow-failure-observer"])
def test_admitted_timeout_has_at_most_one_redacted_terminal_attempt(
    fake_transport, monkeypatch, phase
):
    monkeypatch.setattr(mcp_composition, "_CALL_TIMEOUT", 0.03)
    monkeypatch.setattr(
        mcp_composition, "_OBSERVER_TIMEOUT", 0.01 if phase == "slow-failure-observer" else 1
    )
    pair = (uuid4(), uuid4())
    events = []

    async def stall(*_args, **_kwargs):
        await asyncio.Event().wait()

    if phase != "completion":
        fake_transport.client.call_tool.side_effect = stall

    async def record(context, *, kind, payload):
        assert (context.run_id, context.step_id) == pair
        events.append((kind.value, payload))
        if phase == "completion" and kind.value == "tool_completed":
            await stall()
        if phase == "slow-failure-observer" and kind.value == "tool_failed":
            await stall()

    async def invoke():
        async with (
            asyncio.timeout(2),
            mcp_composition.open_scoped_business_tools(
                actor_user_id=uuid4(),
                environ=SETTINGS,
                observer=WorkflowToolExecutionObserver(SimpleNamespace(record_event=record)),
                trusted_trace=pair,
            ) as scoped,
        ):
            with pytest.raises(ToolExecutionError) as rejected:
                await scoped.execute(
                    ToolExecutionRequest(
                        _ORDER_TOOL, {"order_id": "DEMO-001"}, {"secret": "private"}, *pair
                    )
                )
            assert rejected.value.code == "UPSTREAM_UNAVAILABLE"

    asyncio.run(invoke())
    terminal = "tool_completed" if phase == "completion" else "tool_failed"
    assert [kind for kind, _ in events] == ["tool_started", terminal]
    assert events[0][1] == {"tool_name": _ORDER_TOOL, "arguments": {}}
    assert "DEMO-001" not in repr(events) and "private" not in repr(events)
    if terminal == "tool_failed":
        assert events[-1][1]["error"]["code"] == "UPSTREAM_UNAVAILABLE"
    assert len(fake_transport.closed) == 1
