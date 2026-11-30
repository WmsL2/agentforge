"""Chat file repository."""

from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy import update as sql_update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.db.models.chat_file import ChatFile
from app.db.models.conversation import Conversation, Message


async def sum_size_for_user(db: AsyncSession, user_id: UUID) -> int:
    """Return total bytes of chat files uploaded by a user."""
    result = await db.execute(
        select(func.coalesce(func.sum(ChatFile.size), 0)).where(ChatFile.user_id == user_id)
    )
    return int(result.scalar_one())


async def get_by_id(db: AsyncSession, file_id: UUID) -> ChatFile | None:
    """Get a chat file by ID."""
    return await db.get(ChatFile, file_id)


async def get_many(db: AsyncSession, file_ids: Iterable[UUID]) -> list[ChatFile]:
    """Batch-load multiple chat files by IDs."""
    ids = list(file_ids)
    if not ids:
        return []
    result = await db.execute(select(ChatFile).where(ChatFile.id.in_(ids)))
    return list(result.scalars().all())


async def link_to_message(
    db: AsyncSession, *, message_id: UUID, actor_user_id: UUID, file_ids: Iterable[UUID]
) -> None:
    """Associate the complete owned batch with a single owned target."""
    target = await db.scalar(
        select(Message.id)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(Message.id == message_id, Conversation.user_id == actor_user_id)
        .with_for_update(of=(Conversation, Message))
    )
    if target is None:
        raise NotFoundError(message="Attachment association unavailable")

    ids = set(file_ids)
    rows = await db.execute(
        select(ChatFile.id, ChatFile.message_id)
        .where(ChatFile.id.in_(ids), ChatFile.user_id == actor_user_id)
        .order_by(ChatFile.id)
        .with_for_update()
    )
    found = rows.all()
    if len(found) != len(ids) or any(row.message_id not in (None, target) for row in found):
        raise NotFoundError(message="Attachment association unavailable")
    updated = await db.scalars(
        sql_update(ChatFile)
        .where(
            ChatFile.id.in_(ids),
            ChatFile.user_id == actor_user_id,
            or_(ChatFile.message_id.is_(None), ChatFile.message_id == target),
        )
        .values(message_id=target)
        .returning(ChatFile.id)
    )
    if set(updated.all()) != ids:
        raise NotFoundError(message="Attachment association unavailable")


async def create(
    db: AsyncSession,
    *,
    user_id: UUID,
    filename: str,
    mime_type: str,
    size: int,
    storage_path: str,
    file_type: str,
    parsed_content: str | None = None,
) -> ChatFile:
    """Create a new chat file record."""
    chat_file = ChatFile(
        user_id=user_id,
        filename=filename,
        mime_type=mime_type,
        size=size,
        storage_path=storage_path,
        file_type=file_type,
        parsed_content=parsed_content,
    )
    db.add(chat_file)
    await db.flush()
    return chat_file
