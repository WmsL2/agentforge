"""Opt-in PostgreSQL proofs for attachment and regeneration ownership."""

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import delete, select, text

from app.core.exceptions import NotFoundError
from app.db.models.chat_file import ChatFile
from app.db.models.conversation import Conversation, Message
from app.db.models.user import User
from app.services.agent import load_regeneration, persist_assistant_turn, persist_user_turn
from app.services.conversation import ConversationService


async def seed(db, owner, other):
    db.add_all(
        [
            User(id=uid, email=f"{uid}@example.invalid", hashed_password=None)
            for uid in (owner, other)
        ]
    )
    await db.flush()
    owned = Conversation(user_id=owner)
    foreign = Conversation(user_id=other)
    db.add_all([owned, foreign])
    await db.flush()
    first = Message(conversation_id=owned.id, role="user", content="original")
    second = Message(conversation_id=owned.id, role="user", content="another message")
    foreign_message = Message(conversation_id=foreign.id, role="user", content="foreign")
    files = [
        ChatFile(
            user_id=uid,
            filename="synthetic.txt",
            mime_type="text/plain",
            size=1,
            storage_path=f"{uid}/synthetic.txt",
            file_type="text",
        )
        for uid in (owner, other)
    ]
    db.add_all([first, second, foreign_message, *files])
    await db.flush()
    return owned.id, first.id, second.id, foreign_message.id, files[0].id, files[1].id


@pytest.mark.anyio
async def test_attachment_single_message_policy(postgres_session):
    owner, other = uuid4(), uuid4()
    _, first, second, foreign_target, owned_file, foreign_file = await seed(
        postgres_session, owner, other
    )
    service = ConversationService(postgres_session)
    for target, files in [
        (first, [owned_file, foreign_file]),
        (first, [foreign_file]),
        (first, [uuid4()]),
        (foreign_target, [owned_file]),
    ]:
        with pytest.raises(NotFoundError, match="Attachment association unavailable"):
            await service.link_files_to_message(
                target, [str(file) for file in files], actor_user_id=owner
            )
        associations = await postgres_session.scalars(
            select(ChatFile.message_id).where(ChatFile.id.in_([owned_file, foreign_file]))
        )
        assert associations.all() == [None, None]

    for _ in range(2):
        await service.link_files_to_message(first, [str(owned_file)] * 2, actor_user_id=owner)
    with pytest.raises(NotFoundError, match="Attachment association unavailable"):
        await service.link_files_to_message(second, [str(owned_file)], actor_user_id=owner)
    assert (
        await postgres_session.scalar(select(ChatFile.message_id).where(ChatFile.id == owned_file))
        == first
    )


@pytest.fixture
async def committed_attachments(postgres_restart_session_factory):
    factory = postgres_restart_session_factory
    owner, other = uuid4(), uuid4()
    async with factory.begin() as db:
        ids = await seed(db, owner, other)
    try:
        yield factory, owner, other, ids
    finally:
        async with factory.begin() as db:
            await db.execute(delete(User).where(User.id.in_([owner, other])))


@pytest.mark.anyio
async def test_competing_associations(committed_attachments):
    factory, owner, _, (_, first, second, _, owned_file, _) = committed_attachments
    pid = asyncio.get_running_loop().create_future()

    async def compete():
        async with factory.begin() as db:
            pid.set_result(await db.scalar(text("SELECT pg_backend_pid()")))
            await ConversationService(db).link_files_to_message(
                second, [str(owned_file)], actor_user_id=owner
            )

    task = None
    try:
        async with asyncio.timeout(15):
            async with factory.begin() as db:
                owner_pid = await db.scalar(text("SELECT pg_backend_pid()"))
                await ConversationService(db).link_files_to_message(
                    first, [str(owned_file)], actor_user_id=owner
                )
                task = asyncio.create_task(compete())
                contender = await pid
                async with factory() as observer:
                    while True:
                        blockers = await observer.scalar(
                            text("SELECT pg_blocking_pids(:contender_pid)"),
                            {"contender_pid": contender},
                        )
                        if owner_pid in blockers:
                            break
                        if task.done():
                            task.result()
                            pytest.fail("Contender completed before owner committed")
                        await asyncio.sleep(0.01)
            with pytest.raises(NotFoundError):
                await task
    finally:
        if task and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    async with factory() as db:
        file = await db.get(ChatFile, owned_file)
        assert (file.user_id, file.message_id) == (owner, first)


@pytest.mark.anyio
async def test_regeneration_preserves_attachment_and_transcript(committed_attachments, monkeypatch):
    (
        factory,
        owner,
        other,
        (conversation, first, second, foreign_target, owned_file, foreign_file),
    ) = committed_attachments
    async with factory.begin() as db:
        await db.delete(await db.get(Message, second))
        await ConversationService(db).link_files_to_message(
            first, [str(owned_file)], actor_user_id=owner
        )
        answer = Message(conversation_id=conversation, role="assistant", content="old answer")
        db.add(answer)
        await db.flush()
        answer_id = answer.id

    @asynccontextmanager
    async def db_context():
        async with factory.begin() as db:
            yield db

    monkeypatch.setattr("app.services.agent.get_db_context", db_context)
    with pytest.raises(NotFoundError):
        await persist_user_turn(
            SimpleNamespace(id=owner),
            "must roll back",
            [str(foreign_file)],
            str(conversation),
            None,
        )
    for unavailable_id in (foreign_target, answer_id, uuid4()):
        with pytest.raises(NotFoundError):
            await load_regeneration(str(conversation), str(unavailable_id), owner)
    with pytest.raises(NotFoundError):
        await persist_user_turn(SimpleNamespace(id=other), "foreign", [], None, str(conversation))
    with pytest.raises(NotFoundError):
        await persist_assistant_turn(str(conversation), "foreign", None, [], actor_user_id=other)
    for output in ("new answer", "newest answer"):
        assert await load_regeneration(str(conversation), str(first), owner) == ("original", [])
        await persist_assistant_turn(
            str(conversation),
            output,
            None,
            [],
            actor_user_id=owner,
            regeneration_message_id=str(first),
        )

    async with factory() as db:
        file = await db.get(ChatFile, owned_file)
        assert (file.user_id, file.message_id) == (owner, first)
        contents = await db.execute(
            select(Message.role, Message.content)
            .where(Message.conversation_id == conversation)
            .order_by(Message.created_at, Message.id)
        )
        assert contents.all() == [
            ("user", "original"),
            ("assistant", "old answer"),
            ("assistant", "new answer"),
            ("assistant", "newest answer"),
        ]
    async with factory.begin() as db:
        foreign = await db.get(ChatFile, foreign_file)
        foreign.message_id = first
    with pytest.raises(NotFoundError):
        await load_regeneration(str(conversation), str(first), owner)

    async with factory.begin() as db:
        foreign = await db.get(ChatFile, foreign_file)
        foreign.message_id = None

    async with factory.begin() as db:
        row = await db.get(Conversation, conversation)
        row.user_id = None
    try:
        with pytest.raises(NotFoundError):
            await load_regeneration(str(conversation), str(first), owner)
        with pytest.raises(NotFoundError):
            await persist_user_turn(
                SimpleNamespace(id=owner), "ownerless", [], str(conversation), None
            )
    finally:
        async with factory.begin() as db:
            row = await db.get(Conversation, conversation)
            row.user_id = owner

    await persist_user_turn(SimpleNamespace(id=owner), "newer turn", [], str(conversation), None)
    with pytest.raises(NotFoundError):
        await load_regeneration(str(conversation), str(first), owner)
    with pytest.raises(NotFoundError):
        await persist_assistant_turn(
            str(conversation),
            "stale regenerate",
            None,
            [],
            actor_user_id=owner,
            regeneration_message_id=str(first),
        )
