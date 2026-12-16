"""Explicit, isolated composition for the fixed customer support workflow."""

import json
from collections import deque
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import timedelta
from types import MappingProxyType
from typing import final
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.demo_business.approval_binding import build_refund_approval_extension
from app.demo_business.domain import DEMO_WORKSPACE_ID
from app.demo_business.environment import (
    DemoIsolationError,
    _demo_engine,
    open_demo_session,
    verify_configuration,
)
from app.demo_business.mcp_composition import (
    ScopedDemoTools,
    open_scoped_business_tools,
    open_scoped_demo_tools,
)
from app.demo_business.query_service import parse_order_reference
from app.demo_business.refund_authorization import definition_snapshot_digest
from app.demo_business.refund_policy import POLICY_VERSION
from app.demo_business.refund_preparation import (
    DECISION_NODE,
    DemoRunBinding,
    prepare_refund_request,
    require_bound_run,
    require_lease,
)
from app.demo_business.refund_tool import REFUND_TOOL_NAME
from app.repositories.workflow.run.claim import claim_execution
from app.services.agent_runtime.runner.implementations import (
    LangGraphAgentRunner,
    LangGraphToolAdapter,
)
from app.services.agent_runtime.runner.implementations.langgraph import ModelFactory
from app.services.knowledge.retrieval_service import KnowledgeRetrievalService
from app.services.tool import ToolExecutionError, ToolExecutionRequest, ToolExecutionResult
from app.services.workflow.application.background.domain import (
    BackgroundRunExecutionResult,
    BackgroundRunExecutionStatus,
    WorkflowExecutionJob,
    WorkflowExecutionLease,
)
from app.services.workflow.application.background.executor import BackgroundRunExecutor
from app.services.workflow.application.observability import (
    SQLAlchemyWorkflowExecutionObserver,
    WorkflowToolExecutionObserver,
)
from app.services.workflow.definition.model.domain import (
    WorkflowDefinition,
    WorkflowEdge,
    WorkflowNode,
)
from app.services.workflow.definition.model.domain import (
    WorkflowNodeKind as Kind,
)
from app.services.workflow.definition.serialization.serializer import serialize_workflow_graph
from app.services.workflow.execution.engine.engine import WorkflowEngine
from app.services.workflow.execution.executor.agent.executor import AgentNodeExecutor
from app.services.workflow.execution.executor.approval.executor import ApprovalNodeExecutor
from app.services.workflow.execution.executor.contract import (
    NodeExecutionContext,
    NodeExecutionResult,
)
from app.services.workflow.execution.executor.dispatching.executor import DispatchingNodeExecutor
from app.services.workflow.execution.executor.implementations.deterministic import (
    DeterministicNodeExecutor,
)
from app.services.workflow.execution.executor.knowledge.executor import KnowledgeNodeExecutor
from app.services.workflow.execution.observability.observer import WorkflowExecutionObserver

POLICY_FILENAME = f"{POLICY_VERSION}.md"
NODE_FAILURE = "Demo workflow node execution failed."
LEASE_DURATION = timedelta(minutes=3)
READ_TOOLS = ("demo_business__get_order", "demo_business__get_payment_records")
_EDGES = {
    "intent": ("start",),
    "knowledge": ("start",),
    DECISION_NODE: ("start", "intent", "knowledge"),
    "approval": (DECISION_NODE,),
    "refund": ("start", DECISION_NODE, "approval"),
    "final": ("start", DECISION_NODE, "refund", "knowledge"),
    "end": ("final",),
}
_INSTRUCTIONS = {
    "intent": "Look up both order and payment records using the supplied order_id.",
    DECISION_NODE: "Suggest a payment using JSON with only payment_id, or use null.",
    "refund": "Call simulate_refund using the prepared refund_request_id.",
    "final": "Explain the outcome and its policy source.",
}


def refund_workflow_definition(
    workflow_id: UUID, knowledge_base_id: UUID, *, revision: int = 1
) -> WorkflowDefinition:
    nodes = [WorkflowNode("start", Kind.START)]
    for node_id in _EDGES:
        if node_id in _INSTRUCTIONS:
            nodes.append(
                WorkflowNode(
                    node_id,
                    Kind.AGENT,
                    {
                        "runner": "langgraph",
                        "instruction": _INSTRUCTIONS[node_id],
                        "model": f"demo-refund-{node_id}",
                    },
                )
            )
        elif node_id == "knowledge":
            nodes.append(
                WorkflowNode(
                    node_id,
                    Kind.KNOWLEDGE,
                    {
                        "knowledge_base_id": str(knowledge_base_id),
                        "query_source": "workflow_input",
                        "input_key": "policy_query",
                        "top_k": 1,
                    },
                )
            )
        elif node_id == "approval":
            nodes.append(
                WorkflowNode(
                    node_id,
                    Kind.APPROVAL,
                    {"prompt": "Review the demo decision before continuing the workflow."},
                )
            )
        else:
            nodes.append(WorkflowNode(node_id, Kind.END))
    return WorkflowDefinition(
        workflow_id,
        "Customer Support & Refund",
        "start",
        revision=revision,
        nodes=tuple(nodes),
        edges=tuple(
            WorkflowEdge(f"{source}-{target}", source, target)
            for target, sources in _EDGES.items()
            for source in sources
        ),
    )


class _DemoObserver(SQLAlchemyWorkflowExecutionObserver):
    async def start_step(self, *, run_id, node, execution_context):
        safe = replace(execution_context, workflow_input={}, upstream_outputs={}, node_outputs={})
        return await super().start_step(run_id=run_id, node=node, execution_context=safe)

    async def complete_step(self, context, *, result):
        await super().complete_step(context, result=NodeExecutionResult())


class _RestrictedTools:
    def __init__(
        self, scope: ScopedDemoTools, allowed: tuple[str, ...], expected_arguments: dict[str, str]
    ) -> None:
        self.scope = scope
        self.allowed = allowed
        self.expected_arguments = expected_arguments
        self.results: dict[str, ToolExecutionResult] = {}
        self.started: set[str] = set()

    async def execute(self, request: ToolExecutionRequest) -> ToolExecutionResult:
        name = request.tool_name
        if (
            name not in self.allowed
            or name in self.started
            or request.arguments != self.expected_arguments
        ):
            raise ToolExecutionError("INVALID_INPUT", "Invalid demo tool invocation.")
        self.started.add(name)
        result = await self.scope.execute(request)
        self.results[name] = result
        return result

    def adapted(self):
        adapter = LangGraphToolAdapter(self)  # ty: ignore[invalid-argument-type]
        return tuple(
            adapter.adapt(item) for item in self.scope.definitions() if item.name in self.allowed
        )


class _DemoAgentExecutor:
    def __init__(
        self,
        environ: Mapping[str, str],
        binding: DemoRunBinding,
        lease: WorkflowExecutionLease,
        model_factory: ModelFactory,
        tool_observer: WorkflowToolExecutionObserver | None,
    ) -> None:
        self.environ = environ
        self.binding = binding
        self.lease = lease
        self.model_factory = model_factory
        self.tool_observer = tool_observer

    async def _agent(self, node, context, tools=()):
        runner = LangGraphAgentRunner(self.model_factory, tools, recursion_limit=10)
        try:
            return await AgentNodeExecutor({"langgraph": runner}).execute(node, context)
        finally:
            await runner.aclose()

    async def execute(
        self, node: WorkflowNode, context: NodeExecutionContext
    ) -> NodeExecutionResult:
        upstream = context.upstream_outputs
        if (
            context.workspace_id != DEMO_WORKSPACE_ID
            or context.actor_user_id != self.binding.actor_id
            or context.run_id != self.lease.run_id
            or context.step_id is None
        ):
            raise RuntimeError(NODE_FAILURE)
        pair = (context.run_id, context.step_id)
        if node.id == "intent":
            order = upstream["start"]["order_id"]
            parse_order_reference(order)
            async with open_scoped_demo_tools(
                actor_user_id=self.binding.actor_id,
                environ=self.environ,
                trusted_trace=pair,
                observer=self.tool_observer,
            ) as scope:
                tools = _RestrictedTools(scope, READ_TOOLS, {"order_id": order})
                await self._agent(node, context, tools.adapted())
                return NodeExecutionResult(
                    output={name: tools.results[name].output for name in READ_TOOLS}
                )
        if node.id == DECISION_NODE:
            proposal = (await self._agent(node, context)).output
            order = upstream["start"]["order_id"]
            if not isinstance(proposal, str) or len(proposal) > 256:
                return _invalid_proposal()
            try:
                candidate = json.loads(proposal)
                if not isinstance(candidate, dict) or set(candidate) != {"payment_id"}:
                    return _invalid_proposal()
                value = candidate["payment_id"]
                payment = None if value is None else UUID(value)
                if payment is not None and (str(payment) != value or not payment.int):
                    return _invalid_proposal()
            except (ValueError, TypeError, AttributeError):
                return _invalid_proposal()
            decision = await prepare_refund_request(
                self.environ, self.binding, self.lease, context.step_id, order, payment
            )
            return NodeExecutionResult(output=decision)
        if node.id == "refund":
            decision = upstream[DECISION_NODE]
            if decision["status"] != "PREPARED":
                return NodeExecutionResult(output={"status": "DENIED", "code": decision["code"]})
            async with open_scoped_business_tools(
                actor_user_id=self.binding.actor_id,
                environ=self.environ,
                trusted_trace=pair,
                observer=self.tool_observer,
            ) as scope:
                tools = _RestrictedTools(
                    scope, (REFUND_TOOL_NAME,), {"refund_request_id": decision["refund_request_id"]}
                )
                safe_upstream = dict(upstream)
                safe_upstream["approval"] = {"decision": upstream["approval"]["decision"]}
                await self._agent(
                    node, replace(context, upstream_outputs=safe_upstream), tools.adapted()
                )
                result = tools.results[REFUND_TOOL_NAME].output
                if result.get("status") != "DENIED":
                    raise RuntimeError(NODE_FAILURE)
                return NodeExecutionResult(output=result)
        if node.id == "final":
            await self._agent(node, context)
            refund = upstream["refund"]
            message = {
                "POLICY_REJECTED": "The payment does not qualify under the synthetic refund policy.",
                "EXECUTOR_INVALID": "The workflow has no business authorization to issue a refund.",
            }.get(refund["code"], "The workflow did not issue a refund.")
            return NodeExecutionResult(
                output={
                    "refund": refund,
                    "message": message,
                    "policy_version": POLICY_VERSION,
                    "sources": [
                        {key: item[key] for key in ("document_id", "chunk_id", "filename")}
                        for item in upstream["knowledge"]["results"]
                    ],
                }
            )
        raise RuntimeError(NODE_FAILURE)


def _invalid_proposal() -> NodeExecutionResult:
    return NodeExecutionResult(
        output={"status": "DENIED", "code": "INVALID_PROPOSAL", "policy_version": POLICY_VERSION}
    )


class _SafeExecutor:
    def __init__(self, delegate: DispatchingNodeExecutor) -> None:
        self.delegate = delegate

    async def execute(
        self, node: WorkflowNode, context: NodeExecutionContext
    ) -> NodeExecutionResult:
        try:
            result = await self.delegate.execute(node, context)
            if node.kind == Kind.KNOWLEDGE:
                items = result.output["results"]
                if not items or any(item["filename"] != POLICY_FILENAME for item in items):
                    raise ValueError("Unexpected policy evidence")
            return result
        except Exception:
            raise RuntimeError(NODE_FAILURE) from None


def build_demo_engine(
    environ: Mapping[str, str],
    binding: DemoRunBinding,
    lease: WorkflowExecutionLease,
    retrieval: KnowledgeRetrievalService,
    model_factory: ModelFactory,
    observer: WorkflowExecutionObserver,
) -> WorkflowEngine:
    """Compose the existing engine with scoped, fixed demo node execution."""
    dispatcher = DispatchingNodeExecutor(
        DeterministicNodeExecutor(),
        _DemoAgentExecutor(
            environ, binding, lease, model_factory, WorkflowToolExecutionObserver(observer)
        ),
        ApprovalNodeExecutor(observer=observer),
        KnowledgeNodeExecutor(retrieval),
    )
    return WorkflowEngine(_SafeExecutor(dispatcher), observer=observer)


async def execute_demo_job(
    environ: Mapping[str, str],
    job: WorkflowExecutionJob,
    *,
    workflow_id: UUID,
    knowledge_base_id: UUID,
    actor_id: UUID,
    revision: int,
    retrieval_factory: Callable[[async_sessionmaker[AsyncSession]], KnowledgeRetrievalService],
    model_factory: ModelFactory,
    business_approval: bool = False,
) -> BackgroundRunExecutionResult:
    """Claim only the prebound demo run and use the normal durable worker path."""
    settings = dict(environ)
    snapshot = serialize_workflow_graph(
        refund_workflow_definition(workflow_id, knowledge_base_id, revision=revision)
    )
    binding = DemoRunBinding(actor_id, workflow_id, revision, definition_snapshot_digest(snapshot))
    try:
        async with open_demo_session(settings) as session:
            run = await require_bound_run(session, job.run_id, binding)
            if set(run.input) != {"order_id", "policy_query"}:
                raise ValueError("Unexpected demo workflow input")
            parse_order_reference(run.input["order_id"])
            query = run.input["policy_query"]
            if not isinstance(query, str) or not 1 <= len(query.strip()) <= 2000:
                raise ValueError("Invalid policy query")
            lease = await claim_execution(session, job.run_id, LEASE_DURATION)
        if lease is None:
            return BackgroundRunExecutionResult(
                job.run_id, BackgroundRunExecutionStatus.NOT_CLAIMED
            )
        async with open_demo_session(settings) as session:
            await require_lease(session, lease)
            await require_bound_run(session, job.run_id, binding)
        async with _demo_engine(settings) as (engine, _):
            sessions = async_sessionmaker(engine, expire_on_commit=False)

            @asynccontextmanager
            async def checkpoint_transaction() -> AsyncIterator[AsyncSession]:
                async with sessions() as db, db.begin():
                    # Match the verified Demo table order before locking or writing the Run.
                    # Legacy approval interruptions also write approval_requests.
                    await db.execute(
                        text(
                            "LOCK TABLE public.approval_requests, public.workflow_checkpoints "
                            "IN ROW EXCLUSIVE MODE"
                        )
                    )
                    yield db

            retrieval: KnowledgeRetrievalService = retrieval_factory(sessions)
            observer = _DemoObserver(sessions)
            workflow = build_demo_engine(
                settings, binding, lease, retrieval, model_factory, observer
            )
            result = await BackgroundRunExecutor(
                sessions,
                workflow,
                lease_duration=LEASE_DURATION,
                checkpoint_transaction_factory=checkpoint_transaction,
                approval_extension=(
                    build_refund_approval_extension(settings, binding, lease)
                    if business_approval
                    else None
                ),
            ).execute_claimed(job, lease)
            return replace(result, release_error=NODE_FAILURE) if result.release_error else result
    except Exception:
        raise RuntimeError(NODE_FAILURE) from None


@final
class DemoWorkflowDispatcher:
    """Queue jobs for the explicitly bound demo runtime in this process."""

    def __init__(
        self,
        environ: Mapping[str, str],
        workflow_id: UUID,
        knowledge_base_id: UUID,
        actor_id: UUID,
        revision: int,
        retrieval_factory: Callable[[async_sessionmaker[AsyncSession]], KnowledgeRetrievalService],
        model_factory: ModelFactory,
    ) -> None:
        self._environ = MappingProxyType(dict(environ))
        self._installation = verify_configuration(self._environ)
        definition = refund_workflow_definition(workflow_id, knowledge_base_id, revision=revision)
        self._binding = DemoRunBinding(
            actor_id,
            workflow_id,
            revision,
            definition_snapshot_digest(serialize_workflow_graph(definition)),
        )
        self._knowledge_base_id = knowledge_base_id
        self._retrieval_factory = retrieval_factory
        self._model_factory = model_factory
        self._jobs: deque[WorkflowExecutionJob] = deque()

    def require_target(self, environ: Mapping[str, str], binding: DemoRunBinding) -> None:
        configuration = dict(environ)
        if (
            verify_configuration(configuration) != self._installation
            or configuration != self._environ
            or binding != self._binding
        ):
            raise DemoIsolationError("Demo dispatcher target does not match the approval service")

    async def dispatch(self, job: WorkflowExecutionJob) -> None:
        self._jobs.append(job)

    async def execute_next(self) -> BackgroundRunExecutionResult | None:
        if not self._jobs:
            return None
        return await execute_demo_job(
            self._environ,
            self._jobs.popleft(),
            workflow_id=self._binding.workflow_id,
            knowledge_base_id=self._knowledge_base_id,
            actor_id=self._binding.actor_id,
            revision=self._binding.revision,
            retrieval_factory=self._retrieval_factory,
            model_factory=self._model_factory,
            business_approval=True,
        )
