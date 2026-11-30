import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useChatStore, useConversationStore } from "@/stores";
import { useChat } from "./use-chat";

const socket = vi.hoisted(() => ({
  connected: true,
  send: vi.fn(),
  onMessage: (_event: MessageEvent) => {},
  connect: vi.fn(),
  disconnect: vi.fn(),
}));

vi.mock("./use-websocket", () => ({
  useWebSocket: (options: { onMessage: (event: MessageEvent) => void }) => {
    socket.onMessage = options.onMessage;
    return { isConnected: socket.connected, connect: socket.connect, disconnect: socket.disconnect, sendMessage: socket.send };
  },
}));

const conversation = "00000000-0000-4000-8000-000000000001";
const otherConversation = "00000000-0000-4000-8000-000000000002";
const persisted = "00000000-0000-4000-8000-000000000003";

function event(type: string, data: object) {
  act(() => socket.onMessage(new MessageEvent("message", { data: JSON.stringify({ type, data }) })));
}

describe("committed chat message identities", () => {
  beforeEach(() => {
    socket.send.mockClear();
    socket.connected = true;
    useChatStore.getState().clearMessages();
    useConversationStore.getState().setCurrentConversationId(conversation);
  });

  it("uses the confirmed user ID immediately without replaying an attachment or adding a bubble", () => {
    const { result } = renderHook(() => useChat({ conversationId: conversation }));
    act(() => result.current.sendMessage("hello", [persisted]));
    const request = socket.send.mock.calls[0]?.[0];
    const pending = useChatStore.getState().messages[0];
    if (!pending || !request) throw new Error("Expected an optimistic user message");
    expect(pending.isTemporaryId).toBe(true);
    event("user_message_saved", { client_message_id: request.client_message_id, message_id: persisted, conversation_id: conversation });
    expect(useChatStore.getState().messages[0]).toEqual({ ...pending, id: persisted, isTemporaryId: false });
    event("complete", { conversation_id: conversation });
    act(() => result.current.regenerate(persisted, conversation));
    expect(socket.send).toHaveBeenLastCalledWith({ type: "regenerate", conversation_id: conversation, user_message_id: persisted });
    expect(useChatStore.getState().messages).toHaveLength(1);
  });

  it("reuses the persisted source after reloading the transcript", () => {
    const timestamp = new Date();
    const initial = [
      { id: persisted, role: "user" as const, content: "original", conversationId: conversation, timestamp },
      { id: otherConversation, role: "assistant" as const, content: "previous answer", conversationId: conversation, timestamp },
    ];
    initial.forEach(useChatStore.getState().addMessage);
    const { result } = renderHook(() => useChat({ conversationId: conversation }));
    act(() => result.current.regenerate(persisted, conversation));
    event("model_request_start", {});
    const newAnswerId = "00000000-0000-4000-8000-000000000004";
    event("message_saved", { message_id: newAnswerId, conversation_id: conversation });
    event("complete", { conversation_id: conversation });
    expect(useChatStore.getState().messages.slice(0, 2)).toEqual(initial);
    expect(useChatStore.getState().messages[2]?.id).toBe(newAnswerId);
    act(() => result.current.regenerate(persisted, conversation));
    expect(socket.send).toHaveBeenCalledTimes(2);
    expect(useChatStore.getState().messages.filter((message) => message.role === "user")).toHaveLength(1);
  });

  it("ignores mismatched correlation and stale acknowledgement after switching", () => {
    const { result } = renderHook(() => useChat({ conversationId: conversation }));
    act(() => result.current.sendMessage("hello"));
    const pending = useChatStore.getState().messages[0];
    if (!pending) throw new Error("Expected an optimistic user message");
    event("user_message_saved", { client_message_id: "wrong", message_id: persisted, conversation_id: conversation });
    act(() => useConversationStore.getState().setCurrentConversationId(otherConversation));
    event("user_message_saved", { client_message_id: pending.id, message_id: persisted, conversation_id: conversation });
    expect(useChatStore.getState().messages[0]).toEqual(pending);
  });

  it("does not send regeneration while disconnected, busy, or addressed to a temporary ID", () => {
    socket.connected = false;
    const { result, rerender } = renderHook(() => useChat({ conversationId: conversation }));
    act(() => result.current.regenerate(persisted, conversation));
    socket.connected = true;
    rerender();
    act(() => result.current.regenerate("temporary", conversation));
    expect(socket.send).not.toHaveBeenCalled();
    act(() => result.current.regenerate(persisted, conversation));
    act(() => result.current.regenerate(persisted, conversation));
    expect(socket.send).toHaveBeenCalledTimes(1);
  });
});
