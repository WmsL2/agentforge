"""Per-connection AI agent session (LangGraph)."""

import asyncio
import contextlib
import logging
from typing import Any, ClassVar
from uuid import UUID

from fastapi import WebSocket, WebSocketDisconnect
from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage
from langchain_core.messages.ai import add_usage

from app.agents.langgraph_assistant import AgentContext, get_agent
from app.core.config import settings
from app.db.models.user import User
from app.services.agent import (
    load_regeneration,
    persist_assistant_turn,
    persist_user_turn,
    send_event,
)

logger = logging.getLogger(__name__)


class AgentSession:
    """One WebSocket session with the LangGraph ReAct agent."""

    # Control frames this session implements, beyond `stop`. Anything else with
    # a `type` is ignored rather than treated as a prompt.
    _HANDLED_FRAME_TYPES: ClassVar[frozenset[str]] = frozenset({"message", "regenerate"})

    def __init__(
        self,
        websocket: WebSocket,
        user: User,
    ) -> None:
        self.websocket = websocket
        self.user = user
        self.conversation_history: list[dict[str, str]] = []
        self.context: AgentContext = {}
        self.context["user_id"] = str(user.id) if user else None
        self.context["user_name"] = user.email if user else None
        self.current_conversation_id: str | None = None
        self._last_usage_metadata: Any = None
        # TODO: reasoning is streamed to the UI (thinking_delta) but not collected for
        # persistence here — Message.thinking stays empty for this framework. The text is
        # already extracted below; accumulate it per turn and pass it to
        # persist_assistant_turn(thinking=...) like the PydanticAI session does.
        self._thinking_streamed: bool = False
        self._turn_task: asyncio.Task[None] | None = None
        self._turn_id: str | None = None

    async def handle_frame(self, data: dict[str, Any]) -> None:
        """Dispatch one incoming WebSocket frame.

        A ``stop`` cancels the running turn; any other frame starts a new turn as
        a cancellable background task. Clients serialize turns, so a frame that
        arrives while a turn is running is ignored.
        """
        if self._turn_task is not None and (
            not isinstance(data, dict) or data.get("type") != "stop"
        ):
            return
        if not isinstance(data, dict):
            await self._reject_frame(None)
            return
        msg_type = data.get("type")
        turn_id = data.get("turn_id")
        valid_turn_id = turn_id is None or (isinstance(turn_id, str) and 0 < len(turn_id) <= 64)
        if not valid_turn_id:
            await self._reject_frame(None)
            return

        if msg_type == "stop":
            await self._cancel_turn()
            return

        # A frame carrying a `type` this session does not implement is a control
        # frame, not a prompt — the shared frontend hook emits `resume` and
        # `ask_user_response` regardless of which framework is generated. Falling
        # through would start a turn with an empty message and answer the user
        # with "Empty message".
        if msg_type is not None and not isinstance(msg_type, str):
            await self._reject_frame(turn_id)
            return
        if msg_type is not None and msg_type not in self._HANDLED_FRAME_TYPES:
            logger.debug("Ignoring unsupported control frame")
            return

        message = data.get("message", "")
        files = data.get("file_ids", [])
        valid = (
            isinstance(message, str)
            and len(message) <= 32000
            and isinstance(files, list)
            and len(files) <= 10
            and data.get("model") in [None, *settings.AI_AVAILABLE_MODELS]
            and data.get("thinking_effort")
            in (None, "none", "minimal", "low", "medium", "high", "xhigh")
        )
        correlation = data.get("client_message_id")
        valid = valid and (
            correlation is None or (isinstance(correlation, str) and 0 < len(correlation) <= 64)
        )
        try:
            if msg_type == "regenerate":
                allowed = {
                    "type",
                    "conversation_id",
                    "user_message_id",
                    "model",
                    "thinking_effort",
                    "turn_id",
                }
                valid = valid and data.keys() <= allowed
                UUID(data["user_message_id"])
                UUID(data["conversation_id"])
            valid = valid and all(isinstance(value, str) and UUID(value) for value in files)
            if data.get("conversation_id") is not None:
                UUID(data["conversation_id"])
        except (ValueError, TypeError, AttributeError, KeyError):
            valid = False
        if not valid:
            await self._reject_frame(turn_id)
            return
        task = asyncio.create_task(self._run_turn(data))
        self._turn_task = task
        self._turn_id = turn_id
        task.add_done_callback(self._on_turn_done)

    async def _reject_frame(self, turn_id: str | None) -> None:
        await self._send_turn_error("Invalid message", turn_id)
        await self._send_complete(turn_id)

    async def _send_turn_error(self, message: str, turn_id: str | None) -> None:
        payload = {"message": message}
        if turn_id is not None:
            payload["turn_id"] = turn_id
        await send_event(self.websocket, "error", payload)

    async def _send_complete(self, turn_id: str | None, *, stopped: bool = False) -> None:
        data: dict[str, str | bool | None] = {
            "conversation_id": self.current_conversation_id,
            "turn_id": turn_id,
        }
        if stopped:
            data["stopped"] = True
        await send_event(self.websocket, "complete", data)

    def _on_turn_done(self, task: asyncio.Task[None]) -> None:
        """Surface transport failures and clear only this task's slot."""
        if self._turn_task is task:
            self._turn_task = None
            self._turn_id = None
        if not task.cancelled():
            exc = task.exception()
            if isinstance(exc, WebSocketDisconnect):
                logger.info("Client disconnected during agent turn")
            elif exc is not None:
                logger.error("Agent turn task crashed")

    async def _run_turn(self, data: dict[str, Any]) -> None:
        """Release admission after work finishes, before publishing completion."""
        await self.process_message(data)
        self._turn_task = None
        self._turn_id = None
        await self._send_complete(data.get("turn_id"))

    async def _cancel_turn(self, *, notify: bool = True) -> None:
        """Wait for cleanup before admitting another turn on this connection."""
        task = self._turn_task
        if task is None or task.done():
            return
        turn_id = self._turn_id
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        if self._turn_task is task:
            self._turn_task = None
            self._turn_id = None
        if notify:
            await self._send_complete(turn_id, stopped=True)

    async def shutdown(self) -> None:
        """Cancel any in-flight turn."""
        await self._cancel_turn(notify=False)

    async def process_message(self, data: dict[str, Any]) -> None:
        """Process one user turn: persist input, run the agent, stream events, persist output."""
        user_message = data.get("message", "")
        file_ids = data.get("file_ids", [])

        regeneration_id = data.get("user_message_id") if data.get("type") == "regenerate" else None
        try:
            if regeneration_id is not None:
                conversation_id = data["conversation_id"]
                user_message, history = await load_regeneration(
                    conversation_id, regeneration_id, self.user.id
                )
            else:
                if not user_message and not file_ids:
                    await self._send_turn_error("Empty message", data.get("turn_id"))
                    return
                conversation_id, created, message_id, history = await persist_user_turn(
                    self.user,
                    user_message,
                    file_ids,
                    requested_conversation_id=data.get("conversation_id"),
                    current_conversation_id=(
                        self.current_conversation_id if "conversation_id" not in data else None
                    ),
                )
                if created:
                    await send_event(
                        self.websocket,
                        "conversation_created",
                        {
                            "conversation_id": conversation_id,
                            "client_message_id": data.get("client_message_id"),
                        },
                    )
                acknowledgement = {"message_id": message_id, "conversation_id": conversation_id}
                if data.get("client_message_id") is not None:
                    acknowledgement["client_message_id"] = data["client_message_id"]
                await send_event(self.websocket, "user_message_saved", acknowledgement)
            self.current_conversation_id = conversation_id
            self.conversation_history = history
            await send_event(self.websocket, "user_prompt", {"content": user_message})
            assistant = get_agent(
                model_name=data.get("model"),
                thinking_effort=data.get("thinking_effort"),
            )
            collected_tool_calls: list[dict[str, Any]] = []
            final_output = await self._stream_agent_response(
                assistant, user_message, collected_tool_calls
            )

            assistant_msg_id = None
            if final_output:
                assistant_msg_id = await persist_assistant_turn(
                    conversation_id,
                    final_output,
                    getattr(assistant, "model_name", None),
                    collected_tool_calls,
                    actor_user_id=self.user.id,
                    regeneration_message_id=regeneration_id,
                )

            if assistant_msg_id:
                await send_event(
                    self.websocket,
                    "message_saved",
                    {
                        "message_id": assistant_msg_id,
                        "turn_id": data.get("turn_id"),
                        "conversation_id": self.current_conversation_id,
                    },
                )

        except WebSocketDisconnect:
            raise
        except Exception:
            logger.error("Agent request failed")
            await self._send_turn_error("Agent request failed", data.get("turn_id"))

    async def _stream_agent_response(
        self,
        assistant: Any,
        user_message: str,
        collected_tool_calls: list[dict[str, Any]],
    ) -> str:
        """Run the LangGraph agent stream and forward all events; return accumulated text."""
        final_output = ""
        seen_tool_call_ids: set[str] = set()
        pending: dict[str, dict[str, Any]] = {}
        # Sum usage_metadata across the turn's model calls. We add only the
        # usage dicts (via add_usage), never whole chunks — merging full
        # AIMessageChunks via `+` crashes on scalar additional_kwargs like the
        # OpenAI Responses API's float ``created_at``.
        self._last_usage_metadata = None
        # Per-turn flag: did we already stream reasoning from token chunks?
        # If not, _stream_update_event falls back to the final message's
        # reasoning so thinking is shown for providers that don't stream it.
        self._thinking_streamed = False

        await send_event(self.websocket, "model_request_start", {})

        async for stream_mode, data in assistant.stream(
            user_message, history=self.conversation_history, context=self.context
        ):
            if stream_mode == "messages":
                chunk, _metadata = data
                if isinstance(chunk, AIMessageChunk):
                    if chunk.usage_metadata:
                        self._last_usage_metadata = (
                            chunk.usage_metadata
                            if self._last_usage_metadata is None
                            else add_usage(self._last_usage_metadata, chunk.usage_metadata)
                        )
                    final_output += await self._stream_message_chunk(chunk)
            elif stream_mode == "updates":
                await self._stream_update_event(
                    data, seen_tool_call_ids, pending, collected_tool_calls
                )

        await send_event(self.websocket, "final_result", {"output": final_output})
        return final_output

    @staticmethod
    def _extract_reasoning(message: Any) -> str:
        """Pull reasoning/thinking text from a LangChain message or chunk.

        Covers three shapes:
          * Anthropic extended thinking — ``{"type":"thinking","thinking":"..."}``
          * OpenAI Responses API — ``{"type":"reasoning","summary":[{"type":"summary_text","text":"..."}]}``
          * Legacy providers — ``additional_kwargs.reasoning_content`` (string)
        """
        out = ""
        content = getattr(message, "content", None)
        if isinstance(content, list):
            for block in content:
                if not isinstance(block, dict):
                    continue
                btype = block.get("type")
                if btype == "thinking":
                    out += block.get("thinking", "") or ""
                elif btype == "reasoning":
                    for summary in block.get("summary", []) or []:
                        if isinstance(summary, dict) and summary.get("type") == "summary_text":
                            out += summary.get("text", "") or ""
        legacy = (getattr(message, "additional_kwargs", None) or {}).get("reasoning_content")
        if isinstance(legacy, str):
            out += legacy
        return out

    async def _stream_message_chunk(self, chunk: AIMessageChunk) -> str:
        """Emit text + reasoning deltas from a streaming chunk.

        Tool calls are intentionally NOT emitted here. Streamed
        ``tool_call_chunks`` carry only partial JSON-string argument
        fragments, not a usable args dict — emitting from here produced
        ``tool_call`` events with empty ``args`` (and, because they were
        deduped against the same id set, suppressed the complete event).
        The canonical tool call, with full args, is emitted from the
        ``updates`` stream in ``_stream_update_event``.
        """
        text_content = ""
        if chunk.content:
            if isinstance(chunk.content, str):
                text_content = chunk.content
            elif isinstance(chunk.content, list):
                for block in chunk.content:
                    if isinstance(block, str):
                        text_content += block
                    elif isinstance(block, dict) and block.get("type") == "text":
                        text_content += block.get("text", "")
            if text_content:
                await send_event(self.websocket, "text_delta", {"content": text_content})

        reasoning_content = self._extract_reasoning(chunk)
        if reasoning_content:
            self._thinking_streamed = True
            await send_event(self.websocket, "thinking_delta", {"content": reasoning_content})
        return text_content

    async def _stream_update_event(
        self,
        update_data: dict[str, Any],
        seen_tool_call_ids: set[str],
        pending: dict[str, dict[str, Any]],
        collected_tool_calls: list[dict[str, Any]],
    ) -> None:
        """Process LangGraph ``updates`` events — the source of truth for tools.

        Tool calls here carry the complete name + parsed ``args`` from
        ``AIMessage.tool_calls`` (unlike the partial streamed chunks). Also
        emits a reasoning fallback for providers that attach the chain of
        thought to the final message instead of streaming it.
        """
        for node_name, update in update_data.items():
            if node_name == "tools":
                for msg in update.get("messages", []):
                    if isinstance(msg, ToolMessage):
                        tc = pending.get(msg.tool_call_id)
                        if tc is not None:
                            tc["result"] = str(msg.content)
                        await send_event(
                            self.websocket,
                            "tool_result",
                            {"tool_call_id": msg.tool_call_id, "content": msg.content},
                        )
            elif node_name == "agent":
                for msg in update.get("messages", []):
                    if not isinstance(msg, AIMessage):
                        continue
                    if not self._thinking_streamed:
                        reasoning = self._extract_reasoning(msg)
                        if reasoning:
                            self._thinking_streamed = True
                            await send_event(
                                self.websocket,
                                "thinking_delta",
                                {"content": reasoning},
                            )
                    for tc_in in msg.tool_calls or []:
                        tc_id = tc_in.get("id", "")
                        if not tc_id:
                            continue
                        tc = {
                            "tool_call_id": tc_id,
                            "tool_name": tc_in.get("name", ""),
                            "args": tc_in.get("args", {}),
                        }
                        pending[tc_id] = tc
                        collected_tool_calls.append(tc)
                        if tc_id not in seen_tool_call_ids:
                            seen_tool_call_ids.add(tc_id)
                            await send_event(self.websocket, "tool_call", tc)
