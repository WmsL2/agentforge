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
    assert HARNESS["FRONTEND_URL"] == "http://localhost:18701"
    assert env["NEXT_PUBLIC_SITE_URL"] == HARNESS["FRONTEND_URL"]
    assert json.loads(env["CORS_ORIGINS"]) == [HARNESS["FRONTEND_URL"]]
    assert env["BACKEND_URL"] == env["NEXT_PUBLIC_API_URL"] == "http://127.0.0.1:18702"
    assert "HTTPS_PROXY" not in env
    assert Path(env["MEDIA_DIR"]).parent == tmp_path
    source["POSTGRES_PORT"] = "5432"
    with pytest.raises(ValueError):
        HARNESS["require_identity"](source)


def write_diagnostic_report(path, variant="pass"):
    import xml.etree.ElementTree as ET

    root = ET.Element("testsuites", tests="3", failures="0", errors="0", skipped="0")
    suite = ET.SubElement(root, "testsuite", name=HARNESS["SPEC"], **root.attrib)
    for name in sorted(HARNESS["SCENARIOS"]):
        case = ET.SubElement(suite, "testcase", name=name, classname=HARNESS["SPEC"])
        if name == "Connected Knowledge lifecycle" and variant != "pass":
            ET.SubElement(
                case, variant
            ).text = "synthetic-sensitive JWT cookie prompt /private/media"
            key = {"failure": "failures", "skipped": "skipped", "error": "errors"}[variant]
            root.set(key, "1")
            suite.set(key, "1")
    ET.ElementTree(root).write(path)


@pytest.mark.parametrize(
    "variant,outcome", [("pass", "PASS"), ("failure", "FAIL"), ("skipped", "SKIP")]
)
def test_junit_diagnostics_are_allowlisted(tmp_path, capsys, variant, outcome):
    report = tmp_path / "connected.xml"
    write_diagnostic_report(report, variant)
    if variant == "pass":
        HARNESS["verify_junit"](report)
    else:
        with pytest.raises(ValueError):
            HARNESS["verify_junit"](report)
    output = capsys.readouterr().out
    records = [json.loads(line) for line in output.splitlines()]
    assert records[0] == {
        "kind": "junit",
        "outcome": "READ",
        "tests": 3,
        "failures": int(variant == "failure"),
        "errors": 0,
        "skipped": int(variant == "skipped"),
    }
    scenarios = [record for record in records if record["kind"] == "scenario"]
    assert len(scenarios) == 3
    assert {record["name"] for record in scenarios} == HARNESS["SCENARIOS"]
    assert (
        next(
            record["outcome"]
            for record in scenarios
            if record["name"] == "Connected Knowledge lifecycle"
        )
        == outcome
    )
    for sensitive in ("synthetic-sensitive", "JWT", "cookie", "prompt", "/private/media"):
        assert sensitive not in output


@pytest.mark.parametrize("malformed", [False, True])
def test_junit_missing_or_malformed_is_explicit(tmp_path, capsys, malformed):
    path = tmp_path / "connected.xml"
    if malformed:
        path.write_text("<failure>synthetic-sensitive", encoding="utf-8")
    with pytest.raises(ValueError):
        HARNESS["verify_junit"](path)
    assert json.loads(capsys.readouterr().out)["outcome"] == ("INVALID" if malformed else "MISSING")


@pytest.mark.parametrize("mode", ["nonzero", "timeout"])
def test_child_failure_does_not_become_success(tmp_path, capsys, monkeypatch, mode):
    import subprocess
    from unittest.mock import Mock

    write_diagnostic_report(tmp_path / "connected.xml")
    child = Mock()
    if mode == "timeout":
        child.wait.side_effect = subprocess.TimeoutExpired("synthetic-sensitive", 1)
    else:
        child.wait.return_value = 7
    monkeypatch.setattr(HARNESS["subprocess"], "Popen", Mock(return_value=child))
    processes = HARNESS["Processes"]({"ATOMIC7_DEMO_DIR": str(tmp_path)})
    with pytest.raises(subprocess.TimeoutExpired if mode == "timeout" else ValueError):
        processes.check("connected Chromium", ["synthetic-sensitive"], tmp_path, 1)
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    phase = records[1]
    assert phase["outcome"] == ("TIMEOUT" if mode == "timeout" else "FAIL")
    if mode == "nonzero":
        assert phase["exit_code"] == 7
    assert any(record["kind"] == "junit" for record in records)
    assert all("synthetic-sensitive" not in json.dumps(record) for record in records)


def test_persistence_summary_validates_complete_group_set(tmp_path, capsys):
    path = tmp_path / "persistence.json"
    path.write_text(json.dumps(dict.fromkeys(HARNESS["PERSISTENCE_GROUPS"], "PASS")))
    HARNESS["summarize_persistence"](path, complete=True)
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert {record["group"] for record in records} == set(HARNESS["PERSISTENCE_GROUPS"])
    path.write_text(json.dumps({"document_index": "FAIL"}))
    with pytest.raises(ValueError):
        HARNESS["summarize_persistence"](path, complete=True)
    assert "PASS" not in capsys.readouterr().out


def test_verified_group_records_only_completed_assertions(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts/atomic7"))
    evidence = runpy.run_path(str(ROOT / "scripts/atomic7/evidence.py"))
    records = {}
    with evidence["verified_group"](tmp_path, records, "document_index"):
        assert records == {}
        assert not (tmp_path / "persistence.json").exists()
    assert records == {"document_index": "PASS"}
    with (
        pytest.raises(AssertionError),
        evidence["verified_group"](tmp_path, records, "tool_workflow"),
    ):
        raise AssertionError("synthetic-sensitive")
    persisted = (tmp_path / "persistence.json").read_text()
    assert json.loads(persisted) == {"document_index": "PASS", "tool_workflow": "FAIL"}
    assert "synthetic-sensitive" not in persisted


def test_persistence_and_provider_categories_are_sanitized(tmp_path, capsys):
    (tmp_path / "persistence.json").write_text(
        json.dumps(dict.fromkeys(HARNESS["PERSISTENCE_GROUPS"], "PASS"))
    )
    counters = {"embeddings": 3, "plain_answers": 1, "tool_calls": 2, "tool_answers": 2}
    (tmp_path / "provider-counts.json").write_text(json.dumps(counters))
    process = HARNESS["Processes"]({"ATOMIC7_DEMO_DIR": str(tmp_path)})
    process.inspect_evidence("persisted scenario evidence", complete=True)
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert records[-1] == {"kind": "provider", **counters}
    (tmp_path / "provider-counts.json").write_text(json.dumps({"synthetic-secret": "private"}))
    with pytest.raises(ValueError):
        process.inspect_evidence("persisted scenario evidence", complete=True)
    output = capsys.readouterr().out
    assert "synthetic-secret" not in output and "private" not in output
    assert json.loads(output.splitlines()[-1]) == {"kind": "provider", "outcome": "INCOMPLETE"}


@pytest.mark.parametrize("variant", ["pass", "missing", "unexpected", "runner_error"])
def test_collection_exact_scenarios(tmp_path, capsys, variant):
    specs = [
        {"file": HARNESS["SPEC"], "title": name, "tests": []}
        for name in sorted(HARNESS["SCENARIOS"])
    ]
    errors = []
    if variant == "missing":
        specs.pop()
    elif variant == "unexpected":
        specs.append({"file": HARNESS["SPEC"], "title": "unrelated", "tests": []})
    elif variant == "runner_error":
        errors = [{"message": "Error: No tests found synthetic-secret"}]
        specs = []
    report = tmp_path / "collection.json"
    report.write_text(json.dumps({"errors": errors, "suites": [{"specs": specs}]}))
    if variant == "pass":
        assert HARNESS["runner_report"](report, collection=True)
    else:
        with pytest.raises(ValueError):
            HARNESS["runner_report"](report, collection=True)
    output = capsys.readouterr().out
    assert "synthetic-secret" not in output
    assert json.loads(output.splitlines()[-1])["outcome"] == (
        "PASS" if variant == "pass" else "FAIL"
    )


@pytest.mark.parametrize(
    "message,category",
    [
        ("Error: No tests found", "NO_TESTS"),
        ("Error loading config synthetic-secret", "CONFIG_LOAD"),
        ("Cannot find module synthetic-secret", "MODULE_IMPORT"),
        (
            "Playwright Test did not expect test.describe.configure() to be called here",
            "INVALID_DECLARATION",
        ),
        ("browserType.launch: synthetic-secret", "BROWSER_LAUNCH"),
        ("synthetic-secret unrecognized", "UNCLASSIFIED"),
    ],
)
def test_runner_errors_emit_only_safe_identity(tmp_path, capsys, message, category):
    report = tmp_path / "runner.json"
    report.write_text(
        json.dumps(
            {
                "errors": [
                    {
                        "message": message,
                        "stack": "synthetic-secret",
                        "location": {"file": "/private/playwright.connected.config.ts", "line": 7},
                    }
                ],
                "suites": [],
            }
        )
    )
    assert not HARNESS["runner_report"](report)
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert records[0] == {
        "kind": "runner_error",
        "category": category,
        "source": "playwright.connected.config.ts",
        "line": 7,
    }
    assert "synthetic-secret" not in json.dumps(records)
    assert "/private" not in json.dumps(records)


def test_collection_and_execution_use_same_installed_node_cli():
    execute = HARNESS["playwright_command"]()
    assert execute == [
        "node",
        "node_modules/playwright/cli.js",
        "test",
        "--config=playwright.connected.config.ts",
    ]
    assert HARNESS["playwright_command"](collection=True) == [*execute, "--list"]


@pytest.mark.parametrize("malformed", [False, True])
def test_runner_report_missing_and_malformed_fail_closed(tmp_path, capsys, malformed):
    report = tmp_path / "runner.json"
    if malformed:
        report.write_text("synthetic-secret invalid json")
    with pytest.raises(ValueError):
        HARNESS["runner_report"](report, collection=True)
    record = json.loads(capsys.readouterr().out)
    assert record == {"kind": "runner", "outcome": "INVALID" if malformed else "MISSING"}


def test_nonzero_collection_fails_even_with_exact_discovery(tmp_path, monkeypatch, capsys):
    from unittest.mock import Mock

    specs = [
        {"file": HARNESS["SPEC"], "title": name, "tests": []}
        for name in sorted(HARNESS["SCENARIOS"])
    ]
    (tmp_path / "collection.json").write_text(
        json.dumps({"errors": [], "suites": [{"specs": specs}]})
    )
    child = Mock()
    child.wait.return_value = 9
    monkeypatch.setattr(HARNESS["subprocess"], "Popen", Mock(return_value=child))
    process = HARNESS["Processes"]({"ATOMIC7_DEMO_DIR": str(tmp_path)})
    with pytest.raises(ValueError):
        process.check("connected collection", ["node"], tmp_path, 1)
    output = capsys.readouterr().out
    assert '"exit_code": 9' in output
    assert '"outcome": "FAIL"' in output


@pytest.mark.parametrize(
    "variant", ["ready", "status", "identity", "redirect", "external", "oversized", "timeout"]
)
def test_login_page_readiness_is_bounded_and_exact(monkeypatch, capsys, variant):
    from email.message import Message
    from io import BytesIO
    from unittest.mock import Mock
    from urllib.error import HTTPError

    html = b'<h1>Sign in to <em>your workspace.</em></h1><form><input id="email" type="email"><input id="password" type="password"><button type="submit">Sign in</button></form>'
    if variant == "identity":
        html = b"<h1>Unrelated page</h1><form></form>"
    elif variant == "oversized":
        html = b"x" * (1024 * 1024 + 1)
    response = Mock()
    response.status = 503 if variant == "status" else 200
    response.geturl.return_value = HARNESS["FRONTEND_URL"] + "/login"
    response.headers = Message()
    response.headers["Content-Type"] = "text/html; charset=utf-8"
    response.read1.side_effect = BytesIO(html).read1
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    opener = Mock()
    opener.open.return_value = response
    if variant == "external":
        response.geturl.return_value = "https://outside.invalid/login?synthetic-secret"
    elif variant == "redirect":
        opener.open.side_effect = HTTPError("synthetic-secret", 302, "private headers", {}, None)
    elif variant == "timeout":
        opener.open.side_effect = TimeoutError("synthetic-secret")
    monkeypatch.setitem(
        HARNESS["login_page_ready"].__globals__, "build_opener", Mock(return_value=opener)
    )
    assert HARNESS["login_page_ready"]() == (variant == "ready")
    opener.open.assert_called_once_with(HARNESS["FRONTEND_URL"] + "/login", timeout=5)
    output = capsys.readouterr().out
    assert "synthetic-secret" not in output and "Sign in" not in output
    assert json.loads(output)["phase"] == "frontend login page"


@pytest.mark.parametrize(
    "signature,category",
    [
        ("net::ERR_CONNECTION_REFUSED", "NAV_CONNECTION_REFUSED"),
        ("net::ERR_CONNECTION_RESET", "NAV_CONNECTION_RESET"),
        ("net::ERR_ABORTED", "NAV_ABORTED"),
        ("net::ERR_TOO_MANY_REDIRECTS", "NAV_REDIRECT_LOOP"),
        ("net::ERR_EMPTY_RESPONSE", "NAV_EMPTY_RESPONSE"),
        ("net::ERR_NAME_NOT_RESOLVED", "NAV_NAME_NOT_RESOLVED"),
        ("net::ERR_FAILED", "NAV_FAILED"),
        ("Timeout 20000ms exceeded", "NAV_TIMEOUT"),
        ("Target page, context or browser has been closed", "PAGE_CLOSED"),
        ("other navigation failure", "NAV_OTHER"),
    ],
)
def test_navigation_diagnostics_use_fixed_categories(tmp_path, capsys, signature, category):
    report = tmp_path / "runner.json"
    report.write_text(
        json.dumps(
            {
                "errors": [
                    {
                        "message": f"page.goto: {signature} at http://private/?token=synthetic-secret",
                        "location": {"file": "/private/demo.connected.ts", "line": 33},
                    }
                ],
                "suites": [],
            }
        )
    )
    assert not HARNESS["runner_report"](report)
    output = capsys.readouterr().out
    records = [json.loads(line) for line in output.splitlines()]
    assert records[0] == {
        "kind": "runner_error",
        "category": category,
        "phase": "browser navigation",
        "source": "demo.connected.ts",
        "line": 33,
    }
    assert "synthetic-secret" not in output and "http://" not in output


def test_api_readiness_is_not_a_login_document(monkeypatch, capsys):
    from email.message import Message
    from unittest.mock import Mock

    response = Mock(status=200)
    response.geturl.return_value = HARNESS["FRONTEND_URL"] + "/login"
    response.headers = Message()
    response.headers["Content-Type"] = "application/json"
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    opener = Mock()
    opener.open.return_value = response
    monkeypatch.setitem(
        HARNESS["login_page_ready"].__globals__, "build_opener", Mock(return_value=opener)
    )
    assert not HARNESS["login_page_ready"]()
    response.read1.assert_not_called()
    assert json.loads(capsys.readouterr().out)["outcome"] == "INVALID_HTML"


def test_connected_frontend_boundary_and_business_body():
    config = (ROOT / "frontend/playwright.connected.config.ts").read_text()
    scenario = (ROOT / "frontend/e2e-connected/demo.connected.ts").read_text()
    assert 'baseURL: "http://localhost:18701"' in config
    assert 'NEXT_PUBLIC_SITE_URL !== "http://localhost:18701"' in config
    assert 'const baseURL = "http://localhost:18701"' in scenario
    assert "expect(destination.origin).toBe(baseURL)" in scenario
    assert "cookie.httpOnly" in scenario
    assert HARNESS["frontend_command"]() == [
        "node",
        "node_modules/next/dist/bin/next",
        "dev",
        "--hostname",
        "localhost",
        "--port",
        "18701",
    ]


@pytest.mark.parametrize("families", [("v4",), ("v6",), ("v4", "v6")])
def test_frontend_preflight_resolves_and_binds_loopback(monkeypatch, capsys, families):
    import socket
    from unittest.mock import Mock

    addresses = {
        "v4": (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", 18701)),
        "v6": (socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("::1", 18701, 0, 0)),
    }
    resolve = Mock(return_value=[addresses[f] for f in families] * 2)
    monkeypatch.setattr(HARNESS["socket"], "getaddrinfo", resolve)
    handles = []

    def create(family, kind):
        handle = Mock()
        handle.__enter__ = Mock(return_value=handle)
        handle.__exit__ = Mock(return_value=False)
        handles.append((family, kind, handle))
        return handle

    monkeypatch.setattr(HARNESS["socket"], "socket", create)
    HARNESS["frontend_port_preflight"]()
    resolve.assert_called_once_with(
        "localhost", 18701, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP
    )
    assert len(handles) == len(families)
    for (family, kind, handle), key in zip(handles, families, strict=True):
        assert family == addresses[key][0] and kind == socket.SOCK_STREAM
        handle.bind.assert_called_once_with(addresses[key][4])
        handle.connect.assert_not_called()
        handle.__exit__.assert_called_once()
        if key == "v6":
            handle.setsockopt.assert_called_once_with(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
    assert '"outcome": "AVAILABLE"' in capsys.readouterr().out


@pytest.mark.parametrize("address", ["0.0.0.0", "192.0.2.1", "::", "::ffff:192.0.2.1", "invalid"])
def test_frontend_preflight_rejects_nonloopback_before_binding(monkeypatch, address):
    import socket
    from unittest.mock import Mock

    monkeypatch.setattr(
        HARNESS["socket"],
        "getaddrinfo",
        Mock(
            return_value=[
                (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", 18701)),
                (
                    socket.AF_INET6 if ":" in address else socket.AF_INET,
                    socket.SOCK_STREAM,
                    socket.IPPROTO_TCP,
                    "",
                    (address, 18701),
                ),
            ]
        ),
    )
    create = Mock()
    monkeypatch.setattr(HARNESS["socket"], "socket", create)
    with pytest.raises(ValueError):
        HARNESS["frontend_port_preflight"]()
    create.assert_not_called()


@pytest.mark.parametrize(
    "mode", ["occupied", "unsupported", "all_unsupported", "uncheckable", "empty"]
)
def test_frontend_preflight_fails_closed_and_distinguishes_families(monkeypatch, capsys, mode):
    import errno
    import socket
    from unittest.mock import Mock

    records = [
        (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", 18701)),
        (socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("::1", 18701, 0, 0)),
    ]
    monkeypatch.setattr(
        HARNESS["socket"], "getaddrinfo", Mock(return_value=[] if mode == "empty" else records)
    )
    handles = []

    def create(family, kind):
        if mode == "all_unsupported" or (mode == "unsupported" and family == socket.AF_INET6):
            raise OSError(errno.EAFNOSUPPORT, "synthetic-secret")
        h = Mock()
        h.__enter__ = Mock(return_value=h)
        h.__exit__ = Mock(return_value=False)
        handles.append(h)
        if family == socket.AF_INET6 and mode in {"occupied", "uncheckable"}:
            h.bind.side_effect = OSError(
                errno.EADDRINUSE if mode == "occupied" else errno.EACCES, "synthetic-secret"
            )
        return h

    monkeypatch.setattr(HARNESS["socket"], "socket", create)
    if mode == "unsupported":
        HARNESS["frontend_port_preflight"]()
    else:
        with pytest.raises(ValueError):
            HARNESS["frontend_port_preflight"]()
    output = capsys.readouterr().out
    assert "synthetic-secret" not in output
    if mode == "occupied":
        assert '"outcome": "OCCUPIED"' in output
    elif mode in {"unsupported", "all_unsupported"}:
        assert '"outcome": "UNAVAILABLE_FAMILY"' in output
    elif mode == "uncheckable":
        assert '"outcome": "UNCHECKABLE"' in output
    for handle in handles:
        handle.__exit__.assert_called_once()


@pytest.mark.parametrize(
    "location,category",
    [
        ("/login", "KNOWN_LOOPBACK"),
        ("/en/login", "KNOWN_LOOPBACK"),
        ("http://127.0.0.1:18701/login", "KNOWN_LOOPBACK"),
        ("http://[::1]:18701/pl/login", "KNOWN_LOOPBACK"),
        ("//localhost:18701/login", "KNOWN_LOOPBACK"),
        ("/private/synthetic-secret", "UNKNOWN_ROUTE"),
        ("https://outside.invalid/synthetic-secret", "EXTERNAL"),
        ("http://localhost:18702/login", "UNEXPECTED_PORT"),
        ("https://localhost:18701/login", "UNEXPECTED_SCHEME"),
        ("http://synthetic-secret@localhost:18701/login", "SENSITIVE_LOCATION"),
        ("/login?token=synthetic-secret", "SENSITIVE_LOCATION"),
        ("/login#synthetic-secret", "SENSITIVE_LOCATION"),
        ("http://[synthetic-secret/login", "MALFORMED"),
        ("http://localhost:invalid/login", "MALFORMED"),
        ("/login\nsynthetic-secret", "MALFORMED"),
        ("/\\synthetic-secret", "MALFORMED"),
        ("/" + "synthetic-secret" * 200, "OVERSIZED"),
        (None, "MISSING"),
        ("", "MALFORMED"),
    ],
)
def test_redirect_diagnostics_are_bounded_and_never_follow(monkeypatch, capsys, location, category):
    from unittest.mock import Mock
    from urllib.error import HTTPError

    headers = {} if location is None else {"Location": location}
    opener = Mock()
    opener.open.side_effect = HTTPError("synthetic-secret", 307, "synthetic-secret", headers, None)
    monkeypatch.setitem(
        HARNESS["login_page_ready"].__globals__, "build_opener", Mock(return_value=opener)
    )
    assert not HARNESS["login_page_ready"]()
    opener.open.assert_called_once_with("http://localhost:18701/login", timeout=5)
    output = capsys.readouterr().out
    record = json.loads(output)
    assert record["status"] == 307 and record["outcome"] == "HTTP_REJECTED"
    assert record["location_category"] == category
    assert record["location_present"] == (location is not None)
    assert "synthetic-secret" not in output and "http://" not in output and "https://" not in output
    if location == "/en/login":
        assert record["route"] == "/en/login"
        assert record["origin_relation"] == "SAME_ORIGIN" and record["path_changed"]
    elif location == "http://127.0.0.1:18701/login":
        assert record["origin"] == "LOOPBACK_IPV4"
        assert record["origin_relation"] == "DIFFERENT_ORIGIN" and record["host_changed"]
    assert HARNESS["NoRedirect"]().redirect_request(None, None, None, None, None) is None


@pytest.mark.parametrize(
    "mode",
    [
        "success",
        "admin",
        "wrong_identity",
        "foreign_chat",
        "missing_cookie",
        "wrong_me",
        "initial_status",
        "click_failure",
        "response_timeout",
    ],
)
def test_login_helper_executes_ordinary_user_contract_without_a_browser(mode):
    """Execute the actual transpiled helper with transport/UI seams, never a backend."""
    import subprocess

    script = r"""
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const ts=require('./node_modules/typescript'),mode=process.argv[1];
const source=fs.readFileSync('e2e-connected/demo.connected.ts','utf8');
const state={handlers:{},waits:[],url:'http://localhost:18701/login',records:[],closed:false,order:[]};
const base='http://localhost:18701';
const user={id:'synthetic-id',email:mode==='wrong_identity'?'other@example.com':'atomic7-owner@example.com',role:mode==='admin'?'admin':'user'};
const response=(path,status,data,method='GET')=>({url:()=>base+path,status:()=>status,ok:()=>status>=200&&status<300,json:async()=>data,request:()=>({method:()=>method})});
const deliver=r=>{for(const w of state.waits)if(w.predicate(r))w.resolve(r);};
const locator={fill:async()=>{},click:async()=>{
 state.order.push('click');
 if(mode==='click_failure'){for(const w of state.waits)w.reject(new Error('page.waitForResponse: Target page, context or browser has been closed'));throw new Error('locator.click: Timeout 12000ms exceeded');}
 const req={url:()=>base+'/api/auth/login',method:()=> 'POST',failure:()=>null};
 for(const f of state.handlers.request||[])f(req);
 if(mode==='response_timeout'){for(const w of state.waits)w.reject(new Error('page.waitForResponse: Timeout 12000ms exceeded'));return;}
 state.url=mode==='foreign_chat'?'http://outside.invalid/chat':base+'/chat';
 deliver(response('/api/auth/login',200,{user},'POST'));
}};
const page={url:()=>state.url,locator:()=>locator,getByLabel:()=>locator,getByRole:()=>locator,
 on:(name,fn)=>{(state.handlers[name]??=[]).push(fn);},off:(name,fn)=>{state.handlers[name]=(state.handlers[name]||[]).filter(x=>x!==fn);},
 waitForResponse:(predicate)=>{state.order.push('observe');return new Promise((resolve,reject)=>state.waits.push({predicate,resolve,reject}));},
 goto:async()=>{state.order.push('navigate');deliver(response('/api/auth/me',mode==='initial_status'?200:401,{}));return response('/login',200,{});},
 request:{get:async(path,options)=>{assert.equal(path,'/api/auth/me');assert.equal(options.maxRedirects,0);return response('/api/auth/me',200,{...user,id:mode==='wrong_me'?'other-id':user.id});}}
};
const context={newPage:async()=>page,cookies:async()=>mode==='missing_cookie'?[]:[{name:'access_token',httpOnly:true}],close:async()=>{state.closed=true;}};
const browser={newContext:async()=>context};
const expect=actual=>({toBe:expected=>assert.equal(actual,expected),toBeTruthy:()=>assert.ok(actual),toEqual:expected=>assert.deepEqual(actual,expected),
 toMatchObject:expected=>{for(const [k,v]of Object.entries(expected))assert.deepEqual(actual[k],v);},
 not:{toBeNull:()=>assert.notEqual(actual,null)},
 toHaveURL:async(expected)=>assert.equal(actual.url(),expected),toHaveText:async()=>{},toBeVisible:async()=>{},toBeEnabled:async()=>{}
});
const test=()=>{};test.describe={configure:()=>{}};test.beforeAll=()=>{};test.afterAll=()=>{};
const sandbox={exports:{},Error,URL,console,process:{env:{ATOMIC7_DEMO_DIR:'/owned/agentforge-atomic7-seam'}},
 require:name=>name==='@playwright/test'?{expect,test}:name==='node:fs'?{writeFileSync:(path,text)=>{state.records=JSON.parse(text).records;}}:require(name)};
vm.createContext(sandbox);vm.runInContext(ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText+'\nexports.runLogin=login;',sandbox);
(async()=>{let succeeded=false;try{await sandbox.exports.runLogin(browser,'owner');succeeded=true;}catch{}await new Promise(resolve=>setImmediate(resolve));
 console.log(JSON.stringify({succeeded,records:state.records,closed:state.closed,order:state.order}));})().catch(()=>process.exit(1));
"""
    result = subprocess.run(
        ["node", "-e", script, mode],
        cwd=ROOT / "frontend",
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, "Node seam failed without emitting unrestricted stderr"
    report = json.loads(result.stdout)
    assert report["succeeded"] == (mode == "success")
    assert report["order"][:2] == ["observe", "navigate"]
    phases = {record["phase"] for record in report["records"]}
    assert "NAVIGATION" in phases
    if mode == "success":
        assert {
            "CLIENT_INITIALIZED",
            "POST_REQUEST",
            "LOGIN_RESPONSE",
            "IDENTITY_VERIFIED",
            "CHAT_NAVIGATION",
            "HTTPONLY_COOKIE",
            "AUTHENTICATED_ME",
        } <= phases
        assert not report["closed"]
    else:
        assert "FAILED" in phases and report["closed"]
        assert "AUTHENTICATED_ME" not in phases
    assert all(record["account"] == "OWNER" for record in report["records"])


def authentication_records():
    records = []
    for account in ("OWNER", "ADMIN", "MEMBER"):
        for phase in HARNESS["AUTH_PHASES"] - {"FAILED", "REQUEST_FAILED"}:
            item = {"account": account, "phase": phase, "elapsed_ms": 1}
            if phase in HARNESS["AUTH_STATUSES"]:
                item["status"] = HARNESS["AUTH_STATUSES"][phase]
            records.append(item)
    return records


@pytest.mark.parametrize(
    "variant",
    [
        "complete",
        "partial",
        "status",
        "bool_status",
        "string_status",
        "bad_account",
        "bad_phase",
        "extra_sensitive",
        "bad_category",
        "bad_elapsed",
        "missing",
        "malformed",
        "oversized",
        "too_many",
    ],
)
def test_authentication_evidence_is_bounded_and_allowlisted(tmp_path, capsys, variant):
    records = authentication_records()
    if variant == "partial":
        records = records[:1]
    elif variant in {"status", "bool_status", "string_status"}:
        record = next(item for item in records if item["phase"] == "LOGIN_RESPONSE")
        record["status"] = {"status": 503, "bool_status": True, "string_status": "200"}[variant]
    elif variant == "bad_account":
        records[0]["account"] = "synthetic-secret"
    elif variant == "bad_phase":
        records[0]["phase"] = "synthetic-secret"
    elif variant == "extra_sensitive":
        records[0]["body"] = "synthetic-secret"
    elif variant == "bad_category":
        records[0]["category"] = "synthetic-secret"
    elif variant == "bad_elapsed":
        records[0]["elapsed_ms"] = True
    elif variant == "too_many":
        records *= 4
    path = tmp_path / "authentication.json"
    if variant != "missing":
        path.write_text(json.dumps({"version": 1, "records": records}), encoding="utf-8")
    if variant == "malformed":
        path.write_text("synthetic-secret invalid", encoding="utf-8")
    elif variant == "oversized":
        path.write_text("synthetic-secret" * 3000, encoding="utf-8")
    assert HARNESS["summarize_authentication"](path) == (variant == "complete")
    output = capsys.readouterr().out
    assert "synthetic-secret" not in output
    if variant == "status":
        assert '"status": 503' in output and '"outcome": "COMPLETE"' not in output
    elif variant not in {"complete", "partial"}:
        assert json.loads(output)["outcome"] == ("MISSING" if variant == "missing" else "INVALID")


@pytest.mark.parametrize(
    "signature,category",
    [
        ("page.waitForResponse: Timeout 12000ms exceeded", "WAIT_RESPONSE_TIMEOUT"),
        ("locator.click: Timeout 12000ms exceeded", "LOCATOR_ACTION_TIMEOUT"),
        ("locator.fill: Element is not editable", "LOCATOR_ACTION"),
        ("Error: expect(received).toBe(expected)", "ASSERTION_FAILURE"),
        ("Test timeout of 95000ms exceeded", "TEST_TIMEOUT"),
        ("Target page, context or browser has been closed", "PAGE_CLOSED"),
        ("login response unavailable", "UNCLASSIFIED"),
    ],
)
def test_login_runner_signatures_are_sanitized(tmp_path, capsys, signature, category):
    path = tmp_path / "runner.json"
    path.write_text(
        json.dumps(
            {
                "errors": [
                    {
                        "message": signature + " synthetic-secret",
                        "location": {"file": HARNESS["SPEC"], "line": 45},
                    }
                ],
                "suites": [],
            }
        )
    )
    assert not HARNESS["runner_report"](path)
    output = capsys.readouterr().out
    assert json.loads(output.splitlines()[0])["category"] == category
    assert "synthetic-secret" not in output


def test_failed_browser_still_emits_authentication_phases(tmp_path, monkeypatch, capsys):
    from unittest.mock import Mock

    records = [{"account": "OWNER", "phase": "LOGIN_RESPONSE", "elapsed_ms": 4, "status": 401}]
    (tmp_path / "authentication.json").write_text(json.dumps({"version": 1, "records": records}))
    child = Mock()
    child.wait.return_value = 1
    monkeypatch.setattr(HARNESS["subprocess"], "Popen", Mock(return_value=child))
    with pytest.raises(ValueError):
        HARNESS["Processes"]({"ATOMIC7_DEMO_DIR": str(tmp_path)}).check(
            "connected Chromium", ["node"], tmp_path, 1
        )
    output = capsys.readouterr().out
    assert '"phase": "LOGIN_RESPONSE"' in output and '"status": 401' in output
    assert '"outcome": "FAIL"' in output and '"outcome": "PASS"' not in output
