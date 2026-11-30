import json
import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.db.models.chat_file import ChatFile
from app.db.models.conversation import Conversation, Message, ToolCall
from app.repositories import (
    chat_file_repo,
    conversation_repo,
)
from app.schemas.admin_conversation import AdminConversationList, AdminConversationRead
from app.schemas.conversation import (
    ConversationCreate,
    ConversationUpdate,
    ConversationWithLatestMessage,
    MessageCreate,
    MessageRead,
    ToolCallComplete,
    ToolCallCreate,
)

logger = logging.getLogger(__name__)

# Maximum number of conversations to export in a single request to prevent DoS.
MAX_EXPORT_LIMIT = 1000


def _safe_parse_args(args: Any) -> dict:
    """Parse tool call args to a dict; returns {} on failure."""
    if isinstance(args, dict):
        return args
    if isinstance(args, str) and args.strip():
        try:
            return json.loads(args)
        except json.JSONDecodeError:
            return {}
    return {}


class ConversationService:
    def __init__(self, db: AsyncSession):
        self.db = db

    EXPORT_CHUNK_SIZE = 1000
    MESSAGE_EXPORT_LIMIT = 10000

    async def export_all(self) -> list[dict[str, Any]]:
        """Export all conversations with messages for admin download.

        Uses keyset pagination on (created_at, id) to avoid skipping or
        duplicating conversations when data changes during export.
        """
        export_data: list[dict[str, Any]] = []
        last_created_at: datetime | None = None
        last_id: UUID | None = None

        while True:
            items = await conversation_repo.export_chunk(
                self.db,
                last_created_at=last_created_at,
                last_id=last_id,
                limit=self.EXPORT_CHUNK_SIZE,
            )
            if not items:
                break

            conv_messages_map: dict[str, list[Message | MessageRead]] = {}

            for conv in items:
                messages, _ = await self.list_messages(
                    conv.id, skip=0, limit=self.MESSAGE_EXPORT_LIMIT, include_tool_calls=True
                )
                conv_messages_map[str(conv.id)] = messages

            for conv in items:
                messages = conv_messages_map.get(str(conv.id), [])
                export_data.append(
                    {
                        "id": str(conv.id),
                        "user_id": str(conv.user_id) if conv.user_id else None,
                        "title": conv.title,
                        "created_at": conv.created_at.isoformat() if conv.created_at else None,
                        "updated_at": conv.updated_at.isoformat() if conv.updated_at else None,
                        "is_archived": conv.is_archived,
                        "messages": [
                            {
                                "id": str(m.id),
                                "role": m.role,
                                "content": m.content,
                                "created_at": m.created_at.isoformat() if m.created_at else None,
                                "model_name": m.model_name,
                                "tokens_used": m.tokens_used,
                                "tool_calls": [
                                    {
                                        "tool_name": tc.tool_name,
                                        "args": _safe_parse_args(tc.args),
                                        "result": tc.result,
                                        "status": tc.status,
                                    }
                                    for tc in (m.tool_calls or [])
                                ]
                                if hasattr(m, "tool_calls") and m.tool_calls
                                else [],
                            }
                            for m in messages
                        ],
                    }
                )

            last_created_at = items[-1].created_at
            last_id = items[-1].id

            if len(items) < self.EXPORT_CHUNK_SIZE:
                break

        return export_data

    async def get_conversation(
        self,
        conversation_id: UUID,
        *,
        include_messages: bool = False,
        user_id: UUID | None = None,
    ) -> Conversation:
        conversation = await conversation_repo.get_conversation_by_id(
            self.db, conversation_id, include_messages=include_messages
        )
        if not conversation:
            raise NotFoundError(
                message="Conversation not found",
                details={"conversation_id": str(conversation_id)},
            )
        if (
            user_id is not None
            and hasattr(conversation, "user_id")
            and conversation.user_id is not None
            and str(conversation.user_id) != str(user_id)
        ):
            raise NotFoundError(
                message="Conversation not found",
                details={"conversation_id": str(conversation_id)},
            )
        return conversation

    async def list_conversations(
        self,
        user_id: UUID | None = None,
        *,
        skip: int = 0,
        limit: int = 50,
        include_archived: bool = False,
    ) -> tuple[list[Conversation], int]:
        items = await conversation_repo.get_conversations_by_user(
            self.db,
            user_id=user_id,
            skip=skip,
            limit=limit,
            include_archived=include_archived,
        )
        total = await conversation_repo.count_conversations(
            self.db,
            user_id=user_id,
            include_archived=include_archived,
        )
        return items, total

    async def list_conversations_admin(
        self,
        *,
        skip: int = 0,
        limit: int = 50,
        include_archived: bool = False,
        search: str | None = None,
    ) -> tuple[list[ConversationWithLatestMessage], int]:
        rows, total = await conversation_repo.get_all_conversations_with_count(
            self.db,
            skip=skip,
            limit=limit,
            include_archived=include_archived,
            search=search,
        )

        items = [
            ConversationWithLatestMessage(
                id=conv.id,
                user_id=conv.user_id,
                title=conv.title,
                is_archived=conv.is_archived,
                created_at=conv.created_at,
                updated_at=conv.updated_at,
                message_count=msg_count,
            )
            for conv, msg_count in rows
        ]
        return items, total

    async def admin_list_with_users(
        self,
        *,
        skip: int = 0,
        limit: int = 50,
        search: str | None = None,
        user_id: UUID | None = None,
        include_archived: bool = False,
        archived_only: bool = False,
        sort_by: str = "updated_at",
        sort_dir: str = "desc",
    ) -> AdminConversationList:
        rows, total = await conversation_repo.admin_list_with_users(
            self.db,
            skip=skip,
            limit=limit,
            search=search,
            user_id=user_id,
            include_archived=include_archived,
            archived_only=archived_only,
            sort_by=sort_by,
            sort_dir=sort_dir,
        )
        items = [
            AdminConversationRead(
                id=conv.id,
                user_id=conv.user_id,
                title=conv.title,
                is_archived=conv.is_archived,
                message_count=msg_count,
                user_email=email,
                created_at=conv.created_at,
                updated_at=conv.updated_at,
            )
            for conv, msg_count, email in rows
        ]
        return AdminConversationList(items=items, total=total)

    async def create_conversation(
        self,
        data: ConversationCreate,
    ) -> Conversation:
        """Create a new conversation."""
        return await conversation_repo.create_conversation(
            self.db,
            user_id=data.user_id,
            title=data.title,
        )

    async def update_conversation(
        self,
        conversation_id: UUID,
        data: ConversationUpdate,
        user_id: UUID | None = None,
    ) -> Conversation:
        conversation = await self.get_conversation(
            conversation_id,
            user_id=user_id,
        )
        update_data = data.model_dump(exclude_unset=True)
        if (
            "active_knowledge_base_ids" in update_data
            and update_data["active_knowledge_base_ids"] is not None
        ):
            update_data["active_knowledge_base_ids"] = [
                str(kb_id) for kb_id in update_data["active_knowledge_base_ids"]
            ]
        return await conversation_repo.update_conversation(
            self.db, db_conversation=conversation, update_data=update_data
        )

    async def archive_conversation(
        self,
        conversation_id: UUID,
        user_id: UUID | None = None,
    ) -> Conversation:
        conversation = await self.get_conversation(
            conversation_id,
            user_id=user_id,
        )
        return await conversation_repo.archive_conversation(self.db, db_conversation=conversation)

    async def delete_conversation(
        self,
        conversation_id: UUID,
        user_id: UUID | None = None,
    ) -> bool:
        conversation = await self.get_conversation(
            conversation_id,
            user_id=user_id,
        )
        await conversation_repo.delete_conversation(self.db, db_conversation=conversation)
        return True

    async def get_conversation_with_messages(
        self,
        conversation_id: UUID,
    ) -> Conversation:
        return await self.get_conversation(conversation_id, include_messages=True)

    async def get_message(self, message_id: UUID) -> Message:
        message = await conversation_repo.get_message_by_id(self.db, message_id)
        if not message:
            raise NotFoundError(
                message="Message not found",
                details={"message_id": str(message_id)},
            )
        return message

    async def list_messages(
        self,
        conversation_id: UUID,
        *,
        skip: int = 0,
        limit: int = 100,
        include_tool_calls: bool = False,
        user_id: UUID | None = None,
    ) -> tuple[list[Message | MessageRead], int]:
        await self.get_conversation(conversation_id, user_id=user_id)
        items = await conversation_repo.get_messages_by_conversation(
            self.db,
            conversation_id,
            skip=skip,
            limit=limit,
            include_tool_calls=include_tool_calls,
        )
        total = await conversation_repo.count_messages(self.db, conversation_id)
        return list(items), total

    async def add_message(
        self,
        conversation_id: UUID,
        data: MessageCreate,
        user_id: UUID | None = None,
    ) -> Message:
        await self.get_conversation(conversation_id, user_id=user_id)
        return await conversation_repo.create_message(
            self.db,
            conversation_id=conversation_id,
            role=data.role,
            content=data.content,
            thinking=data.thinking,
            model_name=data.model_name,
            tokens_used=data.tokens_used,
        )

    async def delete_message(self, message_id: UUID) -> bool:
        deleted = await conversation_repo.delete_message(self.db, message_id)
        if not deleted:
            raise NotFoundError(
                message="Message not found",
                details={"message_id": str(message_id)},
            )
        return True

    async def get_tool_call(self, tool_call_id: UUID) -> ToolCall:
        tool_call = await conversation_repo.get_tool_call_by_id(self.db, tool_call_id)
        if not tool_call:
            raise NotFoundError(
                message="Tool call not found",
                details={"tool_call_id": str(tool_call_id)},
            )
        return tool_call

    async def list_tool_calls(self, message_id: UUID) -> list[ToolCall]:
        await self.get_message(message_id)
        return await conversation_repo.get_tool_calls_by_message(self.db, message_id)

    async def start_tool_call(
        self,
        message_id: UUID,
        data: ToolCallCreate,
    ) -> ToolCall:
        await self.get_message(message_id)
        return await conversation_repo.create_tool_call(
            self.db,
            message_id=message_id,
            tool_call_id=data.tool_call_id,
            tool_name=data.tool_name,
            args=data.args,
            started_at=data.started_at or datetime.now(UTC),
        )

    async def complete_tool_call(
        self,
        tool_call_id: UUID,
        data: ToolCallComplete,
    ) -> ToolCall:
        tool_call = await self.get_tool_call(tool_call_id)
        return await conversation_repo.complete_tool_call(
            self.db,
            db_tool_call=tool_call,
            result=data.result,
            completed_at=data.completed_at or datetime.now(UTC),
            success=data.success,
        )

    async def lock_owned_conversation(
        self, conversation_id: UUID, actor_user_id: UUID
    ) -> Conversation:
        conversation = await self.db.scalar(
            select(Conversation)
            .where(Conversation.id == conversation_id, Conversation.user_id == actor_user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if conversation is None:
            raise NotFoundError(message="Conversation unavailable")
        return conversation

    async def link_files_to_message(
        self, message_id: UUID, file_ids: list[str], *, actor_user_id: UUID
    ) -> None:
        try:
            ids = {UUID(value) for value in file_ids}
        except (ValueError, TypeError, AttributeError):
            raise NotFoundError(message="Attachment association unavailable") from None
        if ids:
            await chat_file_repo.link_to_message(
                self.db, message_id=message_id, file_ids=ids, actor_user_id=actor_user_id
            )

    async def regeneration_target(
        self, conversation_id: UUID, message_id: UUID, actor_user_id: UUID
    ) -> Message:
        await self.lock_owned_conversation(conversation_id, actor_user_id)
        target = await self.db.scalar(
            select(Message)
            .where(Message.conversation_id == conversation_id, Message.role == "user")
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(1)
        )
        if target is None or target.id != message_id or len(target.content) > 32000:
            raise NotFoundError(message="Message unavailable")
        answered = await self.db.scalar(
            select(Message.id)
            .where(
                Message.conversation_id == conversation_id,
                Message.role == "assistant",
                tuple_(Message.created_at, Message.id) > (target.created_at, target.id),
            )
            .limit(1)
        )
        files = await self.db.execute(
            select(ChatFile.user_id).where(ChatFile.message_id == target.id).limit(11)
        )
        owners = files.scalars().all()
        if answered is None or len(owners) > 10 or any(owner != actor_user_id for owner in owners):
            raise NotFoundError(message="Message unavailable")
        return target

    async def agent_history_prefix(self, message: Message) -> list[dict[str, str]]:
        rows = await self.db.execute(
            select(Message.role, Message.content)
            .where(
                Message.conversation_id == message.conversation_id,
                Message.role.in_(("user", "assistant")),
                tuple_(Message.created_at, Message.id) < (message.created_at, message.id),
            )
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(32)
        )
        history: list[dict[str, str]] = []
        remaining = 32000
        for role, content in rows:
            if history and role == "assistant" and history[-1]["role"] == "assistant":
                continue
            if len(content) > remaining:
                break
            history.append({"role": role, "content": content})
            remaining -= len(content)
        return history[::-1]

    async def list_attached_files(self, file_ids: list[str]) -> list[Any]:
        return await chat_file_repo.get_many(self.db, [UUID(fid) for fid in file_ids])
