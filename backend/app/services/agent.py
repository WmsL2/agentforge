"""Shared agent service utilities.

Houses framework-agnostic helpers used by every WebSocket agent route:
  - ``AgentConnectionManager`` + ``send_event`` — WebSocket fan-out
  - ``build_message_history`` — convert dicts to provider-native messages
  - ``persist_user_turn`` / ``persist_assistant_turn`` — DB persistence
  - ``resolve_kb_collections`` — Teams+RAG collection lookup
  - ``normalize_tool_args`` / ``truncate_title`` — small utilities

Framework-specific concerns (multimodal input, streaming events) stay in the route.
"""

import json
import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import WebSocket, WebSocketDisconnect
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.api.deps import get_conversation_service
from app.db.session import get_db_context
from app.schemas.conversation import (
    ConversationCreate,
    ConversationUpdate,
    MessageCreate,
    ToolCallComplete,
    ToolCallCreate,
)

logger = logging.getLogger(__name__)


async def send_event(websocket: WebSocket, event_type: str, data: Any) -> bool:
    """Send a JSON event to a WebSocket client.

    Returns True if sent successfully, False if the connection is already closed.
    """
    try:
        await websocket.send_json({"type": event_type, "data": data})
        return True
    except (WebSocketDisconnect, RuntimeError):
        return False


class AgentConnectionManager:
    """WebSocket connection manager for AI agent."""

    def __init__(self) -> None:
        self.active_connections: list[WebSocket] = []

    async def connect(self, websocket: WebSocket) -> None:
        """Accept and store a new WebSocket connection."""
        # Echo back the application subprotocol chosen during auth (if any)
        subprotocol = getattr(websocket.state, "accept_subprotocol", None)
        await websocket.accept(subprotocol=subprotocol)
        self.active_connections.append(websocket)
        logger.info(
            "Agent WebSocket connected. Total connections: %d", len(self.active_connections)
        )

    def disconnect(self, websocket: WebSocket) -> None:
        """Remove a WebSocket connection."""
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
        logger.info(
            "Agent WebSocket disconnected. Total connections: %d", len(self.active_connections)
        )

    async def send_event(self, websocket: WebSocket, event_type: str, data: Any) -> bool:
        """Forward to the module-level :func:`send_event`."""
        return await send_event(websocket, event_type, data)


def build_message_history(
    history: list[dict[str, str]],
) -> list[HumanMessage | AIMessage | SystemMessage]:
    """Convert conversation history to LangChain message format."""
    messages: list[HumanMessage | AIMessage | SystemMessage] = []

    for msg in history:
        if msg["role"] == "user":
            messages.append(HumanMessage(content=msg["content"]))
        elif msg["role"] == "assistant":
            messages.append(AIMessage(content=msg["content"]))
        elif msg["role"] == "system":
            messages.append(SystemMessage(content=msg["content"]))

    return messages


def truncate_title(text: str, limit: int = 50) -> str:
    """Return text truncated to ``limit`` characters."""
    return text[:limit] if len(text) > limit else text


async def persist_user_turn(
    user: Any,
    user_message: str,
    file_ids: list[str],
    requested_conversation_id: str | None,
    current_conversation_id: str | None,
) -> tuple[str, bool, str, list[dict[str, str]]]:
    """Return the persisted identity and bounded context after the commit."""
    selected_id = requested_conversation_id or current_conversation_id
    async with get_db_context() as db:
        service = get_conversation_service(db)
        if selected_id:
            conversation = await service.lock_owned_conversation(UUID(selected_id), user.id)
            if not conversation.title and user_message:
                await service.update_conversation(
                    conversation.id,
                    ConversationUpdate(title=truncate_title(user_message)),
                    user_id=user.id,
                )
        else:
            conversation = await service.create_conversation(
                ConversationCreate(user_id=user.id, title=truncate_title(user_message))
            )
        message = await service.add_message(
            conversation.id, MessageCreate(role="user", content=user_message), user_id=user.id
        )
        await service.link_files_to_message(message.id, file_ids, actor_user_id=user.id)
        history = await service.agent_history_prefix(message)
        return str(conversation.id), selected_id is None, str(message.id), history


async def load_regeneration(
    conversation_id: str, message_id: str, actor_user_id: UUID
) -> tuple[str, list[dict[str, str]]]:
    async with get_db_context() as db:
        service = get_conversation_service(db)
        target = await service.regeneration_target(
            UUID(conversation_id), UUID(message_id), actor_user_id
        )
        return target.content, await service.agent_history_prefix(target)


def normalize_tool_args(args: Any) -> dict[str, Any]:
    """Coerce a tool-call ``args`` payload to a dict (handles JSON strings + None)."""
    if isinstance(args, str):
        return json.loads(args) if args.strip() else {}
    if args is None:
        return {}
    return args


async def persist_assistant_turn(
    conversation_id: str,
    output: str,
    model_name: str | None,
    collected_tool_calls: list[dict[str, Any]],
    thinking: str | None = None,
    *,
    actor_user_id: UUID,
    regeneration_message_id: str | None = None,
) -> str:
    """Persist the assistant message and any tool calls. Returns the saved message id."""
    async with get_db_context() as db:
        service = get_conversation_service(db)
        target_id = UUID(conversation_id)
        if regeneration_message_id is None:
            await service.lock_owned_conversation(target_id, actor_user_id)
        else:
            await service.regeneration_target(
                target_id, UUID(regeneration_message_id), actor_user_id
            )
        message = await service.add_message(
            target_id,
            MessageCreate(
                role="assistant", content=output, thinking=thinking, model_name=model_name
            ),
            user_id=actor_user_id,
        )
        for call in collected_tool_calls:
            stored = await service.start_tool_call(
                message.id,
                ToolCallCreate(
                    tool_call_id=call["tool_call_id"],
                    tool_name=call["tool_name"],
                    args=normalize_tool_args(call.get("args")),
                    started_at=datetime.now(UTC),
                ),
            )
            if call.get("result"):
                await service.complete_tool_call(
                    stored.id,
                    ToolCallComplete(
                        result=call["result"], completed_at=datetime.now(UTC), success=True
                    ),
                )
        return str(message.id)
