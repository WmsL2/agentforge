"""Offline fixture protocol and connected harness guards."""

import json
import runpy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = runpy.run_path(str(ROOT / "backend/tests/integrations/demo/provider.py"))
HARNESS = runpy.run_path(str(ROOT / "scripts/atomic7/run.py"))


def test_embeddings_keep_real_dimension():
    kind, response = FIXTURE["respond"](
        "/v1/embeddings",
        {
            "model": "text-embedding-3-small",
            "dimensions": 1536,
            "input": ["one", "two"],
        },
    )
    assert kind == "embeddings"
    assert [entry["index"] for entry in response["data"]] == [0, 1]
    assert all(len(entry["embedding"]) == 1536 for entry in response["data"])


def test_tool_call_and_answer_require_synthetic_tool_result():
    chat = FIXTURE["respond"]
    payload = {
        "model": "gpt-4o-mini",
        "messages": [{"role": "user", "content": "test"}],
        "tools": [{"function": {"name": "knowledge_search"}}],
    }
    kind, response = chat("/v1/chat/completions", payload)
    assert kind == "tool_calls"
    tool = response["choices"][0]["message"]["tool_calls"][0]["function"]
    assert tool["name"] == "knowledge_search"
    assert json.loads(tool["arguments"])["top_k"] == 1
    payload["messages"].append({"role": "tool", "content": "unrelated data"})
    with pytest.raises(ValueError):
        chat("/v1/chat/completions", payload)
    payload["messages"][-1]["content"] = "Grass carp growth"
    kind, response = chat("/v1/chat/completions", payload)
    assert kind == "tool_answers"
    assert response["choices"][0]["message"]["content"] == FIXTURE["ANSWER"]


@pytest.mark.parametrize(
    "path,payload",
    [
        ("/v1/embeddings", {"model": "test", "dimensions": 1, "input": ["test"]}),
        ("/v1/embeddings", []),
        ("/v1/chat/completions", {"model": "test", "messages": [{"role": "user"}], "stream": True}),
    ],
)
def test_malformed_provider_input_is_rejected(path, payload):
    with pytest.raises(ValueError):
        FIXTURE["respond"](path, payload)


@pytest.mark.parametrize("variant", ["pass", "missing", "failure", "skipped", "error", "duplicate"])
def test_connected_junit_gate(tmp_path, variant):
    import xml.etree.ElementTree as ET

    root = ET.Element("testsuites", tests="3", failures="0", errors="0", skipped="0")
    suite = ET.SubElement(
        root, "testsuite", name=HARNESS["SPEC"], tests="3", failures="0", errors="0", skipped="0"
    )
    for name in sorted(HARNESS["SCENARIOS"]):
        test = ET.SubElement(suite, "testcase", name=name, classname=HARNESS["SPEC"])
        if name == "Connected Knowledge lifecycle":
            if variant == "missing":
                test.attrib["name"] = "unrelated passing test"
            elif variant in {"failure", "skipped", "error"}:
                ET.SubElement(test, variant)
            elif variant == "duplicate":
                ET.SubElement(suite, "testcase", **test.attrib)
    report = tmp_path / "junit.xml"
    ET.ElementTree(root).write(report)
    if variant == "pass":
        HARNESS["verify_junit"](report)
    else:
        with pytest.raises(ValueError):
            HARNESS["verify_junit"](report)


def test_harness_rejects_other_environment_identity():
    with pytest.raises(ValueError):
        HARNESS["require_identity"]({"AGENTFORGE_ATOMIC7_CONNECTED": "1", "POSTGRES_DB": "wrong"})


def test_harness_environment_exclusively_uses_test_targets(tmp_path):
    source = {
        "AGENTFORGE_ATOMIC7_CONNECTED": "1",
        "POSTGRES_HOST": "127.0.0.1",
        "POSTGRES_PORT": "18704",
        "POSTGRES_DB": HARNESS["DATABASE"],
        "POSTGRES_USER": "atomic7",
        "POSTGRES_PASSWORD": "synthetic-atomic7-db",
        "REDIS_HOST": "127.0.0.1",
        "REDIS_PORT": "18705",
        "LLM_BASE_URL": "ignored",
        "OPENAI_API_KEY": "ignored",
        "HTTPS_PROXY": "ignored",
    }
    HARNESS["require_identity"](source)
    env = HARNESS["environment"](source, tmp_path)
    assert env["AGENTFORGE_ENV_FILE"] == "none"
    assert env["LLM_BASE_URL"] == env["EMBEDDING_BASE_URL"] == "http://127.0.0.1:18703/v1"
    assert env["CELERY_BROKER_URL"].endswith("/13")
    assert env["CELERY_RESULT_BACKEND"].endswith("/14")
    assert env["REDIS_DB"] == "12"
    assert env["OPENAI_API_KEY"] == ""
    assert "HTTPS_PROXY" not in env
    assert Path(env["MEDIA_DIR"]).parent == tmp_path
    source["POSTGRES_PORT"] = "5432"
    with pytest.raises(ValueError):
        HARNESS["require_identity"](source)
