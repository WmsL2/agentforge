"""Opt-in real PostgreSQL refresh rotation and committed-state proofs."""

import asyncio
from uuid import uuid4

import pytest
from sqlalchemy import delete, select, text

from app.core.exceptions import AuthenticationError
from app.core.security import create_refresh_token
from app.db.models.session import Session
from app.db.models.user import User
from app.services.session import SessionService


@pytest.fixture
async def refresh_state(postgres_restart_session_factory):
    factory = postgres_restart_session_factory
    user_id = uuid4()
    token = create_refresh_token(user_id)
    async with factory.begin() as db:
        db.add(User(id=user_id, email=f"a6-{user_id}@example.invalid", hashed_password=None))
        await db.flush()
        row = await SessionService(db).create_session(user_id, token)
        old_id = row.id
    try:
        yield factory, user_id, token, old_id
    finally:
        async with factory.begin() as db:
            await db.execute(delete(User).where(User.id == user_id))


async def _rows(factory, user_id):
    async with factory() as db:
        return list((await db.scalars(select(Session).where(Session.user_id == user_id))).all())


@pytest.mark.anyio
async def test_normal_rotation(refresh_state):
    factory, user_id, token, old_id = refresh_state
    async with factory.begin() as db:
        _, successor = await SessionService(db).rotate_refresh_token(token)
    assert successor != token
    rows = await _rows(factory, user_id)
    assert len(rows) == 2
    assert not next(row for row in rows if row.id == old_id).is_active
    assert sum(row.is_active for row in rows) == 1


@pytest.mark.anyio
async def test_old_token_reuse(refresh_state):
    factory, _, token, _ = refresh_state
    async with factory.begin() as db:
        await SessionService(db).rotate_refresh_token(token)
    with pytest.raises(AuthenticationError):
        async with factory.begin() as db:
            await SessionService(db).rotate_refresh_token(token)


@pytest.mark.anyio
async def test_concurrent_refresh_single_successor(refresh_state):
    factory, user_id, token, old_id = refresh_state
    contender_pid = asyncio.Future()
    start_contender = asyncio.Event()

    async def contender():
        async with factory.begin() as db:
            pid = await db.scalar(text("SELECT pg_backend_pid()"))
            contender_pid.set_result(pid)
            await start_contender.wait()
            try:
                await SessionService(db).rotate_refresh_token(token)
            except AuthenticationError:
                return "rejected"
            return "success"

    task = None
    try:
        async with asyncio.timeout(15):
            async with factory.begin() as owner:
                owner_pid = await owner.scalar(text("SELECT pg_backend_pid()"))
                await SessionService(owner).rotate_refresh_token(token)
                task = asyncio.create_task(contender())
                pid = await contender_pid
                start_contender.set()
                # Observe a real PostgreSQL lock wait before releasing the owner.
                async with factory() as observer:
                    while True:
                        blockers = await observer.scalar(
                            text("SELECT pg_blocking_pids(:contender_pid)"), {"contender_pid": pid}
                        )
                        if owner_pid in blockers:
                            break
                        if task.done():
                            task.result()
                            pytest.fail("Contender completed before owner committed")
                        await asyncio.sleep(0.01)
            assert await task == "rejected"
    finally:
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    rows = await _rows(factory, user_id)
    assert len(rows) == 2
    assert not next(row for row in rows if row.id == old_id).is_active
    successors = [row for row in rows if row.is_active]
    assert len(successors) == 1
    assert successors[0].user_id == user_id


@pytest.mark.anyio
async def test_replacement_failure_rolls_back(refresh_state, monkeypatch):
    factory, user_id, token, old_id = refresh_state

    async def fail(service, *args, **kwargs):
        await service.db.flush()
        raise RuntimeError("synthetic replacement failure")

    with monkeypatch.context() as patch:
        patch.setattr(SessionService, "create_session", fail)
        with pytest.raises(RuntimeError, match="synthetic replacement failure"):
            async with factory.begin() as db:
                await SessionService(db).rotate_refresh_token(token)
    rows = await _rows(factory, user_id)
    assert [(row.id, row.is_active) for row in rows] == [(old_id, True)]


@pytest.mark.anyio
async def test_duplicate_legacy_hash_rejected(refresh_state):
    factory, user_id, token, _ = refresh_state
    async with factory.begin() as db:
        await SessionService(db).create_session(user_id, token)
    with pytest.raises(AuthenticationError):
        async with factory.begin() as db:
            await SessionService(db).rotate_refresh_token(token)
    assert all(row.is_active for row in await _rows(factory, user_id))


@pytest.mark.anyio
async def test_wrong_subject_rejected(refresh_state):
    factory, user_id, _, old_id = refresh_state
    token = create_refresh_token(uuid4())
    from app.services.session import _hash_token

    async with factory.begin() as db:
        row = await db.get(Session, old_id)
        row.refresh_token_hash = _hash_token(token)
    with pytest.raises(AuthenticationError):
        async with factory.begin() as db:
            await SessionService(db).rotate_refresh_token(token)
    rows = await _rows(factory, user_id)
    assert [(row.id, row.is_active) for row in rows] == [(old_id, True)]
