import asyncio
import json
import sys
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, call
from uuid import UUID, uuid4

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from mcp import Client

from app.composition.tool_platform import open_tool_platform
from app.demo_business import mcp_composition, mcp_server
from app.demo_business.domain import DEMO_WORKSPACE_ID
from app.demo_business.query_service import (
    BusinessErrorCode,
    BusinessQueryError,
    DemoReadIdentity,
    OrderOutput,
    PaymentsOutput,
)
from app.integrations.mcp.client import (
    MCPClientError,
    MCPSDKClientAdapter,
    MCPToolCallResult,
    MCPToolDescriptor,
)
from app.services.agent_runtime import AgentExecutionRequest
from app.services.agent_runtime.runner.implementations import LangGraphAgentRunner
from app.services.agent_runtime.runner.implementations.langgraph_tool import LangGraphToolAdapter
from app.services.tool import ToolExecutionError, ToolExecutionRequest
from app.services.workflow.application.observability.tool_observer import (
    WorkflowToolExecutionObserver,
)
from app.services.workspace.domain import WorkspacePermission, WorkspaceRole
from app.services.workspace.policy import permissions_for_role
from tests.demo_business.test_environment import SETTINGS
from tests.demo_business.test_mcp_server import ORDER

_ACTOR = uuid4()
_TOOL = "demo_business__get_order"
_PAYMENTS_TOOL = "demo_business__get_payment_records"
_REQUEST = ToolExecutionRequest(_TOOL, {"order_id": "DEMO-001"})
_PAYMENTS = {
    "payments": [
        {
            "payment_id": "29d74e9f-b8c4-4c9c-a2a9-4ddcb8e1bd49",
            "captured_minor": 100,
            "currency": "CNY",
            "status": "CAPTURED",
        }
    ]
}


def descriptors():
    return tuple(
        MCPToolDescriptor(name, "untrusted description", mcp_server.tool_input_schema())
        for name in mcp_server.BUSINESS_TOOLS
    )


@pytest.fixture
def fake_transport(monkeypatch):
    client = SimpleNamespace(
        list_tools=AsyncMock(return_value=descriptors()),
        call_tool=AsyncMock(return_value=MCPToolCallResult(ORDER, metadata={"secret": "raw"})),
    )
    launch = []
    closed = []

    @asynccontextmanager
    async def open_client(command, args, env):
        owner = asyncio.current_task()
        launch.append((command, args, dict(env)))
        try:
            yield client
        finally:
            assert asyncio.current_task() is owner
            closed.append(owner)

    monkeypatch.setattr(mcp_composition, "open_stdio_mcp_client", open_client)
    return SimpleNamespace(client=client, launch=launch, closed=closed)


def test_scoped_registry_uses_fixed_launch_and_does_not_change_global_registry(fake_transport):
    async def invoke():
        async with open_tool_platform(()) as global_registry:
            before = global_registry.definitions()
            async with mcp_composition.open_scoped_demo_tools(
                actor_user_id=_ACTOR,
                environ={
                    **SETTINGS,
                    "UNRELATED_SECRET": "not-forwarded",
                    mcp_server.ACTOR_SETTING: "forged",
                },
            ) as scoped:
                assert [d.name for d in scoped.definitions()] == [
                    _TOOL,
                    "demo_business__get_payment_records",
                ]
                assert scoped.definitions()[0].description != "untrusted description"
                result = await scoped.execute(ToolExecutionRequest(_TOOL, {"order_id": "DEMO-001"}))
                assert result.output == ORDER and not result.metadata
                assert (await asyncio.create_task(scoped.execute(_REQUEST))).output == ORDER
            with pytest.raises(ToolExecutionError, match="unavailable"):
                await scoped.execute(ToolExecutionRequest(_TOOL, {"order_id": "DEMO-001"}))
            with pytest.raises(ToolExecutionError, match="unavailable"):
                scoped.definitions()
            assert global_registry.definitions() == before
            assert [tool.name for tool in before] == ["current_datetime"]

    asyncio.run(invoke())
    assert len(fake_transport.closed) == 1
    ((command, args, env),) = fake_transport.launch
    assert command == sys.executable
    assert args[:3] == ("-I", "-B", "-c")
    assert "app.demo_business.mcp_server" in args[3]
    assert env == {**SETTINGS, mcp_server.ACTOR_SETTING: str(_ACTOR)}
    assert (
        fake_transport.client.call_tool.await_args_list
        == [call("get_order", {"order_id": "DEMO-001"})] * 2
    )


@pytest.mark.parametrize(
    ("case", "code"),
    [
        ("disabled", "UPSTREAM_UNAVAILABLE"),
        ("wrong-db", "UPSTREAM_UNAVAILABLE"),
        ("driver-override", "UPSTREAM_UNAVAILABLE"),
        ("missing-actor", "NOT_FOUND_OR_FORBIDDEN"),
    ],
)
def test_configuration_and_identity_are_checked_before_launch(fake_transport, case, code):
    config = dict(SETTINGS)
    actor = _ACTOR
    if case == "disabled":
        config.pop("AGENTFORGE_V014_DEMO")
    elif case == "wrong-db":
        config["POSTGRES_DB"] = "secret database"
    elif case == "driver-override":
        config["DATABASE_URL"] = "secret URL"
    else:
        actor = None

    async def invoke():
        async with mcp_composition.open_scoped_demo_tools(actor_user_id=actor, environ=config):
            pytest.fail("invalid launch created a scope")

    with pytest.raises(ToolExecutionError) as rejected:
        asyncio.run(invoke())
    assert rejected.value.code == code
    assert "secret" not in str(rejected.value)
    assert not fake_transport.launch


@pytest.mark.parametrize("case", ["missing", "duplicate", "refund", "schema", "forged-schema"])
def test_discovery_rejects_every_nonmatching_snapshot(fake_transport, case):
    order, payment = descriptors()
    if case == "missing":
        offered = (order,)
    elif case == "duplicate":
        offered = (order, payment, order)
    elif case == "refund":
        offered = (order, payment, MCPToolDescriptor("simulate_refund", "", order.input_schema))
    else:
        schema = mcp_server.tool_input_schema()
        if case == "schema":
            schema["additionalProperties"] = True
        else:
            schema["properties"]["actor_user_id"] = {"type": "string"}
        offered = (MCPToolDescriptor("get_order", "", schema), payment)
    fake_transport.client.list_tools.return_value = offered

    async def invoke():
        async with mcp_composition.open_scoped_demo_tools(actor_user_id=_ACTOR, environ=SETTINGS):
            pytest.fail("incompatible discovery created a scope")

    with pytest.raises(ToolExecutionError, match="unavailable"):
        asyncio.run(invoke())
    assert len(fake_transport.closed) == 1
    fake_transport.client.call_tool.assert_not_awaited()


@pytest.mark.parametrize("phase", ["connect", "discovery", "call", "close"])
def test_cooperative_timeouts_and_same_task_cleanup(fake_transport, monkeypatch, phase):
    interrupted = []

    async def wait(*_args, **_kwargs):
        try:
            await asyncio.Event().wait()
        finally:
            interrupted.append(asyncio.current_task())

    if phase in {"connect", "close"}:
        monkeypatch.setattr(mcp_composition, f"_{phase.upper()}_TIMEOUT", 0.01)

        @asynccontextmanager
        async def open_client(*_args, **_kwargs):
            if phase == "connect":
                await wait()
            try:
                yield fake_transport.client
            finally:
                await wait()

        monkeypatch.setattr(mcp_composition, "open_stdio_mcp_client", open_client)
    elif phase == "discovery":
        monkeypatch.setattr(mcp_composition, "_DISCOVERY_TIMEOUT", 0.01)
        fake_transport.client.list_tools.side_effect = wait
    else:
        monkeypatch.setattr(mcp_composition, "_CALL_TIMEOUT", 0.01)
        fake_transport.client.call_tool.side_effect = wait

    async def invoke():
        owner = asyncio.current_task()
        with pytest.raises(ToolExecutionError, match="unavailable"):
            async with mcp_composition.open_scoped_demo_tools(
                actor_user_id=_ACTOR, environ=SETTINGS
            ) as scoped:
                if phase == "call":
                    await scoped.execute(ToolExecutionRequest(_TOOL, {"order_id": "DEMO-001"}))
        assert interrupted == [owner]

    asyncio.run(invoke())
    if phase in {"discovery", "call"}:
        assert len(fake_transport.closed) == 1


@pytest.mark.parametrize(
    ("remote", "code"),
    [
        (MCPToolCallResult({"code": "INVALID_INPUT"}, True), "INVALID_INPUT"),
        (MCPToolCallResult({"code": "NOT_FOUND_OR_FORBIDDEN"}, True), "NOT_FOUND_OR_FORBIDDEN"),
        (MCPToolCallResult({"code": "UPSTREAM_UNAVAILABLE"}, True), "UPSTREAM_UNAVAILABLE"),
        (
            MCPToolCallResult({"code": "INVALID_INPUT", "message": "raw SECRET"}, True),
            "UPSTREAM_UNAVAILABLE",
        ),
        (MCPToolCallResult("raw SECRET", True), "UPSTREAM_UNAVAILABLE"),
        (MCPToolCallResult({**ORDER, "customer_id": "raw SECRET"}), "UPSTREAM_UNAVAILABLE"),
        (
            MCPToolCallResult({**ORDER, "order_lines": ORDER["order_lines"] * 33}),
            "UPSTREAM_UNAVAILABLE",
        ),
        (MCPClientError("arbitrary", "raw SECRET"), "UPSTREAM_UNAVAILABLE"),
    ],
)
def test_remote_errors_and_oversized_or_unapproved_results_are_redacted(
    fake_transport, remote, code
):
    if isinstance(remote, MCPClientError):
        fake_transport.client.call_tool.side_effect = remote
    else:
        fake_transport.client.call_tool.return_value = remote

    async def invoke():
        async with mcp_composition.open_scoped_demo_tools(
            actor_user_id=_ACTOR, environ=SETTINGS
        ) as scoped:
            await scoped.execute(ToolExecutionRequest(_TOOL, {"order_id": "DEMO-001"}))

    with pytest.raises(ToolExecutionError) as rejected:
        asyncio.run(invoke())
    assert rejected.value.code == code
    assert "SECRET" not in str(rejected.value)
    assert len(fake_transport.closed) == 1


def test_trace_payloads_are_redacted_and_correlation_never_authorizes(monkeypatch):
    forged_actor = uuid4()
    query = AsyncMock(side_effect=BusinessQueryError(BusinessErrorCode.NOT_FOUND_OR_FORBIDDEN))
    fake_service = SimpleNamespace(get_order=query, get_payment_records=AsyncMock())
    monkeypatch.setattr(mcp_server, "BusinessQueryService", lambda _config: fake_service)
    events = SimpleNamespace(record_event=AsyncMock())
    observer = WorkflowToolExecutionObserver(events)
    run, step = uuid4(), uuid4()

    @asynccontextmanager
    async def open_client(_command, _args, env):
        identity = mcp_server._launch_identity(env)
        async with Client(mcp_server.create_business_server(identity, env)) as client:
            yield MCPSDKClientAdapter(client)

    monkeypatch.setattr(mcp_composition, "open_stdio_mcp_client", open_client)

    async def invoke():
        async with mcp_composition.open_scoped_demo_tools(
            actor_user_id=_ACTOR, environ=SETTINGS, observer=observer, trusted_trace=(run, step)
        ) as scoped:
            for arguments, code in (
                ({"order_id": "DEMO-001", "actor_user_id": str(forged_actor)}, "INVALID_INPUT"),
                ({"order_id": "DEMO-001"}, "NOT_FOUND_OR_FORBIDDEN"),
            ):
                request = ToolExecutionRequest(
                    _TOOL,
                    arguments,
                    {"actor_user_id": forged_actor, "workspace_id": uuid4()},
                    run,
                    step,
                )
                with pytest.raises(ToolExecutionError) as rejected:
                    await scoped.execute(request)
                assert rejected.value.code == code

    asyncio.run(invoke())
    query.assert_awaited_once_with(DemoReadIdentity(DEMO_WORKSPACE_ID, _ACTOR), "DEMO-001")
    assert events.record_event.await_count == 3
    for item in events.record_event.await_args_list:
        correlation = item.args[0]
        assert correlation.run_id == run and correlation.step_id == step
        payload = repr(item.kwargs["payload"])
        for value in (str(forged_actor), str(_ACTOR), "workspace_id", "actor_user_id", "DEMO-001"):
            assert value not in payload


def test_global_workspace_permission_policy_has_no_business_grant():
    assert all("business" not in permission.value for permission in WorkspacePermission)
    for role in WorkspaceRole:
        assert {
            WorkspacePermission.WORKFLOW_READ,
            WorkspacePermission.RUN_READ,
            WorkspacePermission.KNOWLEDGE_READ,
        } <= permissions_for_role(role)
    assert WorkspacePermission.APPROVAL_DECIDE not in permissions_for_role(WorkspaceRole.MEMBER)


def test_success_trace_excludes_business_input_and_upstream_metadata(fake_transport):
    events = SimpleNamespace(record_event=AsyncMock())
    observer = WorkflowToolExecutionObserver(events)
    run, step = uuid4(), uuid4()

    async def invoke():
        async with mcp_composition.open_scoped_demo_tools(
            actor_user_id=_ACTOR, environ=SETTINGS, observer=observer, trusted_trace=(run, step)
        ) as scoped:
            return await scoped.execute(
                ToolExecutionRequest(
                    _TOOL, {"order_id": "DEMO-001"}, {"secret": "caller"}, run, step
                )
            )

    assert asyncio.run(invoke()).output == ORDER
    start, complete = events.record_event.await_args_list
    assert start.args[0].run_id == run and complete.args[0].step_id == step
    assert start.kwargs["payload"] == {"tool_name": _TOOL, "arguments": {}}
    assert complete.kwargs["payload"] == {"tool_name": _TOOL, "metadata": {}}


@pytest.mark.parametrize("phase", ["body", "drain"])
def test_cancelled_owner_exits_scope_and_closes_client(fake_transport, phase):
    async def invoke():
        entered = asyncio.Event()
        draining = asyncio.Event()
        interrupted = asyncio.Event()
        child = None
        scope = None

        async def blocked_call(*_):
            entered.set()
            try:
                await asyncio.Event().wait()
            finally:
                interrupted.set()

        fake_transport.client.call_tool.side_effect = blocked_call

        async def own():
            nonlocal child, scope
            async with mcp_composition.open_scoped_demo_tools(
                actor_user_id=_ACTOR, environ=SETTINGS
            ) as scope:
                child = asyncio.create_task(scope.execute(_REQUEST))
                if phase == "body":
                    await asyncio.Event().wait()
                else:
                    await entered.wait()
                    draining.set()

        task = asyncio.create_task(own())
        await asyncio.wait_for(entered.wait(), 2)
        if phase == "drain":
            await asyncio.wait_for(draining.wait(), 2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert interrupted.is_set()
        assert fake_transport.closed == [task]
        with pytest.raises(asyncio.CancelledError):
            await child
        with pytest.raises(ToolExecutionError, match="unavailable"):
            await scope.execute(_REQUEST)
        fake_transport.client.call_tool.assert_awaited_once()

    asyncio.run(invoke())


def test_unrelated_task_with_scope_reference_has_no_authority(fake_transport):
    async def invoke():
        assigned = asyncio.Future()

        async def borrow():
            scoped = await assigned
            with pytest.raises(ToolExecutionError, match="unavailable"):
                await scoped.execute(_REQUEST)
            with pytest.raises(ToolExecutionError, match="unavailable"):
                scoped.definitions()

        outsider = asyncio.create_task(borrow())
        async with mcp_composition.open_scoped_demo_tools(
            actor_user_id=_ACTOR, environ=SETTINGS
        ) as scoped:
            assigned.set_result(scoped)
            await outsider
        fake_transport.client.call_tool.assert_not_awaited()

    asyncio.run(invoke())


def test_exit_drains_admitted_call_and_rejects_queued_and_stale_capabilities(fake_transport):
    async def invoke():
        entered, release, queued, exiting, after_exit = (asyncio.Event() for _ in range(5))

        async def blocked_call(*_):
            entered.set()
            await release.wait()
            assert not fake_transport.closed
            return MCPToolCallResult(ORDER)

        fake_transport.client.call_tool.side_effect = blocked_call

        async def own():
            async with mcp_composition.open_scoped_demo_tools(
                actor_user_id=_ACTOR, environ=SETTINGS
            ) as scoped:

                async def wait_for_slot():
                    queued.set()
                    with pytest.raises(ToolExecutionError, match="unavailable"):
                        await scoped.execute(_REQUEST)

                async def use_stale_capability():
                    await after_exit.wait()
                    with pytest.raises(ToolExecutionError, match="unavailable"):
                        await scoped.execute(_REQUEST)

                first = asyncio.create_task(scoped.execute(_REQUEST))
                await asyncio.wait_for(entered.wait(), 2)
                waiting = asyncio.create_task(wait_for_slot())
                stale = asyncio.create_task(use_stale_capability())
                await asyncio.wait_for(queued.wait(), 2)
                exiting.set()
            after_exit.set()
            await waiting
            await stale
            assert (await first).output == ORDER

        owner = asyncio.create_task(own())
        await asyncio.wait_for(exiting.wait(), 2)
        assert not owner.done() and not fake_transport.closed
        release.set()
        await asyncio.wait_for(owner, 2)
        assert fake_transport.closed == [owner]
        fake_transport.client.call_tool.assert_awaited_once()

    asyncio.run(invoke())


@pytest.mark.parametrize(
    "case", ["unbound", "partial", "malformed", "zero", "other-run", "other-step"]
)
def test_untrusted_correlation_never_reaches_persistent_observer(fake_transport, case):
    events = SimpleNamespace(record_event=AsyncMock())
    pair = (uuid4(), uuid4())
    run, step = {
        "unbound": pair,
        "partial": (pair[0], None),
        "malformed": (str(pair[0]), pair[1]),
        "zero": (UUID(int=0), pair[1]),
        "other-run": (uuid4(), pair[1]),
        "other-step": (pair[0], uuid4()),
    }[case]

    async def invoke():
        async with mcp_composition.open_scoped_demo_tools(
            actor_user_id=_ACTOR,
            environ=SETTINGS,
            observer=WorkflowToolExecutionObserver(events),
            trusted_trace=None if case == "unbound" else pair,
        ) as scoped:
            forged_metadata = {"trace_run_id": pair[0], "trace_step_id": pair[1]}
            result = await scoped.execute(
                ToolExecutionRequest(_TOOL, _REQUEST.arguments, forged_metadata, run, step)
            )
            assert result.output == ORDER
            with pytest.raises(ToolExecutionError, match="Invalid"):
                await scoped.execute(
                    ToolExecutionRequest(_TOOL, {"actor": "forged"}, forged_metadata, run, step)
                )

    asyncio.run(invoke())
    events.record_event.assert_not_awaited()
    fake_transport.client.call_tool.assert_awaited_once()


@pytest.mark.parametrize("case", ["partial", "malformed", "zero"])
def test_invalid_trusted_binding_rejects_launch(fake_transport, case):
    binding = {
        "partial": (uuid4(),),
        "malformed": (str(uuid4()), uuid4()),
        "zero": (uuid4(), UUID(int=0)),
    }[case]

    async def invoke():
        async with mcp_composition.open_scoped_demo_tools(
            actor_user_id=_ACTOR, environ=SETTINGS, trusted_trace=binding
        ):
            pytest.fail("invalid trusted binding created a scope")

    with pytest.raises(ToolExecutionError) as rejected:
        asyncio.run(invoke())
    assert rejected.value.code == "INVALID_INPUT"
    assert not fake_transport.launch


class _BusinessChatModel:
    def __init__(self):
        self.calls = []
        self.tools = ()

    def bind_tools(self, tools):
        self.tools = tuple(tool.name for tool in tools)
        return self

    async def ainvoke(self, messages):
        self.calls.append(messages)
        if len(self.calls) == 1:
            return AIMessage(
                content="",
                tool_calls=[
                    {"name": _TOOL, "args": {"order_id": "DEMO-001"}, "id": "order"},
                    {"name": _PAYMENTS_TOOL, "args": {"order_id": "DEMO-001"}, "id": "payments"},
                ],
            )
        return AIMessage(content="Both business records read.")


def test_langgraph_toolnode_reaches_distinct_actor_bound_business_mcp_servers(monkeypatch):
    actor_ids = (_ACTOR, uuid4())
    order_query = AsyncMock(return_value=OrderOutput.model_validate(ORDER))
    payments_query = AsyncMock(return_value=PaymentsOutput.model_validate(_PAYMENTS))
    fake_service = SimpleNamespace(get_order=order_query, get_payment_records=payments_query)
    monkeypatch.setattr(mcp_server, "BusinessQueryService", lambda _config: fake_service)
    clients, owners, closed, scopes = {}, {}, {}, {}

    @asynccontextmanager
    async def in_memory(_command, _args, env):
        identity = mcp_server._launch_identity(env)
        actor = identity.actor_user_id
        owners[actor] = asyncio.current_task()
        async with Client(mcp_server.create_business_server(identity, env)) as client:
            clients[actor] = client
            yield MCPSDKClientAdapter(client)
        closed[actor] = asyncio.current_task()

    monkeypatch.setattr(mcp_composition, "open_stdio_mcp_client", in_memory)

    async def invoke():
        ready = asyncio.Barrier(2)

        async def run_actor(actor, other_actor):
            model = _BusinessChatModel()
            events = SimpleNamespace(record_event=AsyncMock())
            pair = (uuid4(), uuid4())
            async with mcp_composition.open_scoped_demo_tools(
                actor_user_id=actor,
                environ=SETTINGS,
                observer=WorkflowToolExecutionObserver(events),
                trusted_trace=pair,
            ) as scoped:
                scopes[actor] = scoped
                await ready.wait()
                with pytest.raises(ToolExecutionError, match="unavailable"):
                    await scopes[other_actor].execute(_REQUEST)
                adapter = LangGraphToolAdapter(scoped)
                runner = LangGraphAgentRunner(
                    model_factory=lambda _name: model,
                    tools=[adapter.adapt(definition) for definition in scoped.definitions()],
                )
                try:
                    result = await runner.run(
                        AgentExecutionRequest(
                            instruction="Read the synthetic order and its payments.",
                            input="DEMO-001",
                            model="deterministic-offline",
                            trace_run_id=pair[0],
                            trace_step_id=pair[1],
                        )
                    )
                finally:
                    await runner.aclose()
                assert result.output == "Both business records read."
            assert model.tools == (_TOOL, _PAYMENTS_TOOL)
            assert len(model.calls) == 2
            messages = [m for m in model.calls[1] if isinstance(m, ToolMessage)]
            assert [(m.name, m.tool_call_id, json.loads(m.content)) for m in messages] == [
                (_TOOL, "order", ORDER),
                (_PAYMENTS_TOOL, "payments", _PAYMENTS),
            ]
            assert events.record_event.await_count == 4
            for event in events.record_event.await_args_list:
                assert (event.args[0].run_id, event.args[0].step_id) == pair
            payloads = [event.kwargs["payload"] for event in events.record_event.await_args_list]
            for name in (_TOOL, _PAYMENTS_TOOL):
                assert [payload for payload in payloads if payload["tool_name"] == name] == [
                    {"tool_name": name, "arguments": {}},
                    {"tool_name": name, "metadata": {}},
                ]
            with pytest.raises(ToolExecutionError, match="unavailable"):
                await scoped.execute(_REQUEST)

        async with asyncio.timeout(8):
            await asyncio.gather(run_actor(*actor_ids), run_actor(*reversed(actor_ids)))

    asyncio.run(invoke())
    assert clients[actor_ids[0]] is not clients[actor_ids[1]]
    assert owners[actor_ids[0]] is not owners[actor_ids[1]]
    assert closed == owners
    for query in (order_query, payments_query):
        assert query.await_count == 2
        query.assert_has_awaits(
            [call(DemoReadIdentity(DEMO_WORKSPACE_ID, actor), "DEMO-001") for actor in actor_ids],
            any_order=True,
        )
