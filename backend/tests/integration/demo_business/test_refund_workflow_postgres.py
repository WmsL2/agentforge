"""Opt-in Atomic 4 and Atomic 5 Slice 2 acceptance in a disposable CI database."""

import asyncio
import json
import os
from collections import Counter
from contextlib import asynccontextmanager, contextmanager
from dataclasses import asdict, replace
from datetime import timedelta
from http.server import HTTPServer
from io import BytesIO
from pathlib import Path
from threading import Thread
from uuid import uuid4

import httpx
import pytest
from fastapi import UploadFile
from langchain_openai import ChatOpenAI
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import async_sessionmaker
from starlette.datastructures import Headers

from app.core.exceptions import AuthorizationError, ExternalServiceError, NotFoundError
from app.db.models import WorkflowRun, WorkspaceMembership
from app.db.models.workflow.approval.model import ApprovalRequest
from app.db.models.workflow.observability.run_step import WorkflowRunStep
from app.db.models.workflow.observability.trace_event import WorkflowTraceEvent
from app.demo_business import refund_preparation, workflow_composition
from app.demo_business.approval_binding import RefundApprovalError
from app.demo_business.domain import DEMO_WORKSPACE_ID, demo_fixture_id
from app.demo_business.environment import _demo_engine, open_demo_session
from app.demo_business.models import (
    DemoPayment,
    DemoRefundAuthorization,
    DemoRefundLedger,
    DemoRefundRequest,
)
from app.demo_business.query_service import BusinessErrorCode
from app.demo_business.refund_approval_service import DemoRefundApprovalService
from app.demo_business.refund_authorization import RefundPayload, definition_snapshot_digest
from app.demo_business.refund_authorization_repository import RefundAuthorizationRepository
from app.demo_business.refund_policy import REQUEST_TTL
from app.demo_business.workflow_composition import (
    NODE_FAILURE,
    POLICY_FILENAME,
    DemoWorkflowDispatcher,
    execute_demo_job,
    refund_workflow_definition,
)
from app.repositories.workflow.checkpoint import repository as checkpoint_repo
from app.repositories.workflow.checkpoint.repository import get_latest_workflow_checkpoint
from app.repositories.workflow.run import repository as run_repo
from app.schemas.knowledge import KnowledgeBaseCreate
from app.schemas.workflow.definition import WorkflowCreate
from app.services.knowledge.chunking import ChunkingConfig
from app.services.knowledge.document_parser import KnowledgeDocumentParser
from app.services.knowledge.document_service import KnowledgeDocumentService
from app.services.knowledge.document_storage import KnowledgeDocumentStorage
from app.services.knowledge.embedding import OpenAIEmbeddingProvider
from app.services.knowledge.indexing_service import KnowledgeIndexExecutor, KnowledgeIndexingService
from app.services.knowledge.retrieval_service import KnowledgeRetrievalService
from app.services.knowledge.service import KnowledgeBaseService
from app.services.workflow.application.approval.service import (
    WorkflowApprovalConflictError,
    WorkflowApprovalService,
)
from app.services.workflow.application.background.claim_service import WorkflowExecutionClaimService
from app.services.workflow.application.background.durability import (
    FencedDurableWorkflowExecutionPersistence,
)
from app.services.workflow.application.definition.service import WorkflowService
from app.services.workflow.application.run.async_service import WorkflowAsyncRunService
from app.services.workflow.definition.serialization.serializer import serialize_workflow_graph
from app.services.workflow.execution.engine.engine import WorkflowEngine
from app.services.workflow.execution.executor.implementations.deterministic import (
    DeterministicNodeExecutor,
)
from app.services.workspace.authorization import WorkspaceAuthorizationService
from tests.integrations.demo.provider import DIMENSIONS, Handler

ACTOR = demo_fixture_id("member")
APPROVER = demo_fixture_id("admin")
OPT_IN = "AGENTFORGE_RUN_V014_REFUND_WORKFLOW"
EMBEDDING_MODEL = "text-embedding-3-small"
PAYMENT = demo_fixture_id("payment:DEMO-003:0")
_NODES = ("start", "intent", "knowledge", "decision", "approval", "refund", "final", "end")
_STATUSES = (
    "pending",
    "running",
    "paused",
    "interrupted",
    "completed",
    "failed",
    "cancelled",
    "not_claimed",
    "lease_lost",
)
_SAFE_CODES = (
    *(code.value for code in BusinessErrorCode),
    "node_execution_failed",
    "langgraph_execution_failed",
    "KNOWLEDGE_RETRIEVAL_DATABASE_ERROR",
    "KNOWLEDGE_INDEX_MODEL_INCOMPATIBLE",
    "INVALID_EXECUTION",
    "INVALID_PROPOSAL",
    "PAYMENT_SELECTION_REQUIRED",
    "POLICY_REJECTED",
    "REQUEST_CONFLICT",
)
_PROVIDER_COUNTERS = (
    "embeddings",
    "refund_tool_calls",
    "refund_tool_answers",
    "refund_decision",
    "refund_final",
)


class _Dispatcher:
    def __init__(self):
        self.jobs = []

    async def dispatch(self, job):
        self.jobs.append(job)


@contextmanager
def _provider():
    class TestHandler(Handler):
        counts = Counter()

    with HTTPServer(("127.0.0.1", 0), TestHandler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", TestHandler.counts
        finally:
            server.shutdown()
            thread.join(timeout=5)
            assert not thread.is_alive()


async def _checkpoint(settings):
    async with open_demo_session(settings) as db:
        ledger_rows = (await db.scalars(select(DemoRefundLedger))).all()
        assert len(ledger_rows) == 2
        assert {row.payment_id for row in ledger_rows} == {
            demo_fixture_id("payment:DEMO-004:0"),
            demo_fixture_id("payment:DEMO-001:0"),
        }
        prior = (
            await db.scalars(
                select(DemoRefundRequest).where(
                    DemoRefundRequest.policy_version == "a3-synthetic-test"
                )
            )
        ).all()
        assert sorted(row.status for row in prior) == ["APPROVED", "EXECUTED"]
        assert await db.scalar(select(func.count()).select_from(DemoRefundRequest)) == 4
        for reference, state in (
            ("DEMO-001", "REFUNDED"),
            ("DEMO-003", "CAPTURED"),
            ("DEMO-004", "REFUNDED"),
        ):
            payment = await db.get(DemoPayment, demo_fixture_id(f"payment:{reference}:0"))
            assert payment is not None and payment.status == state
        return {row.id for row in ledger_rows}


async def _install_policy(sessions, storage, embeddings):
    chunking = ChunkingConfig()
    policy = Path(__file__).resolve().parents[4] / "docs/v0.14/fixtures" / POLICY_FILENAME
    async with sessions() as db:
        authorization = WorkspaceAuthorizationService(db)
        knowledge = await KnowledgeBaseService(db, authorization).create_knowledge_base(
            DEMO_WORKSPACE_ID,
            APPROVER,
            KnowledgeBaseCreate(name=f"Synthetic Refund Policy v1 {uuid4()}"),
        )
        await db.commit()
        document = await KnowledgeDocumentService(
            db, authorization, KnowledgeDocumentStorage(storage), KnowledgeDocumentParser()
        ).upload_document(
            DEMO_WORKSPACE_ID,
            knowledge.id,
            APPROVER,
            UploadFile(
                BytesIO(policy.read_bytes()),
                filename=POLICY_FILENAME,
                headers=Headers({"content-type": "text/markdown"}),
            ),
        )
        job = await KnowledgeIndexingService(
            db,
            authorization,
            _Dispatcher(),
            chunking_config=chunking,
            embedding_model=EMBEDDING_MODEL,
            embedding_dimensions=DIMENSIONS,
        ).request_index(DEMO_WORKSPACE_ID, knowledge.id, document.id, APPROVER)
    result = await KnowledgeIndexExecutor(
        sessions, embeddings, chunking_config=chunking, lease_duration=timedelta(minutes=2)
    ).execute(job.id)
    assert result.status == "succeeded"
    return knowledge.id, document.id


async def _only_request(db, run_id):
    return (
        await db.scalars(select(DemoRefundRequest).where(DemoRefundRequest.run_id == run_id))
    ).one()


def _request_identity(request):
    return request.id, request.payload_digest, request.expires_at


async def _verify_prepared(db, run, request):
    payment = await db.get(DemoPayment, PAYMENT)
    assert payment is not None and payment.status == "CAPTURED"
    assert payment.currency == "CNY"
    expected = RefundPayload(
        DEMO_WORKSPACE_ID,
        ACTOR,
        run.id,
        run.workflow_id,
        run.workflow_revision,
        definition_snapshot_digest(run.definition_snapshot),
        payment.customer_id,
        payment.order_id,
        payment.id,
        payment.captured_minor,
        "CNY",
        "refund-policy-v1",
        request.expires_at,
    )
    actual = RefundPayload(
        request.workspace_id,
        request.actor_user_id,
        request.run_id,
        request.workflow_id,
        request.workflow_revision,
        request.definition_digest,
        request.customer_id,
        request.order_id,
        request.payment_id,
        request.amount_minor,
        request.currency,
        request.policy_version,
        request.expires_at,
    )
    assert actual == expected and request.payload_digest == expected.digest()
    assert request.status == "PREPARED"


class _DecisionCheckpointFault(RuntimeError):
    """Interrupt the target workflow after the preparation transaction committed."""


def _known(value, choices):
    return value if value in choices else None


def _error_code(error):
    return _known(error.get("code"), _SAFE_CODES) if isinstance(error, dict) else None


def _exception_chain(error):
    # Keep type names and recognized codes only. Suppressed causes may explain a fixed node error.
    chain = []
    for _ in range(6):
        if error is None:
            break
        code = _known(getattr(error, "code", None), _SAFE_CODES)
        if type(error) is RuntimeError and error.args == (
            "Cannot send a request, as the client has been closed.",
        ):
            code = "PROVIDER_HTTP_CLIENT_CLOSED"
        chain.append(
            {
                "type": type(error).__name__,
                "code": code,
            }
        )
        error = error.__cause__ or error.__context__
    return chain


async def _persisted_fault_diagnostics(settings, run_id):
    async with open_demo_session(settings) as db:
        run = await db.get(WorkflowRun, run_id)
        checkpoint = await get_latest_workflow_checkpoint(db, run_id)
        steps = (
            await db.scalars(
                select(WorkflowRunStep)
                .where(WorkflowRunStep.run_id == run_id)
                .order_by(WorkflowRunStep.sequence)
            )
        ).all()
        failures = (
            await db.scalars(
                select(WorkflowTraceEvent).where(
                    WorkflowTraceEvent.run_id == run_id, WorkflowTraceEvent.kind == "tool_failed"
                )
            )
        ).all()
        run_error = run.error if run and isinstance(run.error, dict) else {}
        return {
            "run_status": _known(run.status, _STATUSES) if run else None,
            "failed_node": _known(run_error.get("node_id"), _NODES),
            "run_error_code": _error_code(run_error),
            "completed_nodes": [node for node in checkpoint.completed_node_ids if node in _NODES]
            if checkpoint
            else [],
            "pending_node": _known(checkpoint.pending_node_id, _NODES) if checkpoint else None,
            "steps": [
                {
                    "node": _known(step.node_id, _NODES),
                    "status": _known(step.status, _STATUSES),
                    "error_code": _error_code(step.error),
                    "tool_error_codes": [
                        _error_code(event.payload.get("error"))
                        for event in failures
                        if event.step_id == step.id
                    ],
                }
                for step in steps
            ],
        }


async def _recover_preparation(settings, job, execute, counts, ledger_ids, monkeypatch):
    original_prepare = refund_preparation.prepare_refund_request
    original_persist = FencedDurableWorkflowExecutionPersistence.persist_node_completion
    attempts = []
    results = []
    observations = []
    faults = []
    node_errors = []
    preparation_attempts = preparation_results = 0
    before_fault = counts.copy()
    original_node = workflow_composition._SafeExecutor.execute

    async def observe_node(self, node, context):
        try:
            return await original_node(self, node, context)
        except Exception as error:
            if context.run_id == job.run_id:
                node_errors.append(
                    {
                        "node": _known(node.id, _NODES),
                        "exceptions": _exception_chain(error),
                    }
                )
            raise

    async def count_preparation(*args):
        nonlocal preparation_attempts, preparation_results
        preparation_attempts += 1
        result = await original_prepare(*args)
        preparation_results += 1
        return result

    async def observe_preparation(environ, binding, lease, step_id, order_reference, payment_id):
        assert lease.run_id == job.run_id
        assert order_reference == "DEMO-003" and payment_id == PAYMENT
        attempts.append((lease, step_id))
        args = (environ, binding, lease, step_id, order_reference, payment_id)
        if len(attempts) == 1:
            ready = asyncio.Barrier(2)

            @asynccontextmanager
            async def observe_transaction(environment):
                # Rendezvous before the real verified session takes its PostgreSQL locks.
                await ready.wait()
                async with open_demo_session(environment) as db:
                    transaction_id = await db.scalar(select(func.txid_current()))
                    yield db
                    row = await _only_request(db, job.run_id)
                    observations.append((transaction_id, _request_identity(row)))

            with monkeypatch.context() as race:
                race.setattr(refund_preparation, "open_demo_session", observe_transaction)
                async with asyncio.TaskGroup() as tasks:
                    first = tasks.create_task(count_preparation(*args))
                    second = tasks.create_task(count_preparation(*args))
            result = first.result()
            assert result == second.result() and result["status"] == "PREPARED"
            assert len(observations) == 2 and observations[0][0] != observations[1][0]
            assert observations[0][1] == observations[1][1]
            assert str(observations[0][1][0]) == result["refund_request_id"]
        else:
            result = await count_preparation(*args)
        results.append(result)
        return result

    async def fail_once(self, run, *, completed_node_ids, pending_node_id):
        if (
            not faults
            and run.id == job.run_id
            and "decision" in completed_node_ids
            and pending_node_id == "approval"
        ):
            assert len(results) == 1 and results[0] == run.node_outputs["decision"]
            faults.append(run.id)
            raise _DecisionCheckpointFault
        await original_persist(
            self,
            run,
            completed_node_ids=completed_node_ids,
            pending_node_id=pending_node_id,
        )

    with monkeypatch.context() as probe:
        probe.setattr(workflow_composition, "prepare_refund_request", observe_preparation)
        with monkeypatch.context() as fault:
            fault.setattr(
                FencedDurableWorkflowExecutionPersistence, "persist_node_completion", fail_once
            )
            fault.setattr(workflow_composition._SafeExecutor, "execute", observe_node)
            returned = None
            execution_error = None
            observed_fault = False
            try:
                returned = await execute(job)
            except RuntimeError as error:
                observed_fault = str(error) == NODE_FAILURE and faults == [job.run_id]
                if not observed_fault:
                    execution_error = _exception_chain(error)
            if not observed_fault:
                diagnostics = {
                    "execution_result_status": (
                        _known(returned.status.value, _STATUSES) if returned is not None else None
                    ),
                    "execution_error": execution_error,
                    "provider_success_counts": {
                        key: counts[key] - before_fault[key] for key in _PROVIDER_COUNTERS
                    },
                    "decision_calls": len(attempts),
                    "preparation_attempts": preparation_attempts,
                    "preparation_results": preparation_results,
                    "fault_hits": len(faults),
                    "node_errors": node_errors,
                }
                try:
                    diagnostics.update(await _persisted_fault_diagnostics(settings, job.run_id))
                except Exception as error:
                    diagnostics["diagnostic_read_error"] = _exception_chain(error)
                pytest.fail(
                    f"Decision checkpoint fault was not observed: {json.dumps(diagnostics, sort_keys=True)}",
                    pytrace=False,
                )
        assert faults == [job.run_id]
        ((old_lease, old_step),) = attempts

        async with open_demo_session(settings) as db:
            run = await db.get(WorkflowRun, job.run_id)
            assert (
                run is not None and run.status == "running" and "decision" not in run.node_outputs
            )
            checkpoint = await get_latest_workflow_checkpoint(db, job.run_id)
            assert checkpoint is not None and checkpoint.pending_node_id == "decision"
            assert set(checkpoint.completed_node_ids) == {"start", "intent", "knowledge"}
            assert checkpoint.interrupt is None
            assert (
                await db.scalar(
                    select(ApprovalRequest.id).where(ApprovalRequest.run_id == job.run_id)
                )
                is None
            )
            request = await _only_request(db, job.run_id)
            await _verify_prepared(db, run, request)
            fingerprint = _request_identity(request)
            assert fingerprint == observations[0][1]
            assert set(await db.scalars(select(DemoRefundLedger.id))) == ledger_ids
            assert run.execution_claim_token == old_lease.claim_token
            assert run.execution_claim_generation == old_lease.generation
            now = await db.scalar(select(func.clock_timestamp()))
            assert run.execution_lease_expires_at == old_lease.expires_at > now
            run.execution_lease_expires_at = now - timedelta(seconds=1)

        before_retry = counts.copy()
        outcome = await execute(job)
        assert outcome.run_id == job.run_id and outcome.status.value == "paused"
        assert counts - before_retry == {"refund_decision": 1}

    assert len(attempts) == 2 and len(results) == 2 and results[0] == results[1]
    new_lease, new_step = attempts[1]
    assert new_lease.generation > old_lease.generation
    assert new_lease.claim_token != old_lease.claim_token and new_step != old_step
    async with open_demo_session(settings) as db:
        run = await db.get(WorkflowRun, job.run_id)
        assert run is not None and run.status == "paused"
        assert run.execution_claim_generation == new_lease.generation
        assert run.node_outputs["decision"] == results[0]
        recovered = await get_latest_workflow_checkpoint(db, job.run_id)
        assert recovered is not None and "decision" in recovered.completed_node_ids
        assert recovered.pending_node_id == "approval"
        assert recovered.node_outputs["decision"] == results[0]
        request = await _only_request(db, job.run_id)
        await _verify_prepared(db, run, request)
        assert _request_identity(request) == fingerprint
        assert set(await db.scalars(select(DemoRefundLedger.id))) == ledger_ids
    return outcome, fingerprint


async def _exercise(settings, base_url, counts, tmp_path, monkeypatch, *, binding_suite=False):
    if not binding_suite:
        ledger_ids = await _checkpoint(settings)

    def embeddings():
        return OpenAIEmbeddingProvider(
            api_key="synthetic-fixture-only",
            base_url=base_url,
            model=EMBEDDING_MODEL,
            dimensions=DIMENSIONS,
            batch_size=8,
            timeout_seconds=5,
            max_retries=0,
        )

    def retrieval(sessions):
        return KnowledgeRetrievalService(
            sessions,
            embeddings,
            embedding_model=EMBEDDING_MODEL,
            embedding_dimensions=DIMENSIONS,
            embedding_timeout_seconds=5,
            db_statement_timeout_ms=5000,
        )

    def model(name):
        return ChatOpenAI(
            model=name,
            base_url=base_url,
            api_key="synthetic-fixture-only",
            use_responses_api=False,
            timeout=5,
            max_retries=0,
            http_async_client=httpx.AsyncClient(),
        )

    sandbox = WorkflowEngine(DeterministicNodeExecutor())
    async with _demo_engine(settings) as (db_engine, _):
        sessions = async_sessionmaker(db_engine, expire_on_commit=False)
        base_id, document_id = await _install_policy(sessions, tmp_path, embeddings)
        definition = refund_workflow_definition(uuid4(), base_id)
        async with sessions() as db:
            workflow = await WorkflowService(db, WorkspaceAuthorizationService(db)).create_workflow(
                DEMO_WORKSPACE_ID,
                ACTOR,
                WorkflowCreate.model_validate(
                    {
                        "name": definition.name,
                        "definition": serialize_workflow_graph(definition),
                    }
                ),
            )
            await db.commit()

        async def execute(job):
            return await execute_demo_job(
                settings,
                job,
                workflow_id=workflow.id,
                knowledge_base_id=base_id,
                actor_id=ACTOR,
                revision=workflow.revision,
                retrieval_factory=retrieval,
                model_factory=model,
            )

        if binding_suite:
            await _exercise_business_decision(
                settings, sessions, workflow, base_id, retrieval, model, sandbox, monkeypatch
            )
            return

        for reference, prepared in (("DEMO-003", True), ("DEMO-004", False), ("DEMO-005", False)):
            dispatcher = _Dispatcher()
            async with sessions() as db:
                run = await WorkflowAsyncRunService(
                    db, WorkflowService(db, WorkspaceAuthorizationService(db)), dispatcher
                ).submit_workflow(
                    workflow.id,
                    ACTOR,
                    {"order_id": reference, "policy_query": "What is the synthetic refund policy?"},
                )
            (job,) = dispatcher.jobs
            before = counts["refund_tool_calls"]
            async with sessions() as db:
                started = await db.scalar(select(func.clock_timestamp()))
            if prepared:
                outcome, fingerprint = await _recover_preparation(
                    settings, job, execute, counts, ledger_ids, monkeypatch
                )
            else:
                outcome = await execute(job)
            if reference == "DEMO-005":
                assert outcome.status.value == "failed"
                async with sessions() as db:
                    await _verify_failure(db, run.id, settings["POSTGRES_PASSWORD"])
                continue

            assert outcome.status.value == "paused"
            async with sessions() as db:
                stored = await db.get(WorkflowRun, run.id)
                decision = stored.node_outputs["decision"]
                evidence = stored.node_outputs["knowledge"]["results"][0]
                assert evidence["document_id"] == str(document_id) and evidence["chunk_id"]
                assert decision["policy_version"] == "refund-policy-v1"
                requests = (
                    await db.scalars(
                        select(DemoRefundRequest).where(DemoRefundRequest.run_id == run.id)
                    )
                ).all()
                if prepared:
                    (request,) = requests
                    assert str(request.id) == decision["refund_request_id"]
                    await _verify_prepared(db, stored, request)
                    assert _request_identity(request) == fingerprint
                    finished = await db.scalar(select(func.clock_timestamp()))
                    assert started + REQUEST_TTL <= request.expires_at <= finished + REQUEST_TTL
                else:
                    assert not requests and decision["code"] == "POLICY_REJECTED"
                approval = await db.scalar(
                    select(ApprovalRequest).where(ApprovalRequest.run_id == run.id)
                )
                assert approval is not None and approval.status == "pending"
                resume = _Dispatcher()
                await WorkflowApprovalService(
                    db, WorkflowService(db, WorkspaceAuthorizationService(db)), sandbox
                ).approve_async(workflow.id, run.id, approval.id, APPROVER, resume)
            (resume_job,) = resume.jobs
            assert resume_job.run_id == run.id
            assert (await execute(resume_job)).status.value == "completed"
            async with sessions() as db:
                stored = await db.get(WorkflowRun, run.id)
                assert stored.node_outputs["refund"]["status"] == "DENIED"
                assert stored.node_outputs["final"]["refund"] == stored.node_outputs["refund"]
                if prepared:
                    request = await _only_request(db, run.id)
                    assert request.status == "PREPARED"
                    assert _request_identity(request) == fingerprint
            assert counts["refund_tool_calls"] - before == (2 if prepared else 1)
            async with open_demo_session(settings) as db:
                assert set(await db.scalars(select(DemoRefundLedger.id))) == ledger_ids
                assert (
                    await db.get(DemoPayment, demo_fixture_id("payment:DEMO-003:0"))
                ).status == "CAPTURED"

        async with open_demo_session(settings) as db:
            assert set(await db.scalars(select(DemoRefundLedger.id))) == ledger_ids
            assert await db.scalar(select(func.count()).select_from(DemoRefundRequest)) == 5
        assert counts["refund_decision"] == 3
        assert counts["refund_final"] == 2 and counts["embeddings"] >= 3


async def _verify_failure(db, run_id, db_password):
    run = await db.get(WorkflowRun, run_id)
    steps = (
        await db.scalars(
            select(WorkflowRunStep).where(
                WorkflowRunStep.run_id == run_id,
                WorkflowRunStep.status == "failed",
            )
        )
    ).all()
    (step,) = steps
    assert run.status == "failed" and run.error == {
        "code": "node_execution_failed",
        "message": NODE_FAILURE,
        "node_id": "intent",
    }
    assert step.node_id == "intent"
    assert step.error == {"code": "node_execution_failed", "message": NODE_FAILURE}
    events = (
        await db.scalars(
            select(WorkflowTraceEvent).where(
                WorkflowTraceEvent.run_id == run_id,
                WorkflowTraceEvent.step_id == step.id,
            )
        )
    ).all()
    assert any(
        event.kind == "tool_failed" and event.payload["error"]["code"] == "NOT_FOUND_OR_FORBIDDEN"
        for event in events
    )
    persisted = json.dumps([step.input, step.output, step.error, *[e.payload for e in events]])
    if any(
        forbidden in persisted
        for forbidden in (
            db_password,
            "DEMO-005",
            "Order and payments read.",
            "synthetic-fixture-only",
        )
    ):
        pytest.fail("Unexpected payload persisted in D11 observations", pytrace=False)


def test_dedicated_refund_workflow_postgres(tmp_path, monkeypatch):
    opt_in = os.getenv(OPT_IN)
    if opt_in is None or opt_in == "0":
        pytest.skip(f"Set {OPT_IN}=1 to run the disposable workflow acceptance")
    if opt_in != "1":
        pytest.fail(f"Invalid {OPT_IN} value")

    async def run(base_url, counts):
        async with asyncio.timeout(150):
            await _exercise(dict(os.environ), base_url, counts, tmp_path, monkeypatch)

    with _provider() as (base_url, counts):
        asyncio.run(run(base_url, counts))


async def _exercise_business_decision(
    settings, sessions, workflow, base_id, retrieval, model, sandbox, monkeypatch
):
    graph = refund_workflow_definition(workflow.id, base_id, revision=workflow.revision)
    binding = refund_preparation.DemoRunBinding(
        ACTOR,
        workflow.id,
        workflow.revision,
        definition_snapshot_digest(serialize_workflow_graph(graph)),
    )
    dispatcher = DemoWorkflowDispatcher(
        settings, workflow.id, base_id, ACTOR, workflow.revision, retrieval, model
    )
    service = DemoRefundApprovalService(settings, binding, dispatcher)
    async with open_demo_session(settings) as db:
        prior_requests = {row.id: row.status for row in await db.scalars(select(DemoRefundRequest))}
        ledger_ids = set(await db.scalars(select(DemoRefundLedger.id)))
        payments = {row.id: row.status for row in await db.scalars(select(DemoPayment))}
        assert len(prior_requests) == 5 and len(ledger_ids) == 2

    async def execute(initial):
        return await execute_demo_job(
            settings,
            initial,
            workflow_id=workflow.id,
            knowledge_base_id=base_id,
            actor_id=ACTOR,
            revision=workflow.revision,
            retrieval_factory=retrieval,
            model_factory=model,
            business_approval=True,
        )

    async def submit():
        initial = _Dispatcher()
        async with sessions() as db:
            await WorkflowAsyncRunService(
                db, WorkflowService(db, WorkspaceAuthorizationService(db)), initial
            ).submit_workflow(
                workflow.id,
                ACTOR,
                {"order_id": "DEMO-003", "policy_query": "What is the synthetic refund policy?"},
            )
        (job,) = initial.jobs
        return job

    async def pending_run():
        job = await submit()
        assert (await execute(job)).status.value == "paused"
        async with sessions() as db:
            approval = await db.scalar(
                select(ApprovalRequest).where(ApprovalRequest.run_id == job.run_id)
            )
        assert approval is not None
        review = await service.get_pending_review(
            run_id=job.run_id, approval_id=approval.id, approver_user_id=APPROVER
        )
        assert review is not None and review.payload_digest == review.payload.digest()
        return {
            "run_id": job.run_id,
            "approval_id": approval.id,
            "refund_request_id": review.refund_request_id,
            "expected_payload_digest": review.payload_digest,
            "approver_user_id": APPROVER,
        }, review

    async def inspect(arguments):
        async with open_demo_session(settings) as db:
            run = await db.get(WorkflowRun, arguments["run_id"])
            request = await db.get(DemoRefundRequest, arguments["refund_request_id"])
            binding_row = await db.get(DemoRefundAuthorization, arguments["refund_request_id"])
            approval = await db.get(ApprovalRequest, arguments["approval_id"])
            latest = await get_latest_workflow_checkpoint(db, run.id)
            assert {row.id: row.status for row in await db.scalars(select(DemoPayment))} == payments
            assert set(await db.scalars(select(DemoRefundLedger.id))) == ledger_ids
            assert (
                request.payload_digest
                == binding_row.payload_digest
                == arguments["expected_payload_digest"]
            )
            assert (
                approval.decided_by == binding_row.decided_by or binding_row.decision == "pending"
            )
            assert (
                approval.decided_at == binding_row.decided_at or binding_row.decision == "pending"
            )
            return (run.status, request.status, binding_row.decision, approval.status, latest)

    async def assert_pending(arguments, sequence):
        *states, latest = await inspect(arguments)
        assert states == ["paused", "PENDING_APPROVAL", "pending", "pending"]
        assert latest.sequence == sequence and latest.pending_node_id == "approval"
        assert await dispatcher.execute_next() is None

    async def assert_committed(arguments, review):
        *states, latest = await inspect(arguments)
        assert states == ["paused", "APPROVED", "approved", "approved"]
        assert latest.pending_node_id is None and latest.interrupt is None
        assert latest.node_outputs["approval"]["approval_id"] == str(arguments["approval_id"])
        assert "approval" in latest.completed_node_ids and "refund" not in latest.completed_node_ids
        async with open_demo_session(settings) as db:
            evidence = await RefundAuthorizationRepository(db).load_approved_binding(
                DEMO_WORKSPACE_ID,
                run_id=arguments["run_id"],
                refund_request_id=arguments["refund_request_id"],
            )
            assert evidence is not None and asdict(evidence.payload) == asdict(review.payload)

    def injected_failure(*args, **kwargs):
        raise RuntimeError("injected slice 2 failure")

    failed = await submit()
    with monkeypatch.context() as patch:
        patch.setattr(
            RefundAuthorizationRepository, "create_pending_binding", AsyncFailure(injected_failure)
        )
        with pytest.raises(RuntimeError, match=NODE_FAILURE):
            await execute(failed)
    async with open_demo_session(settings) as db:
        run = await db.get(WorkflowRun, failed.run_id)
        request = await _only_request(db, run.id)
        latest = await get_latest_workflow_checkpoint(db, run.id)
        assert run.status == "running" and run.execution_claim_token is not None
        assert latest.pending_node_id == "approval" and latest.interrupt is None
        assert (
            request.status == "PREPARED"
            and await db.get(DemoRefundAuthorization, request.id) is None
        )
        assert (
            await db.scalar(select(ApprovalRequest.id).where(ApprovalRequest.run_id == run.id))
            is None
        )

    arguments, review = await pending_run()
    *_, original = await inspect(arguments)
    with pytest.raises(AuthorizationError):
        await service.approve_refund(**(arguments | {"approver_user_id": ACTOR}))
    await assert_pending(arguments, original.sequence)
    for target, name in (
        (RefundAuthorizationRepository, "record_decision"),
        (checkpoint_repo, "create_workflow_checkpoint"),
    ):
        with monkeypatch.context() as patch:
            patch.setattr(target, name, AsyncFailure(injected_failure))
            with pytest.raises(RuntimeError, match="injected slice 2 failure"):
                await service.approve_refund(**arguments)
        await assert_pending(arguments, original.sequence)

    from app.demo_business import refund_approval_service

    with monkeypatch.context() as patch:

        @asynccontextmanager
        async def fail_before_commit(environ):
            async with open_demo_session(environ) as db:
                yield db
                stored = await db.get(DemoRefundRequest, arguments["refund_request_id"])
                assert stored.status == "APPROVED"
                injected_failure()

        patch.setattr(refund_approval_service, "open_demo_session", fail_before_commit)
        with pytest.raises(RuntimeError, match="injected slice 2 failure"):
            await service.approve_refund(**arguments)
    await assert_pending(arguments, original.sequence)

    entered, release = asyncio.Event(), asyncio.Event()
    record = RefundAuthorizationRepository.record_decision
    original_dispatch = dispatcher.dispatch

    async def hold(repo, *args, **kwargs):
        await record(repo, *args, **kwargs)
        entered.set()
        await release.wait()

    async def competing(decide):
        await entered.wait()
        release.set()
        return await decide(**arguments)

    async def dispatch(job):
        async with asyncio.timeout(5):
            await assert_committed(arguments, review)
        await original_dispatch(job)

    with monkeypatch.context() as patch:
        patch.setattr(RefundAuthorizationRepository, "record_decision", hold)
        patch.setattr(dispatcher, "dispatch", dispatch)
        first, duplicate, reject = await asyncio.gather(
            service.approve_refund(**arguments),
            competing(service.approve_refund),
            competing(service.reject_refund),
            return_exceptions=True,
        )
    assert first.dispatched
    assert isinstance(duplicate, WorkflowApprovalConflictError)
    assert isinstance(reject, WorkflowApprovalConflictError)
    completed = await dispatcher.execute_next()
    assert completed.run_id == arguments["run_id"] and completed.status.value == "completed"
    states = await inspect(arguments)
    assert states[0] == "completed" and states[-1].node_outputs["refund"]["status"] == "DENIED"
    assert await dispatcher.execute_next() is None

    arguments, review = await pending_run()
    *_, original = await inspect(arguments)
    async with open_demo_session(settings) as db:
        member = await db.scalar(
            select(WorkspaceMembership).where(
                WorkspaceMembership.workspace_id == DEMO_WORKSPACE_ID,
                WorkspaceMembership.user_id == APPROVER,
            )
        )
        assert member is not None and member.role == "admin"
    role_written, release_role = asyncio.Event(), asyncio.Event()

    async def revoke():
        async with open_demo_session(settings) as db:
            await db.execute(
                update(WorkspaceMembership)
                .where(
                    WorkspaceMembership.workspace_id == DEMO_WORKSPACE_ID,
                    WorkspaceMembership.user_id == APPROVER,
                )
                .values(role="member")
            )
            role_written.set()
            await release_role.wait()

    async def decide_revoked():
        await role_written.wait()
        release_role.set()
        with pytest.raises(AuthorizationError):
            await service.approve_refund(**arguments)

    try:
        await asyncio.gather(revoke(), decide_revoked())
        await assert_pending(arguments, original.sequence)
    finally:
        if role_written.is_set():
            async with open_demo_session(settings) as db:
                await db.execute(
                    update(WorkspaceMembership)
                    .where(
                        WorkspaceMembership.workspace_id == DEMO_WORKSPACE_ID,
                        WorkspaceMembership.user_id == APPROVER,
                        WorkspaceMembership.role == "member",
                    )
                    .values(role=member.role)
                )
    # Age both copies of the synthetic binding together using the real database clock.
    async with open_demo_session(settings) as db:
        now = await db.scalar(select(func.clock_timestamp()))
        expired_payload = replace(review.payload, expires_at=now - timedelta(seconds=1))
        request = await db.get(DemoRefundRequest, review.refund_request_id)
        snapshot = await db.get(DemoRefundAuthorization, review.refund_request_id)
        for row in (request, snapshot):
            row.expires_at = expired_payload.expires_at
            row.payload_digest = expired_payload.digest()
        snapshot.bound_at = expired_payload.expires_at - timedelta(seconds=1)
    arguments["expected_payload_digest"] = expired_payload.digest()
    with pytest.raises(RefundApprovalError, match=r"^EXPIRED$"):
        await service.approve_refund(**arguments)
    await assert_pending(arguments, original.sequence)
    rejected = await service.reject_refund(**arguments)
    *states, latest = await inspect(arguments)
    assert not rejected.dispatched and states == ["cancelled", "REJECTED", "rejected", "rejected"]
    assert rejected.decided_at > expired_payload.expires_at
    assert latest.id == original.id and await dispatcher.execute_next() is None

    arguments, review = await pending_run()
    with monkeypatch.context() as patch:
        patch.setattr(dispatcher, "dispatch", AsyncFailure(injected_failure))
        with pytest.raises(ExternalServiceError) as error:
            await service.approve_refund(**arguments)
        assert error.value.code == "WORKFLOW_DISPATCH_FAILED"
    await assert_committed(arguments, review)
    assert await dispatcher.execute_next() is None
    await dispatcher.dispatch(workflow_composition.WorkflowExecutionJob(arguments["run_id"]))
    recovered = await dispatcher.execute_next()
    assert recovered.run_id == arguments["run_id"] and recovered.status.value == "completed"
    assert (await inspect(arguments))[-1].node_outputs["refund"]["status"] == "DENIED"

    async def retain_lease(_service, _lease):
        return False

    with monkeypatch.context() as patch:
        patch.setattr(WorkflowExecutionClaimService, "release", retain_lease)
        arguments, review = await pending_run()
    assert (await service.approve_refund(**arguments)).dispatched
    unclaimed = await dispatcher.execute_next()
    assert unclaimed.run_id == arguments["run_id"] and unclaimed.status.value == "not_claimed"
    assert await dispatcher.execute_next() is None
    await assert_committed(arguments, review)
    async with open_demo_session(settings) as db:
        run = await db.get(WorkflowRun, arguments["run_id"])
        now = await db.scalar(select(func.clock_timestamp()))
        assert run.execution_claim_token is not None and run.execution_lease_expires_at > now
        generation = run.execution_claim_generation
        run.execution_lease_expires_at = now - timedelta(seconds=1)
    await dispatcher.dispatch(workflow_composition.WorkflowExecutionJob(arguments["run_id"]))
    recovered = await dispatcher.execute_next()
    assert recovered.run_id == arguments["run_id"] and recovered.status.value == "completed"
    assert (await inspect(arguments))[-1].node_outputs["refund"]["status"] == "DENIED"
    async with open_demo_session(settings) as db:
        run = await db.get(WorkflowRun, arguments["run_id"])
        assert run.execution_claim_generation > generation

    arguments, review = await pending_run()
    background_job = await submit()
    run_flushed = asyncio.Event()
    update_run = run_repo.update_workflow_run_state

    async def wait_for_approval_lock(db, *, db_run, run):
        updated = await update_run(db, db_run=db_run, run=run)
        if run.id == background_job.run_id and not run_flushed.is_set():
            run_flushed.set()
            # Confirm the independent approval transaction is queued behind this checkpoint write.
            waiting = text("""
                SELECT EXISTS (
                    SELECT 1 FROM pg_catalog.pg_locks
                    WHERE relation = 'public.approval_requests'::regclass
                      AND mode = 'ShareRowExclusiveLock' AND NOT granted
                      AND pg_catalog.pg_backend_pid() = ANY(pg_catalog.pg_blocking_pids(pid))
                )
            """)
            while not await db.scalar(waiting):
                await asyncio.sleep(0.02)
        return updated

    async def approve_during_checkpoint():
        await run_flushed.wait()
        return await service.approve_refund(**arguments)

    with monkeypatch.context() as patch:
        patch.setattr(run_repo, "update_workflow_run_state", wait_for_approval_lock)
        async with asyncio.timeout(10):
            async with asyncio.TaskGroup() as group:
                background = group.create_task(execute(background_job))
                approval = group.create_task(approve_during_checkpoint())
    assert background.result().status.value == "paused" and background.result().lease_released
    assert approval.result().dispatched
    await assert_committed(arguments, review)
    async with open_demo_session(settings) as db:
        checkpoint = await get_latest_workflow_checkpoint(db, background_job.run_id)
        assert checkpoint is not None and checkpoint.pending_node_id == "approval"
        assert checkpoint.interrupt is not None
        assert (await _only_request(db, background_job.run_id)).status == "PENDING_APPROVAL"
    resumed = await dispatcher.execute_next()
    assert resumed.run_id == arguments["run_id"] and resumed.status.value == "completed"
    assert (await inspect(arguments))[-1].node_outputs["refund"]["status"] == "DENIED"

    previous = arguments
    arguments, _ = await pending_run()
    with pytest.raises(NotFoundError):
        await service.approve_refund(**(arguments | {"approval_id": previous["approval_id"]}))
    generic_jobs = _Dispatcher()
    locked, resume_generic = asyncio.Event(), asyncio.Event()
    stage = WorkflowApprovalService.stage_approval

    async def hold_generic(svc, *args, **kwargs):
        locked.set()
        await resume_generic.wait()
        return await stage(svc, *args, **kwargs)

    async def decide_generic():
        async with sessions() as db:
            await WorkflowApprovalService(
                db, WorkflowService(db, WorkspaceAuthorizationService(db)), sandbox
            ).approve_async(
                workflow.id, arguments["run_id"], arguments["approval_id"], APPROVER, generic_jobs
            )

    async def decide_while_generic_holds_run():
        await locked.wait()
        try:
            with pytest.raises(
                WorkflowApprovalConflictError, match="locked by another transaction"
            ):
                async with asyncio.timeout(5):
                    await service.approve_refund(**arguments)
        finally:
            resume_generic.set()

    with monkeypatch.context() as patch:
        patch.setattr(WorkflowApprovalService, "stage_approval", hold_generic)
        async with asyncio.TaskGroup() as group:
            group.create_task(decide_generic())
            group.create_task(decide_while_generic_holds_run())
    with pytest.raises(WorkflowApprovalConflictError):
        await service.approve_refund(**arguments)
    *states, _ = await inspect(arguments)
    assert states == ["paused", "PENDING_APPROVAL", "pending", "approved"]
    (job,) = generic_jobs.jobs
    assert (await execute(job)).status.value == "completed"

    async with open_demo_session(settings) as db:
        assert {
            row.id: row.status
            for row in await db.scalars(
                select(DemoRefundRequest).where(DemoRefundRequest.id.in_(prior_requests))
            )
        } == prior_requests


class AsyncFailure:
    def __init__(self, raise_error):
        self.raise_error = raise_error

    async def __call__(self, *args, **kwargs):
        self.raise_error(*args, **kwargs)


def test_dedicated_refund_approval_binding_postgres(tmp_path, monkeypatch):
    opt_in = os.getenv(OPT_IN)
    if opt_in is None or opt_in == "0":
        pytest.skip(f"Set {OPT_IN}=1 to run the disposable workflow acceptance")
    if opt_in != "1":
        pytest.fail(f"Invalid {OPT_IN} value")

    async def run(base_url, counts):
        async with asyncio.timeout(150):
            await _exercise(
                dict(os.environ), base_url, counts, tmp_path, monkeypatch, binding_suite=True
            )

    with _provider() as (base_url, counts):
        asyncio.run(run(base_url, counts))
