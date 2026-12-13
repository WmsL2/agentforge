# Security Remediation 04 — orjson dependency migration

## CI evidence

PR #54 CI #236 recorded 18 successful jobs and one failure. Security Scan exited with four known vulnerabilities in `orjson 3.12.0` and listed no fixed versions. The affected advisory IDs were `PYSEC-2026-4403`, `PYSEC-2026-4404`, `PYSEC-2026-4405` and `PYSEC-2026-4406`. [Security Scan job](https://github.com/WmsL2/agentforge/actions/runs/48928799781/job/150485703303)

The clean review baseline was `99b4d402941bd28f85afaff18d8cacc1361d9ba6` with tree `c676adb98dc4d69c8676555fcea4241833ecc722`. The dependency inputs were identical to main at `2b46d3ebbbbc804ac74579f529f8c0cb88da5dd5`, so the affected dependency predated Atomic 3.

## Dependency review and migration

The project manifest had no direct `orjson` requirement. A source search of `backend/app`, `backend/cli` and `backend/tests` found no references to it. The original lock recorded exactly two incoming dependency edges.

```text
langgraph 1.2.11 -> langgraph-sdk 0.4.8 -> orjson 3.12.0
langchain-core 1.5.5 -> langsmith 0.11.0 -> orjson 3.12.0 (except PyPy)
```

The upstream migrations retain the current framework versions. LangGraph 1.2.11 allows SDK versions `>=0.4.2,<0.5.0`, and LangChain Core 1.5.5 allows LangSmith versions `>=0.3.45,<1.0.0`. SDK 0.4.16 and LangSmith 0.16.12 each require Python 3.11 or later and publish platform-independent Python wheels. Both require `meteorjson>=3.13.0`, with the non-PyPy marker on LangSmith's edge. The new uv constraints use these two SDK versions as minimums. [LangGraph SDK migration](https://github.com/langchain-ai/langgraph/releases/tag/sdk%3D%3D0.4.16), [LangSmith migration in 0.16.11](https://github.com/langchain-ai/langsmith-python/releases/tag/v0.16.11), [LangSmith 0.16.12](https://github.com/langchain-ai/langsmith-python/releases/tag/v0.16.12), [SDK distribution](https://pypi.org/project/langgraph-sdk/0.4.16/), [LangSmith distribution](https://pypi.org/project/langsmith/0.16.12/)

| Locked package | Before | After |
|---|---|---|
| `langgraph-sdk` | 0.4.8 | 0.4.16 |
| `langsmith` | 0.11.0 | 0.16.12 |
| `orjson` | 3.12.0 | Removed |
| `meteorjson` | Absent | 3.13.0 |

Targeted uv resolution used the existing lockfile and the official PyPI index. LangSmith's HTTP client edge changed from `httpx` to `httpx2` (`>=2,<3` in the published metadata). Both packages were already locked and the resolved `httpx2` stayed at 2.13.0. A parsed TOML comparison found every other package record identical, including LangGraph 1.2.11, LangChain Core 1.5.5, LangChain OpenAI 1.5.1, LangGraph Checkpoint 4.2.0, LangGraph Prebuilt 1.1.0 and MCP 2.2.0.

The Dockerfile uses `python:3.12-slim` and `uv sync --frozen --no-dev`. The official `meteorjson 3.13.0` release requires Python 3.10 or later and publishes CPython 3.12 wheels for Windows, macOS and manylinux, including Linux x86-64 and aarch64. The lock records official PyPI distribution URLs and hashes. Local installation verified the Windows path. [meteorjson distribution and wheel inventory](https://pypi.org/project/meteorjson/3.13.0/#files)

## Local acceptance

Validation used uv 0.12.5 and a separate Windows CPython 3.12.10 environment outside the repository. `uv lock --check`, `uv sync --frozen --dev`, `uv sync --check --frozen --dev` and `uv pip check` succeeded. The parsed lock contained zero `orjson` package records or dependency edges. The installed environment had zero `orjson` distribution records or package requirements and Python could not resolve an `orjson` module. Imports of the two SDKs, `meteorjson`, the demo business composition and the production LangGraph runner succeeded. A standard JSON round trip preserved the Unicode and nested values.

| Check | Result |
|---|---|
| Offline demo business suite | 343 passed |
| In-memory LangGraph + MCP + native refund | 2 passed, covering default denial and controlled commit/replay |
| Existing offline backend selection | 1636 passed, 150 Pydantic deprecation warnings |
| Ruff lint | Passed |
| Ruff format check | 547 files already formatted |
| `pip-audit --progress-spinner=off` | Exit 0, no known vulnerabilities found in audited packages |

The scan used the CI command's default PyPI vulnerability service and pip-audit 2.10.1 without advisory exclusions. The tool reported one skipped distribution, `agentforge 0.13.0`, because that local project distribution could not be found on PyPI. CI #236 previously reported four known vulnerabilities in one package. The local scan found zero across its audited inventory.

The broader regression used the existing offline test selection with the anyio plugin and synthetic local configuration. The two in-memory cases are also part of the 343-test demo suite. [Offline test selection](../v0.13/atomic6-security-hardening.md#final-backend-verification-and-exact-local-commands)

## Validation limits and follow-up

CI #236 recorded 2063 backend passes with 138 skips, 1054 frontend passes, 42 Playwright passes and 345 dedicated Atomic 3 passes. The local rerun covered the Windows offline backend selection and the demo and in-memory scenarios. Linux container runtime, real PostgreSQL, Redis, Celery, external model providers, frontend and browser suites, and hosted PR CI remain unverified for this lock change. Atomic 3 source, tests and CI configuration are unchanged.

Trail of Bits commits to publishing security patches for `meteorjson` through May 31, 2027. Review a long-term supported replacement before that date. This remediation addresses the identified dependency and the observed audit findings. Existing risk acceptance retains its original scope and duration. [Trail of Bits advisory](https://blog.trailofbits.com/2026/12/10/unpatched-critical-vulnerabilities-in-orjson/)
