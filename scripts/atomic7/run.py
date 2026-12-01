"""Own and verify the subprocesses of one explicitly authorized disposable demo."""

import json
import os
import signal
import socket
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from urllib.error import URLError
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
FRONTEND_URL = "http://127.0.0.1:18701"
BACKEND_URL = "http://127.0.0.1:18702"
PROVIDER_URL = "http://127.0.0.1:18703"
PG_PORT = "18704"
REDIS_PORT = "18705"
OPT_IN = "AGENTFORGE_ATOMIC7_CONNECTED"
WORKER = "atomic7-demo@localhost"
TASKS = {"agentforge.knowledge.index.execute", "agentforge.workflow.execute"}
UV = ["uv", "run", "--no-sync"]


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


def verify_junit(path):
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
    for port in (18701, 18702, 18703):
        with socket.socket() as check:
            check.bind(("127.0.0.1", port))


class Processes:
    def __init__(self, env):
        self.env = env
        self.children = []

    def start(self, name, command, cwd):
        print(f"Starting {name}", flush=True)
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
        if child.wait(timeout) != 0:
            raise ValueError(f"{name} failed")

    def wait(self, name, predicate, timeout=65):
        until = time.monotonic() + timeout
        while time.monotonic() < until:
            if any(
                child.poll() is not None
                for child in self.children
                if child not in self.completed
            ):
                raise ValueError(f"Owned service exited while checking {name}")
            try:
                if predicate():
                    print(f"{name} ready", flush=True)
                    return
            except (URLError, ValueError, TimeoutError):
                pass
            time.sleep(0.5)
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
                [
                    "node",
                    "node_modules/next/dist/bin/next",
                    "dev",
                    "--hostname",
                    "127.0.0.1",
                    "--port",
                    "18701",
                ],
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
            task("registered Worker tasks", UV + evidence + ["worker"], timeout=45)
            task(
                "connected Chromium",
                [
                    "bun",
                    "--no-env-file",
                    "node_modules/playwright/cli.js",
                    "test",
                    "--config=playwright.connected.config.ts",
                ],
                FRONTEND,
                320,
            )
            verify_junit(folder / "connected.xml")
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
