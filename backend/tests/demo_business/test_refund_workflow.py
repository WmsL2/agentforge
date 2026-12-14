import asyncio
import json
import runpy
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from langchain_openai import ChatOpenAI
from mcp import Client

from app.demo_business import mcp_composition, mcp_server
from app.demo_business import workflow_composition as composition
from app.demo_business.domain import DEMO_WORKSPACE_ID
from app.demo_business.query_service import (
    BusinessErrorCode,
    BusinessQueryError,
    OrderOutput,
    PaymentsOutput,
)
from app.integrations.mcp.client import MCPSDKClientAdapter
from app.services.workflow.application.background.domain import WorkflowExecutionLease
from app.services.workflow.definition.validation.validator import WorkflowValidator
from app.services.workflow.execution.checkpoint import WorkflowCheckpoint
from app.services.workflow.execution.executor.contract import NodeExecutionContext
from app.services.workflow.execution.observability.observer import WorkflowObservationContext
from app.services.workflow.execution.run.domain import WorkflowRun
from tests.demo_business.test_environment import SETTINGS
from tests.demo_business.test_mcp_composition import _PAYMENTS
from tests.demo_business.test_mcp_server import ORDER

RESPOND = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "integrations" / "demo" / "provider.py")
)["respond"]


def test_fixed_graph_uses_direct_predecessors_and_existing_validation():
    definition = composition.refund_workflow_definition(uuid4(), uuid4())
    assert WorkflowValidator().validate(definition).is_valid
    assert {(edge.source, edge.target) for edge in definition.edges} == {
        ("start", "intent"),
        ("start", "knowledge"),
        ("start", "decision"),
        ("intent", "decision"),
        ("knowledge", "decision"),
        ("decision", "approval"),
        ("start", "refund"),
        ("decision", "refund"),
        ("approval", "refund"),
        ("start", "final"),
        ("decision", "final"),
        ("refund", "final"),
        ("knowledge", "final"),
        ("final", "end"),
    }
    assert all(edge.condition is None for edge in definition.edges)


@pytest.fixture
def demo(monkeypatch):
    run_id, actor, workflow_id, base, request_id = (uuid4() for _ in range(5))
    binding = composition.DemoRunBinding(actor, workflow_id, 1, "a" * 64)
    lease = WorkflowExecutionLease(run_id, uuid4(), 1, datetime.now(UTC))
    retrieval = SimpleNamespace(
        search=AsyncMock(
            return_value=SimpleNamespace(
                query="refund policy",
                total=1,
                results=[
                    SimpleNamespace(
                        chunk_id=uuid4(),
                        document_id=uuid4(),
                        filename=composition.POLICY_FILENAME,
                        content="Synthetic policy",
                        page_start=None,
                        page_end=None,
                        similarity_score=1.0,
                    )
                ],
            )
        )
    )
    observer = SimpleNamespace(
        start_step=AsyncMock(
            side_effect=lambda **kw: WorkflowObservationContext(kw["run_id"], uuid4())
        ),
        complete_step=AsyncMock(),
        fail_step=AsyncMock(),
        interrupt_step=AsyncMock(),
        record_event=AsyncMock(),
    )
    calls = AsyncMock(
        return_value={
            "status": "PREPARED",
            "refund_request_id": str(request_id),
            "policy_version": "refund-policy-v1",
        }
    )
    monkeypatch.setattr(composition, "prepare_refund_request", calls)
    queries = SimpleNamespace(
        get_order=AsyncMock(return_value=OrderOutput.model_validate(ORDER)),
        get_payment_records=AsyncMock(return_value=PaymentsOutput.model_validate(_PAYMENTS)),
    )
    monkeypatch.setattr(mcp_server, "BusinessQueryService", lambda _: queries)

    @asynccontextmanager
    async def transport(_command, _args, env):
        server = mcp_server.create_business_server(mcp_server._launch_identity(env), env)
        async with Client(server) as client:
            yield MCPSDKClientAdapter(client)

    monkeypatch.setattr(mcp_composition, "open_stdio_mcp_client", transport)
    bound = {}

    def chat_request(request):
        payload = json.loads(request.content)
        if "tools" in payload:
            bound[payload["model"]] = [tool["function"]["name"] for tool in payload["tools"]]
        _, result = RESPOND(request.url.path, payload)
        return httpx.Response(200, json=result)

    def model(name):
        return ChatOpenAI(
            model=name,
            base_url="http://fixture.invalid/v1",
            api_key="synthetic",
            use_responses_api=False,
            max_retries=0,
            http_async_client=httpx.AsyncClient(transport=httpx.MockTransport(chat_request)),
        )

    engine = composition.build_demo_engine(SETTINGS, binding, lease, retrieval, model, observer)
    definition = composition.refund_workflow_definition(workflow_id, base)
    run = WorkflowRun(
        run_id,
        workflow_id,
        1,
        DEMO_WORKSPACE_ID,
        actor,
        input={
            "order_id": "DEMO-003",
            "policy_query": "refund policy",
        },
    )
    return SimpleNamespace(**locals())


@pytest.mark.parametrize("prepared", [True, False], ids=["prepared", "policy-denied"])
def test_in_memory_workflow_pauses_and_continues_with_direct_evidence(demo, prepared):
    if not prepared:
        demo.calls.return_value = {
            "status": "DENIED",
            "code": "POLICY_REJECTED",
            "policy_version": "refund-policy-v1",
        }

    async def exercise():
        result = await demo.engine.execute(demo.definition, demo.run)
        assert result.status.value == "paused", result.error
        decision = result.node_outputs["decision"]
        if prepared:
            assert decision["refund_request_id"] == str(demo.request_id)
        else:
            assert decision["code"] == "POLICY_REJECTED"
        knowledge = result.node_outputs["knowledge"]["results"][0]
        assert knowledge["filename"] == composition.POLICY_FILENAME
        assert demo.bound == {"demo-refund-intent": list(composition.READ_TOOLS)}
        outputs = {**result.node_outputs, "approval": {"decision": "approved"}}
        checkpoint = WorkflowCheckpoint(uuid4(), result.id, 1, 6, tuple(outputs), outputs)
        completed = await demo.engine.resume(demo.definition, result, checkpoint)
        assert completed.status.value == "completed", completed.error
        refund = completed.node_outputs["refund"]
        assert refund["status"] == "DENIED"
        assert completed.node_outputs["final"]["refund"] == refund
        assert ("demo-refund-refund" in demo.bound) == prepared

    asyncio.run(exercise())
    demo.calls.assert_awaited_once()
    demo.queries.get_order.assert_awaited_once()
    demo.queries.get_payment_records.assert_awaited_once()


@pytest.mark.parametrize(
    "code", [BusinessErrorCode.NOT_FOUND_OR_FORBIDDEN, BusinessErrorCode.UPSTREAM_UNAVAILABLE]
)
def test_in_memory_mcp_failure_propagates_safe_step_error(demo, code):
    demo.queries.get_order.side_effect = BusinessQueryError(code)
    result = asyncio.run(demo.engine.execute(demo.definition, demo.run))
    assert result.status.value == "failed"
    assert (result.error.code, result.error.message, result.error.node_id) == (
        "node_execution_failed",
        composition.NODE_FAILURE,
        "intent",
    )
    assert demo.observer.fail_step.await_args.kwargs["error"].message == composition.NODE_FAILURE
    failures = [
        call.kwargs["payload"]["error"]
        for call in demo.observer.record_event.await_args_list
        if call.kwargs["kind"].value == "tool_failed"
    ]
    assert [item["code"] for item in failures] == [code.value]
    assert "DEMO-003" not in str(failures)
    demo.calls.assert_not_awaited()


def test_refund_stage_takes_real_default_denial_and_final_ignores_model_claim(demo):
    async def exercise():
        executor = composition._DemoAgentExecutor(
            SETTINGS, demo.binding, demo.lease, demo.model, None
        )
        decision = {"status": "PREPARED", "refund_request_id": str(demo.request_id)}
        context = NodeExecutionContext(
            demo.run_id,
            {},
            {"decision": decision, "approval": {"decision": "approved"}},
            {},
            DEMO_WORKSPACE_ID,
            demo.actor,
            uuid4(),
        )
        nodes = {node.id: node for node in demo.definition.nodes}
        refund = await executor.execute(nodes["refund"], context)
        assert refund.output["status"] == "DENIED"
        assert demo.bound["demo-refund-refund"] == ["simulate_refund"]
        executor._agent = AsyncMock(return_value=SimpleNamespace(output="Refund committed."))
        final = await executor.execute(
            nodes["final"],
            NodeExecutionContext(
                demo.run_id,
                {},
                {"refund": refund.output, "knowledge": {"results": []}},
                {},
                DEMO_WORKSPACE_ID,
                demo.actor,
                uuid4(),
            ),
        )
        assert final.output["refund"] == refund.output

    asyncio.run(exercise())
