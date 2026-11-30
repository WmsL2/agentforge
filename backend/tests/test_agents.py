"""Agent session regression tests."""

import pytest


@pytest.mark.anyio
@pytest.mark.parametrize("correlation", [None, "client-id"])
async def test_user_ack_follows_committed_persistence(monkeypatch, correlation):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock
    from uuid import uuid4

    from app.services.agent_session import AgentSession

    websocket = AsyncMock()
    session = AgentSession(websocket, SimpleNamespace(id=uuid4(), email="fake@example.invalid"))
    conversation, message = str(uuid4()), str(uuid4())

    async def persist(*args, **kwargs):
        websocket.send_json.assert_not_awaited()
        return conversation, True, message, []

    monkeypatch.setattr("app.services.agent_session.persist_user_turn", persist)
    monkeypatch.setattr(
        "app.services.agent_session.get_agent", Mock(return_value=SimpleNamespace())
    )
    monkeypatch.setattr(session, "_stream_agent_response", AsyncMock(return_value=""))
    await session.process_message({"message": "hello", "client_message_id": correlation})
    events = [call.args[0] for call in websocket.send_json.await_args_list]
    assert [event["type"] for event in events][:2] == ["conversation_created", "user_message_saved"]
    assert events[1]["data"] == {
        "conversation_id": conversation,
        "message_id": message,
        **({"client_message_id": correlation} if correlation else {}),
    }


@pytest.mark.anyio
@pytest.mark.parametrize("regenerate", [False, True])
async def test_rejected_turn_leaves_session_state_and_provider_untouched(monkeypatch, regenerate):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock
    from uuid import uuid4

    from app.core.exceptions import NotFoundError
    from app.services.agent_session import AgentSession

    websocket = AsyncMock()
    session = AgentSession(websocket, SimpleNamespace(id=uuid4(), email="fake@example.invalid"))
    original = str(uuid4())
    session.current_conversation_id = original
    reject = AsyncMock(side_effect=NotFoundError(message="private details"))
    monkeypatch.setattr("app.services.agent_session.persist_user_turn", reject)
    monkeypatch.setattr("app.services.agent_session.load_regeneration", reject)
    provider = Mock()
    monkeypatch.setattr("app.services.agent_session.get_agent", provider)
    payload = {"conversation_id": str(uuid4())}
    if regenerate:
        payload.update(type="regenerate", user_message_id=str(uuid4()))
    else:
        payload["message"] = "test"
    await session.process_message(payload)
    assert session.current_conversation_id == original
    provider.assert_not_called()
    websocket.send_json.assert_awaited_once_with(
        {"type": "error", "data": {"message": "Agent request failed"}}
    )


@pytest.mark.anyio
async def test_regeneration_uses_context_and_skips_user_persistence(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock
    from uuid import uuid4

    from app.services.agent_session import AgentSession

    user_id = uuid4()
    websocket = AsyncMock()
    session = AgentSession(websocket, SimpleNamespace(id=user_id, email="fake@example.invalid"))
    conversation, message = str(uuid4()), str(uuid4())
    prefix = [{"role": "user", "content": "older prompt"}]
    load = AsyncMock(return_value=("persisted prompt", prefix))
    save = AsyncMock(return_value=str(uuid4()))
    new_user = AsyncMock()
    monkeypatch.setattr("app.services.agent_session.load_regeneration", load)
    monkeypatch.setattr("app.services.agent_session.persist_assistant_turn", save)
    monkeypatch.setattr("app.services.agent_session.persist_user_turn", new_user)
    monkeypatch.setattr(
        "app.services.agent_session.get_agent", Mock(return_value=SimpleNamespace())
    )

    async def stream(_assistant, prompt, _calls):
        assert prompt == "persisted prompt"
        assert session.conversation_history == prefix
        return "new answer"

    monkeypatch.setattr(session, "_stream_agent_response", stream)
    for _ in range(2):
        await session.process_message(
            {
                "type": "regenerate",
                "conversation_id": conversation,
                "user_message_id": message,
            }
        )
    assert save.await_count == 2
    assert save.call_args.kwargs == {"actor_user_id": user_id, "regeneration_message_id": message}
    new_user.assert_not_awaited()
    await session.handle_frame(
        {
            "type": "regenerate",
            "conversation_id": conversation,
            "user_message_id": message,
            "file_ids": [str(uuid4())],
        }
    )
    assert load.await_count == 2
    assert [call.args[0]["type"] for call in websocket.send_json.await_args_list[-2:]] == [
        "error",
        "complete",
    ]


@pytest.mark.anyio
async def test_agent_releases_slot_before_publishing_complete(monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from uuid import uuid4

    from app.services.agent_session import AgentSession

    websocket = AsyncMock()
    session = AgentSession(websocket, SimpleNamespace(id=uuid4(), email="fake@example.invalid"))
    output_sent, finish_persistence = asyncio.Event(), asyncio.Event()
    next_turn = asyncio.Event()

    async def process(frame):
        if frame["turn_id"] == "first":
            output_sent.set()
            await finish_persistence.wait()
        else:
            next_turn.set()

    async def send(event):
        if event["type"] == "complete" and event["data"]["turn_id"] == "first":
            await session.handle_frame({"message": "next", "turn_id": "next"})

    monkeypatch.setattr(session, "process_message", process)
    websocket.send_json.side_effect = send
    async with asyncio.timeout(2):
        await session.handle_frame({"message": "first", "turn_id": "first"})
        await output_sent.wait()
        await session.handle_frame({"message": "too soon", "turn_id": "early"})
        assert not next_turn.is_set()
        finish_persistence.set()
        await next_turn.wait()
    assert session._turn_task is None


@pytest.mark.anyio
async def test_stop_completes_only_after_cancelled_turn_unwinds(monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from uuid import uuid4

    from app.services.agent_session import AgentSession

    websocket = AsyncMock()
    session = AgentSession(websocket, SimpleNamespace(id=uuid4(), email="fake@example.invalid"))
    started, cleaning, can_finish = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def process(_frame):
        try:
            started.set()
            await asyncio.Event().wait()
        finally:
            cleaning.set()
            await can_finish.wait()

    monkeypatch.setattr(session, "process_message", process)
    async with asyncio.timeout(2):
        await session.handle_frame({"message": "first", "turn_id": "first"})
        await started.wait()
        stop = asyncio.create_task(session.handle_frame({"type": "stop"}))
        await cleaning.wait()
        websocket.send_json.assert_not_awaited()
        assert session._turn_task is not None
        can_finish.set()
        await stop
    assert session._turn_task is None
    websocket.send_json.assert_awaited_once_with(
        {"type": "complete", "data": {"conversation_id": None, "turn_id": "first", "stopped": True}}
    )
