"""Own and verify the subprocesses of one explicitly authorized disposable demo."""

import errno
import ipaddress
import json
import os
import re
import signal
import socket
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from collections import Counter
from contextlib import ExitStack
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
DATABASE = "agentforge_v013_atomic7_demo_verify"
SPEC = "demo.connected.ts"
SCENARIOS = {
    "Connected Knowledge lifecycle",
    "Connected explicit Workflow approval and resume",
    "Connected Agent knowledge tool and membership revocation",
}
FRONTEND_URL = "http://localhost:18701"
BACKEND_URL = "http://127.0.0.1:18702"
PROVIDER_URL = "http://127.0.0.1:18703"
PG_PORT = "18704"
REDIS_PORT = "18705"
OPT_IN = "AGENTFORGE_ATOMIC7_CONNECTED"
WORKER = "atomic7-demo@localhost"
TASKS = {"agentforge.knowledge.index.execute", "agentforge.workflow.execute"}
UV = ["uv", "run", "--no-sync"]
AUTH_PHASES = {
    "NAVIGATION",
    "CLIENT_INITIALIZED",
    "FORM_READY",
    "SUBMIT_ACTION",
    "POST_REQUEST",
    "LOGIN_RESPONSE",
    "REQUEST_FAILED",
    "IDENTITY_VERIFIED",
    "CHAT_NAVIGATION",
    "HTTPONLY_COOKIE",
    "ME_RESPONSE",
    "AUTHENTICATED_ME",
    "FAILED",
}
AUTH_STATUSES = {
    "CLIENT_INITIALIZED": 401,
    "LOGIN_RESPONSE": 200,
    "ME_RESPONSE": 200,
    "AUTHENTICATED_ME": 200,
}
AUTH_CATEGORIES = {
    "PAGE_CLOSED",
    "WAIT_RESPONSE_TIMEOUT",
    "LOCATOR_ACTION_TIMEOUT",
    "LOCATOR_ACTION",
    "ASSERTION_FAILURE",
    "TEST_TIMEOUT",
    "UNCLASSIFIED",
    "ERR_CONNECTION_REFUSED",
    "ERR_CONNECTION_RESET",
    "ERR_ABORTED",
    "ERR_FAILED",
}


def playwright_command(*, collection=False):
    command = [
        "node",
        "node_modules/playwright/cli.js",
        "test",
        "--config=playwright.connected.config.ts",
    ]
    return command + (["--list"] if collection else [])


def frontend_command():
    return [
        "node",
        "node_modules/next/dist/bin/next",
        "dev",
        "--hostname",
        "localhost",
        "--port",
        "18701",
    ]


def runner_report(path, *, collection=False):
    try:
        if path.stat().st_size > 2 * 1024 * 1024:
            raise ValueError
        report = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(report, dict) or not isinstance(report.get("errors"), list):
            raise TypeError
        suites = report.get("suites")
        if not isinstance(suites, list):
            raise TypeError
    except (OSError, ValueError, TypeError):
        diagnostic("runner", outcome="MISSING" if not path.exists() else "INVALID")
        raise ValueError("Runner report unavailable") from None

    errors = list(report["errors"])
    identities = []

    def visit(suite, depth=0):
        if not isinstance(suite, dict) or depth > 10:
            raise ValueError("Invalid runner suite")
        for spec in suite.get("specs", []):
            identities.append((spec.get("file"), spec.get("title")))
            for test in spec.get("tests", []):
                for result in test.get("results", []):
                    errors.extend(result.get("errors", []))
        for child in suite.get("suites", []):
            visit(child, depth + 1)

    for suite in suites:
        visit(suite)
    for error in errors[:8]:
        if not isinstance(error, dict):
            raise TypeError("Invalid runner error")
        # Only recognized error signatures become categories. Never emit the message.
        message = error.get("message", "")
        category = "UNCLASSIFIED"
        if isinstance(message, str):
            patterns = (
                (
                    "NAV_CONNECTION_REFUSED",
                    r"page\.goto:[\s\S]*\bnet::ERR_CONNECTION_REFUSED\b",
                ),
                (
                    "NAV_CONNECTION_RESET",
                    r"page\.goto:[\s\S]*\bnet::ERR_CONNECTION_RESET\b",
                ),
                ("NAV_ABORTED", r"page\.goto:[\s\S]*\bnet::ERR_ABORTED\b"),
                (
                    "NAV_REDIRECT_LOOP",
                    r"page\.goto:[\s\S]*\bnet::ERR_TOO_MANY_REDIRECTS\b",
                ),
                (
                    "NAV_EMPTY_RESPONSE",
                    r"page\.goto:[\s\S]*\bnet::ERR_EMPTY_RESPONSE\b",
                ),
                (
                    "NAV_NAME_NOT_RESOLVED",
                    r"page\.goto:[\s\S]*\bnet::ERR_NAME_NOT_RESOLVED\b",
                ),
                ("NAV_FAILED", r"page\.goto:[\s\S]*\bnet::ERR_FAILED\b"),
                (
                    "NAV_TIMEOUT",
                    r"page\.goto: Timeout \d+ms exceeded|Test timeout of \d+ms exceeded[\s\S]*page\.goto",
                ),
                (
                    "PAGE_CLOSED",
                    r"Target page, context or browser has been closed|Browser (?:has been closed|closed)",
                ),
                ("NAV_OTHER", r"page\.goto:"),
                (
                    "WAIT_RESPONSE_TIMEOUT",
                    r"page\.waitForResponse: Timeout \d+ms exceeded",
                ),
                (
                    "LOCATOR_ACTION_TIMEOUT",
                    r"locator\.[a-zA-Z]+: Timeout \d+ms exceeded",
                ),
                ("LOCATOR_ACTION", r"locator\.(?:click|fill|check|press):"),
                ("ASSERTION_FAILURE", r"\bexpect(?:\(|\.)"),
                ("TEST_TIMEOUT", r"Test timeout of \d+ms exceeded"),
                ("NO_TESTS", r"^Error: No tests found"),
                (
                    "INVALID_DECLARATION",
                    r"Playwright Test did not expect test\.(?:describe|beforeAll|afterAll|beforeEach|afterEach|use|skip|only)",
                ),
                ("BROWSER_LAUNCH", r"browserType\.launch:"),
                ("CONFIG_LOAD", r"Error (?:while reading|loading) config"),
                (
                    "MODULE_IMPORT",
                    r"(?:Cannot find module|Cannot find package|Module not found|Transform failed|SyntaxError:)",
                ),
            )
            category = next(
                (name for name, pattern in patterns if re.search(pattern, message)),
                category,
            )
        fields = {"category": category}
        if category.startswith("NAV_") or category == "PAGE_CLOSED":
            fields["phase"] = "browser navigation"
        elif category in {
            "WAIT_RESPONSE_TIMEOUT",
            "LOCATOR_ACTION_TIMEOUT",
            "LOCATOR_ACTION",
            "ASSERTION_FAILURE",
            "TEST_TIMEOUT",
        }:
            fields["phase"] = "browser execution"
        location = error.get("location")
        if isinstance(location, dict):
            name = str(location.get("file", "")).replace("\\", "/").rsplit("/", 1)[-1]
            if name in {SPEC, "playwright.connected.config.ts"}:
                fields["source"] = name
                line = location.get("line")
                if type(line) is int and 1 <= line <= 100000:
                    fields["line"] = line
        diagnostic("runner_error", **fields)
    diagnostic("runner", outcome="ERROR" if errors else "READ", error_count=len(errors))
    if collection:
        expected = Counter({(SPEC, name): 1 for name in SCENARIOS})
        if errors or Counter(identities) != expected:
            diagnostic("collection", outcome="FAIL", tests=len(identities))
            raise ValueError("Connected collection gate failed")
        diagnostic("collection", outcome="PASS", tests=len(identities))
    return not errors


def summarize_authentication(path):
    """Validate the complete bounded snapshot before emitting any phase record."""
    try:
        with path.open("rb") as stream:
            data = stream.read(32769)
        if len(data) > 32768:
            raise ValueError
        report = json.loads(data)
        if not isinstance(report, dict) or set(report) != {"version", "records"}:
            raise ValueError
        if type(report["version"]) is not int or report["version"] != 1:
            raise ValueError
        records = report["records"]
        if not isinstance(records, list) or len(records) > 96:
            raise ValueError
        for record in records:
            if not isinstance(record, dict) or not {
                "account",
                "phase",
                "elapsed_ms",
            } <= set(record):
                raise ValueError
            if set(record) - {
                "account",
                "phase",
                "elapsed_ms",
                "status",
                "category",
                "stage",
            }:
                raise ValueError
            if (
                record["account"] not in {"OWNER", "ADMIN", "MEMBER"}
                or record["phase"] not in AUTH_PHASES
            ):
                raise ValueError
            if (
                type(record["elapsed_ms"]) is not int
                or not 0 <= record["elapsed_ms"] <= 310000
            ):
                raise ValueError
            if "status" in record and (
                type(record["status"]) is not int or not 100 <= record["status"] <= 599
            ):
                raise ValueError
            if record["phase"] in AUTH_STATUSES and "status" not in record:
                raise ValueError
            if "category" in record and record["category"] not in AUTH_CATEGORIES:
                raise ValueError
            if "stage" in record and record["stage"] not in AUTH_PHASES - {
                "FAILED",
                "REQUEST_FAILED",
            }:
                raise ValueError
            if (
                record["phase"] in {"FAILED", "REQUEST_FAILED"}
                and "category" not in record
            ):
                raise ValueError
            if record["phase"] == "FAILED" and "stage" not in record:
                raise ValueError
    except (OSError, ValueError, TypeError, KeyError):
        diagnostic(
            "authentication", outcome="MISSING" if not path.exists() else "INVALID"
        )
        return False
    diagnostic("authentication", outcome="READ", records=len(records))
    for record in records:
        diagnostic("authentication_phase", **record)
    required = AUTH_PHASES - {"FAILED", "REQUEST_FAILED"}
    complete = all(
        required
        <= {record["phase"] for record in records if record["account"] == account}
        for account in ("OWNER", "ADMIN", "MEMBER")
    ) and all(
        record["phase"] not in {"FAILED", "REQUEST_FAILED"}
        and (
            record["phase"] not in AUTH_STATUSES
            or record["status"] == AUTH_STATUSES[record["phase"]]
        )
        for record in records
    )
    diagnostic("authentication", outcome="COMPLETE" if complete else "PARTIAL")
    return complete


class LoginIdentity(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_form = False
        self.in_heading = False
        self.heading = []
        self.fields = set()
        self.submit = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            self.in_form = True
        if tag == "h1":
            self.in_heading = True
        if (
            self.in_form
            and tag == "input"
            and (attrs.get("id"), attrs.get("type"))
            in {
                ("email", "email"),
                ("password", "password"),
            }
        ):
            self.fields.add(attrs["id"])
        if self.in_form and tag == "button" and attrs.get("type") == "submit":
            self.submit = True

    def handle_endtag(self, tag):
        if tag == "form":
            self.in_form = False
        if tag == "h1":
            self.in_heading = False

    def handle_data(self, data):
        if self.in_heading:
            self.heading.append(data)


def redirect_details(location):
    """Classify a refused redirect without emitting any untrusted URL text."""
    details = {"location_present": location is not None}
    if location is None:
        return {**details, "location_category": "MISSING"}
    if len(location) > 2048:
        return {**details, "location_category": "OVERSIZED"}
    if (
        not location
        or "\\" in location
        or any(ord(char) <= 32 or ord(char) == 127 for char in location)
    ):
        return {**details, "location_category": "MALFORMED"}
    try:
        supplied = urlsplit(location)
        details["location_type"] = (
            "ABSOLUTE" if supplied.scheme or supplied.netloc else "RELATIVE"
        )
        target = urlsplit(urljoin(FRONTEND_URL + "/login", location))
        port = target.port
        if (
            target.username is not None
            or target.password is not None
            or "?" in location
            or "#" in location
        ):
            return {**details, "location_category": "SENSITIVE_LOCATION"}
        if not target.hostname:
            raise ValueError("Missing hostname")
    except ValueError:
        return {**details, "location_category": "MALFORMED"}
    origins = {
        "localhost": "FRONTEND",
        "127.0.0.1": "LOOPBACK_IPV4",
        "::1": "LOOPBACK_IPV6",
    }
    if target.hostname not in origins:
        return {**details, "location_category": "EXTERNAL"}
    if target.scheme != "http":
        return {**details, "location_category": "UNEXPECTED_SCHEME"}
    if port != 18701:
        return {**details, "location_category": "UNEXPECTED_PORT"}
    expected = urlsplit(FRONTEND_URL + "/login")
    same_origin = (target.scheme, target.hostname, port) == (
        expected.scheme,
        expected.hostname,
        expected.port,
    )
    route = (
        target.path if target.path in {"/login", "/en/login", "/pl/login"} else "OTHER"
    )
    return {
        **details,
        "location_category": "UNKNOWN_ROUTE" if route == "OTHER" else "KNOWN_LOOPBACK",
        "origin": origins[target.hostname],
        "route": route,
        "origin_relation": "SAME_ORIGIN" if same_origin else "DIFFERENT_ORIGIN",
        "host_changed": target.hostname != expected.hostname,
        "scheme_changed": target.scheme != expected.scheme,
        "port_changed": port != expected.port,
        "path_changed": target.path != expected.path,
    }


def login_page_ready():
    # The consistent localhost profile must return the login document directly.
    url = FRONTEND_URL + "/login"
    opener = build_opener(ProxyHandler({}), NoRedirect())
    try:
        with opener.open(url, timeout=5) as response:
            status = response.status
            if status != 200 or response.geturl() != url:
                diagnostic(
                    "readiness",
                    phase="frontend login page",
                    status=status,
                    outcome="REJECTED",
                )
                return False
            if response.headers.get_content_type() != "text/html":
                diagnostic(
                    "readiness",
                    phase="frontend login page",
                    status=status,
                    outcome="INVALID_HTML",
                )
                return False
            limit = 1024 * 1024
            deadline = time.monotonic() + 5
            data = bytearray()
            while len(data) <= limit:
                if time.monotonic() >= deadline:
                    raise TimeoutError
                chunk = response.read1(min(65536, limit + 1 - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
            if len(data) > 1024 * 1024:
                diagnostic(
                    "readiness",
                    phase="frontend login page",
                    status=status,
                    outcome="OVERSIZED",
                )
                return False
            page = LoginIdentity()
            page.feed(data.decode("utf-8"))
            ready = (
                " ".join("".join(page.heading).split()) == "Sign in to your workspace."
                and page.fields == {"email", "password"}
                and page.submit
            )
            diagnostic(
                "readiness",
                phase="frontend login page",
                status=status,
                outcome="READY" if ready else "WRONG_PAGE",
            )
            return ready
    except HTTPError as error:
        redirect = (
            redirect_details(error.headers.get("Location") if error.headers else None)
            if error.code in {301, 302, 303, 307, 308}
            else {}
        )
        diagnostic(
            "readiness",
            phase="frontend login page",
            status=error.code,
            outcome="HTTP_REJECTED",
            **redirect,
        )
        error.close()
        return False
    except (URLError, TimeoutError, UnicodeError, ValueError):
        diagnostic("readiness", phase="frontend login page", outcome="UNAVAILABLE")
        return False


def require_identity(env):
    expected = {
        OPT_IN: "1",
        "POSTGRES_HOST": "127.0.0.1",
        "POSTGRES_DB": DATABASE,
        "POSTGRES_PORT": PG_PORT,
        "REDIS_HOST": "127.0.0.1",
        "REDIS_PORT": REDIS_PORT,
        "POSTGRES_USER": "atomic7",
        "POSTGRES_PASSWORD": "synthetic-atomic7-db",
    }
    if any(env.get(key) != value for key, value in expected.items()):
        raise ValueError("Disposable demo identity is missing or incorrect")


PERSISTENCE_GROUPS = (
    "document_index",
    "membership_revocation",
    "explicit_workflow",
    "tool_workflow",
    "provider_protocol",
)
PROVIDER_CATEGORIES = ("embeddings", "plain_answers", "tool_calls", "tool_answers")
PHASES = (
    "database and Redis isolation",
    "migrations",
    "migration head and accounts",
    "deterministic Provider",
    "FastAPI",
    "Celery Worker",
    "Next.js",
    "Provider",
    "Next.js proxy",
    "frontend login page",
    "registered Worker tasks",
    "connected collection",
    "connected Chromium",
    "persisted scenario evidence",
)


def diagnostic(kind, **fields):
    print(json.dumps({"kind": kind, **fields}, sort_keys=True), flush=True)


def summarize_junit(path):
    try:
        if path.stat().st_size > 1024 * 1024:
            raise ValueError
        root = ET.parse(path).getroot()
        counts = {
            key: int(root.attrib[key])
            for key in ("tests", "failures", "errors", "skipped")
        }
        if root.tag != "testsuites" or any(
            value < 0 or value > 10000 for value in counts.values()
        ):
            raise ValueError
    except FileNotFoundError:
        diagnostic("junit", outcome="MISSING")
        raise ValueError("Dedicated JUnit report missing") from None
    except (OSError, ET.ParseError, KeyError, ValueError):
        diagnostic("junit", outcome="INVALID")
        raise ValueError("Dedicated JUnit report invalid") from None
    diagnostic("junit", outcome="READ", **counts)
    cases = list(root.iter("testcase"))
    for name in sorted(SCENARIOS):
        matches = [
            case
            for case in cases
            if case.get("classname") == SPEC and case.get("name") == name
        ]
        outcome = "MISSING"
        if len(matches) > 1:
            outcome = "INVALID"
        elif matches:
            case = matches[0]
            outcome = next(
                (
                    status
                    for tag, status in (
                        ("error", "ERROR"),
                        ("failure", "FAIL"),
                        ("skipped", "SKIP"),
                    )
                    if case.find(tag) is not None
                ),
                "PASS",
            )
        diagnostic("scenario", name=name, outcome=outcome)


def summarize_persistence(path, *, complete):
    try:
        if path.stat().st_size > 16384:
            raise ValueError
        records = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(records, dict) or not records.keys() <= set(
            PERSISTENCE_GROUPS
        ):
            raise ValueError
        for group, result in records.items():
            if result not in ("PASS", "FAIL"):
                raise ValueError
        if complete and (
            set(records) != set(PERSISTENCE_GROUPS) or set(records.values()) != {"PASS"}
        ):
            raise ValueError
        for group in PERSISTENCE_GROUPS:
            if group in records:
                diagnostic("persistence", group=group, outcome=records[group])
    except (OSError, ValueError):
        diagnostic("persistence", outcome="INVALID" if path.exists() else "MISSING")
        raise ValueError("Persistence evidence incomplete") from None


def verify_junit(path):
    summarize_junit(path)
    root = ET.parse(path).getroot()
    if root.tag != "testsuites" or root.attrib.get("tests") != str(len(SCENARIOS)):
        raise ValueError("Invalid Playwright report")
    suites = root.findall("testsuite")
    if (
        len(suites) != 1
        or suites[0].attrib.get("name") != SPEC
        or any(
            root.attrib.get(key, "0") != "0"
            for key in ("failures", "errors", "skipped")
        )
    ):
        raise ValueError("Unexpected connected test suite or aggregate outcome")
    cases = list(root.iter("testcase"))
    expected = Counter({(SPEC, name): 1 for name in SCENARIOS})
    actual = Counter((case.get("classname"), case.get("name")) for case in cases)
    if (
        actual != expected
        or suites[0].attrib.get("tests") != str(len(SCENARIOS))
        or any(
            suites[0].attrib.get(key, "0") != "0"
            for key in ("failures", "errors", "skipped")
        )
        or any(
            case.find(kind) is not None
            for case in cases
            for kind in ("failure", "error", "skipped")
        )
    ):
        raise ValueError("Connected scenario gate failed")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def get_json(url):
    with build_opener(ProxyHandler({}), NoRedirect()).open(url, timeout=6) as response:
        return json.loads(response.read(64 * 1024))


def environment(source, directory):
    env = {
        name: source[name]
        for name in ("PATH", "HOME", "LANG", "LC_ALL", "PLAYWRIGHT_BROWSERS_PATH", "CI")
        if name in source
    }
    for name in (
        "POSTGRES_HOST",
        "POSTGRES_PORT",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "POSTGRES_DB",
        "REDIS_HOST",
        "REDIS_PORT",
    ):
        env[name] = source[name]
    env.update(
        {
            OPT_IN: "1",
            "AGENTFORGE_ENV_FILE": "none",
            "ENVIRONMENT": "local",
            "SECRET_KEY": "synthetic-atomic7-signing-key-at-least-32-chars",
            "API_KEY": "synthetic-atomic7-machine-key",
            "OPENAI_API_KEY": "",
            "LLM_API_KEY": "synthetic-atomic7-llm",
            "EMBEDDING_API_KEY": "synthetic-atomic7-embedding",
            "AI_MODEL": "gpt-4o-mini",
            "KNOWLEDGE_AGENT_ENABLED": "true",
            "LLM_BASE_URL": PROVIDER_URL + "/v1",
            "EMBEDDING_BASE_URL": PROVIDER_URL + "/v1",
            "CORS_ORIGINS": json.dumps([FRONTEND_URL]),
            "MEDIA_DIR": str(directory / "media"),
            "COOKIE_SECURE": "false",
            "CELERY_BROKER_URL": f"redis://127.0.0.1:{REDIS_PORT}/13",
            "CELERY_RESULT_BACKEND": f"redis://127.0.0.1:{REDIS_PORT}/14",
            "REDIS_DB": "12",
            "BACKEND_URL": BACKEND_URL,
            "NEXT_PUBLIC_API_URL": BACKEND_URL,
            "NEXT_PUBLIC_WS_URL": "ws://127.0.0.1:18702",
            "NEXT_PUBLIC_SITE_URL": FRONTEND_URL,
            "ATOMIC7_DEMO_DIR": str(directory),
            "NEXT_TELEMETRY_DISABLED": "1",
            "PLAYWRIGHT_JUNIT_OUTPUT_FILE": str(directory / "connected.xml"),
        }
    )
    return env


def frontend_port_preflight():
    """Check every resolved localhost address without connecting to a listener."""
    try:
        resolved = socket.getaddrinfo(
            "localhost", 18701, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP
        )
        addresses = []
        for family, kind, protocol, _, address in resolved:
            if (
                family not in {socket.AF_INET, socket.AF_INET6}
                or kind != socket.SOCK_STREAM
                or protocol != socket.IPPROTO_TCP
                or not ipaddress.ip_address(address[0]).is_loopback
                or address[1] != 18701
            ):
                raise ValueError("Unexpected localhost resolution")
            if (family, address) not in addresses:
                addresses.append((family, address))
    except (OSError, ValueError):
        diagnostic("frontend_port", outcome="INVALID_RESOLUTION")
        raise ValueError("Frontend localhost resolution failed") from None
    usable = 0
    with ExitStack() as checks:
        for family, address in addresses:
            label = "IPv4" if family == socket.AF_INET else "IPv6"
            try:
                check = checks.enter_context(socket.socket(family, socket.SOCK_STREAM))
                if family == socket.AF_INET6:
                    check.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
                check.bind(address)
            except OSError as error:
                if error.errno in {errno.EAFNOSUPPORT, errno.EPROTONOSUPPORT}:
                    diagnostic(
                        "frontend_port", family=label, outcome="UNAVAILABLE_FAMILY"
                    )
                    continue
                diagnostic(
                    "frontend_port",
                    family=label,
                    outcome="OCCUPIED"
                    if error.errno == errno.EADDRINUSE
                    else "UNCHECKABLE",
                )
                raise ValueError("Frontend loopback port preflight failed") from None
            usable += 1
            diagnostic("frontend_port", family=label, outcome="AVAILABLE")
    if not usable:
        raise ValueError("No usable localhost address family")


def validate_workspace():
    if os.name != "posix":
        raise ValueError("Runtime harness requires a POSIX disposable environment")
    if any(
        file.name == ".env" or file.name.startswith(".env.")
        for file in FRONTEND.iterdir()
        if file.name != ".env.example"
    ):
        raise ValueError(
            "Demo requires a frontend checkout without active dotenv files"
        )
    frontend_port_preflight()
    for port in (18702, 18703):
        with socket.socket() as check:
            check.bind(("127.0.0.1", port))


class Processes:
    def __init__(self, env):
        self.env = env
        self.children = []

    def start(self, name, command, cwd):
        if name not in PHASES:
            raise ValueError("Unknown harness phase")
        diagnostic("phase", name=name, outcome="START")
        child = subprocess.Popen(
            command,
            cwd=cwd,
            env=self.env,
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.children.append(child)
        return child

    def check(self, name, command, cwd, timeout):
        child = self.start(name, command, cwd)
        try:
            code = child.wait(timeout)
        except subprocess.TimeoutExpired:
            diagnostic("phase", name=name, outcome="TIMEOUT")
            self.inspect_evidence(name, complete=False)
            raise
        if code != 0:
            diagnostic("phase", name=name, outcome="FAIL", exit_code=code)
            self.inspect_evidence(name, complete=False)
            raise ValueError(f"{name} failed")
        try:
            self.inspect_evidence(name, complete=True)
        except (ValueError, TypeError):
            diagnostic("phase", name=name, outcome="EVIDENCE_FAIL", exit_code=code)
            raise
        diagnostic("phase", name=name, outcome="PASS", exit_code=code)

    def inspect_evidence(self, name, *, complete):
        directory = Path(self.env["ATOMIC7_DEMO_DIR"])
        if name in {"connected Chromium", "connected collection"}:
            collection = name == "connected collection"
            valid_authentication = (
                summarize_authentication(directory / "authentication.json")
                if not collection
                else False
            )
            try:
                valid_runner = runner_report(
                    directory / ("collection.json" if collection else "runner.json"),
                    collection=collection,
                )
            except (ValueError, TypeError):
                if complete:
                    raise
            else:
                if complete and not valid_runner:
                    raise ValueError("Playwright runner reported errors")
            if collection:
                return
            if complete:
                verify_junit(directory / "connected.xml")
                if not valid_authentication:
                    raise ValueError("Authentication phase evidence incomplete")
            else:
                try:
                    summarize_junit(directory / "connected.xml")
                except ValueError:
                    pass
        elif name == "persisted scenario evidence":
            try:
                summarize_persistence(directory / "persistence.json", complete=complete)
                counters_path = directory / "provider-counts.json"
                if counters_path.stat().st_size > 4096:
                    raise ValueError
                counters = json.loads(counters_path.read_text(encoding="utf-8"))
                if not isinstance(counters, dict) or set(counters) != set(
                    PROVIDER_CATEGORIES
                ):
                    raise ValueError
                if any(
                    type(value) is not int or not 0 <= value <= 256
                    for value in counters.values()
                ):
                    raise ValueError
                diagnostic("provider", **counters)
            except (OSError, ValueError):
                diagnostic("provider", outcome="INCOMPLETE")
                if complete:
                    raise ValueError("Provider evidence incomplete") from None

    def wait(self, name, predicate, timeout=65):
        until = time.monotonic() + timeout
        while time.monotonic() < until:
            exited = next(
                (
                    child
                    for child in self.children
                    if child not in self.completed and child.poll() is not None
                ),
                None,
            )
            if exited is not None:
                diagnostic(
                    "phase",
                    name=name,
                    outcome="CHILD_EXIT",
                    exit_code=exited.returncode,
                )
                raise ValueError(f"Owned service exited while checking {name}")
            try:
                if predicate():
                    diagnostic("phase", name=name, outcome="READY")
                    return
            except (URLError, ValueError, TimeoutError):
                pass
            time.sleep(0.5)
        diagnostic("phase", name=name, outcome="TIMEOUT")
        raise ValueError(f"{name} readiness timed out")

    def close(self):
        for sig in (signal.SIGTERM, signal.SIGKILL):
            for child in reversed(self.children):
                # Only groups created by this harness.
                try:
                    os.killpg(child.pid, sig)
                except ProcessLookupError:
                    pass
            deadline = time.monotonic() + 5
            for child in reversed(self.children):
                try:
                    child.wait(timeout=max(0.05, deadline - time.monotonic()))
                except subprocess.TimeoutExpired:
                    pass


def main():
    require_identity(os.environ)
    validate_workspace()
    with tempfile.TemporaryDirectory(prefix="agentforge-atomic7-") as tmp:
        folder = Path(tmp).resolve()
        env = environment(os.environ, folder)
        processes = Processes(env)
        evidence = ["python", str(ROOT / "scripts/atomic7/evidence.py")]
        try:

            def task(label, command, cwd=BACKEND, timeout=60):
                processes.check(label, command, cwd, timeout)

            task("database and Redis isolation", UV + evidence + ["preflight"])
            task("migrations", UV + ["alembic", "upgrade", "head"])
            task("migration head and accounts", UV + evidence + ["seed"])
            processes.completed = set(processes.children)
            processes.start(
                "deterministic Provider",
                UV + ["python", "tests/integrations/demo/provider.py"],
                BACKEND,
            )
            processes.start(
                "FastAPI",
                UV
                + ["uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "18702"],
                BACKEND,
            )
            processes.start(
                "Celery Worker",
                UV
                + [
                    "celery",
                    "-A",
                    "app.worker.celery_app:celery_app",
                    "worker",
                    "--pool=solo",
                    "--hostname",
                    WORKER,
                    "--loglevel=WARNING",
                ],
                BACKEND,
            )
            processes.start(
                "Next.js",
                frontend_command(),
                FRONTEND,
            )
            processes.wait(
                "Provider", lambda: get_json(PROVIDER_URL + "/atomic7/counts") == {}
            )
            processes.wait(
                "FastAPI",
                lambda: (
                    get_json(BACKEND_URL + "/api/v1/health/ready")["status"] == "ready"
                ),
            )
            processes.wait(
                "Next.js proxy",
                lambda: (
                    get_json(FRONTEND_URL + "/api/health/ready")["status"] == "ready"
                ),
            )
            processes.wait("frontend login page", login_page_ready, timeout=65)
            task("registered Worker tasks", UV + evidence + ["worker"], timeout=45)
            task(
                "connected collection",
                playwright_command(collection=True),
                FRONTEND,
                45,
            )
            task("connected Chromium", playwright_command(), FRONTEND, 320)
            task("persisted scenario evidence", UV + evidence + ["verify"])
            print("Connected Chromium gate and persisted scenario evidence passed.")
        finally:
            processes.close()


def interrupted(_signum, _frame):
    raise SystemExit("Atomic 7 harness interrupted")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        # Commands contain only fixed test arguments. Avoid exposing arbitrary response bodies.
        raise SystemExit(f"Atomic 7 harness failed ({type(error).__name__})") from None
