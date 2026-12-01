"""Disposable database/worker checks and independent persisted evidence."""

import asyncio
import hashlib
import json
import os
import sys
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from run import DATABASE, TASKS, WORKER, get_json, require_identity


@contextmanager
def verified_group(folder, records, name):
    try:
        yield
    except BaseException:
        records[name] = "FAIL"
        raise
    else:
        records[name] = "PASS"
    finally:
        (folder / "persistence.json").write_text(json.dumps(records), encoding="utf-8")


async def database(action, folder):
    from app.core.config import settings
    from app.core.security import get_password_hash
    from app.db.models.knowledge import (
        KnowledgeDocument,
        KnowledgeDocumentChunk,
        KnowledgeIndexJob,
    )
    from app.db.models.user import User
    from app.db.models.workflow import WorkflowRun
    from app.db.models.workflow.approval.model import ApprovalRequest
    from app.db.models.workflow.checkpoint.model import WorkflowCheckpoint
    from app.db.models.workflow.definition.model import Workflow
    from app.db.models.workflow.observability.run_step import WorkflowRunStep
    from app.db.models.workflow.observability.trace_event import WorkflowTraceEvent
    from app.db.models.workspace import WorkspaceMembership
    from app.db.session import async_session_maker, close_db
    from redis.asyncio import Redis
    from sqlalchemy import func, select, text
    from sqlalchemy.engine import make_url

    url = make_url(settings.DATABASE_URL)
    assert (url.host, url.port, url.database) == ("127.0.0.1", 18704, DATABASE)
    try:
        async with async_session_maker.begin() as db:
            assert await db.scalar(text("SELECT current_database()")) == DATABASE
            if action == "preflight":
                count = await db.scalar(
                    text("SELECT count(*) FROM pg_tables WHERE schemaname = 'public'")
                )
                assert count == 0, "Disposable database must be empty"
                for index in (12, 13, 14):
                    async with Redis(
                        host="127.0.0.1", port=18705, db=index, socket_timeout=3
                    ) as redis:
                        assert await redis.dbsize() == 0, (
                            "Disposable Redis scope must be empty"
                        )
                return
            heads = (
                await db.scalars(text("SELECT version_num FROM alembic_version"))
            ).all()
            assert heads == ["0046_add_workflow_run_actor_identity"]
            if action == "seed":
                for role in ("owner", "admin", "member"):
                    db.add(
                        User(
                            email=f"atomic7-{role}@example.com",
                            hashed_password=get_password_hash("Atomic7Synthetic!72"),
                            onboarding_completed_at=datetime.now(UTC),
                        )
                    )
                return

            ids = json.loads((folder / "evidence.json").read_text(encoding="utf-8"))
            records = {}
            with verified_group(folder, records, "document_index"):
                doc = await db.get(KnowledgeDocument, UUID(ids["document"]))
                job = await db.get(KnowledgeIndexJob, UUID(ids["job"]))
                chunk = await db.get(KnowledgeDocumentChunk, UUID(ids["chunk"]))
                owner = await db.scalar(
                    select(User).where(User.email == "atomic7-owner@example.com")
                )
                assert doc and job and chunk and owner
                assert str(doc.workspace_id) == ids["workspace"]
                assert str(doc.knowledge_base_id) == ids["knowledge"]
                assert job.document_id == doc.id and job.status == "succeeded"
                assert chunk.document_id == doc.id
                assert (
                    chunk.index_generation_id
                    == job.index_generation_id
                    == doc.active_index_generation_id
                )
                assert str(doc.active_index_generation_id) == ids["generation"]
                assert (
                    doc.parsed_content
                    == "Grass carp growth is related to body length and body weight."
                )
                original = (folder / "media/knowledge" / doc.storage_path).resolve()
                assert (folder / "media/knowledge") in original.parents
                assert hashlib.sha256(original.read_bytes()).hexdigest() == doc.sha256
                assert (
                    chunk.content
                    == doc.parsed_content[chunk.start_offset : chunk.end_offset]
                )
            with verified_group(folder, records, "membership_revocation"):
                member = await db.scalar(
                    select(User).where(User.email == "atomic7-member@example.com")
                )
                assert member
                assert (
                    await db.scalar(
                        select(WorkspaceMembership).where(
                            WorkspaceMembership.workspace_id == doc.workspace_id,
                            WorkspaceMembership.user_id == member.id,
                        )
                    )
                    is None
                )

            for kind in ("explicit", "tool"):
                with verified_group(folder, records, kind + "_workflow"):
                    run = await db.get(WorkflowRun, UUID(ids[kind]))
                    assert (
                        run
                        and run.status == "completed"
                        and run.actor_user_id == owner.id
                    )
                    workflow = await db.get(Workflow, run.workflow_id)
                    assert workflow and workflow.workspace_id == doc.workspace_id
                    assert run.definition_snapshot == workflow.definition
                    assert (
                        run.workflow_revision == workflow.revision
                        and run.output is not None
                    )
                    steps = (
                        await db.scalars(
                            select(WorkflowRunStep).where(
                                WorkflowRunStep.run_id == run.id
                            )
                        )
                    ).all()
                    trace = (
                        await db.scalars(
                            select(WorkflowTraceEvent).where(
                                WorkflowTraceEvent.run_id == run.id
                            )
                        )
                    ).all()
                    checkpoints = (
                        await db.scalars(
                            select(WorkflowCheckpoint)
                            .where(WorkflowCheckpoint.run_id == run.id)
                            .order_by(WorkflowCheckpoint.sequence)
                        )
                    ).all()
                    assert {step.node_id for step in steps} == {
                        node["id"] for node in workflow.definition["nodes"]
                    }
                    assert trace and checkpoints
                    assert [point.sequence for point in checkpoints] == list(
                        range(1, len(checkpoints) + 1)
                    )
                    assert all(
                        point.workflow_revision == run.workflow_revision
                        for point in checkpoints
                    )
                    assert "end" in checkpoints[-1].completed_node_ids
                    assert (
                        await db.scalar(
                            select(func.count())
                            .select_from(WorkflowRun)
                            .where(WorkflowRun.workflow_id == workflow.id)
                        )
                        == 1
                    )
                    assert "Grounded grass carp answer." in json.dumps(
                        run.node_outputs["agent"]
                    )
                    if kind == "explicit":
                        assert run.node_outputs["knowledge"]["results"][0][
                            "chunk_id"
                        ] == str(chunk.id)
                        approval = await db.get(ApprovalRequest, UUID(ids["approval"]))
                        assert (
                            approval
                            and approval.run_id == run.id
                            and approval.status == "approved"
                        )
                        paused = [
                            point
                            for point in checkpoints
                            if point.pending_node_id == "approval"
                        ]
                        assert paused and "end" not in paused[0].completed_node_ids
                    else:
                        assert run.node_outputs["agent"]["sources"][0][
                            "chunk_id"
                        ] == str(chunk.id)
                        assert any(
                            event.kind == "tool_completed" and event.step_id
                            for event in trace
                        )
            with verified_group(folder, records, "provider_protocol"):
                counters = get_json("http://127.0.0.1:18703/atomic7/counts")
                categories = (
                    "embeddings",
                    "plain_answers",
                    "tool_calls",
                    "tool_answers",
                )
                assert isinstance(counters, dict) and counters.keys() <= set(categories)
                assert all(
                    type(value) is int and 0 <= value <= 256
                    for value in counters.values()
                )
                safe_counters = {key: counters.get(key, 0) for key in categories}
                (folder / "provider-counts.json").write_text(
                    json.dumps(safe_counters), encoding="utf-8"
                )
                assert counters.get("embeddings", 0) >= 3
                assert counters.get("plain_answers", 0) >= 1
                assert (
                    counters.get("tool_answers", 0)
                    == counters.get("tool_calls", 0)
                    >= 2
                )
    finally:
        await close_db()


def main():
    require_identity(os.environ)
    assert os.environ.get("AGENTFORGE_ENV_FILE") == "none"
    folder = Path(os.environ["ATOMIC7_DEMO_DIR"]).resolve(strict=True)
    assert folder.name.startswith("agentforge-atomic7-")
    action = sys.argv[1]
    if action == "worker":
        from app.worker.celery_app import celery_app

        deadline = time.monotonic() + 35
        while time.monotonic() < deadline:
            result = (
                celery_app.control.inspect(destination=[WORKER], timeout=2).registered()
                or {}
            )
            if TASKS <= set(result.get(WORKER, [])):
                return
            time.sleep(0.5)
        raise RuntimeError("Expected Worker registration unavailable")
    if action not in {"preflight", "seed", "verify"}:
        raise ValueError("Unknown evidence action")
    asyncio.run(database(action, folder))


if __name__ == "__main__":
    main()
