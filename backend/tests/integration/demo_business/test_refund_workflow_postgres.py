"""Opt-in Atomic 4 acceptance against the completed Atomic 3 CI database."""

import asyncio
import json
import os
from collections import Counter
from contextlib import asynccontextmanager, contextmanager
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
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker
from starlette.datastructures import Headers

from app.db.models import WorkflowRun
from app.db.models.workflow.approval.model import ApprovalRequest
from app.db.models.workflow.observability.run_step import WorkflowRunStep
from app.db.models.workflow.observability.trace_event import WorkflowTraceEvent
from app.demo_business import refund_preparation, workflow_composition
from app.demo_business.domain import DEMO_WORKSPACE_ID, demo_fixture_id
from app.demo_business.environment import _demo_engine, open_demo_session
from app.demo_business.models import DemoPayment, DemoRefundLedger, DemoRefundRequest
from app.demo_business.query_service import BusinessErrorCode
from app.demo_business.refund_authorization import RefundPayload, definition_snapshot_digest
from app.demo_business.refund_policy import REQUEST_TTL
from app.demo_business.workflow_composition import (
    NODE_FAILURE,
    POLICY_FILENAME,
    execute_demo_job,
    refund_workflow_definition,
)
from app.repositories.workflow.checkpoint.repository import get_latest_workflow_checkpoint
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
from app.services.workflow.application.approval.service import WorkflowApprovalService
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
            DEMO_WORKSPACE_ID, APPROVER, KnowledgeBaseCreate(name="Synthetic Refund Policy v1")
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


async def _exercise(settings, base_url, counts, tmp_path, monkeypatch):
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
