"""Static contracts and GNU Make command flow; never invoke real Docker."""

import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
BACKEND_ROLES = ("app", "celery_worker", "celery_beat", "flower", "migrate")
BUSINESS = ("app", "celery_worker", "celery_beat", "flower", "frontend")


@pytest.fixture
def compose():
    return yaml.safe_load((ROOT / "docker-compose.prod.yml").read_text(encoding="utf-8"))


def test_shared_release_artifacts(compose):
    services = compose["services"]
    image = services["app"]["image"]
    assert "${PROD_PROJECT:?" in image and "${RELEASE_ID:?" in image
    for role in BACKEND_ROLES:
        assert services[role]["image"] == image
        assert services[role]["pull_policy"] == "never"
        assert ("build" in services[role]) == (role == "app")
    assert "${PROD_PROJECT:?" in services["frontend"]["image"]
    assert "${RELEASE_ID:?" in services["frontend"]["image"]
    assert services["frontend"]["pull_policy"] == "never"
    assert "agentforge_backend:dev" not in str(compose)
    assert set(services["app"]["build"]["args"]) == {"PYTHON_IMAGE", "UV_IMAGE"}
    assert "${BUN_IMAGE:?" in services["frontend"]["build"]["args"]["BUN_IMAGE"]
    for role in ("db", "redis"):
        assert ":?" in services[role]["image"]


@pytest.mark.parametrize("role", ["app", "frontend"])
def test_repository_and_tag_partition_prevents_cross_project_collision(compose, role):
    pairs = [("agentforge-prod-a", "b-r1"), ("agentforge-prod-a-b", "r1")]
    # Reproduce the ambiguity of the previously accepted inputs.
    assert len({f"{project}-{release}" for project, release in pairs}) == 1
    template = compose["services"][role]["image"]
    references = [
        template.replace("${PROD_PROJECT:?PROD_PROJECT is required}", project).replace(
            "${RELEASE_ID:?RELEASE_ID is required}", release
        )
        for project, release in pairs
    ]
    suffix = "backend" if role == "app" else "frontend"
    assert references == [f"agentforge/{project}-{suffix}:{release}" for project, release in pairs]
    assert references[0] != references[1]
    assert references[0].split(":")[0] != references[1].split(":")[0]


def test_frozen_nonroot_multistage_builds_remain():
    backend = (ROOT / "backend/Dockerfile").read_text(encoding="utf-8")
    frontend = (ROOT / "frontend/Dockerfile").read_text(encoding="utf-8")
    assert "ARG PYTHON_IMAGE=python:3.12-slim" in backend
    assert "ARG UV_IMAGE=ghcr.io/astral-sh/uv:latest" in backend
    assert "FROM ${UV_IMAGE} AS uv_binary" in backend
    assert backend.count("FROM ${PYTHON_IMAGE}") == 1
    assert "FROM ${PYTHON_IMAGE} AS security_base" in backend
    assert "FROM security_base AS builder" in backend
    assert "FROM security_base AS runtime" in backend
    assert "uv sync --frozen --no-install-project --no-dev" in backend
    assert "uv sync --frozen --no-dev" in backend and "USER appuser" in backend
    assert "ARG BUN_IMAGE=oven/bun:1" in frontend
    assert "bun install --frozen-lockfile" in frontend and "USER nextjs" in frontend
    assert "FROM base AS runner" in frontend


def _security_base_run(dockerfile: str) -> str:
    base = dockerfile.split("FROM ${PYTHON_IMAGE} AS security_base\n", 1)[1].split(
        "FROM security_base AS builder", 1
    )[0]
    runs = [line[4:] for line in base.replace("\\\n", " ").splitlines() if line.startswith("RUN ")]
    assert len(runs) == 1  # Upgrade, verification and cleanup share one image layer.
    return runs[0]


def test_shared_security_base_enforces_targeted_debian_fix():
    backend = (ROOT / "backend/Dockerfile").read_text(encoding="utf-8")
    run = _security_base_run(backend)
    assert run.startswith("set -eu;")
    assert ". /etc/os-release;" in run
    assert 'case "${ID}:${VERSION_CODENAME}" in' in run
    assert "glibc_minimum='2.36-9+deb12u15'" in run
    assert "glibc_minimum='2.41-12+deb13u6'" in run
    assert "zstd_minimum='1.5.4+dfsg2-5+deb12u1'" in run
    assert "zstd_minimum='1.5.7+dfsg-1+deb13u1'" in run
    assert "openssl_minimum='3.5.10-1~deb13u1'" in run
    assert "openssl_packages='libssl3t64 openssl openssl-provider-legacy'" in run
    assert "exit 1 ;;" in run
    query = "dpkg-query -W -f='${Package}|${Status}|${Version}\\n'"
    assert run.count(query) == 2
    assert 'state != "install ok installed"' in run and "count != 1" in run
    assert run.count('case "$package" in libc6|libc-bin|libzstd1) exit 1 ;; esac') == 2
    assert run.count("for package in libc6 libc-bin libzstd1 $openssl_packages; do") == 2
    assert run.count('dpkg --validate-version "$installed" || exit 1') == 2
    assert 'dpkg --compare-versions "$installed" ge "$minimum"' in run
    assert 'dpkg --compare-versions "$installed" ge "$previous" || exit 1' in run
    assert 'if [ "$#" -gt 0 ]; then' in run
    assert "signed-by=/usr/share/keyrings/debian-archive-keyring.gpg" in run
    assert "https://security.debian.org/debian-security %s-security main" in run
    assert "Dir::Etc::sourcelist=/tmp/agentforge-security.list" in run
    assert "Dir::Etc::sourceparts=-" in run
    assert "Dir::State::lists=/tmp/agentforge-apt-lists" in run
    assert run.count("APT::Update::Error-Mode=any") == 2
    assert "update || exit 1;" in run
    assert 'install -y --no-install-recommends --only-upgrade --no-remove "$@" || exit 1;' in run
    assert run.rindex("dpkg --compare-versions") < run.index("rm -rf ")
    assert "/tmp/agentforge-security.list /tmp/agentforge-apt-lists /var/lib/apt/lists/*" in run
    for unsafe in (
        "dist-upgrade",
        "apt-get upgrade",
        "--allow-downgrades",
        "--allow-unauthenticated",
        "trusted=yes",
        "|| true",
    ):
        assert unsafe not in run


# Controlled command model, not a replacement implementation of Debian versioning.
# Comparisons use only the explicitly ordered fixture versions below. Actual shell
# logic is extracted from Dockerfile; no real APT/dpkg or host package state is used.
_FAKE_SECURITY_COMMAND = r"""
import json, os, sys
from pathlib import Path
path = Path(os.environ['RF02_STATE'])
data = json.loads(path.read_text())
tool, args = sys.argv[1], sys.argv[2:]
data['calls'].append([tool, *args])
def save():
    path.write_text(json.dumps(data))
def stop(code):
    save()
    sys.exit(code)
if tool == 'dpkg-query':
    data['queries'] = data.get('queries', 0) + 1
    if data.get('query_failure_at') == data['queries']:
        stop(42)
    for name, row in data['packages'].items():
        entry = name + '|' + row['status'] + '|' + row['version']
        print(entry + '|extra' if name == data.get('malformed') else entry)
        if data.get('duplicate') == name:
            print(entry)
    stop(0)
if tool == 'dpkg':
    if len(args) == 2 and args[0] == '--validate-version':
        stop(1 if args[1] == data.get('invalid_version') else 0)
    if len(args) != 4 or args[0] != '--compare-versions' or args[2] != 'ge':
        stop(42)
    ranks = data['version_order']
    if args[1] not in ranks or args[3] not in ranks:
        stop(2)
    stop(0 if ranks[args[1]] >= ranks[args[3]] else 1)
if tool == 'apt-get':
    if 'update' in args:
        stop(42 if data.get('update_failure') else 0)
    if 'install' not in args:
        stop(42)
    if data.get('install_failure'):
        stop(42)
    selected = [v for v in args[args.index('install') + 1:] if not v.startswith('-')]
    data['selected'] = selected
    for name in selected:
        if name not in data['packages']:
            stop(42)
        data['packages'][name]['version'] = data['candidates'][name]
    for name, version in data.get('force_versions', {}).items():
        data['packages'][name]['version'] = version
    data['packages'].update(data.get('introduced_packages', {}))
    if data.get('remove_after'):
        data['packages'].pop(data['remove_after'], None)
    if data.get('bad_status_after'):
        data['packages'][data['bad_status_after']]['status'] = 'install ok half-configured'
    stop(42 if data.get('install_failure_after_apply') else 0)
if tool == 'rm':
    stop(0)  # Never delete host paths, even if a future extraction regresses.
stop(42)
"""


def _run_security_base(tmp_path, scenario):
    git = shutil.which("git")
    shell = (
        Path(git).parent.parent / "bin/sh.exe"
        if os.name == "nt" and git
        else Path(shutil.which("sh") or "missing-sh")
    )
    assert shell.is_file(), "POSIX shell unavailable: security behavior verification BLOCKED"
    work = tmp_path / "isolated security with spaces"
    work.mkdir()
    state = work / "state.json"
    state.write_text(json.dumps(scenario), encoding="utf-8")
    os_release = work / "os-release"
    os_release.write_text(f"ID=debian\nVERSION_CODENAME={scenario['release']}\n", encoding="utf-8")
    command = work / "fake-command.py"
    command.write_text(_FAKE_SECURITY_COMMAND, encoding="utf-8")
    binary = work / "bin"
    binary.mkdir()
    commands = {
        tool: [Path(sys.executable).as_posix(), command.as_posix(), tool]
        for tool in ("dpkg-query", "dpkg", "apt-get", "rm")
    }
    commands.update({tool: [f"/usr/bin/{tool}"] for tool in ("awk", "mkdir")})
    for tool, argv in commands.items():
        wrapper = binary / tool
        wrapper.write_text(
            "#!/bin/sh\nexec " + " ".join(map(shlex.quote, argv)) + ' "$@"\n',
            encoding="utf-8",
            newline="\n",
        )
        wrapper.chmod(0o700)
    run = _security_base_run((ROOT / "backend/Dockerfile").read_text(encoding="utf-8"))
    run = run.replace(". /etc/os-release;", '. "$RF02_OS_RELEASE";')
    run = run.replace("/tmp/agentforge-", '"$RF02_WORK"/agentforge-')
    run = run.replace("/var/lib/apt/lists/*", '"$RF02_WORK"/host-apt-lists/*')
    env = dict(
        os.environ,
        RF02_STATE=str(state),
        RF02_WORK=work.as_posix(),
        RF02_OS_RELEASE=os_release.as_posix(),
        RF02_BIN=binary.as_posix(),
    )
    preamble = (
        'RF02_BIN="$(/usr/bin/cygpath -u "$RF02_BIN")" || exit 1; ' if os.name == "nt" else ""
    )
    result = subprocess.run(
        [str(shell), "-c", preamble + 'PATH="$RF02_BIN"; export PATH; ' + run],
        cwd=work,
        env=env,
        capture_output=True,
        text=True,
        timeout=45,
    )
    return result, json.loads(state.read_text(encoding="utf-8")), work


@pytest.mark.parametrize(
    "case",
    [
        "bookworm-compliant",
        "bookworm-old",
        "trixie-compliant",
        "trixie-old",
        "all-old",
        "mixed",
        "optional-absent",
        "all-openssl-absent",
        "dependency-at-floor",
        "dependency-newer",
        "dependency-below-floor",
        "dependency-inconsistent-state",
        "zstd-absent",
        "query-fails",
        "post-query-fails",
        "inconsistent-state",
        "post-state",
        "apt-update-fails",
        "apt-install-fails",
        "apt-install-fails-after-apply",
        "post-insufficient",
        "post-removal",
        "downgrade",
        "unknown-release",
        "comparison-error",
        "duplicate",
        "zstd-insufficient",
        "zstd-removal",
    ],
)
def test_security_base_behavior(tmp_path, case):
    zstd_old, zstd_floor = "1.5.7+dfsg-1", "1.5.7+dfsg-1+deb13u1"
    ssl_old, ssl_floor, ssl_new = "3.5.9-1~deb13u1", "3.5.10-1~deb13u1", "3.5.11-1~deb13u1"
    targets = ["libssl3t64", "openssl", "openssl-provider-legacy"]
    packages = {name: {"status": "install ok installed", "version": ssl_floor} for name in targets}
    packages["libzstd1"] = {"status": "install ok installed", "version": zstd_floor}
    data = {
        "release": "trixie",
        "packages": packages,
        "calls": [],
        "candidates": dict.fromkeys(targets, ssl_floor),
    }
    data["candidates"]["libzstd1"] = zstd_floor
    data["version_order"] = {
        zstd_old: 0,
        zstd_floor: 1,
        ssl_old: 0,
        ssl_floor: 1,
        ssl_new: 2,
        "1.5.4+dfsg2-5": 0,
        "1.5.4+dfsg2-5+deb12u1": 1,
    }
    expected = []
    successful = case in {
        "bookworm-compliant",
        "bookworm-old",
        "trixie-compliant",
        "trixie-old",
        "all-old",
        "mixed",
        "optional-absent",
        "all-openssl-absent",
        "dependency-at-floor",
        "dependency-newer",
    }
    if case.startswith("bookworm"):
        data["release"] = "bookworm"
        packages["libzstd1"]["version"] = "1.5.4+dfsg2-5+deb12u1"
        data["candidates"]["libzstd1"] = "1.5.4+dfsg2-5+deb12u1"
        for name in targets:
            packages[name]["version"] = ssl_old
        if case == "bookworm-old":
            packages["libzstd1"]["version"] = "1.5.4+dfsg2-5"
            expected = ["libzstd1"]
    elif case in {"trixie-old", "all-old"}:
        for name in targets:
            packages[name]["version"] = ssl_old
        expected = targets.copy()
        if case == "all-old":
            packages["libzstd1"]["version"] = zstd_old
            expected.insert(0, "libzstd1")
    elif case in {"mixed", "downgrade"}:
        packages["libssl3t64"]["version"] = ssl_old
        packages["openssl"]["version"] = ssl_new
        expected = ["libssl3t64"]
        if case == "downgrade":
            data["force_versions"] = {"openssl": ssl_floor}
    elif case == "optional-absent":
        del packages["openssl"], packages["openssl-provider-legacy"]
        packages["libssl3t64"]["version"] = ssl_old
        expected = ["libssl3t64"]
    elif case == "all-openssl-absent":
        for name in targets:
            del packages[name]
    elif case.startswith("dependency-"):
        del packages["openssl-provider-legacy"]
        packages["libssl3t64"]["version"] = ssl_old
        expected = ["libssl3t64"]
        data["introduced_packages"] = {
            "openssl-provider-legacy": {
                "status": "install ok installed",
                "version": (
                    ssl_old
                    if case == "dependency-below-floor"
                    else ssl_new
                    if case == "dependency-newer"
                    else ssl_floor
                ),
            }
        }
        if case == "dependency-inconsistent-state":
            data["introduced_packages"]["openssl-provider-legacy"]["status"] = (
                "install ok half-configured"
            )
    elif case == "zstd-absent":
        del packages["libzstd1"]
    elif case == "unknown-release":
        data["release"] = "sid"
    elif case == "query-fails":
        data["query_failure_at"] = 1
    elif case == "inconsistent-state":
        packages["openssl"]["status"] = "deinstall ok config-files"
    elif case == "comparison-error":
        packages["openssl"]["version"] = "invalid-fixture-version"
    elif case == "duplicate":
        data["duplicate"] = "openssl"
    elif case != "trixie-compliant":
        packages["libssl3t64"]["version"] = ssl_old
        if case == "post-query-fails":
            data["query_failure_at"] = 2
        elif case == "post-state":
            data["bad_status_after"] = "libssl3t64"
        elif case == "apt-update-fails":
            data["update_failure"] = True
        elif case == "apt-install-fails":
            data["install_failure"] = True
        elif case == "apt-install-fails-after-apply":
            data["install_failure_after_apply"] = True
        elif case == "post-insufficient":
            data["candidates"]["libssl3t64"] = ssl_old
        elif case == "post-removal":
            data["remove_after"] = "openssl-provider-legacy"
        elif case == "zstd-insufficient":
            packages["libzstd1"]["version"] = zstd_old
            data["candidates"]["libzstd1"] = zstd_old
        elif case == "zstd-removal":
            data["remove_after"] = "libzstd1"
    glibc_floor = "2.36-9+deb12u15" if data["release"] == "bookworm" else "2.41-12+deb13u6"
    data["version_order"][glibc_floor] = 1
    for name in ("libc6", "libc-bin"):
        packages[name] = {"status": "install ok installed", "version": glibc_floor}
    original = json.loads(json.dumps(packages))
    result, final, work = _run_security_base(tmp_path, data)
    if case == "unknown-release":
        assert final["calls"] == []
    else:
        assert final["calls"] and final["calls"][0][0] == "dpkg-query", result.stderr
    assert (result.returncode == 0) == successful, (result.returncode, result.stdout, result.stderr)
    apt = [call for call in final["calls"] if call[0] == "apt-get"]
    if successful:
        assert final.get("selected", []) == expected
        assert len(apt) == (2 if expected else 0)
        assert final["queries"] == 2
        for name, row in original.items():
            if name == "libzstd1" or data["release"] == "trixie":
                assert f"security package verified: {data['release']} {name} " in result.stdout
                assert (
                    final["version_order"][final["packages"][name]["version"]]
                    >= data["version_order"][row["version"]]
                )
        if expected:
            source = (work / "agentforge-security.list").read_text()
            assert f"{data['release']}-security main" in source and "signed-by=" in source
            assert "--only-upgrade" in apt[1] and "--no-remove" in apt[1]
        if data["release"] == "bookworm":
            assert "not applicable to Debian bookworm" in result.stdout
            assert not any(ssl_floor in call for call in final["calls"])
        for name in targets:
            if name not in original and data["release"] == "trixie":
                assert f"security package absent: trixie {name}" in result.stdout
                assert name not in final.get("selected", [])
                if name in final["packages"]:
                    assert (
                        f"security package verified: trixie {name} "
                        f"{final['packages'][name]['version']}"
                    ) in result.stdout
                else:
                    assert f"security package final absent: trixie {name}" in result.stdout
    else:
        assert not any(call[0] == "rm" for call in final["calls"])
        if case in {
            "query-fails",
            "inconsistent-state",
            "comparison-error",
            "duplicate",
            "unknown-release",
            "zstd-absent",
        }:
            assert not apt
        if case == "apt-update-fails":
            assert len(apt) == 1
        if case in {"apt-install-fails", "apt-install-fails-after-apply"}:
            assert len(apt) == 2 and final["queries"] == 1
        if case in {
            "post-query-fails",
            "post-state",
            "post-insufficient",
            "post-removal",
            "downgrade",
            "zstd-insufficient",
            "zstd-removal",
            "dependency-below-floor",
            "dependency-inconsistent-state",
        }:
            assert len(apt) == 2 and final["queries"] == 2
    if case.startswith("dependency-"):
        assert "openssl-provider-legacy" not in final["selected"]


@pytest.mark.parametrize(
    ("release", "case", "selected", "apt_attempts", "exit_code"),
    [
        ("bookworm", "compliant", [], 0, 0),
        ("bookworm", "both-old", ["libc6", "libc-bin"], 2, 0),
        ("trixie", "compliant", [], 0, 0),
        ("trixie", "both-old", ["libc6", "libc-bin"], 2, 0),
        ("trixie", "libc6-old", ["libc6"], 2, 0),
        ("trixie", "libc-bin-old", ["libc-bin"], 2, 0),
        ("bookworm", "newer", [], 0, 0),
        ("trixie", "newer-candidate", ["libc6"], 2, 0),
        ("bookworm", "missing-libc6", [], 0, 1),
        ("trixie", "missing-libc-bin", [], 0, 1),
        ("trixie", "duplicate", [], 0, 1),
        ("trixie", "bad-status", [], 0, 1),
        ("trixie", "malformed", [], 0, 1),
        ("trixie", "invalid-version", [], 0, 1),
        ("trixie", "comparison-error", [], 0, 2),
        ("trixie", "update-failure", [], 1, 1),
        ("trixie", "install-failure", [], 2, 1),
        ("bookworm", "below-floor-after", ["libc6"], 2, 1),
        ("trixie", "removed-after", ["libc6"], 2, 1),
        ("trixie", "downgraded-after", ["libc6"], 2, 1),
        ("trixie", "combined", ["libc6", "libc-bin", "libzstd1", "libssl3t64", "openssl"], 2, 0),
        ("sid", "unknown-release", [], 0, 1),
    ],
)
def test_glibc_security_base_behavior(tmp_path, release, case, selected, apt_attempts, exit_code):
    old, floor, newer = (
        ("2.36-9+deb12u14", "2.36-9+deb12u15", "2.36-9+deb12u16")
        if release == "bookworm"
        else ("2.41-12+deb13u5", "2.41-12+deb13u6", "2.41-12+deb13u7")
    )
    zstd_old = "1.5.7+dfsg-1"
    zstd_floor = "1.5.4+dfsg2-5+deb12u1" if release == "bookworm" else "1.5.7+dfsg-1+deb13u1"
    ssl_old, ssl_floor = "3.5.9-1~deb13u1", "3.5.10-1~deb13u1"
    candidates = {"libc6": floor, "libc-bin": floor, "libzstd1": zstd_floor}
    packages = {
        name: {"status": "install ok installed", "version": version}
        for name, version in candidates.items()
    }
    data = {
        "release": release,
        "packages": packages,
        "calls": [],
        "candidates": candidates,
        "version_order": {
            old: 0,
            floor: 1,
            newer: 2,
            zstd_old: 0,
            zstd_floor: 1,
            ssl_old: 0,
            ssl_floor: 1,
        },
    }
    if case in {"both-old", "combined"}:
        packages["libc6"]["version"] = old
        packages["libc-bin"]["version"] = old
    elif case == "libc-bin-old":
        packages["libc-bin"]["version"] = old
    elif apt_attempts:
        packages["libc6"]["version"] = old

    if case == "combined":
        packages["libzstd1"]["version"] = zstd_old
        for name in ("libssl3t64", "openssl"):
            packages[name] = {"status": "install ok installed", "version": ssl_old}
            candidates[name] = ssl_floor
    elif case == "newer":
        for name in ("libc6", "libc-bin"):
            packages[name]["version"] = newer
    elif case == "newer-candidate":
        candidates["libc6"] = newer
    elif case.startswith("missing-"):
        del packages[case.removeprefix("missing-")]
    elif case == "duplicate":
        data["duplicate"] = "libc6"
    elif case == "bad-status":
        packages["libc-bin"]["status"] = "install ok half-configured"
    elif case == "malformed":
        data["malformed"] = "libc6"
    elif case == "invalid-version":
        packages["libc6"]["version"] = data["invalid_version"] = "missing-leading-digit"
    elif case == "comparison-error":
        packages["libc6"]["version"] = "2.41-12+unranked"
    elif case == "update-failure":
        data["update_failure"] = True
    elif case == "install-failure":
        data["install_failure"] = True
    elif case == "below-floor-after":
        candidates["libc6"] = old
    elif case == "removed-after":
        data["remove_after"] = "libc-bin"
    elif case == "downgraded-after":
        packages["libc-bin"]["version"] = newer
        data["force_versions"] = {"libc-bin": floor}

    result, final, work = _run_security_base(tmp_path, data)
    assert result.returncode == exit_code, (result.stdout, result.stderr)
    assert final.get("selected", []) == selected
    apt = [call for call in final["calls"] if call[0] == "apt-get"]
    assert len(apt) == apt_attempts
    if apt:
        assert (work / "agentforge-security.list").read_text().strip() == (
            "deb [signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] "
            f"https://security.debian.org/debian-security {release}-security main"
        )
    if selected:
        assert apt[1][-len(selected) :] == selected
    if exit_code:
        assert not any(call[0] == "rm" for call in final["calls"])
        if case.endswith("-after"):
            assert final["queries"] == 2
        if case == "unknown-release":
            assert final["calls"] == []
        if case == "comparison-error":
            assert ["dpkg", "--compare-versions", "2.41-12+unranked", "ge", floor] in final["calls"]
    else:
        assert final["queries"] == 2
        for name, row in packages.items():
            version = candidates[name] if name in selected else row["version"]
            assert final["packages"][name]["version"] == version
            assert f"security package verified: {release} {name} {version}\n" in result.stdout


def test_migration_success_is_required_for_every_business_role(compose):
    services = compose["services"]
    migrate = services["migrate"]
    assert migrate["command"] == ["alembic", "upgrade", "head"]
    assert migrate["restart"] == "no"
    assert migrate["depends_on"]["db"]["condition"] == "service_healthy"
    for role in BUSINESS:
        assert services[role]["depends_on"]["migrate"]["condition"] == (
            "service_completed_successfully"
        )
    for role in ("migrate", "celery_beat"):
        assert services[role]["healthcheck"] == {"disable": True}
    assert "healthcheck" not in services["app"]  # Inherits status-aware image probe.
    for role, probe in [("celery_worker", "worker"), ("flower", "flower")]:
        check = services[role]["healthcheck"]
        assert check["test"] == ["CMD", "python", "-m", "app.services.operational_probe", probe]
        assert check["timeout"] == "10s" and check["interval"] == "30s"
    front = services["frontend"]["healthcheck"]
    assert front["test"][:3] == ["CMD", "bun", "-e"]
    assert "AbortSignal.timeout(5000)" in front["test"][3] and "r.ok" in front["test"][3]
    assert front["timeout"] == "10s"
    backend = (ROOT / "backend/Dockerfile").read_text(encoding="utf-8")
    assert "CMD python -m app.services.operational_probe api" in backend
    assert "--timeout=10s" in backend


def test_authenticated_infrastructure_probes(compose):
    services = compose["services"]
    postgres = services["db"]["healthcheck"]["test"]
    assert postgres[:2] == ["CMD", "pg_isready"]
    assert postgres[postgres.index("-h") + 1] == "127.0.0.1"
    assert postgres[postgres.index("-d") + 1] == services["db"]["environment"]["POSTGRES_DB"]
    redis = services["redis"]
    assert (
        redis["environment"]["REDIS_PASSWORD"]
        == compose["x-production-environment"]["REDIS_PASSWORD"]
    )
    probe = redis["healthcheck"]["test"]
    assert probe[0] == "CMD-SHELL"
    assert 'REDISCLI_AUTH="$$REDIS_PASSWORD"' in probe[1]
    assert '&& [ "$$reply" = "PONG" ]' in probe[1]
    assert '"$$REDIS_PORT"' in probe[1]
    assert "echo" not in probe[1] and " -a " not in probe[1]


def test_networks_storage_and_exposure(compose):
    assert compose["networks"] == {
        "backend-internal": {"driver": "bridge", "internal": True},
        "provider-egress": {"driver": "bridge", "internal": False},
    }
    assert compose["volumes"] == {"media_data": None, "postgres_data": None, "redis_data": None}
    for role, service in compose["services"].items():
        assert "container_name" not in service and "privileged" not in service
        expected = (
            {"backend-internal", "provider-egress"}
            if role in {"app", "celery_worker"}
            else {"backend-internal"}
        )
        assert set(service["networks"]) == expected
        if role in {"app", "celery_worker"}:
            assert service["networks"]["provider-egress"]["gw_priority"] == 1
        assert not any(mount.startswith((".", "/")) for mount in service.get("volumes", []))
    services = compose["services"]
    assert (
        services["app"]["volumes"]
        == services["celery_worker"]["volumes"]
        == ["media_data:/app/media"]
    )
    assert services["db"]["volumes"] == ["postgres_data:/var/lib/postgresql/data"]
    assert services["redis"]["volumes"] == ["redis_data:/data"]
    assert "ports" not in services["db"] and "ports" not in services["redis"]
    for role in ("app", "frontend", "flower"):
        assert "BIND_HOST:-127.0.0.1}" in services[role]["ports"][0]
        assert "HOST_PORT:-" in services[role]["ports"][0]
    frontend = services["frontend"]
    assert frontend["environment"]["BACKEND_URL"] == "http://app:8000"
    assert frontend["environment"]["COOKIE_SECURE"] == "${COOKIE_SECURE:-true}"
    assert not any("PASSWORD" in name or "KEY" in name for name in frontend["build"]["args"])


@pytest.fixture
def fake_deployment(tmp_path):
    make = shutil.which("make")
    if os.name == "nt":
        git = shutil.which("git")
        shell = Path(git).parent.parent / "bin/sh.exe" if git else None
    else:
        shell = Path(shutil.which("sh")) if shutil.which("sh") else None
    if not make or not shell or not shell.is_file():
        pytest.skip(
            "GNU Make/POSIX shell unavailable; executable flow NOT RUN (static checks remain)"
        )
    work = tmp_path / "isolated deployment with spaces"
    work.mkdir()
    private = work / ".env.prod.offline"
    private.write_text("# synthetic file: fake Docker never reads it\n", encoding="utf-8")
    log = work / "calls.log"
    mock = work / "fake-docker"
    mock.write_text(
        """#!/bin/sh
set -eu
printf '%s|' "$@" >> "$FAKE_LOG"
printf '\\n' >> "$FAKE_LOG"
case "$*" in
  'compose version --short') printf '%s\\n' "${FAKE_VERSION:-2.33.1}"; exit 0;;
esac
case "$*" in
  *"${FAKE_FAIL:-never-match-this-step}"*) exit 42;;
esac
case "$*" in
  *'config --images') printf '%s\\n' "agentforge/$PROD_PROJECT-backend:$RELEASE_ID" "agentforge/$PROD_PROJECT-frontend:$RELEASE_ID" 'synthetic-postgres' 'synthetic-redis';;
  *'ps --status running --quiet migrate') if [ "${FAKE_RUNNING:-0}" = 1 ]; then echo synthetic-running-migrate; fi;;
esac
""",
        encoding="utf-8",
        newline="\n",
    )
    mock.chmod(0o700)

    def run(
        target="prod", *, fail="never-match-this-step", version="2.33.1", running="0", **values
    ):
        log.unlink(missing_ok=True)
        env = dict(
            os.environ,
            FAKE_LOG=str(log),
            FAKE_FAIL=fail,
            FAKE_VERSION=version,
            FAKE_RUNNING=running,
        )
        inputs = {
            "PROD_PROJECT": "agentforge-prod-offline",
            "RELEASE_ID": "r1",
            "PROD_ENV_FILE": private.as_posix(),
            "PROD_DOCKER": mock.as_posix(),
            "SHELL": shell.as_posix(),
        } | values
        result = subprocess.run(
            [
                make,
                "--no-print-directory",
                "-f",
                str(ROOT / "Makefile"),
                target,
                *(f"{name}={value}" for name, value in inputs.items()),
            ],
            cwd=work,
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        calls = (
            [line.rstrip("|").split("|") for line in log.read_text().splitlines()]
            if log.exists()
            else []
        )
        return result, calls

    return run, private


@pytest.mark.parametrize("target", ["prod", "docker-prod"])
def test_executable_startup_sequence_uses_selected_images_and_fresh_gate(fake_deployment, target):
    run, private = fake_deployment
    result, calls = run(target)
    assert result.returncode == 0, result.stderr
    actions = [" ".join(call) for call in calls]
    stop = next(i for i, item in enumerate(actions) if " stop app " in item)
    remove = next(i for i, item in enumerate(actions) if " rm --force migrate" in item)
    up = next(i for i, item in enumerate(actions) if " up --detach --no-build --pull never" in item)
    preflight = next(i for i, call in enumerate(calls) if "run" in call)
    query = next(i for i, call in enumerate(calls) if "ps" in call)
    assert query < preflight < stop < remove < up
    assert all(i < preflight for i, call in enumerate(calls) if call[:2] == ["image", "inspect"])
    preflight_call = calls[preflight]
    assert preflight_call[preflight_call.index("run") :] == [
        "run",
        "--rm",
        "--no-deps",
        "--pull",
        "never",
        "-T",
        "migrate",
        "python",
        "-c",
        "from app.core.config import settings; print('CONFIGURATION_VALID')",
    ]
    assert "--build" not in preflight_call and "alembic" not in preflight_call
    assert any("image inspect" in item for item in actions[:stop])
    assert any("config --quiet" in item for item in actions[:stop])
    for call in calls:
        if call[:2] == ["compose", "version"] or call[:2] == ["image", "inspect"]:
            continue
        assert call[call.index("--project-name") + 1] == "agentforge-prod-offline"
        assert Path(call[call.index("--env-file") + 1]).resolve() == private.resolve()
    assert not any("--build" in call or "exec" in call or "sleep" in call for call in calls)


@pytest.mark.parametrize(
    "failure", ["config --quiet", "image inspect", " ps ", " run ", " stop ", " rm ", " up "]
)
def test_deployment_failure_propagates_without_followup(fake_deployment, failure):
    run, _ = fake_deployment
    result, calls = run(fail=failure)
    assert result.returncode != 0
    assert failure.strip() in " ".join(calls[-1])
    assert not any("restart" in call for call in calls)


@pytest.mark.parametrize("target", ["prod", "docker-prod"])
def test_failed_settings_preflight_cannot_stop_existing_business(fake_deployment, target):
    run, _ = fake_deployment
    result, calls = run(target, fail=" run ")
    assert result.returncode != 0
    assert "run" in calls[-1] and "migrate" in calls[-1]
    assert not any("stop" in call or "rm" in call or "up" in call for call in calls)


@pytest.mark.parametrize(
    "values",
    [
        {"PROD_PROJECT": ""},
        {"PROD_PROJECT": "agentforge"},
        {"PROD_PROJECT": "agentforge-prod-X"},
        {"PROD_PROJECT": "agentforge-prod-a;echo unsafe"},
        {"RELEASE_ID": ""},
        {"RELEASE_ID": "latest"},
        {"RELEASE_ID": "dev"},
        {"RELEASE_ID": "r/1"},
        {"PROD_ENV_FILE": "backend/.env"},
        {"PROD_ENV_FILE": "backend/.env.prod.example"},
        {"PROD_ENV_FILE": "backend/.env.prod.missing"},
    ],
)
def test_invalid_identity_or_input_rejected_before_docker(fake_deployment, values):
    run, _ = fake_deployment
    result, calls = run(**values)
    assert result.returncode != 0
    assert calls == []


@pytest.mark.parametrize("version", ["2.32.9", "2.33.0", "broken"])
def test_unsupported_compose_rejected_before_deployment_changes(fake_deployment, version):
    run, _ = fake_deployment
    result, calls = run(version=version)
    assert result.returncode != 0
    assert calls == [["compose", "version", "--short"]]


def test_running_migration_is_not_removed(fake_deployment):
    run, _ = fake_deployment
    result, calls = run(running="1")
    assert result.returncode != 0
    assert not any(
        "run" in call or "stop" in call or "rm" in call or "up" in call for call in calls
    )


def test_preflight_has_no_private_media_or_separate_settings_implementation(compose):
    migrate = compose["services"]["migrate"]
    assert "volumes" not in migrate
    assert migrate["environment"] == compose["x-production-environment"]
    assert migrate["environment"]["ENVIRONMENT"] == "production"
    assert migrate["image"] == compose["services"]["app"]["image"]
    assert "build" not in migrate and migrate["pull_policy"] == "never"
    flower = compose["services"]["flower"]["environment"]
    assert flower["FLOWER_BASIC_AUTH"] == (
        compose["x-production-environment"]["FLOWER_USER"]
        + ":"
        + compose["x-production-environment"]["FLOWER_PASSWORD"]
    )


def test_each_release_update_removes_previous_migration_gate(fake_deployment):
    run, _ = fake_deployment
    for release in ("r1", "r2"):
        result, calls = run(RELEASE_ID=release)
        assert result.returncode == 0, result.stderr
        assert any(call[-3:] == ["rm", "--force", "migrate"] for call in calls)
        assert any(
            f"agentforge/agentforge-prod-offline-backend:{release}" in call for call in calls
        )
        assert calls[-1][-5:] == ["up", "--detach", "--no-build", "--pull", "never"]


@pytest.mark.parametrize("failure", [" pull ", " build "])
def test_build_failure_stops_artifact_preparation(fake_deployment, failure):
    run, _ = fake_deployment
    result, calls = run("docker-prod-build", fail=failure)
    assert result.returncode != 0
    assert failure.strip() in calls[-1]
    assert not any("up" in call or "stop" in call for call in calls)


@pytest.mark.parametrize(
    "target",
    ["prod-down", "docker-prod-down", "prod-logs", "docker-prod-logs", "docker-prod-build"],
)
def test_stop_logs_and_build_targets_are_scoped_and_non_destructive(fake_deployment, target):
    run, _ = fake_deployment
    result, calls = run(target)
    assert result.returncode == 0, result.stderr
    assert not any("up" in call or "--volumes" in call or "-v" in call for call in calls)
    if target == "docker-prod-build":
        assert calls[-2][-3:] == ["pull", "db", "redis"]
        assert calls[-1][-4:] == ["build", "--pull", "app", "frontend"]
    else:
        assert calls[-1][-1:] == ["down"] if "down" in target else calls[-1][-2:] == ["logs", "-f"]


def test_atomic6_private_context_static_contract(tmp_path):
    from pathlib import PurePosixPath

    marker_paths = {
        "private/.env.production",
        "tmp/media/marker.txt",
        "data/private.txt",
        "nested/.cache/marker.txt",
        "work/.venv/marker.txt",
        "certs/private.key",
        "backups/synthetic.tar.gz",
        "nested/local.sqlite3",
    }
    for marker in marker_paths:
        path = tmp_path / marker
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("synthetic exclusion marker", encoding="utf-8")

    for context in ("backend", "frontend"):
        rules = (ROOT / context / ".dockerignore").read_text(encoding="utf-8").splitlines()
        exclusions = [rule[3:] for rule in rules if rule.startswith("**/")]
        for marker in marker_paths:
            parts = PurePosixPath(marker).parts
            assert any(PurePosixPath(part).match(rule) for part in parts for rule in exclusions), (
                marker
            )
    backend = (ROOT / "backend/Dockerfile").read_text(encoding="utf-8")
    assert "COPY . /app" not in backend
    assert "COPY app /app/app" in backend
    assert "COPY alembic /app/alembic" in backend
    assert "COPY cli /app/cli" in backend


def test_backend_copy_sources_exist():
    import json
    import shlex

    context = ROOT / "backend"
    missing = []
    for line in (context / "Dockerfile").read_text(encoding="utf-8").splitlines():
        instruction, _, operands = line.strip().partition(" ")
        if instruction.upper() != "COPY":
            continue
        flags = []
        while operands.startswith("--"):
            flag, _, operands = operands.partition(" ")
            flags.append(flag)
            operands = operands.lstrip()
        if any(flag.startswith("--from=") for flag in flags):
            continue
        paths = json.loads(operands) if operands.startswith("[") else shlex.split(operands)
        for source in paths[:-1]:
            if not (context / source).exists():
                missing.append(source)
    assert not missing, f"Missing backend COPY sources: {missing}"
