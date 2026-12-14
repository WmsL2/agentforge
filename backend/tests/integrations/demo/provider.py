"""Loopback-only deterministic OpenAI fixture for the connected demo."""

import json
import os
from collections import Counter
from http.server import BaseHTTPRequestHandler, HTTPServer

ANSWER = "Grounded grass carp answer."
MAX_BODY = 256 * 1024
DIMENSIONS = 1536


def _refund_message(model: str, messages: list, names: list) -> tuple[str, dict]:
    stage = model.removeprefix("demo-refund-")
    context = json.loads(next(item["content"] for item in messages if item["role"] == "user"))
    results = [item for item in messages if item["role"] == "tool"]
    if stage == "intent" and names == [
        "demo_business__get_order",
        "demo_business__get_payment_records",
    ]:
        if not results:
            return "refund_tool_calls", _refund_calls(
                names, {"order_id": context["start"]["order_id"]}
            )
        if sorted(item.get("tool_call_id", "") for item in results) == [
            "call_refund_0",
            "call_refund_1",
        ]:
            return "refund_tool_answers", {
                "role": "assistant",
                "content": "Order and payments read.",
            }
    if stage == "decision" and not names and not results:
        payments = context["intent"]["demo_business__get_payment_records"]["payments"]
        payment_id = payments[0]["payment_id"] if len(payments) == 1 else None
        return "refund_decision", {
            "role": "assistant",
            "content": json.dumps({"payment_id": payment_id}),
        }
    if stage == "refund" and names == ["simulate_refund"]:
        if not results:
            return "refund_tool_calls", _refund_calls(
                names, {"refund_request_id": context["decision"]["refund_request_id"]}
            )
        if len(results) == 1 and results[0].get("tool_call_id") == "call_refund_0":
            outcome = json.loads(results[0]["content"])
            if outcome["status"] == "DENIED":
                return "refund_tool_answers", {"role": "assistant", "content": "Refund denied."}
    if stage == "final" and not names and not results and context["refund"]["status"] == "DENIED":
        return "refund_final", {"role": "assistant", "content": "Refund denied."}
    raise ValueError("Invalid synthetic refund exchange")


def _refund_calls(names: list, arguments: dict) -> dict:
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": f"call_refund_{index}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }
            for index, name in enumerate(names)
        ],
    }


def respond(path: str, payload: object) -> tuple[str, dict]:
    if not isinstance(payload, dict) or not isinstance(model := payload.get("model"), str):
        raise ValueError("Invalid request")
    if path == "/v1/embeddings":
        inputs = payload.get("input")
        if isinstance(inputs, str):
            inputs = [inputs]
        if (
            payload.get("dimensions") != DIMENSIONS
            or not isinstance(inputs, list)
            or not 1 <= len(inputs) <= 32
            or not all(isinstance(item, str) and item for item in inputs)
        ):
            raise ValueError("Invalid embeddings request")
        return "embeddings", {
            "object": "list",
            "model": model,
            "data": [
                {"object": "embedding", "index": index, "embedding": [1.0] + [0.0] * 1535}
                for index in range(len(inputs))
            ],
            "usage": {"prompt_tokens": 1, "total_tokens": 1},
        }
    if path != "/v1/chat/completions":
        raise LookupError("Unknown endpoint")
    messages, tools = payload.get("messages"), payload.get("tools", [])
    if (
        payload.get("stream")
        or not isinstance(messages, list)
        or not messages
        or not all(
            isinstance(item, dict) and isinstance(item.get("role"), str) for item in messages
        )
        or not isinstance(tools, list)
        or not all(
            isinstance(item, dict) and isinstance(item.get("function"), dict) for item in tools
        )
    ):
        raise ValueError("Invalid chat request")

    names = [tool["function"].get("name") for tool in tools]
    if model.startswith("demo-refund-"):
        try:
            kind, message = _refund_message(model, messages, names)
        except (KeyError, IndexError, TypeError, StopIteration) as error:
            raise ValueError("Invalid synthetic refund exchange") from error
        return kind, {
            "id": "chatcmpl-v014-refund",
            "object": "chat.completion",
            "created": 1,
            "model": model,
            "choices": [
                {
                    "index": 0,
                    "message": message,
                    "finish_reason": "tool_calls" if "tool_calls" in message else "stop",
                }
            ],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }
    searched = any(item["role"] == "tool" for item in messages)
    if searched and not any(
        item["role"] == "tool" and "grass carp" in json.dumps(item.get("content")).lower()
        for item in messages
    ):
        raise ValueError("Missing synthetic knowledge result")
    if "knowledge_search" in names and not searched:
        kind = "tool_calls"
        message = {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_atomic7_knowledge",
                    "type": "function",
                    "function": {
                        "name": "knowledge_search",
                        "arguments": json.dumps({"query": "grass carp growth", "top_k": 1}),
                    },
                }
            ],
        }
    else:
        kind = "tool_answers" if searched else "plain_answers"
        message = {"role": "assistant", "content": ANSWER}
    return kind, {
        "id": "chatcmpl-atomic7",
        "object": "chat.completion",
        "created": 1,
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": message,
                "finish_reason": "tool_calls" if kind == "tool_calls" else "stop",
            }
        ],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
    }


class Handler(BaseHTTPRequestHandler):
    counts: Counter[str] = Counter()

    def setup(self) -> None:
        self.request.settimeout(5)
        super().setup()

    def send_json(self, status: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if self.path == "/atomic7/counts":
            self.send_json(200, dict(self.counts))
        else:
            self.send_json(404, {"error": "Unknown endpoint"})

    def do_POST(self) -> None:
        if self.path not in {"/v1/embeddings", "/v1/chat/completions"}:
            self.send_json(404, {"error": "Unknown endpoint"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length > MAX_BODY:
                self.send_json(413, {"error": "Request too large"})
                return
            if length <= 0 or len(self.headers.get_all("Content-Length", [])) != 1:
                raise ValueError("Invalid length")
            body = self.rfile.read(length)
            if len(body) != length:
                raise ValueError("Incomplete request")
            kind, result = respond(self.path, json.loads(body))
        except (ValueError, UnicodeError, RecursionError, TimeoutError):
            self.send_json(400, {"error": "Invalid fixture request"})
            return
        if sum(self.counts.values()) >= 256:
            self.send_json(429, {"error": "Fixture request budget exceeded"})
            return
        self.counts[kind] += 1
        self.send_json(200, result)

    def log_message(self, format: str, *args: object) -> None:
        return


if __name__ == "__main__":
    if os.environ.get("AGENTFORGE_ATOMIC7_CONNECTED") != "1":
        raise SystemExit("Connected fixture requires explicit opt-in")
    with HTTPServer(("127.0.0.1", 18703), Handler) as server:
        server.serve_forever()
