import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useAuthStore, useChatStore, useConversationStore } from "@/stores";
import { useChat } from "./use-chat";

const socket = vi.hoisted(() => ({
  connected: true,
  send: vi.fn(),
  onMessage: (_event: MessageEvent) => {},
  onClose: () => {},
  connect: vi.fn(),
  disconnect: vi.fn(),
}));

vi.mock("./use-websocket", () => ({
  useWebSocket: (options: { onMessage: (event: MessageEvent) => void; onClose: () => void }) => {
    socket.onMessage = options.onMessage;
    socket.onClose = options.onClose;
    return { isConnected: socket.connected, connect: socket.connect, disconnect: socket.disconnect, sendMessage: socket.send };
  },
}));

const conversation = "00000000-0000-4000-8000-000000000001";
const otherConversation = "00000000-0000-4000-8000-000000000002";
const persisted = "00000000-0000-4000-8000-000000000003";

function event(type: string, data: object) {
  const lastTurn = [...socket.send.mock.calls].reverse().find(([payload]) => payload.turn_id);
  const tagged = { turn_id: lastTurn?.[0].turn_id, ...data };
  act(() => socket.onMessage(new MessageEvent("message", { data: JSON.stringify({ type, data: tagged }) })));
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
    expect(socket.send).toHaveBeenLastCalledWith({ type: "regenerate", turn_id: expect.any(String), conversation_id: conversation, user_message_id: persisted });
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


it("keeps admission closed through output and persistence acknowledgements", () => {
  socket.send.mockClear();
  socket.connected = true;
  useChatStore.getState().clearMessages();
  useConversationStore.getState().setCurrentConversationId(conversation);
  const { result } = renderHook(() => useChat({ conversationId: conversation }));
  act(() => result.current.sendMessage("first"));
  act(() => result.current.sendMessage("queued"));
  event("model_request_start", {});
  event("final_result", { output: "answer" });
  expect(result.current.isProcessing).toBe(true);
  event("message_saved", { message_id: persisted, conversation_id: conversation });
  expect(result.current.isProcessing).toBe(true);
  act(() => result.current.regenerate(persisted, conversation));
  expect(socket.send).toHaveBeenCalledTimes(1);
  expect(result.current.queuedMessages).toHaveLength(1);
  event("complete", { conversation_id: conversation });
  expect(socket.send).toHaveBeenCalledTimes(2);
  expect(socket.send.mock.lastCall?.[0]).toMatchObject({ message: "queued" });
  expect(result.current.queuedMessages).toHaveLength(0);
});


it("waits for stopped completion, then ignores terminal and saved events from the old turn", () => {
  socket.send.mockClear();
  socket.connected = true;
  useChatStore.getState().clearMessages();
  useConversationStore.getState().setCurrentConversationId(conversation);
  const { result } = renderHook(() => useChat({ conversationId: conversation }));
  act(() => result.current.sendMessage("first"));
  const oldTurn = socket.send.mock.lastCall?.[0].turn_id;
  act(() => result.current.sendMessage("next"));
  act(() => result.current.stopGeneration());
  expect(socket.send).toHaveBeenLastCalledWith({ type: "stop" });
  expect(result.current.isProcessing).toBe(true);
  event("complete", { stopped: true, conversation_id: conversation });
  expect(socket.send.mock.lastCall?.[0].message).toBe("next");
  event("model_request_start", {});
  const last = useChatStore.getState().messages.at(-1);
  event("message_saved", { turn_id: oldTurn, conversation_id: conversation, message_id: persisted });
  event("complete", { turn_id: oldTurn, conversation_id: conversation });
  expect(useChatStore.getState().messages.at(-1)).toEqual(last);
  expect(result.current.isProcessing).toBe(true);
});

it("presents a rejected turn before any assistant output and releases it on completion", () => {
  socket.send.mockClear();
  socket.connected = true;
  useChatStore.getState().clearMessages();
  useConversationStore.getState().setCurrentConversationId(conversation);
  const { result } = renderHook(() => useChat({ conversationId: conversation }));
  act(() => result.current.sendMessage("rejected"));
  event("error", { message: "Agent request failed" });
  expect(useChatStore.getState().messages.at(-1)?.content).toContain("Agent request failed");
  expect(result.current.isProcessing).toBe(true);
  event("complete", { conversation_id: conversation });
  expect(result.current.isProcessing).toBe(false);
  expect(useChatStore.getState().messages.every((message) => message.isTemporaryId)).toBe(true);
});

it("keeps streamed events in their originating conversation and handles disconnect", () => {
  socket.send.mockClear();
  socket.connected = true;
  useChatStore.getState().clearMessages();
  useConversationStore.getState().setCurrentConversationId(conversation);
  const { result } = renderHook(() => useChat({ conversationId: conversation }));
  act(() => result.current.sendMessage("first"));
  act(() => useConversationStore.getState().setCurrentConversationId(otherConversation));
  event("model_request_start", {});
  event("error", { message: "old error" });
  expect(useChatStore.getState().messages).toHaveLength(1);
  const checkAuth = useAuthStore.getState().checkAuth;
  useAuthStore.setState({ checkAuth: vi.fn().mockResolvedValue(undefined) });
  try {
    act(() => socket.onClose());
  } finally {
    useAuthStore.setState({ checkAuth });
  }
  expect(result.current.isProcessing).toBe(false);
  expect(useChatStore.getState().messages[0]?.isTemporaryId).toBe(true);
});
