# AgentForge v0.13 — Atomic 8: Integration & Release
## Stage 1 — Integration & Security Audit

Audit date: 2026-12-02 (Asia/Shanghai). Target: **AgentForge v0.13.0 - Engineering Hardening**.
Status: **Stage 1 audit report prepared for review; release readiness not declared.**
Only this report is added. All implementation, version, dependency, CI and publication proposals below are unexecuted.

## 1. Baseline

Read-only baseline matched before work:

| Surface | Verified value |
| --- | --- |
| Repository | https://github.com/WmsL2/agentforge |
| Local repository | D:\agent_project\agentforge |
| Branch | main |
| HEAD / main / origin/main | `4eab6a2d196633814be12e32d519c0ebfdc126cf` |
| HEAD tree | `db012223c67d1dfca6d7f48ce295e0abe8668d10` |
| Peeled v0.12.0 | `6e4cca6bc188d829bc09431080b08ad86e37f3fb` |
| Initial worktree / staging | Clean / empty |
| Initial git diff --check | PASS |

Atomic 1–7 COMPLETE, PR #46 MERGED and PR CI #217 SUCCESS are the supplied maintainer baseline. Main #218 jobs/logs and commit were independently read using the authorized read-only GitHub connector. PR #217 was not independently re-read in this audit; label its evidence maintainer-supplied, ChatGPT-verified. No pull/fetch/switch/reset/stash or Git mutation was performed.

Read scope included AGENTS.md, roadmap/amendment, all seven v0.13 Atomic reports, v0.12 integration/release records, README, SECURITY, ENV_VARS, deployment/security/recovery/demo guides, CI, both Dockerfiles, both dependency manifests/locks, version tests, application/CLI version consumers and implementation/tests underlying the matrix. Historical report headers are not acceptance evidence by themselves.

## 2. Maintainer-approved Release Scope

The [2026-11-26 roadmap acceptance amendment](roadmap.md) defines an engineering-practice, portfolio, technical-demo and interview-preparation release. The Web Engineering Foundation supplies authentication, administration and the application shell; Agent Platform Core supplies Workspace authorization, durable workflows, Knowledge/RAG and their integration.

Mandatory future gates remain final source review, appropriate regressions, security disposition, consistent metadata, release documentation and maintainer-controlled publication. Commercial production deployment, complete production staging and full disaster-recovery drills are **not default release blockers** under this amendment. Their evidence stays NOT RUN, not PASS. A real defect affecting the portfolio use case must still be fixed or explicitly resolved; no new active P0 was established by this source audit. Production behavior was not certified.

## 3. A1–A7 Integration Matrix

Evidence codes are defined in section 5. Source references in section 4 are repository-relative baseline paths and one-based source anchors; multiple anchors refer to distinct checks, not a claim that an entire file was executed.

| Atomic | Integrated outcome checked against actual source | Evidence and boundary |
| --- | --- | --- |
| A1 | Original 4 P0 / 17 P1 / 9 P2 inventory and amended release scope | All 30 rows reconciled below; original severity retained |
| A2 | Explicit environment selection, capability-aware production validation, escaped DB/Redis URLs, canonical Celery broker/results, sanitized errors | config.py and test_config.py; C1 unit evidence; actual private production settings NOT RUN |
| A3 | One versioned backend-role image, migration-success dependency, project-scoped resources, explicit provider egress | Compose/Makefile/Dockerfiles plus C1 contract tests; T218 builds backend only; complete production Compose NOT RUN |
| A4 | Healthy/live/ready separation, bounded role probes, configured versus connected, protected metrics, request IDs and handler/Celery redaction | health services/routes, operational_probe.py, metrics.py, middleware.py, logging.py; C1 tests; metrics are process-local |
| A5 | Existing Claim/Lease/Fencing recovery, approval/checkpoint continuity; preview-only reconciliation and transaction-aware file cleanup; paired recovery runbook | workflow background executor/durability/recovery_scanner and repository run/claim; C4 real PostgreSQL jobs; no full restore drill or exactly-once external-side-effect claim |
| A6 | JWT/session and Workspace enforcement, private files, bounded uploads/parsing/agent turns, browser origin/cookie controls, context exclusions and vulnerability policy | security.py/session.py, workspace/authorization.py, file_upload.py, middleware.py, document_parser.py, frontend proxies; C1/C5; deployment limits remain |
| A7 | Real login for three Workspace roles, connected browser-to-worker/Knowledge/workflow paths and independent DB verification | C2/C3; deterministic provider over HTTP; no commercial provider or manual local demo claim |

Cross-Atomic boundaries: request transaction owns file commit; successful flush is not a committed file/DB transaction. Cleanup after failed metadata creation follows successful rollback, and ambiguous outer commit retains files. Knowledge reconciliation is a read-only candidate preview. Workflow fencing does not promise exactly-once provider effects. Refresh rotation uses row locking and persistence checks; access tokens and existing WebSocket sessions are not universally revoked immediately. Main PostgreSQL storage does not prove that every transitive library avoids SQLite.

## 4. Original Finding Disposition Matrix

Every original finding appears exactly once. “VERIFIED” is limited to the evidence layer shown. A source fix and successful dedicated CI are not a production deployment PASS. C1 aggregate success confirms the suite ran; test function/source inspection identifies coverage without claiming individual results absent from logs.

| ID | Original problem | Atomic | Current implementation / source position | Executed evidence | Environment / layer | Disposition | Remaining limits | Stage 2 need |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P0-01 | API Celery URLs omitted Redis authentication | A2/A3 | backend/app/core/config.py:282,290,430; docker-compose.prod.yml:4–31 | C1; C3 connected job | Source/unit + CI deterministic integration | IMPLEMENTED — RUNTIME NOT RUN | Production authenticated API/Worker/result path remains NOT RUN | No source change; retain runtime boundary |
| P0-02 | Backend roles could use different/missing images | A3 | docker-compose.prod.yml:23–31,63; Makefile:190–198 | C1; T218 | Static shared image contract + backend CI build | IMPLEMENTED — RUNTIME NOT RUN | All effective production role image IDs not inspected | Docs; security rebuild candidate |
| P0-03 | Internal-only network blocked provider egress | A3/A6 | docker-compose.prod.yml:51–52,126–127,215–218 | C1; C3 | Static topology + deterministic CI provider HTTP | IMPLEMENTED — RUNTIME NOT RUN | CI loopback is not production Compose DNS/TLS/egress; bridge is not egress firewall | Docs only; optional deployment validation |
| P0-04 | Fixed sleep/migrate after business startup | A3 | Makefile:190–198; docker-compose.prod.yml:31,63–72 | C1 | Static/unit mocked orchestration | IMPLEMENTED — RUNTIME NOT RUN | Real Compose cold-start and failed migration gating NOT RUN | No source defect established |
| P1-01 | Development/production environment crossover | A2/A3 | backend/app/core/config.py:118,358; Makefile:167–187 | C1 | Settings unit + static file selection | VERIFIED | Private production config not read or rendered | No |
| P1-02 | Incomplete production secret/capability checks | A2 | backend/app/core/config.py:358–444; backend/tests/core/test_config.py:211,243 | C1 | Synthetic positive/negative unit tests | VERIFIED | Validation does not establish secret entropy or provider connectivity | No |
| P1-03 | Unescaped credentials in DB/Redis/Celery URLs | A2 | backend/app/core/config.py:209–219,282,430; backend/tests/core/test_config.py:274,327,351 | C1 | Reserved-character consumer/round-trip unit tests | VERIFIED | No private credentials or production network check | No |
| P1-04 | Worker/Beat could retain local Settings | A2/A3 | docker-compose.prod.yml:4–31; backend/tests/core/test_config.py:504 | C1 | Role environment source/unit contract | IMPLEMENTED — RUNTIME NOT RUN | Effective running role settings not inspected | Docs boundary only |
| P1-05 | Fixed container/resource names collided | A3 | docker-compose.prod.yml:23–24,203,215–229; Makefile:167–187 | C1 | Project-scoped resource static/mocked tests | IMPLEMENTED — RUNTIME NOT RUN | Two-project coexistence not run | Docs boundary only |
| P1-06 | HTTP health probe ignored status | A4 | backend/app/services/operational_probe.py:13; backend/tests/core/test_operational_observability.py:261 | C1 | Bounded status/timeout unit tests | VERIFIED | Live production failure injection NOT RUN | No |
| P1-07 | Non-HTTP roles inherited API healthcheck | A4 | docker-compose.prod.yml:72,130,149,167; backend/app/services/operational_probe.py:22 | C1 | Role-specific source and probe unit tests | IMPLEMENTED — RUNTIME NOT RUN | Worker own-node pong/Flower health implemented; Beat deliberately disabled, migrate exit-code; effective container inspect NOT RUN | No |
| P1-08 | Production frontend healthcheck missing | A4 | docker-compose.prod.yml:194–195; backend/tests/core/test_operational_observability.py:359 | C1 | Bun bounded-fetch contract tests | IMPLEMENTED — RUNTIME NOT RUN | Production frontend image/container probe NOT RUN | No |
| P1-09 | Configured mistaken for connected | A4 | backend/app/services/health.py:94; frontend/src/app/[locale]/(dashboard)/admin/system/page.tsx | C1; C3 | Source/unit health semantics; separate CI connectivity | VERIFIED | Configured worker/provider capability is not a connectivity PASS | Docs preserve distinction |
| P1-10 | Readiness leaked raw exceptions | A2/A4 | backend/app/services/health.py:40,72; backend/app/core/config.py:444 | C1 | Synthetic error/redaction unit tests | VERIFIED | No guarantee of universal sensitive-data redaction | No |
| P1-11 | Minimal operational metrics absent | A4 | backend/app/api/routes/v1/health.py:70; backend/app/core/metrics.py:7 | C1 | API-key/access/cardinality unit tests | VERIFIED | Counters are process-local, nonpersistent; no fleet aggregation/SLA claim | Docs clarify scope |
| P1-12 | Root-only logging filter missed descendant/worker data | A4 | backend/app/core/logging.py:18,111,128; backend/app/worker/celery_app.py:10–15 | C1 | Handler/formatter/Celery/traceback synthetic tests | VERIFIED | Bounded coverage is not comprehensive PII protection | SECURITY.md correction |
| P1-13 | Paired DB/media restore not proven | A5 | docs/recovery.md; backend/app/services/knowledge/document_storage.py:49 | C4; runbook | Source/unit/real PostgreSQL lifecycle, no restore drill | DEFERRED | Paired backup/restore drill NOT RUN; RPO/RTO unmeasured | Docs only; optional separately authorized drill |
| P1-14 | Orphan cleanup raced uncommitted uploads | A5 | backend/app/services/knowledge/document_storage.py:117; document_service.py:194,227,241 (same directory) | C1; C4 | Preview-only source/unit + CI PostgreSQL lifecycle | VERIFIED | Reconciliation never unlinks; snapshots do not prove orphanhood; destructive maintenance needs new scope | No destructive cleanup |
| P1-15 | Public ports/TLS/Secure-cookie/proxy mismatch | A3/A6 | docker-compose.prod.yml:55,164,194,203; docs/security.md; frontend/src/app/api | C1; C3 auth evidence | Loopback/source/unit; CI browser authentication | IMPLEMENTED — RUNTIME NOT RUN | Public TLS/WSS/proxy/firewall/Secure-cookie deployment NOT RUN | Docs only; optional deployment checks |
| P1-16 | Docker context could contain private artifacts | A6 | backend/.dockerignore; frontend/.dockerignore; backend/Dockerfile:23–38; backend/tests/core/test_deployment_contract.py:383,416 | C1; T218 | Synthetic ignore/COPY contract + backend build | IMPLEMENTED — RUNTIME NOT RUN | No effective context/layer marker inspection; did not read actual private data | Docs limitation; separately authorized image check |
| P1-17 | Storage/queue/spend/resource limits incomplete | A6 | backend/app/core/config.py:197–199; backend/app/core/middleware.py:178; backend/app/services/knowledge/document_parser.py; docs/security.md | C1; C3; C5 | Request/parser/provider/admission tests + real auth/upload CI | NEEDS MAINTAINER DECISION | Storage soft cap unenforced; no global queue/storage/spend ceiling; cooperative cancellation; anonymous Redis limiter fails open | Document residual scope; no quota redesign without approval |
| P2-01 | Production docs used development Compose | A3/A8 | docs/deploy.md; Makefile:190,399,405 | C1; static command audit | Source/doc consistency | VERIFIED | Commands existing does not prove deployment | No command repair established |
| P2-02 | Health docs used status ok instead of healthy | A4/A8 | backend/app/api/routes/v1/health.py:31; docs/deploy.md | C1; static audit | Response/schema source + documentation | VERIFIED | Liveness not readiness or provider availability | No |
| P2-03 | Referenced nonexistent nginx/nginx.conf | A3/A6/A8 | Makefile:190–198; docs/deploy.md; docs/security.md | Static reference/target audit | Operator-managed proxy policy, no packaged proxy certification | VERIFIED | Actual operator TLS/proxy config NOT RUN | No imaginary nginx file; docs policy only |
| P2-04 | Backend build confused with full-stack deployment | A7/A8 | .github/workflows/ci.yml:1188–1204; docs/demo.md | T218; C3 | Backend image build + connected CI, separate evidence | OPEN | Frontend image not scanned; full production Compose not run | Clarify verification matrix in release docs |
| P2-05 | Informational Trivy success read as zero vulnerabilities | A6/A8 | .github/workflows/ci.yml:1198–1204; docs/security.md | T218; T211; public advisories | Actual complete image scan + advisory review | NEEDS MAINTAINER DECISION | 54 HIGH; fixable libzstd1 still installed; 53 other decisions outstanding | Security remediation/exception and full disposition required |
| P2-06 | No deployed full-stack integration evidence | A7/A8 | docs/demo.md:41,88; .github/workflows/ci.yml connected job; docs/v0.13/roadmap.md amendment | C3 | Real Chromium/API/PostgreSQL/Redis/Celery + deterministic provider CI | VERIFIED | Revised portfolio integration gate supported; local/manual demo and full production staging still NOT RUN | Correct generic NOT RUN text; preserve old history |
| P2-07 | Commercial provider smoke absent | A7/A8 | docs/demo.md; docs/v0.13/roadmap.md amendment | No executed commercial-provider evidence | Optional external paid-service validation | DEFERRED | NOT RUN; deterministic protocol success is not commercial compatibility/quality/availability | Disclosure only; separate endpoint/model/data/budget authorization |
| P2-08 | Restore drill absent | A5/A8 | docs/recovery.md; docs/release-v0.12.md historical record | Same as P1-13 | Documentation, no runtime drill | DEFERRED | NOT RUN; do not invent RPO/RTO | Preserve limitation; optional new authorization |
| P2-09 | ENV docs encouraged dumps/computed URL inputs | A2/A8 | ENV_VARS.md; backend/app/core/config.py:209–219,282,430,444 | C1; static audit | Explicit input/computed-field and sanitized diagnostics | VERIFIED | Did not load actual dotenv or print Settings | No bulk config rewrite |

The four original P0s have source-level remedies. Their full production runtime acceptance remains NOT RUN. P1-17 and P2-05 require explicit maintainer decisions; they are not silently accepted by the roadmap amendment. P1-13/P2-08 share the same deferred restore evidence rather than representing two executed drills.

## 5. Main CI #218 Evidence

All results in this section are **historical CI evidence independently retrieved in this audit**, not tests rerun locally. [Main #218](https://github.com/WmsL2/agentforge/actions/runs/46800364629) is push/main at the expected SHA, completed successfully: 18/18 jobs. Run timestamps: 2026-12-02 03:08:40–03:15:10 UTC (11:08:40–11:15:10 Asia/Shanghai).

| Code | Direct evidence | Result / limits |
| --- | --- | --- |
| C1 | [Backend pytest job](https://github.com/WmsL2/agentforge/actions/runs/46800364629/job/143184933044) | 1669 passed, 136 skipped, 150 warnings; coverage 84.39%. Skips are not PASS. Includes offline/synthetic contract tests; does not make all opt-in integrations PASS |
| C2 | [Frontend job](https://github.com/WmsL2/agentforge/actions/runs/46800364629/job/143184932910) | Vitest 43 files / 1054 passed; atomic7-login.test.ts 9 passed; Foundation Playwright 42 passed |
| C3 | [Connected demo job](https://github.com/WmsL2/agentforge/actions/runs/46800364629/job/143184933064) | Chromium 3 tests, zero failures/errors/skips; OWNER/ADMIN/MEMBER each AUTHENTICATED_ME HTTP 200 |
| C4 | [Workflow release](https://github.com/WmsL2/agentforge/actions/runs/46800364629/job/143184932998), [recovery/approval](https://github.com/WmsL2/agentforge/actions/runs/46800364629/job/143184932944), [Knowledge lifecycle](https://github.com/WmsL2/agentforge/actions/runs/46800364629/job/143184933150) | Dedicated real PostgreSQL CI: 6 passed; 11 passed; 1 passed, respectively. No local database was started |
| C5 | [Auth/session PostgreSQL job](https://github.com/WmsL2/agentforge/actions/runs/46800364629/job/143184933134) | Auth/session 6 passed; attachment transaction target 3 passed. Real DB CI evidence, not production settings |
| S218 | [Security Scan job](https://github.com/WmsL2/agentforge/actions/runs/46800364629/job/143184933165) | pip-audit: no known vulnerabilities found; distinct from OS image scan and not a frontend audit |
| T218 | [Docker build and raw Trivy report](https://github.com/WmsL2/agentforge/actions/runs/46800364629/job/143185527602) | Backend image agentforge:latest, Debian 13.8; build SUCCESS; 54 HIGH / 0 CRITICAL; displayed Python HIGH/CRITICAL rows zero |
| T211 | [Main #211 Docker report](https://github.com/WmsL2/agentforge/actions/runs/46380819819/job/141719880864) | Independently retrieved complete historical report; normalized records compared with T218 |

C3 independent persistence checks all PASS: document_index, membership_revocation, explicit_workflow, tool_workflow and provider_protocol. Provider HTTP counters: embeddings=5, plain_answers=1, tool_calls=2, tool_answers=2. Log confirms the connected Chromium gate and persisted scenario evidence passed. This is actual service/browser/DB/worker and deterministic-provider integration, distinct from Foundation mocks, commercial model availability and production Compose.

The 18 successful job names are: lint; test; test-frontend; atomic5-async-run-e2e; atomic6-recovery-approval-e2e; atomic7-postgres-release-e2e; v011-atomic1-knowledge-postgres-e2e; v011-atomic2-documents-postgres-e2e; v011-atomic3-vector-index-postgres-e2e; v011-atomic4-retrieval-postgres-e2e; v011-atomic5-knowledge-agent-postgres-e2e; v011-atomic6-workflow-knowledge-postgres-e2e; v011-atomic7-workflow-agent-knowledge-postgres-e2e; v011-atomic8-knowledge-lifecycle-e2e; v013-atomic6-auth-session-postgres-e2e; v013-atomic7-connected-demo-e2e; Security Scan; docker. Aggregate job success alone is not a statement that each job contains no skip.

## 6. Vulnerability Inventory

### 6.1 Completeness, counts and comparison

The complete T218 Unicode grid was parsed with per-column merged-cell inheritance. Horizontal separators clear only the fields they actually separate. In particular ncurses-bin inherits its CVE/severity/version/status from ncurses-base; counting only explicitly printed CVE lines loses that record. Blank fixed-version cells are not allowed to inherit libzstd1's fix into login.

| Metric | Count |
| --- | ---: |
| Package/CVE records | 54 |
| Unique CVEs | 14 |
| Unique affected binary packages | 22 |
| Debian source-package families | 8 |
| HIGH / CRITICAL | 54 / 0 |
| Fixable records (fixed version confirmed for trixie) | 1 |
| Affected, no confirmed trixie fix, excluding deferred | 46 |
| Fix deferred, no confirmed trixie fix | 7 |
| No confirmed fix total (46 + 7; overlapping union, not extra records) | 53 |
| Unknown/unrecovered records | 0 |

T211 and T218 have identical normalized package/CVE sets **and** installed/fixed versions, severity and scanner status across all 54 rows. Added=0; removed=0; changed=0. This compares records rather than totals; it does not establish unchanged Trivy DB bytes, package reachability or identical full images.

### 6.2 Artifact identity and scan scope

| Object | Evidence and interpretation |
| --- | --- |
| Backend source input | .github/workflows/ci.yml:1188–1204 builds ./backend, loads locally, tags agentforge:latest; no frontend image build/scan in this job |
| Python base resolved reference | `python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016` |
| Base provenance | BuildKit materials identify python@3.12-slim with platform=linux/amd64 and the above digest; this alone does not resolve whether the base digest denotes a multi-platform index or platform manifest |
| UV resolved reference | `ghcr.io/astral-sh/uv:latest@sha256:9a080616fc96583cc7014041433121eec66b0e00d255a25b4d9ba81397716fbb` |
| Final image manifest | `sha256:3f0142626872e5afb6b3f416ff44820256e63ff87c68928f03ac03fd73b723a9`; exported manifest and descriptor media type application/vnd.oci.image.manifest.v1+json |
| Exported configuration blob | `sha256:4fc6a1cafc5a623703381d448b9195310f425a7497a27fce04ee4f9b056f78cd`; separate from manifest |
| Action labels | Action output labels ImageID and Digest both print the final manifest digest; do not reinterpret the ImageID label as a verified Docker inspect configuration ID |
| Missing evidence | No local image inspect or pull; base index/media type and platform child digest not independently confirmed; frontend image scan unavailable |

Anonymous read-only registry metadata lookup was attempted without blobs/layers or daemon use. Browser retrieval was unavailable; direct Python metadata lookup failed (URLError, then authorized retry ConnectionRefusedError). This is an evidence limitation, not proof that a newer base is absent. No registry credentials were exposed. Current Dockerfile defaults remain mutable tags; observed resolutions are historical evidence, not committed reproducibility pins.

Trivy severity=HIGH,CRITICAL and exit-code=0 are informational settings; SUCCESS does not mean zero vulnerabilities. Python package rows at these severities being zero does not establish absence of lower-severity issues, native bundled-library problems or frontend vulnerabilities.

### 6.3 Complete record inventory

Each row uses T218 as scanner evidence and its linked official Debian tracker as current distribution-status evidence. Source-package links identify the relevant Debian source family; they do not assert that each binary implements the vulnerable command. Applicability codes are the explicit family assessments in section 7. R1/R2 actions are defined in section 8. “—” means no corresponding trixie fixed version confirmed, not missing data. Status=fixed means a fix exists in scanner metadata, **not** installed remediation.

| Record | Package | Source package | CVE | Severity | Installed version | Fixed version | Scanner status | Evidence source | Applicability code | Proposed disposition |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| V01 | bsdutils | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-76642](https://security-tracker.debian.org/tracker/CVE-2026-76642) | HIGH | `1:2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V02 | bsdutils | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78408](https://security-tracker.debian.org/tracker/CVE-2026-78408) | HIGH | `1:2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V03 | bsdutils | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78409](https://security-tracker.debian.org/tracker/CVE-2026-78409) | HIGH | `1:2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V04 | bsdutils | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78410](https://security-tracker.debian.org/tracker/CVE-2026-78410) | HIGH | `1:2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V05 | libacl1 | [acl](https://packages.debian.org/source/trixie/acl) | [CVE-2026-54369](https://security-tracker.debian.org/tracker/CVE-2026-54369) | HIGH | `2.3.2-2+b1` | — | affected | T218 + linked tracker | acl | R2: maintainer decision |
| V06 | libblkid1 | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-76642](https://security-tracker.debian.org/tracker/CVE-2026-76642) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V07 | libblkid1 | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78408](https://security-tracker.debian.org/tracker/CVE-2026-78408) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V08 | libblkid1 | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78409](https://security-tracker.debian.org/tracker/CVE-2026-78409) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V09 | libblkid1 | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78410](https://security-tracker.debian.org/tracker/CVE-2026-78410) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V10 | liblastlog2-2 | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-76642](https://security-tracker.debian.org/tracker/CVE-2026-76642) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V11 | liblastlog2-2 | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78408](https://security-tracker.debian.org/tracker/CVE-2026-78408) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V12 | liblastlog2-2 | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78409](https://security-tracker.debian.org/tracker/CVE-2026-78409) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V13 | liblastlog2-2 | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78410](https://security-tracker.debian.org/tracker/CVE-2026-78410) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V14 | libmount1 | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-76642](https://security-tracker.debian.org/tracker/CVE-2026-76642) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V15 | libmount1 | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78408](https://security-tracker.debian.org/tracker/CVE-2026-78408) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V16 | libmount1 | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78409](https://security-tracker.debian.org/tracker/CVE-2026-78409) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V17 | libmount1 | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78410](https://security-tracker.debian.org/tracker/CVE-2026-78410) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V18 | libncursesw6 | [ncurses](https://packages.debian.org/source/trixie/ncurses) | [CVE-2025-69720](https://security-tracker.debian.org/tracker/CVE-2025-69720) | HIGH | `6.5+20250216-2` | — | affected | T218 + linked tracker | ncurses | R2: maintainer decision |
| V19 | libsmartcols1 | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-76642](https://security-tracker.debian.org/tracker/CVE-2026-76642) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V20 | libsmartcols1 | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78408](https://security-tracker.debian.org/tracker/CVE-2026-78408) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V21 | libsmartcols1 | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78409](https://security-tracker.debian.org/tracker/CVE-2026-78409) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V22 | libsmartcols1 | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78410](https://security-tracker.debian.org/tracker/CVE-2026-78410) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V23 | libsqlite3-0 | [sqlite3](https://packages.debian.org/source/trixie/sqlite3) | [CVE-2026-119373](https://security-tracker.debian.org/tracker/CVE-2026-119373) | HIGH | `3.46.1-7+deb13u2` | — | affected | T218 + linked tracker | sqlite3 | R2: maintainer decision |
| V24 | libsqlite3-0 | [sqlite3](https://packages.debian.org/source/trixie/sqlite3) | [CVE-2026-119374](https://security-tracker.debian.org/tracker/CVE-2026-119374) | HIGH | `3.46.1-7+deb13u2` | — | affected | T218 + linked tracker | sqlite3 | R2: maintainer decision |
| V25 | libsqlite3-0 | [sqlite3](https://packages.debian.org/source/trixie/sqlite3) | [CVE-2026-119379](https://security-tracker.debian.org/tracker/CVE-2026-119379) | HIGH | `3.46.1-7+deb13u2` | — | affected | T218 + linked tracker | sqlite3 | R2: maintainer decision |
| V26 | libssl3t64 | [openssl](https://packages.debian.org/source/trixie/openssl) | [CVE-2026-107494](https://security-tracker.debian.org/tracker/CVE-2026-107494) | HIGH | `3.5.9-1~deb13u1` | — | fix_deferred | T218 + linked tracker | openssl | R2: maintainer decision |
| V27 | libssl3t64 | [openssl](https://packages.debian.org/source/trixie/openssl) | [CVE-2026-124709](https://security-tracker.debian.org/tracker/CVE-2026-124709) | HIGH | `3.5.9-1~deb13u1` | — | fix_deferred | T218 + linked tracker | openssl | R2: maintainer decision |
| V28 | libsystemd0 | [systemd](https://packages.debian.org/source/trixie/systemd) | [CVE-2026-16742](https://security-tracker.debian.org/tracker/CVE-2026-16742) | HIGH | `257.13-1~deb13u1` | — | affected | T218 + linked tracker | systemd | R2: maintainer decision |
| V29 | libtinfo6 | [ncurses](https://packages.debian.org/source/trixie/ncurses) | [CVE-2025-69720](https://security-tracker.debian.org/tracker/CVE-2025-69720) | HIGH | `6.5+20250216-2` | — | affected | T218 + linked tracker | ncurses | R2: maintainer decision |
| V30 | libudev1 | [systemd](https://packages.debian.org/source/trixie/systemd) | [CVE-2026-16742](https://security-tracker.debian.org/tracker/CVE-2026-16742) | HIGH | `257.13-1~deb13u1` | — | affected | T218 + linked tracker | systemd | R2: maintainer decision |
| V31 | libuuid1 | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-76642](https://security-tracker.debian.org/tracker/CVE-2026-76642) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V32 | libuuid1 | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78408](https://security-tracker.debian.org/tracker/CVE-2026-78408) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V33 | libuuid1 | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78409](https://security-tracker.debian.org/tracker/CVE-2026-78409) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V34 | libuuid1 | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78410](https://security-tracker.debian.org/tracker/CVE-2026-78410) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V35 | libzstd1 | [libzstd](https://packages.debian.org/source/trixie/libzstd) | [CVE-2026-124851](https://security-tracker.debian.org/tracker/CVE-2026-124851) | HIGH | `1.5.7+dfsg-1` | `1.5.7+dfsg-1+deb13u1` | fixed | T218 + linked tracker | libzstd | R1: remediate / explicit exception |
| V36 | login | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-76642](https://security-tracker.debian.org/tracker/CVE-2026-76642) | HIGH | `1:4.16.0-2+really2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V37 | login | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78408](https://security-tracker.debian.org/tracker/CVE-2026-78408) | HIGH | `1:4.16.0-2+really2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V38 | login | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78409](https://security-tracker.debian.org/tracker/CVE-2026-78409) | HIGH | `1:4.16.0-2+really2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V39 | login | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78410](https://security-tracker.debian.org/tracker/CVE-2026-78410) | HIGH | `1:4.16.0-2+really2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V40 | mount | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-76642](https://security-tracker.debian.org/tracker/CVE-2026-76642) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V41 | mount | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78408](https://security-tracker.debian.org/tracker/CVE-2026-78408) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V42 | mount | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78409](https://security-tracker.debian.org/tracker/CVE-2026-78409) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V43 | mount | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78410](https://security-tracker.debian.org/tracker/CVE-2026-78410) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V44 | ncurses-base | [ncurses](https://packages.debian.org/source/trixie/ncurses) | [CVE-2025-69720](https://security-tracker.debian.org/tracker/CVE-2025-69720) | HIGH | `6.5+20250216-2` | — | affected | T218 + linked tracker | ncurses | R2: maintainer decision |
| V45 | ncurses-bin | [ncurses](https://packages.debian.org/source/trixie/ncurses) | [CVE-2025-69720](https://security-tracker.debian.org/tracker/CVE-2025-69720) | HIGH | `6.5+20250216-2` | — | affected | T218 + linked tracker | ncurses | R2: maintainer decision |
| V46 | openssl | [openssl](https://packages.debian.org/source/trixie/openssl) | [CVE-2026-107494](https://security-tracker.debian.org/tracker/CVE-2026-107494) | HIGH | `3.5.9-1~deb13u1` | — | fix_deferred | T218 + linked tracker | openssl | R2: maintainer decision |
| V47 | openssl | [openssl](https://packages.debian.org/source/trixie/openssl) | [CVE-2026-124709](https://security-tracker.debian.org/tracker/CVE-2026-124709) | HIGH | `3.5.9-1~deb13u1` | — | fix_deferred | T218 + linked tracker | openssl | R2: maintainer decision |
| V48 | openssl-provider-legacy | [openssl](https://packages.debian.org/source/trixie/openssl) | [CVE-2026-107494](https://security-tracker.debian.org/tracker/CVE-2026-107494) | HIGH | `3.5.9-1~deb13u1` | — | fix_deferred | T218 + linked tracker | openssl | R2: maintainer decision |
| V49 | openssl-provider-legacy | [openssl](https://packages.debian.org/source/trixie/openssl) | [CVE-2026-124709](https://security-tracker.debian.org/tracker/CVE-2026-124709) | HIGH | `3.5.9-1~deb13u1` | — | fix_deferred | T218 + linked tracker | openssl | R2: maintainer decision |
| V50 | perl-base | [perl](https://packages.debian.org/source/trixie/perl) | [CVE-2026-9538](https://security-tracker.debian.org/tracker/CVE-2026-9538) | HIGH | `5.40.1-6+deb13u1` | — | fix_deferred | T218 + linked tracker | perl | R2: maintainer decision |
| V51 | util-linux | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-76642](https://security-tracker.debian.org/tracker/CVE-2026-76642) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V52 | util-linux | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78408](https://security-tracker.debian.org/tracker/CVE-2026-78408) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V53 | util-linux | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78409](https://security-tracker.debian.org/tracker/CVE-2026-78409) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |
| V54 | util-linux | [util-linux](https://packages.debian.org/source/trixie/util-linux) | [CVE-2026-78410](https://security-tracker.debian.org/tracker/CVE-2026-78410) | HIGH | `2.41.5-0+deb13u1` | — | affected | T218 + linked tracker | util-linux | R2: maintainer decision |

## 7. Fixability and Exposure Assessment

Official Debian tracker statuses are release-specific. An unstable/sid fixed version is not a verified trixie upgrade. Scanner HIGH remains the inventory severity even where the distribution/upstream uses a lower priority. No exploit was executed and effective image binaries, capabilities, dynamic linkage and hostile-input reachability were not inspected.

| Applicability code / records | Official fixability and potential execution path | Existing mitigation / evidence gap |
| --- | --- | --- |
| util-linux / 36 | [76642](https://security-tracker.debian.org/tracker/CVE-2026-76642), [78408](https://security-tracker.debian.org/tracker/CVE-2026-78408), [78409](https://security-tracker.debian.org/tracker/CVE-2026-78409), [78410](https://security-tracker.debian.org/tracker/CVE-2026-78410): trixie installed source version remains vulnerable; tracker no-dsa/minor status, sid fixes do not supply trixie remediation. Paths concern privileged mount helper failure handling, nsenter cgroup descriptors and mount source/subdirectory races | App runs non-root; source does not invoke mount/nsenter. Installed binary flags/capabilities/privileged deployment and indirect invocation unverified. Libraries attributed to this source family are not automatically exploitable via every importer |
| acl / 1 | [54369](https://security-tracker.debian.org/tracker/CVE-2026-54369): vulnerable trixie libacl1; fixed unstable release 2.4.0 changes ABI context | No direct acl CLI execution identified; OS/library reachability uncertain. Do not import sid or cherry-pick an ABI-sensitive package without compatibility review |
| ncurses / 4 | [2025-69720](https://security-tracker.debian.org/tracker/CVE-2025-69720): trixie vulnerable, no-dsa; infocmp command overflow; fixed sid does not establish trixie fix | No app infocmp path found; hostile terminfo input/indirect command execution and effective binaries unverified; retaining shared terminal libraries is not a proven exploit path |
| sqlite3 / 3 | [119373](https://security-tracker.debian.org/tracker/CVE-2026-119373), [119374](https://security-tracker.debian.org/tracker/CVE-2026-119374), [119379](https://security-tracker.debian.org/tracker/CVE-2026-119379): trixie vulnerable/no-dsa; FTS5 merge/delete and session changeset input paths; sid 3.54.1-1 fixes are not trixie remediation | Main DB is PostgreSQL, but Python/transitive SQLite and Celery Beat scheduler may still use SQLite. No direct app sqlite3 import found; absence does not exclude transitive paths. No runtime linkage/options or attacker-controlled SQL/changeset proof |
| openssl / 6 | [107494](https://security-tracker.debian.org/tracker/CVE-2026-107494), [124709](https://security-tracker.debian.org/tracker/CVE-2026-124709): trixie vulnerable/postponed; scanner fix_deferred. Upstream QUIC memory exhaustion issues; upstream Low is not a reason to overwrite Trivy HIGH | Uvicorn/httpx source paths use ordinary HTTP/TCP; this does not prove QUIC unreachable in all native/transitive components. Non-root does not stop memory DoS. Native/bundled OpenSSL versions and enabled QUIC paths unverified |
| systemd / 2 | [16742](https://security-tracker.debian.org/tracker/CVE-2026-16742): trixie vulnerable/no-dsa; homed-managed local-user privilege path; unstable fix not a trixie update | No systemd-homed launch in Dockerfile/role commands; actual homed presence, runtime services, host integration and capabilities not inspected. Shared libsystemd/libudev attribution alone does not establish homed reachability |
| libzstd / 1 | [124851](https://security-tracker.debian.org/tracker/CVE-2026-124851) and [DSA-6657-1](https://security-tracker.debian.org/tracker/DSA-6657-1): **trixie security 1.5.7+dfsg-1+deb13u1 fixes installed 1.5.7+dfsg-1** | No direct zstandard import/.zst upload path identified; native/transitive decompression remains unverified. Native wheels may bundle a separate library; an OS update must not be claimed to patch those without evidence |
| perl / 1 | [9538](https://security-tracker.debian.org/tracker/CVE-2026-9538): trixie vulnerable/postponed; Archive::Tar crafted tar-size memory exhaustion; sid fix is not a supported trixie package | No app Perl Archive::Tar execution found; actual interpreter/module contents and indirect tool invocation unverified. Parser/upload boundaries mitigate some inputs but do not prove all archive paths safe |

The official [OpenSSL 2026-11-24 advisory](https://openssl-library.org/news/secadv/20261124.txt) and [2026-11-17 advisory](https://openssl-library.org/news/secadv/20261117.txt) describe QUIC fixes and upstream 3.5.10 release planning. Upstream patch availability/planning is separate from a verified installed Debian package; do not replace distribution libraries manually on that basis.

Common controls in source: non-root backend/frontend users; loopback public service bindings; internal PostgreSQL/Redis network; explicit API/worker egress network; 10 MiB file and 10 MiB + 256 KiB body budgets; bounded PDF/DOCX extraction and provider/agent resource controls. An egress bridge does not enforce an allowlist, non-root is not an exploitability verdict, and cooperative native-thread/provider cancellation is not a hard process kill. None substitutes for security disposition.

## 8. Proposed Security Dispositions

The existing [security policy](../security.md) requires verified remediation or an explicit time-limited maintainer exception for fixable HIGH/CRITICAL. Codex approves no exception.

| Code | Records / proposed action | Owner, date and decision requirement |
| --- | --- | --- |
| R1 | libzstd1: prioritize verified remediation; if unavailable for the selected build, a maintainer must explicitly approve a bounded exception identifying this installed version, rationale, mitigation, expiry and evidence | Proposed accountable owner: maintainer WmsL2, with a designated security reviewer; assignment/acceptance pending. Re-review by **2026-12-09 or before publication, whichever is earlier** |
| R2 | Remaining 53: retain all records and family exposure analysis; check trixie security updates, effective package paths/capabilities/native linkage and input provenance; propose only bounded deferral pending explicit maintainer decision, never blanket “not applicable” | Same proposed owner/reviewer and re-review date; separate decisions per family/CVE or an explicit enumerated grouped decision; fix_deferred is scanner/distribution status, not maintainer acceptance |
| P1-17 | Explicitly acknowledge unenforced cross-process storage/global queue/commercial spending ceilings and limiter/cancellation limits in the engineering scope | Maintainer decision pending; building new quota/billing systems requires separate scope |

Minimum R1 candidate sequence, **not executed**:

1. Prefer a verified updated official python:3.12-slim base containing the patched trixie package. Resolve OCI index versus linux/amd64 child manifest through registry metadata; record actual fixed package inventory and both builder/runtime base use. “Latest” alone is not evidence.
2. If the verified base still lacks the fix, evaluate a targeted libzstd1 security update against authenticated Debian trixie/security metadata. Inspect dependency changes first. Keep build/runtime native-library compatibility and package indexes consistent; avoid full apt upgrade, sid mixing or manual upstream replacement. This is an alternative plan requiring review, not a patch command authorized here.
3. Use the existing PYTHON_IMAGE argument consistently for builder/runtime. Preserve UV_IMAGE override and document its resolved identity separately; do not upgrade uv merely to patch an OS library. Preserve frozen uv.lock/bun.lock dependency installation and non-root final users. A native ABI/base change still needs actual builds and imports/smoke checks despite frozen language locks.
4. Select and document reproducibility policy: immutable base digest plus recorded platform, or an explicitly approved refresh procedure that captures resolved digests and apt package versions/security repository snapshot. A digest alone does not freeze later unpinned apt repository contents. An exact apt version can disappear and needs a maintenance plan.
5. After separate implementation/runtime authorization, build candidate backend (and any release frontend image), inspect effective OS/package/config metadata, run Trivy at unchanged severities, compare every record, verify libzstd1 is fixed and no regression is hidden; inspect native bundled libraries separately where relevant. Preserve shared backend role identity, migration entrypoint and health probes.

Potential residual count of 53 after fixing one record is **a projection, not a new scan result**. No severity/exit-code/ignore-unfixed/ignore-list/pip-audit/required-CI change is proposed. Security-image changes, dependency changes and image builds are not authorized by this audit.

## 9. Release Metadata Audit

| Surface | Actual baseline | Exact Stage 2 treatment |
| --- | --- | --- |
| backend/pyproject.toml:3 | Project version 0.12.0 | Change only project release field to 0.13.0 |
| backend/app/__init__.py:3 | __version__ 0.12.0 | Change shared runtime constant |
| backend/uv.lock:10–12 | Editable agentforge project version 0.12.0 | Update only matching local project metadata; no dependency re-resolution |
| backend/tests/test_version.py:13 | EXPECTED_VERSION 0.12.0; checks distribution/app/FastAPI/CLI/frontend | Update expected release, retain cross-surface assertions |
| frontend/package.json:3 | Root project version 0.12.0 | Change only root release field |
| frontend/bun.lock | Root workspace has name/dependencies, **no root version field** | No version-only modification or invented field; no lock regeneration for this bump |
| backend/app/main.py:15,174 | Imports __version__, supplies FastAPI.version | No duplicate constant/change required |
| backend/cli/commands.py:13,24 | Imports __version__, click.version_option | No duplicate constant/change required |
| backend/app/api/routes/v1/health.py:9,38 | Liveness details reuse __version__ | No hardcoded version rewrite |
| README.md:7,67–83 | Current metadata 0.12.0; old “not yet released” paragraph | Current metadata 0.13.0 only in Stage 2; v0.12 publication corrected separately; do not say v0.13 published |
| frontend/src/app/[locale]/page.tsx:204,310,515–554 | Current hero/footer/capability summaries still v0.8 | Proposed additional Stage 2 path: update current display and supported capability summary; retain historical v0.8 milestone at line 121 |
| frontend/src/app/[locale]/(auth)/layout.tsx:50,62 | v0.8 current badge plus historical capability wording | Proposed additional Stage 2 path: current badge/summary only; preserve accurate chronology |
| Docker artifact metadata | Backend CI local tag agentforge:latest; no committed release version OCI labels | Not authoritative release publication; Stage 2 must record selected artifact digest/platform/version. OCI label additions are optional separately approved Dockerfile scope, not an invented existing version |
| Alembic graph | Sole static head 0046_add_workflow_run_actor_identity, predecessor 0045_create_knowledge_vector_index | Preserve; no migration justified by release metadata |

The Alembic result was obtained by AST-reading every revision/down_revision and subtracting referenced parents, not by sorting filenames. No migration command or DB connection ran. No indiscriminate replacement: retain API /v1, schema_version values, historical release/test data, third-party dependency versions and migration identities.

## 10. Documentation Consistency Audit

| File | Verified finding and planned correction | Evidence boundary |
| --- | --- | --- |
| README.md | Line 81 says v0.12 not released, contradicted by actual published release. Add v0.13 hardening scope and A1–A7 capabilities, Foundation/Core boundary, demo/security/recovery/release links, supported features and non-goals; retain historical version sections | [v0.12 release](https://github.com/WmsL2/agentforge/releases/tag/v0.12.0), independently retrieved: published 2026-11-24T09:05:39Z, draft=false, prerelease=false. v0.13 remains unreleased |
| docs/demo.md:41,88 | Generic current connected NOT RUN wording is stale. Add environment-specific evidence table: #217 PASS (maintainer-supplied/ChatGPT-verified), #218 PASS (independently read); local complete/manual/production Compose/commercial smoke NOT RUN | Do not rewrite a historical execution note as a past PASS; append/update current summary with dated sources |
| SECURITY.md:19,45,50,52 | passlib claim is false: core/security.py uses direct bcrypt.checkpw/hashpw. “No automatic PII redaction” is stale: handler formatter/Celery controls now exist. Dependency-check checklist needs distinguish executed pip-audit from unexecuted bun audit. Inline code reference notes/thingstofix.md does not exist | Existing Markdown links resolve; missing inline-code file caught separately. Avoid promising new MFA work from the stale reference |
| SECURITY.md | Expand current auth/session, Workspace RBAC, origin/cookie/TLS, private-storage and protected metrics descriptions; link detailed docs/security.md policy and residual limits | core/security.py:9,140,150; services/session.py:86 and repositories/session.py:110 locking; workspace/authorization.py:27,44; no global admin membership bypass or instant access/WS revocation promise |
| docs/security.md | Detailed A6 controls/policy largely match source. Link dated vulnerability disposition, owner/re-review decisions and accurately distinguish #218 connected CI from local/deployment evidence in last paragraph | Bounded formatter/PII tests are not complete redaction; storage/global queue/spending caps explicitly absent; anonymous limiter Redis failures fail open |
| docs/deploy.md | Production Make targets, explicit env input, role probes and operator-managed proxy policy exist; preserve separation of health/ready/configured/connected. Add current release evidence links where needed | No missing local Markdown targets found; no nginx/nginx.conf currently promised as a delivered configuration; no full production Compose claim |
| ENV_VARS.md | Explicit file selection, DB/Redis computed URLs and canonical Celery contract match config.py; no Settings dump required | No real dotenv loaded; no connectivity/entropy claim; only targeted release links if necessary, no broad rewrite |
| docs/recovery.md | Paired DB/media quiescence, isolated validation, preview-only reconciliation and commit ambiguity match implementation | Full recovery drill NOT RUN, RPO/RTO unmeasured; retain this wording and historical references |
| docs/v0.12 and docs/release-v0.12.md | Historical release preparation/testing statements may remain historical even when v0.12 later published | Do not blanket replace historical 0.12 references or backfill unexecuted evidence |

Checked local Markdown links in README.md, SECURITY.md, ENV_VARS.md, docs/deploy.md, docs/security.md, docs/recovery.md and docs/demo.md: no missing relative Markdown link targets. This does not certify every shell snippet, external URL, fragment or inline-code path; the missing SECURITY inline path is explicitly recorded. Make targets prod, prod-down, prod-logs, docker-prod, docker-prod-down, docker-prod-logs, docker-prod-build and run-prod exist. prod enforces explicit file/project selection and migration gating; no live invocation was made.

Planned new **docs/release-v0.13.md**, not created here: release scope; A1–A7 capabilities; architecture/Foundation/Core; upgrade/config/image requirements; unchanged migration head; full security disposition and exceptions; per-environment verification matrix; demo guide; known limits; final source review/regression/security/version/document/publication checklist. Title must remain preparation/unreleased until maintainer actually publishes.

## 11. Deferred Runtime Evidence

| Evidence | Current status | Release treatment under amendment |
| --- | --- | --- |
| Main #218 connected deterministic integration | PASS, historical CI independently read | Supports engineering integration only |
| PR #217 connected integration | PASS, supplied ChatGPT-verified evidence | Not independently re-read here |
| Complete local full-stack demo | NOT RUN | Optional separately authorized |
| Manual on-site browser demo | NOT RUN | Plan only; no invented rehearsal |
| Production Compose cold start/migration failure/role image/health/coexistence/egress checks | NOT RUN for full acceptance | Optional environment validation; preserve earlier partial/build-recovery evidence as historical |
| Actual context/image-layer private marker exclusion | NOT RUN | Source tests/build do not prove effective layers |
| Public TLS/WSS/reverse proxy/firewall/Secure-cookie end-to-end | NOT RUN | Operator-managed deployment work, not production certification |
| Commercial provider smoke | NOT RUN | Requires explicit endpoint/model/data/budget authorization |
| Paired DB/media restore and measured RPO/RTO | NOT RUN / unmeasured | Deferred; no default portfolio blocker |
| Fixed candidate image rebuild, SBOM/native linkage and new Trivy scan | NOT RUN | Needed for verified security-remediation claim if that path is chosen; cannot reuse historical T218 as patched proof |
| Frontend production image vulnerability scan | NOT RUN / no evidence supplied | Explicit scan-scope gap; maintainer must decide required release-candidate evidence |

Existing environment-blocked or partial historical runs are not promoted to PASS. No Docker/WSL/service/database operations took place in this audit.

## 12. Stage 2 Implementation Proposal

**All entries require a subsequent explicit Stage 2 implementation authorization.** They are reviewable proposals, not permission granted by this report. Extra image builds/services/publication need authorization for those operations; optional scope is named below. Do not add unrelated features, migrations, dependencies or CI weakening.

### A. Required corrections before a truthful release claim

| Path / action | Why / minimal change | Acceptance after authorization | Approval / risk / rollback |
| --- | --- | --- | --- |
| docs/v0.13/atomic8-integration-release.md | Append dated review decisions, selected patch/exception evidence and future gate results; retain Stage 1 history | Every finding/security record has explicit disposition; no NOT RUN converted without evidence | Stage 2 scope; revert only later report additions if inaccurate |
| README.md; SECURITY.md; docs/demo.md | Correct identified current factual errors; see C for exact bounds | Source/document consistency and link checks; CI/local/manual scope labels correct | Stage 2 scope; tracked text-only rollback |
| Security remedy or explicit exception | Resolve R1 according to existing policy; record R2 decisions | Patched image evidence or named expiring approved exception; no hidden CVEs | Maintainer decision required; cannot be approved by Codex |

### B. Security candidates and their impact

| Proposed file | Minimal candidate scope / reason | Acceptance tests/evidence | Separate authorization / risk / rollback |
| --- | --- | --- | --- |
| backend/Dockerfile | Select verified patched Python base default/digest used by builder and runtime, or reviewed targeted libzstd1 security update if base refresh is insufficient; preserve PYTHON_IMAGE/UV_IMAGE, frozen sync, copy boundaries, appuser and health behavior | Build linux/amd64 candidate; package version, manifest/config/platform inventory; unchanged Trivy scan; application native imports, readiness/probe smoke; existing deployment contract tests | Security implementation plus build permission; base/native ABI and repository reproducibility risk. Revert Dockerfile to baseline; no image deployed here |
| backend/tests/core/test_deployment_contract.py (conditional) | Only adjust a directly affected image-source contract if Dockerfile semantics change; retain role identity/non-root/COPY/frozen-build assertions | Targeted pytest; assert externally meaningful image contract, no test merely mirroring CVE strings | Additional approved test path; avoid speculative tests if existing checks suffice; revert only candidate changes |
| frontend/Dockerfile (optional) | Only if maintainer authorizes frontend base remediation/pinning or OCI version labels; no known patched frontend finding established by backend scan | Separate frontend build/scan plus Foundation smoke if image changes; preserve frozen Bun/standalone/non-root | Explicit extra scope, not an automatic R1 change; rollback its isolated diff |
| No Python/frontend dependency file changes for R1 | OS library fix does not justify lock re-resolution | Confirm language dependencies unchanged except D's editable/root project metadata | Any actual dependency upgrade requires new evidence and explicit scope |

No necessary business-logic patch was established. Newly discovered failures during Stage 2 must be reported before broadening scope. Candidate flags that skip/fail-open the existing security gate are excluded.

### C. Documentation-only corrections

| File | Minimal change | Acceptance | Authorization / risk / rollback |
| --- | --- | --- | --- |
| README.md | v0.12 published status; current v0.13 preparation/scope and accurate Foundation/Core/capability/demo links | Match release API/source, resolve links, avoid released/production-certified claim | Stage 2; avoid rewriting historical sections; revert text diff |
| SECURITY.md | Direct bcrypt, scoped auth/session/Workspace controls, bounded redaction, cookie/CORS/TLS/storage/metrics/policy, remove/replace absent notes reference; pip-audit vs bun-audit status | Cross-check actual production modules/tests and policy; all referenced paths exist | Stage 2; no new safety guarantees; revert text diff |
| docs/demo.md | Dated #217/#218 CI PASS versus local/manual/prod/commercial NOT RUN table; retain valid commands | Existing harness command/port audit; links and evidence provenance | Stage 2; no new live demo required for text; revert text diff |
| docs/security.md | Link disposition and approved decisions; clarify final current-summary CI/local distinction | All 54 records remain traceable; policy and mitigation limits retained | Stage 2; no risk acceptance by wording; revert text diff |
| docs/deploy.md; ENV_VARS.md; docs/recovery.md (only if needed) | Release/evidence links and current-summary status, preserving valid commands and unmeasured recovery limits | Static target/config/link review; no private env render | Proposed conditional paths, authorize if changed; no architecture/runbook redesign; revert text diff |
| docs/release-v0.13.md (new) | Structure in section 10; explicitly preparation/unreleased, include verified security decisions and known limits | Cross-document version, evidence, security and release checklist review | Stage 2 creation only, not publication; remove newly created draft if abandoned |

### D. Version metadata unification

| Files | Minimum edit | Acceptance | Authorization / risk / rollback |
| --- | --- | --- | --- |
| backend/pyproject.toml; backend/app/__init__.py; backend/uv.lock; backend/tests/test_version.py; frontend/package.json | Exact current release fields 0.12.0 → 0.13.0; editable project lock metadata only | backend/tests/test_version.py checks distribution/app/FastAPI/CLI/frontend; review lock diff contains no dependency resolution; CLI/version/health consumers consistent | Stage 2; stale installed distribution can fail test and must be reported; revert the grouped version diff |
| README.md | Current development metadata 0.13.0, unreleased until publication | No conflict with preserved v0.12 published history or new notes | Stage 2; revert text diff |
| frontend/src/app/[locale]/page.tsx; frontend/src/app/[locale]/(auth)/layout.tsx | Additional identified paths: update current hero/auth/footer version and capability summary only; preserve historical milestones | Target existing frontend tests/type/lint checks and inspect displayed current text; no new test that simply duplicates a literal | Explicit inclusion in Stage 2 allowed paths; presentation risk only; revert text diff |
| frontend/bun.lock; backend/app/main.py; backend/cli/commands.py; health route; Alembic revisions | No direct change expected | Confirm root lock has no version and shared consumers resolve 0.13.0; sole head unchanged | No invented fields, duplicate version constants or migration |

### E. Maintainer decisions

Approve the selected R1 remediation versus a specific time-limited exception; decide each enumerated residual family/CVE with owner/rationale/re-review/mitigations; acknowledge P1-17 incomplete global quotas and fail-open/cooperative limits; determine frontend image scan/provenance evidence required for the release candidate. Confirm the Stage 2 allowed paths and reproducibility policy. Risk acceptance is not inferred from passing CI, no-dsa, fix_deferred or portfolio positioning.

Final Source Review, final CI/regressions and publication remain separate gates. No PR, tag, GitHub release, push or deployment is authorized here.

Proposed focused checks after authorization (not run in Stage 1): from backend, `uv run pytest tests/test_version.py` for D, and `uv run pytest tests/core/test_deployment_contract.py tests/core/test_operational_observability.py` if B changes image/probe contracts. From frontend, use existing `bun run type-check`, `bun run lint` and `bun run test:run` when current UI/version display changes. Required final CI remains unchanged, including dedicated PostgreSQL/connected jobs; a local unit pass cannot substitute for those service gates. Image-remediation acceptance additionally requires an actual candidate build/package inspection/unchanged-severity Trivy scan, not a source-only test. Select exact image commands and artifact identities when the candidate is approved; none is executed or authorized by this paragraph.

### F. Explicitly deferred environment work

Local/manual demo, full production Compose/staging, TLS/proxy/DNS/firewall, optional commercial smoke and full paired restore with measured RPO/RTO remain deferred under the amendment. If later requested, authorize environment/resource identities and any commercial budget first; do not make them default blockers or silently execute them in Stage 2. Security verification of a chosen fix is distinct from a deferred commercial-production certification.

## 13. Release Blocking Items

1. **Fixable HIGH unresolved:** installed libzstd1 remains vulnerable. Before a release claim, verified remediation or an explicit policy-compliant time-limited maintainer exception is required.
2. **Residual security dispositions pending:** no maintainer decision supplied for the other 53 records, their exposure uncertainty or P1-17 limits. No automatic risk acceptance or “not applicable” designation has been made.
3. **Implementation/release gates not executed:** current release metadata remains 0.12.0; identified current documentation/display errors and v0.13 release preparation remain proposed. Stage 2 review/authorization, appropriate regressions, Final Source Review and maintainer publication are outstanding.
4. **Artifact evidence limitations to resolve with chosen security path:** base index/platform-child identity not independently confirmed and frontend image scan absent. These are explicit evidence gaps for the maintainer's release-candidate plan, not fabricated known vulnerabilities or evidence of a failed deployment.

No new confirmed active P0 in current source was found. This audit cannot prove absence of defects. Deferred production/commercial/restore validation is not itself reintroduced as a default release blocker. **Final Source Review PASS, Atomic 8 COMPLETE, release-ready and v0.13.0 RELEASED are not declared.**

## 14. Verification Results

| Check requested separately | Result |
| --- | --- |
| Baseline Git verification | PASS, exact branch/refs/tree/tag, initially clean and empty staging |
| Required documentation/source inspection | Completed read-only; implementations and test coverage traced rather than inferred from titles |
| All 30 finding rows | Complete, 4 P0 + 17 P1 + 9 P2 |
| Main #218 actual jobs/logs | Independently retrieved, 18 successful jobs; historical CI results distinguished from local execution |
| T218 complete inventory / T211 comparison | 54/54 rows recovered; 14 CVEs, 22 packages; identical normalized records; zero missing rows |
| Public advisory corroboration | Official Debian trackers/source package pages and OpenSSL advisories checked; main Debian advisory page access restricted, tracker DSA record supplied corroboration |
| Base registry metadata | LIMITED: anonymous lookup failed, no manifests/layers downloaded; base index/child type unconfirmed |
| Migration graph | Static AST graph: sole head 0046_add_workflow_run_actor_identity; no Alembic/DB execution |
| Existing local Markdown link targets | PASS for seven current overview/security/environment/operations guides; missing inline notes path separately identified |
| New report structure/inventory/whitespace | Checked after writing: required 15 sections, 30 finding rows, 54 inventory rows, unique counts/statuses and final newline |
| Local application tests / builds / scans / services | NOT RUN; not required for this audit-only Markdown change. Historical tests are not represented as reruns |
| Side effects | No dotenv/private configuration reads, dependency install/upgrade, app/CI/version/test edits, paid calls, Docker/WSL/services, containers/volumes/DB changes, Actions rerun or publication |

## 15. Git State

Expected and post-write read-only verified state:

```text
?? docs/v0.13/atomic8-integration-release.md
```

Branch main; HEAD/main/origin/main remain 4eab6a2d196633814be12e32d519c0ebfdc126cf; HEAD tree remains db012223c67d1dfca6d7f48ce295e0abe8668d10; peeled v0.12.0 remains 6e4cca6bc188d829bc09431080b08ad86e37f3fb. Staging empty; git diff --check succeeds; new-file whitespace checked separately because untracked files are excluded from ordinary git diff. No add/commit/push, branch/PR/tag/release operation performed.

Await ChatGPT Atomic 8 Stage 1 Report Review.



## Stage 2A — Targeted Security Remediation

Date: 2026-12-02 (Asia/Shanghai). Stage 1 Report Review PASS is the supplied maintainer decision. Stage 2B has not started.

**SOURCE REMEDIATION IMPLEMENTED — IMAGE VERIFICATION PENDING**

### 1. Exact baseline

Branch main; HEAD/main/origin/main `4eab6a2d196633814be12e32d519c0ebfdc126cf`; HEAD tree `db012223c67d1dfca6d7f48ce295e0abe8668d10`; peeled v0.12.0 `6e4cca6bc188d829bc09431080b08ad86e37f3fb`. All matched before editing. Initial status was exactly the expected untracked Stage 1 report, staging empty and git diff --check successful. A nonempty worktree containing that report was expected, not repaired.

### 2. Stage 1 report preservation

The exact original report was **68,806 bytes**, SHA-256 **42add0009df02a4db53b1ad2c737ce2dc39923cf0f859f3f3872715af837a2f2**. This section was appended as bytes; the original byte prefix and its hash were verified after writing. No Stage 1 row, scan, status or historical NOT RUN was overwritten. Statements above about only adding a report and proposing implementation describe Stage 1, not the later Stage 2A source changes.

The entire 54-row inventory remains historical T218 evidence. No new scan count is asserted here. Stage 1 advisory corroboration is dated evidence; the target advisory/package status was independently refreshed for Stage 2A below.

### 3. Official advisory verification

Official sources re-read on the audit date:

| Source | Verified contract |
| --- | --- |
| [Debian CVE tracker](https://security-tracker.debian.org/tracker/CVE-2026-124851) | Source libzstd; release-specific patched versions; hostile compressed input can disclose decompressor buffer contents. Actual AgentForge image reachability is not established by the description |
| [DSA-6657-1](https://security-tracker.debian.org/tracker/DSA-6657-1) / [trixie binary package](https://packages.debian.org/trixie/libzstd1) | libzstd1 **1.5.7+dfsg-1+deb13u1**, official trixie-security package; installed T218 version 1.5.7+dfsg-1 remains the historical vulnerable version |
| [DLA-4946-1](https://security-tracker.debian.org/tracker/DLA-4946-1) / [bookworm binary package](https://packages.debian.org/bookworm/libzstd1) | libzstd1 **1.5.4+dfsg2-5+deb12u1** for bookworm; do not compare bookworm against the trixie floor |
| Binary package dependency metadata | Both linked package pages list libc6 >= 2.34. No extra package addition was selected; actual APT dependency resolution remains image-build evidence pending |
| [APT manual](https://manpages.debian.org/trixie/apt/apt-get.8.en.html) / [dpkg manual](https://manpages.debian.org/trixie/dpkg/dpkg.1.en.html) | Targeted install/only-upgrade behavior and Debian version comparison; ordinary lexicographic version comparison is not used |

The bookworm page has architecture-specific differences; available fixes are not inferred for arbitrary architectures. Authorized image verification must check the chosen actual platform. Scanner status=fixed means the scanner has fix metadata, not that AgentForge installed it.

### 4. Strategy A evaluation

The [official Python image publication definition](https://raw.githubusercontent.com/docker-library/official-images/master/library/python) currently lists Python 3.12 Debian-slim trixie and bookworm variants, including amd64 and arm64v8; its referenced source commit is `3d7e95597e56a415d9e4abc0f15877e005d2cb2e`. This is an upstream **Git commit**, not an OCI digest. The [upstream slim-trixie Dockerfile](https://raw.githubusercontent.com/docker-library/python/master/3.12/slim-trixie/Dockerfile) confirms its Debian base family.

Neither publication metadata nor a Dockerfile proves the installed libzstd1 version of a particular built image. No current candidate registry index/platform-manifest/config identity and package inventory were obtained. Stage 1's historical resolved python reference and final backend manifest remain historical evidence only. No image content was pulled, no registry troubleshooting resumed, and no digest was guessed. Strategy A was therefore **not selected as verified remediation**. No default base reference was changed.

### 5. Strategy B evaluation

Selected: a shared `security_base` derived from the unchanged `PYTHON_IMAGE` argument, with a release-aware libzstd1 floor. This applies to explicit production overrides as well as the development/CI default when they satisfy the supported Debian-slim prerequisites.

One build-time RUN:

1. Reads `/etc/os-release`; selects distinct verified Debian bookworm/trixie minimums. Unknown/missing distribution metadata or package data fails instead of borrowing another release's floor.
2. Queries the installed libzstd1 version using dpkg-query. If already at or above the floor, it retains that version without requesting a downgrade or needless update.
3. Otherwise creates a temporary source list for **https://security.debian.org/debian-security**, the matching release's security suite and the Debian archive keyring via signed-by. APT sourceparts are disabled for this operation and a separate temporary list directory avoids reusing inherited repository indexes. Inherited source files are not rewritten. Default APT signature validation remains enabled.
4. Runs APT update with Error-Mode=any, then installs only named libzstd1 with --only-upgrade, --no-remove and --no-install-recommends. No blanket upgrade/dist-upgrade, new mirror, downgrade option, ignore flag or startup-time update is introduced. Selection is intentionally limited; actual dependency actions must still be inspected at build time.
5. Queries and compares the resulting installed version using `dpkg --compare-versions ... ge ...`. Failure propagates via set -eu; there is no fallback. A fixed-label line prints only distro and package version for future build evidence.
6. Removes the temporary source/list directories and APT indexes in the same RUN layer.

### 6. Selected implementation and rationale

`backend/Dockerfile` now creates the shared security stage once; both dependency builder and final runtime inherit it. Updating only the default mutable Python tag would not protect explicit production PYTHON_IMAGE overrides. Updating only the builder would leave runtime libraries vulnerable. The conditional targeted operation retains a newer patched package while still enforcing a mandatory final floor check.

This is a **source remediation**, not evidence that APT resolved successfully or an effective candidate image contains the patch. No language dependency graph, lock, application logic, Compose, CI, version or publication file was changed. Reverting this candidate consists of reverting the two tracked source/test diffs and separately preserving the report's history; no deployed data or images were changed.

### 7. Actual Docker build topology

Source topology, not an executed build:

```text
UV_IMAGE ----------------------> uv_binary -- /uv --> builder
PYTHON_IMAGE --> security_base ---------------------> builder
                         \--------------------------> runtime
builder -- /app/.venv and explicit /app content ----> runtime
runtime: USER appuser; existing HEALTHCHECK; existing CMD
```

Only security_base directly uses PYTHON_IMAGE. Builder and named runtime both use security_base. uv binary provenance remains separately controlled by UV_IMAGE. Production app/Worker/Beat/Flower/migrate still select the same project/release backend artifact through unchanged Compose anchors. Development Compose and Main CI still use the unchanged Dockerfile defaults. No role-specific package drift is introduced by the source topology.

### 8. Compatibility analysis

- Defaults remain python:3.12-slim and ghcr.io/astral-sh/uv:latest. Production still requires explicit PYTHON_IMAGE/UV_IMAGE; overrides and immutable ref syntax are preserved. No new build argument or Compose input is required.
- Verified release branches cover current upstream Python 3.12 Debian-slim bookworm and trixie families, rather than silently hardcoding trixie. No actual selected production override was supplied/read, so compatibility with every private/custom reference is **not verified**.
- The operation assumes Debian release metadata, installed libzstd1, APT/dpkg, CA certificates and Debian archive keyring as in the stock supported base family. Unknown releases/custom minimal derivatives fail explicitly pending a verified version contract; no support for Alpine, Ubuntu, sid or unverified historical Debian images is invented. No concrete conflicting supported input was found in the public project templates. If an actual supported override conflicts, stop and request a scoped compatibility decision rather than weakening the guard.
- Existing frozen uv dependency installs, multi-stage application copies, no-dev installation, runtime user, writable directories, health probe and CMD remain. UV_IMAGE is not upgraded. The system library in builder/runtime now comes from one shared stage.
- Same-release backported libzstd1 is the minimum intended native-library change; ABI/import behavior and repository availability still require the actual build. A Python wheel can bundle another native library, which this OS package operation does not prove patched.
- The minimum is deliberately not an exact install pin: future safe versions are retained. Mutable default tags and live Debian indexes mean no bit-for-bit reproducibility claim. Future candidate evidence must record base/platform identities, APT-selected version and final image digest. Production base pins alone do not freeze package repositories.

### 9. Test contract changes

Existing deployment test's `FROM ${PYTHON_IMAGE}` count changes from two to one **together with explicit assertions** that security_base derives from it and builder/runtime both inherit security_base. The assertion was not simply removed. Existing UV/default/frozen/no-dev/non-root/frontend checks remain, as do explicit COPY/context, health, production-role artifact and environment-isolation tests.

One additional test, `test_shared_security_base_enforces_targeted_debian_fix`, checks the single RUN layer, two release floors, fail-closed release branch, pre/post dpkg queries and Debian comparisons, preservation of newer versions, official signed security source, isolated APT indexes, strict update failure handling, targeted only-upgrade/no-remove install, final check before cleanup and absence of dangerous bypass flags.

These are static build contracts. They cannot certify installed packages or eliminate the image-verification gate. Before the Dockerfile edit, the updated/new tests were executed against the old Dockerfile: **2 failed, 43 deselected**, exit 1, as expected (old two-base topology and missing security stage).

### 10. Actual local regression results

All final tests below used the existing backend .venv and established synthetic offline launcher, with AGENTFORGE_ENV_FILE=none, disabled plugin autoload and fresh owned basetemp paths. No dependency install, real dotenv, external database, real Docker or existing app service was used. Deployment execution tests use fake Docker. Full frontend regression was not rerun because frontend source/config/dependencies are unchanged; Stage 3 still requires full-version backend/frontend regression.

| Check | Actual result | Exit | Timing |
| --- | --- | --- | --- |
| Priority contracts/security/config/observability | 424 passed, 54 warnings in 33.78s | 0 | 39.640 s launcher elapsed |
| Atomic 7 focused | 110 passed, 54 warnings in 0.36s | 0 | 6.313 s launcher elapsed |
| Exact backend focused | 346 passed, 54 warnings in 31.45s | 0 | 37.406 s launcher elapsed |
| Exact backend broad | 1586 passed, 150 warnings in 55.85s | 0 | 62.313 s launcher elapsed |
| Ruff check app/tests/cli | All checks passed! | 0 | 0.078 s launcher elapsed |
| Ruff format --check app/tests/cli | 517 files already formatted | 0 | 0.062 s launcher elapsed |
| ty check | Found 2 diagnostics | 0 | 1.516 s launcher elapsed |
| Python syntax | AST parse of changed deployment test passed | 0 | No bytecode compilation required |
| Security RUN POSIX shell syntax | Git sh -n parsed the extracted RUN; no commands executed | 0 | Outside sandbox after MSYS permission failure |
| Dockerfile contract/mutation | Controlled results in section 11 | 0 for valid control | Static/synthetic evidence only |
| git diff --check / report whitespace | PASS after final report append | 0 | Includes separate untracked Markdown check |

Atomic 7 remains 110; focused 345 -> **346** and broad 1585 -> **1586** because exactly one test was added. The final pytest selections have zero failures/errors/skips. Existing warnings remain 54 for the smaller selections and 150 for broad. Ruff format checked 517 files. ty exits 0 with two existing warnings, not zero diagnostics: background/durability.py:123 argument type and background/executor.py:130 optional datetime comparison. Neither file was edited.

Environment failures are preserved as failures, not counted as PASS: the initial sandboxed priority run reported fixture errors and stalled; its identified pytest child was stopped after 253.282 seconds, launcher recorded exit 4294967295, and no completed test count is claimed. A separate sandbox shell parse failed because MSYS could not create its Windows named object (0xC0000022). The same authorized offline priority tests and parse-only check were then approved outside the sandbox and completed successfully. No production service was stopped. Subsequent regressions used the same approved offline approach; no failing source assertion was suppressed.

Exact final pytest selections (repository root; ATOMIC4_RESULT selected separate a8-2a-* log files; --basetemp uses the corresponding fresh subdirectory of .cache/atomic8-stage2a):

```powershell
python .cache/atomic4-offline/run.py pytest tests/core/test_deployment_contract.py tests/core/test_atomic6_security.py tests/core/test_atomic7_demo_provider.py tests/core/test_config.py tests/core/test_operational_observability.py -q --tb=short -p no:cacheprovider --basetemp=D:/agent_project/agentforge/.cache/atomic8-stage2a/priority-final-temp
python .cache/atomic4-offline/run.py pytest tests/core/test_atomic7_demo_provider.py -q --tb=short -p no:cacheprovider --basetemp=D:/agent_project/agentforge/.cache/atomic8-stage2a/atomic7-temp
python .cache/atomic4-offline/run.py pytest tests/core/test_atomic7_demo_provider.py tests/test_agents.py tests/test_security.py tests/test_services_conversation.py tests/test_conversation_message_ownership.py tests/api/test_conversation_authorization.py tests/api/test_auth.py tests/core/test_atomic6_security.py tests/core/test_deployment_contract.py tests/core/test_operational_observability.py tests/knowledge/test_document_service.py -q --tb=short -p no:cacheprovider --basetemp=D:/agent_project/agentforge/.cache/atomic8-stage2a/focused-temp
python .cache/atomic4-offline/run.py pytest tests/api tests/core tests/worker tests/workflow tests/knowledge tests/agent_runtime tests/composition tests/integrations tests/tool tests/schemas tests/workspace tests/test_core.py tests/test_version.py tests/test_security.py tests/test_agents.py tests/test_services_conversation.py tests/test_conversation_message_ownership.py -q --tb=short -p no:cacheprovider --basetemp=D:/agent_project/agentforge/.cache/atomic8-stage2a/broad-temp
python .cache/atomic4-offline/run.py ruff.exe check app tests cli
python .cache/atomic4-offline/run.py ruff.exe format --check app tests cli
python .cache/atomic4-offline/run.py ty.exe check
```

Complete local outputs are retained in ignored .cache/atomic4-offline/a8-2a-*.json and stdout/stderr logs. These are test artifacts, not additional deliverable source changes. The approved -p no:cacheprovider avoids pytest cache writes and does not deselect tests.

### 11. Mutation evidence

The changed test and both Dockerfiles were copied to an owned temporary directory. Pytest root/confcutdir pointed at the isolated copy, with plugin autoload/cache disabled. No real source was edited for mutation. The temporary directory was removed after resolving and verifying that it was inside the owned workspace cache.

| Case | Isolated change | Actual result |
| --- | --- | --- |
| Control | Unmodified current candidate | 2 passed, 43 deselected; exit 0 |
| Inheritance mutant | Runtime FROM security_base replaced with FROM PYTHON_IMAGE | 1 failed, 1 passed, 43 deselected; exit 1 |
| Upgrade mutant | Targeted apt-get install replaced with true | 1 failed, 1 passed, 43 deselected; exit 1 |

SHA-256 checks of real backend Dockerfile, deployment test and frontend Dockerfile were identical before/after mutation execution. Full results are in ignored .cache/atomic8-stage2a/mutation.json. Mutation proves these source-contract defects are detected, not the actual package fix.

### 12. Remaining vulnerabilities

All **54 historical records** remain in Stage 1 section 6. No fresh scan has removed the target. For the other **53 records / 13 CVEs / 7 source families**, the known Stage 1 distribution status, exposure analysis and uncertainty remain applicable as dated evidence; these advisories were not all independently re-fetched in this target-only stage:

| Source family | Records | Known Stage 1 fix state / remaining uncertainty | Proposed action / decision |
| --- | ---: | --- | --- |
| util-linux | 36 | No confirmed trixie fix; privileged mount/nsenter paths; actual binaries/capabilities/indirect paths not inspected | Retain exposure review and pending maintainer decision |
| acl | 1 | No confirmed trixie fix; unstable ABI change is not a supported patch | No sid mixing; pending maintainer decision |
| ncurses | 4 | No confirmed trixie fix; infocmp hostile-input reachability unverified | No blanket library/CLI inapplicability claim; pending decision |
| sqlite3 | 3 | No confirmed trixie fix; PostgreSQL primary storage does not exclude SQLite in transitive components/Beat | Verify actual paths/options; pending decision |
| openssl | 6 | fix_deferred; QUIC paths/native linkage not fully inspected; upstream Low does not replace scanner HIGH | Pending decision and distribution update review |
| systemd | 2 | No confirmed trixie fix; homed not launched in source, effective environment not inspected | Pending decision; non-root is not an exemption |
| perl | 1 | fix_deferred; Archive::Tar indirect/hostile-input path unverified | Pending decision; no automatic acceptance |

Existing mitigations are non-root execution, loopback bindings, internal DB/Redis network, explicit egress topology and bounded ingress/parser/provider controls. Their limits remain those in Stage 1 sections 7–8; portfolio positioning is not an exploitability finding. Proposed accountable owner: maintainer WmsL2 with a designated security reviewer (assignment and acceptance pending). Proposed re-review: **2026-12-09 or before an earlier formal release date**. This is a review target, not an approved exception or expiry of an approved acceptance. No risk exception was approved, and no ignore list, severity, exit-code, ignore-unfixed setting, pip-audit gate or required CI was changed.

### 13. Actual image verification status

**SOURCE REMEDIATION IMPLEMENTED — IMAGE VERIFICATION PENDING**

Actual Docker build, APT resolution, effective installed version, native import/ABI behavior and Trivy rescan: **NOT RUN**. No Docker/WSL, registry troubleshooting, application deployment, private database or paid Provider call was performed. No CVE FIX VERIFIED, Actual Docker Build PASS, Actual Trivy Rescan PASS or 54 -> 53 vulnerability reduction is claimed.

Unchanged CI Docker job runs only on push/main after lint/test; it remains skipped on PR events under the original condition. No PR or Actions rerun was created. A future merged Main build may provide logs and Trivy output, but a cached build may omit the package-version print and a table that omits fixed CVEs may not show the patched installed package. Totals alone do not prove target remediation.

Before release, separately authorized isolated build or future Main CI must provide: exact source commit/diff identity; base registry reference, platform, index versus manifest and config identities; candidate final image digest; actual scan target; actual dpkg-query libzstd1 version satisfying its release floor; complete unchanged-policy Trivy output; explicit comparison confirming the original package/CVE record is absent or explaining why it persists. Native bundled copies require separate applicability evidence where relevant.

If Main logs are insufficient, the minimum further proposal is an approved isolated candidate-image inspection running dpkg-query and release/version comparison against that exact image, plus an unchanged-policy full Trivy scan tied to its digest. This report does not authorize that build/inspection or a CI edit. Frontend image scanning remains a distinct Stage 1 evidence gap.

### 14. Release blockers

- Target security remediation still lacks actual image evidence or an explicitly approved policy-compliant exception. Source tests do not close this release blocker.
- Remaining 53 vulnerability records and P1-17 residual resource limits still require explicit maintainer disposition; none was silently accepted.
- Stage 2A source review is pending. Stage 2B metadata/document preparation has not started; current version remains 0.12.0. Final Source Review and Stage 3 full-version regressions remain future gates.
- Deferred production deployment, complete staging/commercial smoke/full restore remain honestly NOT RUN under the roadmap amendment; they are not reintroduced as default engineering-portfolio blockers.

### 15. Final Git state

```text
 M backend/Dockerfile
 M backend/tests/core/test_deployment_contract.py
?? docs/v0.13/atomic8-integration-release.md
```

All three paths are authorized. Changes remain local and unstaged. Branch main, HEAD/main/origin/main, HEAD tree and peeled v0.12.0 remain the exact baseline above. Staging empty; git diff --check and separate report whitespace/newline checks pass. Original Stage 1 byte prefix SHA-256 is preserved. No add/commit/amend/push/merge, branch/PR/tag/release/Actions operation, dependency/version change or Stage 2B work occurred. Ignored offline test/log/mutation artifacts are not extra tracked changes.

No Final Source Review PASS, Atomic 8 COMPLETE, Release Ready or v0.13.0 RELEASED declaration is made.

Await ChatGPT Atomic 8 Stage 2A Report Review.


## Stage 2B — Release Preparation

Date: 2026-12-02 (Asia/Shanghai). Stage 1 and Stage 2A Report Review PASS are supplied maintainer decisions. Target: **AgentForge v0.13.0 - Engineering Hardening**. Current state: **Release preparation — NOT RELEASED**; actual image remediation remains unverified. This stage prepares metadata/docs and offline evidence, not publication or final acceptance.

### 1. Exact baseline

Branch main; HEAD/main/origin/main `4eab6a2d196633814be12e32d519c0ebfdc126cf`; HEAD tree `db012223c67d1dfca6d7f48ce295e0abe8668d10`; peeled v0.12.0 `6e4cca6bc188d829bc09431080b08ad86e37f3fb`. All matched before editing. Initial worktree had exactly the two unstaged Stage 2A source/test modifications plus the untracked Atomic 8 report. Staging empty; git diff --check passed. No unexpected baseline was reset, stashed, switched or overwritten.

Required source/documents were read against current code, including all seven historical Atomic reports and actual config, auth/session, Workspace, health/logging/storage boundaries. Source and test locations from Stage 1 were used rather than inferring success from report headings.

### 2. Stage 1/2A report preservation

| Protected object at start | Bytes / SHA-256 | Final preservation rule |
| --- | --- | --- |
| Stage 1 original prefix | 68,806 / `42add0009df02a4db53b1ad2c737ce2dc39923cf0f859f3f3872715af837a2f2` | Exact byte prefix unchanged |
| Complete report through Stage 2A | 91,355 / `60c512a9173a00f42c4d895ed2f41e97cac07c2deec0f5869bb9f0f0093ef6e9` | Exact byte prefix unchanged; Stage 2B appended only |
| backend/Dockerfile | 3,159 / `9ecb29956dd8a2ea2b4837dc9d9076c830963730b68dac11984f75186a2abc10` | Entire file unchanged during Stage 2B |
| backend/tests/core/test_deployment_contract.py | 20,237 / `806b46c283328fd2aebf25f2a18caed017e2e3be6cd3b12bd745faa67f1e5c24` | Entire file unchanged during Stage 2B |

The existing security_base origin, builder/runtime inheritance, release-specific floors, signed official APT source, Debian comparisons, failure handling, frozen/no-dev/non-root/COPY/health contracts were re-read and re-tested without redesign. No confirmed source defect requiring additional security edits was found. Original NOT RUN and proposal statements retain their historical stage scope.

### 3. Version metadata changes

| Exact repository-relative path / field | Before | After / verification |
| --- | --- | --- |
| backend/pyproject.toml project.version | 0.12.0 | 0.13.0 |
| backend/app/__init__.py __version__ | 0.12.0 | 0.13.0 |
| backend/uv.lock agentforge editable project.version | 0.12.0 | 0.13.0; only this lock field changed |
| backend/tests/test_version.py EXPECTED_VERSION | 0.12.0 | 0.13.0; all existing assertions retained |
| frontend/package.json root version | 0.12.0 | 0.13.0; no dependency edits |
| Installed editable agentforge distribution | 0.12.0 | 0.13.0 using local-only project refresh |
| FastAPI / CLI / liveness | Shared app version | Actual 0.13.0; CLI exit 0; liveness HTTP 200 through in-memory ASGITransport |
| frontend/bun.lock | No root version field | Unchanged; no invented version or dependency re-resolution |

Additional UI paths were already identified in Stage 1 and re-read before editing:

| Exact path | Current-display field | Before | After |
| --- | --- | --- | --- |
| frontend/src/app/[locale]/page.tsx | Hero badge | v0.8 · Workspace & RBAC | v0.13.0 · Engineering Hardening |
| frontend/src/app/[locale]/page.tsx | Current capability-summary version ceiling | through v0.8 | through v0.13.0 |
| frontend/src/app/[locale]/page.tsx | Current CTA label | AgentForge v0.8 | AgentForge v0.13.0 |
| frontend/src/app/[locale]/page.tsx | Current CTA heading | Workspace-scoped authorization completes the v0.8 release layer. | Engineering hardening for the v0.13.0 development line. |
| frontend/src/app/[locale]/page.tsx | Footer | v0.8 Workspace & RBAC | v0.13.0 Engineering Hardening |
| frontend/src/app/[locale]/(auth)/layout.tsx | Current auth badge | AgentForge v0.8 · Workspace & RBAC | AgentForge v0.13.0 · Engineering Hardening |

Historical v0.8 milestone data and chronological descriptions in these files remain unchanged. No separate version mechanism, new health/CLI constant, API v1 change or migration was introduced. Static revision-graph inspection again found the sole head `0046_add_workflow_run_actor_identity`.

### 4. Dependency graph verification

Before editing, parsed manifest/lock structures and installed distributions were captured in ignored .cache/atomic8-stage2b/before.json. After editing:

- Entire parsed backend/pyproject.toml matches after removing only project.version.
- Entire parsed backend/uv.lock matches after removing only agentforge's own version. All **128 third-party package entries**, source/artifact records, resolution markers, requirements and dependency edges remain identical.
- Entire parsed frontend/package.json matches after removing only root version. frontend/bun.lock is byte-identical to the snapshot; its root workspace has no version.
- All **144 installed third-party distributions** retain their exact versions. Only agentforge's installed editable metadata changed. No third-party library was installed or upgraded; cached build modules were imported read-only for this one operation.
- Stage 2A source hashes match; no production business, CI, Compose, security filter or migration diff exists.

The environment did not have hatchling installed in the backend .venv. Existing host uv cache modules (hatchling 1.33.0, pathspec 1.1.1, trove-classifiers 2026.9.21.13, editables 0.6) were reused transiently through PYTHONPATH, together with already installed dependencies. Pip ran `--no-index --no-deps --no-build-isolation --no-compile --disable-pip-version-check --editable <local backend>`, with PIP_CONFIG_FILE disabled. This builds/installs only the local project; subsequent tests use the normal clean launcher without that temporary PYTHONPATH.

The first sandboxed project-refresh attempt failed while copying the prepared editable wheel (WinError 3), before installation. An approved outside-sandbox retry with a fresh owned TEMP/TMP succeeded. No network/bootstrap dependency installation was attempted. The earlier sandboxed version probe stalled and its specifically identified process was stopped; the same read-only check then passed outside the sandbox. These incomplete/failed attempts are not counted as successful tests. Existing synthetic settings avoided dotenv and real service access throughout.

### 5. Documentation changes

- README.md: current v0.13.0 development metadata and the new Engineering Hardening / 工程加固 section; all seven areas and Foundation/Core boundary; explicit preparation/unreleased, security and runtime limits; demo/release/audit links. Correct v0.12 published status, independently reconfirmed through GitHub release API: published 2026-11-24T09:05:39Z, draft/prerelease false. Historical release capability sections retained.
- SECURITY.md: direct bcrypt instead of passlib; transaction/locking refresh semantics and access-token/socket revocation limits; separate application roles and Workspace RBAC; Secure/HttpOnly/SameSite cookies; bounded redaction, private storage and protected process-local metrics; absent notes reference removed. Existing vulnerability policy retained explicitly; no frontend bun-audit gate invented.
- docs/security.md: password/cookie clarification and current connected CI status versus local/production NOT RUN; source-remediation/image-verification boundary and pending disposition links.
- docs/demo.md: exact #217/#218 run links and historical connected PASS versus local/manual/production/commercial NOT RUN; preserves dedicated ports, isolation, synthetic accounts, real-login gates and manual plan.
- docs/release-v0.13.md: new preparation document containing all 12 requested sections, source boundaries, upgrade requirements, unchanged migration head, record-mapped security decision proposal, per-layer verification, demo guide, limitations, image plan and incomplete release checklist. No final commit/tag/CI/date invented.
- ENV_VARS.md, docs/deploy.md and docs/recovery.md were reviewed and remain unchanged: their current configuration/probe/derived-URL/paired-recovery contracts were consistent. Configured-versus-connected, role health, private storage, trusted TLS/proxy, NOT RUN restore and unmeasured RPO/RTO were retained. No edits merely to fill the allowed-file list.

### 6. Remaining vulnerability disposition proposal

The complete historical V01–V54 inventory is unchanged. Historical 54 HIGH / 0 CRITICAL, 14 CVEs, 22 binaries, 1 fixable + 46 no-confirmed-trixie-fix excluding 7 deferred remain the last scan facts. No actual candidate scan or reduced count exists.

All **14 official Debian CVE tracker pages** linked in Stage 1 were rechecked on 2026-12-02. The libzstd1 fix remains confirmed; no additional confirmed trixie fix was identified for the remaining records. More recent sid/forky packages do not supply a verified trixie remediation. No broader new-CVE scan was performed. Actual candidate scanning could find new/fixable records and remains required.

The complete [release decision table](../release-v0.13.md#security-findings-and-disposition) explicitly maps each group to package names, CVE IDs and original record IDs, with current fixability, application exposure, mitigations, unconfirmed reachability, proposed action, owner, deadline and approval status. It covers libzstd1 (1) and the other 53: util-linux 36, acl 1, ncurses 4, sqlite3 3, openssl 6, systemd 2 and perl 1.

Target status: **SOURCE REMEDIATION IMPLEMENTED — IMAGE VERIFICATION PENDING**. Other 53 are not fixed or risk-free. All exception proposals: **PENDING MAINTAINER APPROVAL**. Proposed owner is WmsL2 with a designated security reviewer; proposed re-review is **2026-12-09 or before an earlier formal release**. These are proposals, not assigned/approved risk acceptance. Non-root/isolation/portfolio use do not prove inapplicability. No further package upgrade, safety-policy change or risk exception occurred.

### 7. Verification matrix and provenance

| Layer | Historical or current evidence | Boundary |
| --- | --- | --- |
| Main #218 / merged Atomic 7 baseline | 18/18 successful jobs; backend 1669 passed, 136 skipped, 150 warnings, 84.39%; frontend 1054/43; Foundation 42; Connected 3, zero failures/errors/skips; persistence 5/5 | Not new CI for this unstaged 0.13.0 candidate; skipped tests are not PASS |
| Historical connected #217/#218 | OWNER/ADMIN/MEMBER authentication, Knowledge, approval/resume, Agent tool/revocation and real deterministic Provider HTTP | #217 maintainer-supplied/ChatGPT-verified; #218 independently read in Stage 1; no commercial model or manual demo claim |
| Historical #218 image | Backend build PASS; Trivy 54 HIGH / 0 CRITICAL | No frontend image scan; not the patched candidate |
| Stage 2A offline | Priority 424; Atomic 7 110; focused 346; broad 1586; controlled mutation detection | Source/synthetic evidence, not actual image contents |
| Stage 2B current offline | Actual results below; version/dependency/doc checks | No real PostgreSQL/Redis/Celery, browser E2E, Docker or production deployment rerun |
| Current candidate image, full local/manual demo, production Compose, commercial smoke, paired restore | NOT RUN; RPO/RTO unmeasured | Deferred runtime is not promoted to PASS |

### 8. Actual regression results

| Check | Status | Actual result | Launcher elapsed |
| --- | --- | --- | --- |
| Version + deployment contracts | PASS | 48 passed, 54 warnings in 54.51s | 76.438 s |
| Atomic 7 focused | PASS | 110 passed, 54 warnings in 0.51s | 10.203 s |
| Backend focused | PASS | 346 passed, 54 warnings in 35.87s | 43.141 s |
| Backend broad | PASS | 1586 passed, 150 warnings in 54.26s | 60.875 s |
| Ruff check | PASS | All checks passed! | 0.078 s |
| Ruff format check | PASS | 517 files already formatted | 0.047 s |
| ty check | PASS | Found 2 diagnostics | 0.765 s |
| Frontend Vitest | PASS | 1054 passed / 43 files | 43.516 s |
| Frontend coverage | PASS | 1054 passed / 43 files; thresholds passed; statements/lines 69.23%, branches 100%, functions 60.86% | 50.204 s |
| Frontend ESLint | PASS | ✖ 13 problems (0 errors, 13 warnings) | 9.438 s |
| Frontend type-check | PASS | PASS | 4.500 s |
| Version surfaces | PASS | distribution/app/FastAPI/CLI/liveness 0.13.0 | 5.203 s |
| Liveness HTTP via ASGITransport | PASS | HTTP 200; details.version=0.13.0; no listener/lifespan | 4.954 s |
| Connected Playwright collection | PASS (collection only) | 3 exact scenarios, zero runner errors | 0.703 s |
| Foundation Playwright collection | PASS (collection only) | 42 tests / 6 files | 1.094 s |
| Isolated frontend build | PARTIAL, exit 0 | Next 15.5.23 compile/static generation succeeded; standalone tracing copy EPERM warning; runnable package NOT VERIFIED | 49.844 s |
| Dependency/source preservation | PASS | 128 third-party lock entries, 144 installed third-party distributions unchanged; Bun lock and Stage 2A source hashes unchanged | Structural/hash checks |

Counts match the Stage 2B selections: standalone version/deployment selection is 3 version tests + 45 deployment cases; Atomic 7 110, backend focused 346 and broad 1586 are unchanged from Stage 2A because no tests were added or removed in Stage 2B. Final pytest selections have zero failures/errors/skips. Full Vitest and coverage each collect 1054 tests / 43 files. Coverage thresholds/configuration remain unchanged.

ESLint's 13 warnings are 12 source warnings plus one unused eslint-disable directive in generated frontend/coverage/block-navigation.js, produced by the requested coverage run; no source lint error or config relaxation. ty retains the same two warnings in background/durability.py:123 and background/executor.py:130. Vitest's existing diagnostic stderr is retained in logs, not described as zero warnings.

The isolated frontend build copied 417 tracked source/assets excluding every dotenv and reused existing node_modules through an owned junction. `bun --no-env-file run build` compiled/prerendered with Next 15.5.23 and exit 0, but warned that standalone traced-file copying could not create a Windows symlink (EPERM). Therefore the **overall local artifact check is PARTIAL**: compilation/static generation succeeded, a runnable standalone package was **NOT VERIFIED**. Runtime-config deprecation warnings also remain. No system privilege/config change, dependency install, Docker run or app server was introduced to conceal this limit. The original frontend build output was not overwritten.

Both Playwright operations used installed Node CLI with --list. Connected JSON contained the exact three expected identities and no runner errors; Foundation listed 42 tests in 6 files. No browser launched, service started or login bypass was added. The liveness check used AsyncClient/ASGITransport without lifespan or network listener and returned HTTP 200 with details.version=0.13.0; this is in-process route evidence, not a deployed health check.

Existing launcher outputs: ignored .cache/atomic4-offline/a8-2b-*.json/stdout/stderr. Isolated build/collection/project-refresh and dependency snapshots: ignored .cache/atomic8-stage2b. The same historical backend selections from Stage 2A were used with fresh a8-2b result names, -p no:cacheprovider and owned basetemp directories. Frontend scripts were test:run, test:coverage, lint and type-check. Static checks were Ruff check/format app tests cli, Python AST, local Markdown target/heading/whitespace checks and git diff --check. No threshold decrease, skipped-test addition, dependency refresh or security CI edit was made. These are evidence for later Stage 3 review, not a Stage 3 acceptance declaration.

### 9. Candidate image verification plan

No execution in Stage 2B. After separate authorization:

1. Identify the exact approved candidate commit (currently unassigned; baseline plus unstaged diff is not a final release commit), source/export hashes and intended platform.
2. Capture PYTHON_IMAGE/UV_IMAGE references and distinguish OCI index, chosen platform manifest and config identities. Build one isolated backend artifact and record its final manifest/config identity and scan target.
3. Inspect actual /etc/os-release and dpkg-query libzstd1 version in that exact artifact; prove Debian ge comparison against the matching bookworm/trixie floor. Cached build logs alone may not show package contents.
4. Obtain complete unchanged-policy Trivy output tied to the digest. Verify the specific original libzstd1/CVE-2026-124851 record is removed or explain persistence; compare all package/CVE/version/status records and newly introduced/fixable HIGH/CRITICAL. Counts alone are insufficient.
5. If future Main CI output lacks package/version or identity evidence, request the minimum separate isolated inspection plus full scan; do not weaken CI or infer a fix from Docker Build PASS. Assess native bundled copies and the separate frontend-image scan gap as needed.

Existing Docker job still runs only on push/main after lint/test and skips PR events under the original condition. No CI rerun, merge or publication was performed. This plan authorizes no runtime operation.

### 10. Release blockers

- Actual candidate libzstd1 image fix/identity/version/full-scan evidence remains absent, unless a separate explicit policy-compliant time-limited exception is approved. No exception is approved here.
- Remaining 53 historical records and P1-17 global-resource residuals await maintainer decisions; potential new candidate findings remain unknown until scanning.
- Stage 2B report review, Final Source Review, Stage 3 full-version acceptance and required candidate CI/publication gates remain pending. Source version 0.13.0 does not mean released.
- Local Windows standalone packaging is PARTIAL; resolve/review this environment limitation if a runnable local artifact is required. It is not a demonstrated production-image defect or a reason to edit unrelated business code.
- Full production deployment/staging, commercial Provider and full restore remain NOT RUN under the amendment, not default portfolio blockers. Their missing evidence is not converted to PASS.

### 11. Authorized file scope and diff accounting

Stage 2A Dockerfile/test are preserved byte-for-byte. Stage 2B modifies only approved metadata/docs plus the two Stage-1-identified current UI display paths. ENV_VARS/deploy/recovery remain unchanged after consistency review. Historical release and Atomic 1–7 files remain unchanged. All paths below are relative to D:/agent_project/agentforge; the review bundle records absolute paths and stats as well.

Tracked diff against unchanged HEAD (includes preserved Stage 2A):

```text
 README.md                                      | 30 ++++++++++++++---
 SECURITY.md                                    | 32 ++++++++++++++----
 backend/Dockerfile                             | 31 +++++++++++++++--
 backend/app/__init__.py                        |  2 +-
 backend/pyproject.toml                         |  2 +-
 backend/tests/core/test_deployment_contract.py | 46 +++++++++++++++++++++++++-
 backend/tests/test_version.py                  |  2 +-
 backend/uv.lock                                |  2 +-
 docs/demo.md                                   | 24 +++++++++++---
 docs/security.md                               | 23 +++++++++++--
 frontend/package.json                          |  2 +-
 frontend/src/app/[locale]/(auth)/layout.tsx    |  2 +-
 frontend/src/app/[locale]/page.tsx             | 10 +++---
 13 files changed, 177 insertions(+), 31 deletions(-)
```

Additionally new/untracked: docs/release-v0.13.md (complete preparation document) and docs/v0.13/atomic8-integration-release.md (full Stage 1/2A history with this append). Ordinary git diff --stat excludes untracked files; their full line/byte counts are included in the final review packet rather than omitted. The packet also contains actual baseline-relative Dockerfile and deployment-contract diffs, whose Stage 2B delta is zero. It is an ignored transfer artifact, not another source-scope change.

### 12. Final Git state

Branch main and exact HEAD/tree/main/origin/main/peeled v0.12.0 remain unchanged. Staging empty. Expected status is the 13 modified tracked paths in the stat plus the two untracked documentation files above. Stage 1 and complete Stage 2A byte-prefix hashes and both security-source hashes match. Local link/heading/path, report preservation, whitespace and git diff --check are verified separately after this append.

All changes remain local/unstaged. No branch, add/commit/amend/push/merge/PR/Actions/tag/release operation; no Docker/WSL/existing service/DB/volume operation; no real dotenv/credentials, commercial Provider, new third-party dependency or security exception. No Final Source Review PASS, Release Ready, Atomic 8 COMPLETE or v0.13.0 RELEASED declaration is made.

Await ChatGPT Atomic 8 Stage 2B Report Review.


## Stage 2B Review Fix 1 — Deployment Compatibility Documentation

Date: 2026-12-02 (Asia/Shanghai). Documentation-only RF-01 correction; no commit/push or runtime authorization. Actual image verification remains PENDING.

### 1. Finding

RF-01: docs/deploy.md described Python 3.12 Debian-slim conventions without explicitly identifying the security_base distribution restriction. The current source accepts Debian bookworm/trixie version contracts and rejects other or unrecognized distributions. This is a documentation drift correction, not a source redesign or compatibility approval.

Baseline verified: main; HEAD/main/origin/main `4eab6a2d196633814be12e32d519c0ebfdc126cf`; tree `db012223c67d1dfca6d7f48ce295e0abe8668d10`; peeled v0.12.0 `6e4cca6bc188d829bc09431080b08ad86e37f3fb`. Initial worktree contained exactly the 15 Stage 2A/2B candidate paths, staging empty, git diff --check successful. All 15 candidate hashes were recorded before edits, together with deploy/Bun lock/CI/Compose checks, in the review packet's before-hashes.json.

### 2. Source evidence and preservation

backend/Dockerfile:9 defines security_base from PYTHON_IMAGE; lines 13–15 select bookworm/trixie floors and reject all other cases; lines 17–32 use dpkg comparison, conditional signed official-security-source upgrade and mandatory final comparison; builder/runtime inherit security_base at lines 35 and 64. PYTHON_IMAGE/UV_IMAGE, frozen/no-dev, non-root, explicit COPY and health probe remain untouched.

Preserved Dockerfile SHA-256: `9ecb29956dd8a2ea2b4837dc9d9076c830963730b68dac11984f75186a2abc10`.
Preserved deployment contract test SHA-256: `806b46c283328fd2aebf25f2a18caed017e2e3be6cd3b12bd745faa67f1e5c24`.

The entire report through Stage 2B is preserved as an exact **112,476-byte** prefix, SHA-256 `e3bc03c1f1ab505f6a280c7d772a202e8427d2b70bc3c5cb8034f876016726c3`. Earlier 68,806-byte Stage 1 and 91,355-byte Stage 2A prefix hashes also remain unchanged. This section is appended only; previous test results, source proposals and NOT RUN states remain historical evidence.

### 3. Documentation changes

- docs/deploy.md: add the explicit support/failure/version/shared-stage contract beside base-image selection, official security-source network requirement, digest-versus-package reproducibility distinction, unverified candidate/custom production images and prohibition on bypassing version/signature checks. Add an existing relative release-document link.
- docs/release-v0.13.md: Upgrade Requirements now explicitly says only bookworm/trixie and rejects other/unrecognized distributions; adds network/reproducibility constraints. Known Limitations explicitly preserves unverified custom/candidate images, image remediation PENDING and pending maintainer confirmation. Existing Security Findings and Disposition already records the target pending image evidence and unapproved decisions; its policy/table is unchanged.
- docs/v0.13/atomic8-integration-release.md: append this RF-01 record only. No other source or candidate file changes in this round.

### 4. Compatibility restriction

PYTHON_IMAGE remains the existing input. The current libzstd1 floor is `1.5.4+dfsg2-5+deb12u1` for Debian bookworm and `1.5.7+dfsg-1+deb13u1` for trixie, using Debian comparison semantics. Unsupported/unrecognized distribution metadata fails the build; this does not establish universal custom-image compatibility. Builder/runtime share security_base. A below-floor build may need official Debian Security access; a base digest alone does not freeze subsequent package resolution. Do not bypass version checks or APT signature validation to pass a build.

Actual candidate images and custom production base references remain unverified. **Final compatibility-scope approval and all remaining-risk/exception decisions remain PENDING MAINTAINER CONFIRMATION/APPROVAL.** Documentation correction grants no compatibility certification, risk exception or release authorization.

### 5. Verification results

PASS: Markdown whitespace/newlines; local links/relative targets/headings; source-to-document release floors and stage/guard/source contract; all three historical prefix hashes; all 17 non-authorized snapshot-file hashes (13 other existing candidate paths plus Bun lock/CI/two Compose files); git diff --check; short status, empty staging and exact Git baseline. Before/after manifests and the RF-01-only documentation patch are included in the regenerated review ZIP.

Application tests were not rerun for this documentation-only fix. The historical Stage 2B results remain 110/346/1586 backend selections, frontend 1054/43, collection-only 3/42 and the recorded PARTIAL Windows standalone packaging check. No new PASS is attributed to those historical tests. Actual Docker Build, package-version inspection and Trivy scan remain NOT RUN. No package/dependency/version/CI/security-gate/Compose or business-source edit occurred.

### 6. Final Git state

This round changes exactly docs/deploy.md, docs/release-v0.13.md and this appended report. Current candidate status contains 14 modified tracked files plus the two untracked documentation files, 16 paths total; it preserves the original 15 candidates and adds docs/deploy.md. All changes remain local/unstaged, staging empty, main and all baseline refs/tree/tag unchanged. Complete absolute-path file/hash/stat manifests are included in the review ZIP; ordinary Git diff statistics exclude the two untracked documents.

No branch/add/commit/push/merge/PR/Actions/tag/release, Docker/WSL/service operation or risk-exception approval. Actual image verification, maintainer compatibility/risk decisions and final release gates remain outstanding. No Final Source Review PASS, Release Ready, Atomic 8 COMPLETE or v0.13.0 RELEASED declaration.

Await ChatGPT Atomic 8 Stage 2B Review Fix 1 Report Review.


## Stage 3 — Integration Acceptance & Release Closeout

Date: 2026-12-03 (Asia/Shanghai). Documentation-only closeout is authorized. Atomic 1–7 COMPLETE and Stage 1/2A/2B/RF-01 review PASS are supplied maintainer decisions. The implementation is merged; **Final Source Review of this closeout candidate remains PENDING**. No Tag/GitHub Release is authorized; no Atomic 8 COMPLETE or RELEASED declaration is made.

### 1. Exact baseline

Branch main; HEAD/main/origin/main `43acc15cce69208cdd5604e1d5114a2be703f21c`; HEAD tree `8d791c52bacf6d32c983fff12e5d7069d7c5c29a`. Reviewed candidate `ea6c696c9f4065aca78abb9842004021199d25dd` has the identical tree; `git diff <candidate> HEAD` has no file differences. Previous baseline is `4eab6a2d196633814be12e32d519c0ebfdc126cf`; peeled v0.12.0 remains `6e4cca6bc188d829bc09431080b08ad86e37f3fb`.

Initial worktree and staging were clean/empty; git diff --check passed. Local and remote v0.13.0 tag absent; GitHub release listing has no published v0.13.0. Read-only GitHub metadata independently corroborates these remote facts. No baseline repair or Git mutation took place.

The original **801-line / 118,335-byte** Stage 1/2A/2B/RF-01 report is preserved as an exact prefix, SHA-256 `41ddea898755aad7befe6ec84cd07eba33fc4a684a0e069188c11ba445d56d3f`. This section is appended only. Prior stage PENDING/NOT RUN statements remain historical, not rewritten as earlier approvals or executions.

### 2. Git integration verification

[PR #47](https://github.com/WmsL2/agentforge/pull/47) metadata reports merged=true, head ea6c696c9f4065aca78abb9842004021199d25dd, merge SHA 43acc15cce69208cdd5604e1d5114a2be703f21c, merged_at 2026-12-03T11:07:58Z. Merge parents are prior main 4eab6a2 and candidate ea6c696, matching a GitHub Merge Commit rather than the planned local fast-forward merge. Local main reflog records `merge origin/main: Fast-forward` at 43acc15.

Actual sequence: maintainer web merge first; ChatGPT's subsequent merge-identity/tree checks and local fast-forward synchronization next, as supplied; this turn independently corroborates the resulting PR, tree, ref, reflog and clean-baseline facts. No nonexistent pre-merge Final Source Review sign-off is invented. Equal implementation trees do not grant sign-off for these later documentation edits.

### 3. Actual PR CI evidence

[PR CI #219](https://github.com/WmsL2/agentforge/actions/runs/47091006012), run 47091006012, source ea6c696c9f4065aca78abb9842004021199d25dd: completed SUCCESS. Independently retrieved job metadata contains 17 success and 1 skipped Docker job under the unchanged PR trigger policy. Skipped Docker is not PASS. No Actions rerun occurred here.

### 4. Actual Main CI evidence

[Main CI #220](https://github.com/WmsL2/agentforge/actions/runs/47092921400), run 47092921400, source 43acc15cce69208cdd5604e1d5114a2be703f21c: completed SUCCESS, **18/18 successful jobs, no skipped jobs**. Independently retrieved actual job logs confirm:

| Evidence | Actual result | Boundary |
| --- | --- | --- |
| [Backend](https://github.com/WmsL2/agentforge/actions/runs/47092921400/job/144206292324) | 1670 passed, **136 skipped**, 150 warnings; coverage 84.39% | Job success does not turn skipped cases into PASS |
| [Frontend](https://github.com/WmsL2/agentforge/actions/runs/47092921400/job/144206292709) | Vitest 1054 passed / 43 files; Foundation Chromium 42 passed | Foundation controlled HTTP fixtures differ from connected service tests |
| [Connected](https://github.com/WmsL2/agentforge/actions/runs/47092921400/job/144206292465) | 3 tests, zero failures/errors/skips; persistence 5/5 | Real connected CI; not production Compose, commercial Provider or manual demo |
| [Security Scan](https://github.com/WmsL2/agentforge/actions/runs/47092921400/job/144206292660) | pip-audit: no known vulnerabilities found | Language dependency audit, not zero OS vulnerabilities |
| [Docker](https://github.com/WmsL2/agentforge/actions/runs/47092921400/job/144207100847) | Actual backend build and Trivy execution PASS; 53 HIGH / 0 CRITICAL | Informational scan exit-code 0; no frontend image scan |

These actual completed runs cover the integrated implementation. They are not a new CI run or local rerun for the current closeout documentation candidate. Final closeout commit/CI identities do not exist yet.

### 5. Connected E2E evidence

Actual #220 log JSON: OWNER, ADMIN and MEMBER each reached AUTHENTICATED_ME with HTTP 200. JUnit tests=3, failures=0, errors=0, skipped=0. Independent persistence groups document_index, membership_revocation, explicit_workflow, tool_workflow and provider_protocol each PASS. Provider counters: embeddings=5, plain_answers=1, tool_calls=2, tool_answers=2. The final log gate confirms Chromium and persisted scenario evidence passed.

These verify real Knowledge lifecycle, explicit Workflow approval/resume, Agent knowledge-tool/membership revocation, DB state and deterministic Provider HTTP, not mock-only browser traffic. They do not prove production Compose networking/ingress, commercial model quality/availability or an executed manual local demonstration. Historical #217/#218 remain in earlier stages and demo documentation.

### 6. Docker build and security remediation evidence

**TARGETED REMEDIATION VERIFIED IN MAIN CI #220 BUILD AND SCAN SCOPE**

The actual #220 trixie/amd64 security_base build logs show:

```text
Unpacking libzstd1:amd64 (1.5.7+dfsg-1+deb13u1) over (1.5.7+dfsg-1)
Setting up libzstd1:amd64 (1.5.7+dfsg-1+deb13u1)
libzstd1 security check: trixie 1.5.7+dfsg-1+deb13u1
```

The shared stage passes its mandatory Debian-version comparison. The same job builds, loads and scans the final agentforge:latest image; its Debian 13.8 scan no longer reports libzstd1/CVE-2026-124851. The maintainer accepts this scoped build/scan evidence and the limitations below.

| Object | Observed identity |
| --- | --- |
| BuildKit base reference | python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 |
| Exported image manifest | sha256:deab7b556bd21b396a3825b69fbd75dd75e89a376866de3b2fa49aaed602623f; descriptor media type application/vnd.oci.image.manifest.v1+json |
| Exported config | sha256:70f6a2834c91253951909589a830614ff7cf0462c24ac44b5850c5141a4e7c37 |
| Scan target | agentforge:latest; same job build/load/scan |
| Observed distribution/platform | Debian 13.8 / trixie; amd64 package log and linux/amd64 provenance material |

No independent final-image dpkg-query or complete native/bundled-library linkage check occurred. Base registry index versus platform manifest and runtime image ID remain independently unconfirmed; do not reinterpret action labels as such proof. Other custom production bases and frontend production image are unverified. This is not comprehensive production-image safety certification. No new local build, package upgrade, registry troubleshooting or scan was executed.

### 7. 54-to-53 record-level comparison

Both actual Docker logs (#218 job 143185527602 and #220 job 144207100847) were independently retrieved. The Unicode grid parser inherits merged cells per column and resets only fields with a horizontal separator; it retains the ncurses-bin inherited record. Normalized package/CVE/severity/status/installed/fixed-version rows were compared, not merely totals.

| Metric | Result |
| --- | ---: |
| Historical #218 rows / HIGH / CRITICAL | 54 / 54 / 0 |
| Current #220 rows / HIGH / CRITICAL | 53 / 53 / 0 |
| Added rows | 0 |
| Removed rows | 1: libzstd1 / CVE-2026-124851 / historical V35 |
| Changed remaining rows | 0 |
| Current affected / fix_deferred | 46 / 7 |
| Current unique CVEs / binary packages | 13 / 21 |

The freshly parsed #218 rows also exactly match the original 54-row historical inventory. Historical V01–V54 numbering/content is unchanged. V35 alone is resolved in the accepted #220 scope. All 53 remaining IDs below retain their scanner status, versions, exposure limitations and conditional maintainer deferral. No record is marked fixed, false-positive or inapplicable by risk acceptance. The parser, raw Docker logs, normalized inventories and comparison JSON are in the review ZIP.

### 8. Approved maintainer decisions

Approval authority is the user's explicit 2026-12-03 maintainer Release Closeout authorization, retained with review evidence; Codex approves no new exception.

- **Compatibility:** accept Debian bookworm/trixie as current security build support; other distributions fail closed; no version/signature bypass.
- **Target evidence:** accept Main #220 actual build/version-check/final-scan evidence for this engineering/portfolio release, including no independent final-image package/native-linkage inspection. Do not broaden to production certification.
- **Remaining 53 HIGH:** conditional, time-limited deferral of exactly the enumerated current records. Risk owner **WmsL2**; re-review **before formal publication, no later than 2026-12-09**. Rationale: engineering/demo scope, no fixed version listed for these trixie records, retained non-root/isolation/input controls, avoiding unverified cross-distribution upgrades, and acknowledged actual attack-surface/native reachability gaps. Portfolio use is not a blanket exemption.
- **Exclusions:** no approval for new vulnerabilities, newly confirmed fixes, changed environments, unverified production exposure or automatic extension after the deadline. Existing records remain affected/deferred and are not reclassified as harmless.
- **P1-17:** accept deferral of cross-process storage quotas, global queue limits and global Provider spending ceilings, preserving existing local request/input/parser/Agent execution limits. No new billing/quota platform.
- **Runtime:** accept Windows standalone packaging PARTIAL, production Compose/commercial smoke/complete paired DB-media restore/manual local demo NOT RUN. They remain in those states.

The [release disposition table](../release-v0.13.md#security-findings-and-disposition) preserves all group Package/CVE/Vxx identities, exposure, uncertainty and mitigations. Group counts: util-linux 36, acl 1, ncurses 4, SQLite 3, OpenSSL 6, systemd 2, Perl 1, total 53. Every row below shares the exact WmsL2 conditional decision/deadline above; “—” is no displayed fixed version in #220, not missing data.

| Historical ID | Package | CVE | Installed in #220 | Scanner status | Fixed version in #220 |
| --- | --- | --- | --- | --- | --- |
| **V01** | bsdutils | CVE-2026-76642 | `1:2.41.5-0+deb13u1` | affected | — |
| **V02** | bsdutils | CVE-2026-78408 | `1:2.41.5-0+deb13u1` | affected | — |
| **V03** | bsdutils | CVE-2026-78409 | `1:2.41.5-0+deb13u1` | affected | — |
| **V04** | bsdutils | CVE-2026-78410 | `1:2.41.5-0+deb13u1` | affected | — |
| **V05** | libacl1 | CVE-2026-54369 | `2.3.2-2+b1` | affected | — |
| **V06** | libblkid1 | CVE-2026-76642 | `2.41.5-0+deb13u1` | affected | — |
| **V07** | libblkid1 | CVE-2026-78408 | `2.41.5-0+deb13u1` | affected | — |
| **V08** | libblkid1 | CVE-2026-78409 | `2.41.5-0+deb13u1` | affected | — |
| **V09** | libblkid1 | CVE-2026-78410 | `2.41.5-0+deb13u1` | affected | — |
| **V10** | liblastlog2-2 | CVE-2026-76642 | `2.41.5-0+deb13u1` | affected | — |
| **V11** | liblastlog2-2 | CVE-2026-78408 | `2.41.5-0+deb13u1` | affected | — |
| **V12** | liblastlog2-2 | CVE-2026-78409 | `2.41.5-0+deb13u1` | affected | — |
| **V13** | liblastlog2-2 | CVE-2026-78410 | `2.41.5-0+deb13u1` | affected | — |
| **V14** | libmount1 | CVE-2026-76642 | `2.41.5-0+deb13u1` | affected | — |
| **V15** | libmount1 | CVE-2026-78408 | `2.41.5-0+deb13u1` | affected | — |
| **V16** | libmount1 | CVE-2026-78409 | `2.41.5-0+deb13u1` | affected | — |
| **V17** | libmount1 | CVE-2026-78410 | `2.41.5-0+deb13u1` | affected | — |
| **V18** | libncursesw6 | CVE-2025-69720 | `6.5+20250216-2` | affected | — |
| **V19** | libsmartcols1 | CVE-2026-76642 | `2.41.5-0+deb13u1` | affected | — |
| **V20** | libsmartcols1 | CVE-2026-78408 | `2.41.5-0+deb13u1` | affected | — |
| **V21** | libsmartcols1 | CVE-2026-78409 | `2.41.5-0+deb13u1` | affected | — |
| **V22** | libsmartcols1 | CVE-2026-78410 | `2.41.5-0+deb13u1` | affected | — |
| **V23** | libsqlite3-0 | CVE-2026-119373 | `3.46.1-7+deb13u2` | affected | — |
| **V24** | libsqlite3-0 | CVE-2026-119374 | `3.46.1-7+deb13u2` | affected | — |
| **V25** | libsqlite3-0 | CVE-2026-119379 | `3.46.1-7+deb13u2` | affected | — |
| **V26** | libssl3t64 | CVE-2026-107494 | `3.5.9-1~deb13u1` | fix_deferred | — |
| **V27** | libssl3t64 | CVE-2026-124709 | `3.5.9-1~deb13u1` | fix_deferred | — |
| **V28** | libsystemd0 | CVE-2026-16742 | `257.13-1~deb13u1` | affected | — |
| **V29** | libtinfo6 | CVE-2025-69720 | `6.5+20250216-2` | affected | — |
| **V30** | libudev1 | CVE-2026-16742 | `257.13-1~deb13u1` | affected | — |
| **V31** | libuuid1 | CVE-2026-76642 | `2.41.5-0+deb13u1` | affected | — |
| **V32** | libuuid1 | CVE-2026-78408 | `2.41.5-0+deb13u1` | affected | — |
| **V33** | libuuid1 | CVE-2026-78409 | `2.41.5-0+deb13u1` | affected | — |
| **V34** | libuuid1 | CVE-2026-78410 | `2.41.5-0+deb13u1` | affected | — |
| **V36** | login | CVE-2026-76642 | `1:4.16.0-2+really2.41.5-0+deb13u1` | affected | — |
| **V37** | login | CVE-2026-78408 | `1:4.16.0-2+really2.41.5-0+deb13u1` | affected | — |
| **V38** | login | CVE-2026-78409 | `1:4.16.0-2+really2.41.5-0+deb13u1` | affected | — |
| **V39** | login | CVE-2026-78410 | `1:4.16.0-2+really2.41.5-0+deb13u1` | affected | — |
| **V40** | mount | CVE-2026-76642 | `2.41.5-0+deb13u1` | affected | — |
| **V41** | mount | CVE-2026-78408 | `2.41.5-0+deb13u1` | affected | — |
| **V42** | mount | CVE-2026-78409 | `2.41.5-0+deb13u1` | affected | — |
| **V43** | mount | CVE-2026-78410 | `2.41.5-0+deb13u1` | affected | — |
| **V44** | ncurses-base | CVE-2025-69720 | `6.5+20250216-2` | affected | — |
| **V45** | ncurses-bin | CVE-2025-69720 | `6.5+20250216-2` | affected | — |
| **V46** | openssl | CVE-2026-107494 | `3.5.9-1~deb13u1` | fix_deferred | — |
| **V47** | openssl | CVE-2026-124709 | `3.5.9-1~deb13u1` | fix_deferred | — |
| **V48** | openssl-provider-legacy | CVE-2026-107494 | `3.5.9-1~deb13u1` | fix_deferred | — |
| **V49** | openssl-provider-legacy | CVE-2026-124709 | `3.5.9-1~deb13u1` | fix_deferred | — |
| **V50** | perl-base | CVE-2026-9538 | `5.40.1-6+deb13u1` | fix_deferred | — |
| **V51** | util-linux | CVE-2026-76642 | `2.41.5-0+deb13u1` | affected | — |
| **V52** | util-linux | CVE-2026-78408 | `2.41.5-0+deb13u1` | affected | — |
| **V53** | util-linux | CVE-2026-78409 | `2.41.5-0+deb13u1` | affected | — |
| **V54** | util-linux | CVE-2026-78410 | `2.41.5-0+deb13u1` | affected | — |

### 9. Pre-release security re-review

On **2026-12-03**, all 13 distinct remaining CVEs were newly checked against their original official Debian tracker URLs. This is a new retrieval, not reuse of the 2026-12-02 check. Results remain affected/no-dsa or fix_deferred/postponed with **no confirmed trixie fix and no change to the disposition**. Sid/unstable/forky fixes are not same-release fixes. No source was inaccessible or substituted with a guessed result; the stop condition was not triggered.

| Official source | Source package | Current trixie source version | Scanner / Debian disposition | Re-review result |
| --- | --- | --- | --- | --- |
| [CVE-2026-76642](https://security-tracker.debian.org/tracker/CVE-2026-76642) | util-linux | 2.41.5-0+deb13u1 | affected / no-dsa | No confirmed trixie fix; no change to disposition |
| [CVE-2026-78408](https://security-tracker.debian.org/tracker/CVE-2026-78408) | util-linux | 2.41.5-0+deb13u1 | affected / no-dsa | No confirmed trixie fix; no change to disposition |
| [CVE-2026-78409](https://security-tracker.debian.org/tracker/CVE-2026-78409) | util-linux | 2.41.5-0+deb13u1 | affected / no-dsa | No confirmed trixie fix; no change to disposition |
| [CVE-2026-78410](https://security-tracker.debian.org/tracker/CVE-2026-78410) | util-linux | 2.41.5-0+deb13u1 | affected / no-dsa | No confirmed trixie fix; no change to disposition |
| [CVE-2026-54369](https://security-tracker.debian.org/tracker/CVE-2026-54369) | acl | 2.3.2-2 | affected / no-dsa | No confirmed trixie fix; no change to disposition |
| [CVE-2025-69720](https://security-tracker.debian.org/tracker/CVE-2025-69720) | ncurses | 6.5+20250216-2 | affected / no-dsa | No confirmed trixie fix; no change to disposition |
| [CVE-2026-119373](https://security-tracker.debian.org/tracker/CVE-2026-119373) | sqlite3 | 3.46.1-7+deb13u2 | affected / no-dsa | No confirmed trixie fix; no change to disposition |
| [CVE-2026-119374](https://security-tracker.debian.org/tracker/CVE-2026-119374) | sqlite3 | 3.46.1-7+deb13u2 | affected / no-dsa | No confirmed trixie fix; no change to disposition |
| [CVE-2026-119379](https://security-tracker.debian.org/tracker/CVE-2026-119379) | sqlite3 | 3.46.1-7+deb13u2 | affected / no-dsa | No confirmed trixie fix; no change to disposition |
| [CVE-2026-107494](https://security-tracker.debian.org/tracker/CVE-2026-107494) | openssl | 3.5.9-1~deb13u1 (security: 3.5.7-1~deb13u3) | fix_deferred / postponed | No confirmed trixie fix; no change to disposition |
| [CVE-2026-124709](https://security-tracker.debian.org/tracker/CVE-2026-124709) | openssl | 3.5.9-1~deb13u1 (security: 3.5.7-1~deb13u3) | fix_deferred / postponed | No confirmed trixie fix; no change to disposition |
| [CVE-2026-16742](https://security-tracker.debian.org/tracker/CVE-2026-16742) | systemd | 257.13-1~deb13u1 | affected / no-dsa | No confirmed trixie fix; no change to disposition |
| [CVE-2026-9538](https://security-tracker.debian.org/tracker/CVE-2026-9538) | perl | 5.40.1-6+deb13u1 | fix_deferred / postponed | No confirmed trixie fix; no change to disposition |

Version cells are tracker source-package versions, which may omit a binary rebuild suffix. Scanner status and Debian policy labels remain distinct from fixability and maintainer acceptance. Official retrieval excerpts, dates/URLs and structured review results are included in the ZIP. This does not scan for every new vulnerability or pre-approve new fixes/exposure; confirm the decision remains valid at publication and stop for changes, with no automatic extension past 2026-12-09.

### 10. Deferred verification and residual risks

Independent final-image package/native-linkage checks, base index/platform/runtime-ID resolution, custom production-base verification and frontend production image scanning remain unverified. Non-root, isolation and input limits are mitigations, not exploitability verdicts. Windows standalone remains PARTIAL; production Compose, commercial smoke, complete paired restore and manual local demo remain NOT RUN, RPO/RTO unmeasured. Refresh/access/socket, bounded redaction, per-process metrics, cooperative cancellation and DB/filesystem transaction limits remain documented. These are accepted limitations/deferrals, not converted to PASS or generalized to new environments.

### 11. Documentation changes

Only README.md, SECURITY.md, docs/security.md, docs/deploy.md, docs/demo.md and docs/release-v0.13.md current summaries are updated; this report is append-only. They now record merged identity, #219/#220 actual CI, target evidence scope, current 53-record conditional decisions, today's official review, accepted compatibility/P1-17/deferred limits and incomplete publication gates. Earlier #217/#218 and Stage 2A/2B evidence remain explicitly historical. The release checklist checks only supported integration/review/decision facts; current closeout Final Source Review/commit/CI/tag/release remain unfinished. No final closeout commit, CI, tag or release date is fabricated.

### 12. Verification results

Read-only/static checks: exact initial clean baseline; remote/local tag and release absence; candidate/merge tree and file equivalence; PR/run/job metadata and selected raw logs; normalized 54-to-53 comparison; all 53 remaining IDs mapped exactly once with owner/deadline/limitations; all 13 official review sources covered; version metadata 0.13.0 and unchanged migration boundary; Markdown whitespace/headings/relative links and referenced paths; 801-line historical byte-prefix integrity; authorized file scope; git diff --check/stat/status; empty staging and final baseline refs. Final review artifacts include actual diff, SHA-256 manifest, verification JSON and official re-review evidence.

All tracked index blob identities were recorded before edits as an equivalent Git/source snapshot. The unchanged baseline/index plus final working-tree diff restricted to the seven authorized documents prove no production source, tests, manifests/locks, frontend, migration, CI/Compose or private configuration edit. No local backend/frontend regression, browser E2E, build, scan, dependency install, DB/Redis, service, Docker/WSL or commercial Provider operation was run. #219/#220 results are independently read historical CI, not reruns here.

### 13. Remaining release gates

Final Source Review of this closeout document candidate is PENDING. Commit/push/PR operations need separate authorization and were not performed; future closeout-document CI must run against the actual future candidate and is not marked PASS. Maintain the risk review before formal publication and at latest 2026-12-09, stopping for new fixes/findings or changed exposure. Tag/GitHub Release are NOT AUTHORIZED; their identifiers/date remain absent. No missing pre-merge Final Source Review sign-off is backfilled and no Atomic 8 COMPLETE or v0.13.0 RELEASED claim is made.

### 14. Final Git state

main, HEAD/main/origin/main 43acc15cce69208cdd5604e1d5114a2be703f21c, tree 8d791c52bacf6d32c983fff12e5d7069d7c5c29a and peeled v0.12.0 remain unchanged. Exactly seven authorized documentation files are modified locally/unstaged; staging empty. The original 801-line report prefix is intact. No new tracked file or Git/runtime publication operation occurred. The review ZIP is ignored under .cache and contains all changed documents, full report, actual diff, file hashes, verification and official evidence.

Await ChatGPT Atomic 8 Release Closeout Report Review.

## Stage 4 — RF-02 Targeted OpenSSL Security Remediation

Date: 2026-12-07 (Asia/Shanghai). Local source implementation and offline verification only.
Maintainer selected Option A; ChatGPT Source Review PASS is a supplied authorization,
not this agent's Final Source Review or image acceptance. Commit/push/merge/tag/release
remain NOT AUTHORIZED. Atomic 8 is NOT COMPLETE; v0.13.0 is NOT RELEASED / release BLOCKED.
**SOURCE REMEDIATION IMPLEMENTED — IMAGE VERIFICATION PENDING**.

### 1. Exact baseline — PASS

Repository D:\agent_project\agentforge, branch main. Before edits: clean worktree,
empty staging. HEAD/main/origin/main: 6515696cef5619c21dacdc3573c173912e08bbd9;
tree f9448638139e83b4738034bfbc3a2d5598229916. Peeled v0.12.0:
6e4cca6bc188d829bc09431080b08ad86e37f3fb. Read-only GitHub metadata confirms
[PR #48](https://github.com/WmsL2/agentforge/pull/48) merged at that HEAD,
Main #222 successful, no v0.13.0 tag remotely or locally and no published v0.13.0
Release. Baseline snapshots, index and hashes are in the ignored review evidence.

Original report: 999 lines, 140602 bytes, SHA-256
a366b3051287763d187b6a36a6087c4317de5de01230341a5c0a9d9896d1d69a;
Git blob 50e6cbc6e79fb530b5d680de7dc3129c9d9b4aa5. All of these original bytes,
including Stage 1/2A/2B/RF-01/Stage 3, remain the exact prefix. This section is appended.

### 2. Main CI #222 evidence — historical PASS, candidate NOT RUN

[Main #222](https://github.com/WmsL2/agentforge/actions/runs/47305666591) ran on
2026-12-04 at baseline HEAD: completed success, 18/18 jobs succeeded. Metadata and
actual Docker, frontend, connected and security logs were retrieved read-only in
this task; backend actual-log summary was also retrieved and retained.

| Historical check | Actual result | RF-02 boundary |
| --- | --- | --- |
| Backend | 1670 passed, 136 skipped, 150 warnings; coverage 84.39% | Historical only; skips are not PASS |
| Frontend Vitest | 1054 passed / 43 files | Not rerun locally for RF-02 |
| Foundation Chromium | 42 passed | Historical fixture-based browser evidence |
| Connected Chromium | 3 tests; zero errors/failures/skips | Historical real-service evidence |
| Independent persistence | 5/5 PASS: document_index, membership_revocation, explicit_workflow, tool_workflow, provider_protocol | Historical, not a new service operation |
| pip-audit | No known vulnerabilities found | Python audit is not OS scan |
| Docker / Trivy | Build PASS; 53 HIGH / 0 CRITICAL | Existing image, not RF-02 acceptance |

Docker job [144948645321](https://github.com/WmsL2/agentforge/actions/runs/47305666591/job/144948645321)
logs security_base RUN as step #10 followed by CACHED at 2026-12-04T09:22:32Z.
That reuse does not establish a fresh OpenSSL upgrade. The scan still installed
3.5.9-1~deb13u1. No CI, Docker, scan or service was triggered here.

### 3. Record-level security comparison — PASS

The full Unicode Trivy grid was parsed with inherited merged-cell values, using
Package-CVE identity, severity, status, installed and fixed version. Compared with
the retained #220 normalized inventory: 53 identities in each; added=0, removed=0,
six changed status/fixed-version records, other 47 identical. libzstd1/CVE-2026-124851
remains absent; historical V35 and all original 54 records remain in earlier evidence.

| Historical IDs | Binary package | CVEs | #220 -> #222 status | Installed / available fix in #222 |
| --- | --- | --- | --- | --- |
| V26, V27 | libssl3t64 | CVE-2026-107494, CVE-2026-124709 | fix_deferred -> fixed | 3.5.9-1~deb13u1 / 3.5.10-1~deb13u1 |
| V46, V47 | openssl | CVE-2026-107494, CVE-2026-124709 | fix_deferred -> fixed | 3.5.9-1~deb13u1 / 3.5.10-1~deb13u1 |
| V48, V49 | openssl-provider-legacy | CVE-2026-107494, CVE-2026-124709 | fix_deferred -> fixed | 3.5.9-1~deb13u1 / 3.5.10-1~deb13u1 |

Scanner fixed means an available fix, not that the installed image is repaired.
The remaining 47 are 46 affected and one fix_deferred. They retain only the original
conditional approval scope, not a new acceptance. No actual 47-HIGH scan is claimed.

### 4. Official Debian verification — PASS (2026-12-07)

Official sources were retrieved before implementation and excerpts retained:
[DSA-6682-1](https://security-tracker.debian.org/tracker/DSA-6682-1),
[CVE-2026-107494](https://security-tracker.debian.org/tracker/CVE-2026-107494),
[CVE-2026-124709](https://security-tracker.debian.org/tracker/CVE-2026-124709),
[openssl source](https://packages.debian.org/trixie/source/openssl),
[libssl3t64](https://packages.debian.org/trixie/libssl3t64),
[openssl](https://packages.debian.org/trixie/openssl),
[openssl-provider-legacy](https://packages.debian.org/trixie/openssl-provider-legacy).
The verified trixie floor is 3.5.10-1~deb13u1; all three binaries derive from openssl.
The library depends on the legacy provider, and CLI/provider depend on libssl3t64;
same-release dependency resolution is necessary. Metadata does not prove an actual
candidate build or availability on every architecture/custom base.

The fixed-version tables/notes identify bookworm as not affected by these two
specific CVEs (vulnerable code absent / only affects >=3.5). No trixie 3.5/t64
contract is imposed on bookworm. This does not clear every bookworm OpenSSL CVE.

### 5. Remaining CVE re-review — PASS for dated read-only review

All 11 official tracker pages were retrieved on 2026-12-07, independently of the
historical 2026-12-03 review. No additional confirmed trixie fix or relevant status
change was found. This is not a guarantee against new findings after this date.

| Official tracker | Trixie source package/version | Dated disposition |
| --- | --- | --- |
| [CVE-2026-76642](https://security-tracker.debian.org/tracker/CVE-2026-76642) | util-linux 2.41.5-0+deb13u1 | vulnerable / no-dsa |
| [CVE-2026-78408](https://security-tracker.debian.org/tracker/CVE-2026-78408) | util-linux 2.41.5-0+deb13u1 | vulnerable / no-dsa |
| [CVE-2026-78409](https://security-tracker.debian.org/tracker/CVE-2026-78409) | util-linux 2.41.5-0+deb13u1 | vulnerable / no-dsa |
| [CVE-2026-78410](https://security-tracker.debian.org/tracker/CVE-2026-78410) | util-linux 2.41.5-0+deb13u1 | vulnerable / no-dsa |
| [CVE-2026-54369](https://security-tracker.debian.org/tracker/CVE-2026-54369) | acl 2.3.2-2 | vulnerable / no-dsa |
| [CVE-2025-69720](https://security-tracker.debian.org/tracker/CVE-2025-69720) | ncurses 6.5+20250216-2 | vulnerable / no-dsa |
| [CVE-2026-119373](https://security-tracker.debian.org/tracker/CVE-2026-119373) | sqlite3 3.46.1-7+deb13u2 | vulnerable / no-dsa |
| [CVE-2026-119374](https://security-tracker.debian.org/tracker/CVE-2026-119374) | sqlite3 3.46.1-7+deb13u2 | vulnerable / no-dsa |
| [CVE-2026-119379](https://security-tracker.debian.org/tracker/CVE-2026-119379) | sqlite3 3.46.1-7+deb13u2 | vulnerable / no-dsa |
| [CVE-2026-16742](https://security-tracker.debian.org/tracker/CVE-2026-16742) | systemd 257.13-1~deb13u1 | vulnerable / no-dsa |
| [CVE-2026-9538](https://security-tracker.debian.org/tracker/CVE-2026-9538) | perl 5.40.1-6+deb13u1 | vulnerable / postponed |

No sid/forky fix is treated as a trixie patch. The 2026-12-09 re-review deadline is
not renewed; newly fixable OpenSSL records are excluded from the December 3 approval.

### 6. Source Review and implementation design

Option A and supplied ChatGPT Source Review PASS authorize this minimal source
slice. Only the existing shared security_base is extended; no architecture or
package-management framework is introduced. Maximum eight authorized tracked
files, all local/unstaged. Final candidate review and image acceptance remain pending.

### 7. Dockerfile modifications

Retain ARG PYTHON_IMAGE/UV_IMAGE, uv_binary, builder/runtime, frozen/no-dev installs,
explicit COPY, non-root appuser, healthcheck and startup. Bookworm libzstd1 floor
remains 1.5.4+dfsg2-5+deb12u1; trixie remains 1.5.7+dfsg-1+deb13u1. Unknown
releases fail closed. Trixie adds the three-package OpenSSL floor 3.5.10-1~deb13u1.

Two successful full dpkg-query snapshots distinguish a genuinely absent optional
target from query failure. Exact target rows require installed state and a nonempty
version; duplicates/inconsistent state abort. libzstd1 remains mandatory. The loop
records originals and logs installed/absent targets, compares with real Debian
dpkg --compare-versions and selects only installed below-floor targets. Comparison
errors other than ordinary less-than abort. No lexical/Python/OpenSSL CLI substitute.

One targeted signed same-release Debian Security transaction upgrades selected
targets with necessary dependencies. The existing isolated sources/lists, keyring,
APT::Update::Error-Mode=any, --no-install-recommends, --only-upgrade and --no-remove
remain. Compliant targets avoid repository updates; absent optional targets are not
selected. No broad upgrade, mixed suite, third-party deb, signature bypass or
downgrade permission is added. Update/install failures explicitly abort.

Final re-query checks each originally installed target including libzstd1 for
installed state, applicable floor and version >= its original version. Removal,
downgrade (even to an above-floor version), query/check failure abort. Final logs
identify distribution, package and version. Upgrade/check/cleanup remain one RUN.
The changed RUN changes the relevant build instruction/cache identity; no permanent
timestamp or global cache disable is introduced. An actual cache outcome is untested.

### 8. Deployment contract and behavior tests

Preserved existing deployment/Make/non-root/frozen/COPY/build-context guarantees;
adapted the libzstd-specific static assertions to the expanded implementation.
Added 24 deterministic parameterized cases executing extracted actual RUN shell
with synthetic os-release and fake dpkg-query/dpkg/apt-get/rm; all writes are owned
temporary paths. Fake Debian comparisons use explicitly ranked fixture versions,
not a purported Debian parser. No host package manager or Docker is executed.

Coverage includes bookworm compliant/old, trixie compliant/old/all-old, mixed/newer,
optional/all-OpenSSL absence, mandatory zstd absence, initial/final query errors,
inconsistent/duplicate states, comparison error, update/install failures, install
failure after applying versions, insufficient post-version, removal, downgrade,
unknown suite and independent zstd insufficient/removal regression cases.

Four isolated mutations were detected by actual behavioral assertions: removed
OpenSSL group, floor lowered to 3.5.9, bypassed install failure after fake application,
and bypassed update failure. Candidate source SHA remained unchanged by mutations.

### 9. Local verification — PASS with explicit limits

Executed using existing backend/.venv and the synthetic offline launcher; no
dependencies installed/updated. Full commands, stdout/stderr and exit codes are
retained as rf02-*.json/log under the review evidence.

```powershell
$env:ATOMIC4_RESULT='rf02-regression-final'
python .cache/atomic4-offline/run.py pytest tests/core/test_deployment_contract.py tests/test_version.py tests/core/test_atomic6_security.py tests/core/test_config.py tests/core/test_operational_observability.py -q --tb=short -p no:cacheprovider --basetemp=D:/agent_project/agentforge/.cache/atomic8-rf02-openssl/regression-final-temp
python .cache/atomic4-offline/run.py ruff.exe check app tests cli
python .cache/atomic4-offline/run.py ruff.exe format --check app tests cli
python .cache/atomic4-offline/run.py ty.exe check
backend/.venv/Scripts/python.exe .cache/atomic8-rf02-openssl/negative_checks.py
backend/.venv/Scripts/python.exe .cache/atomic8-rf02-openssl/verify.py --final
git diff --check
git status --short
```

| Check | Exit / actual result | Classification |
| --- | --- | --- |
| Final five-file offline pytest | 0; 341 passed, 54 Pydantic deprecation warnings | PASS |
| Focused static/behavior check | 0; 26 passed, 43 deselected | PASS; included again in full relevant suite |
| Ruff check app tests cli | 0; all checks passed | PASS |
| Ruff format --check app tests cli | 0; 517 files already formatted | PASS |
| ty check | 0; two existing workflow durability/executor warnings | PASS with warnings, not a clean diagnostic claim |
| Git sh -n, actual extracted RUN | 0 | PASS syntax only |
| Controlled mutations | 0 runner; 4/4 assertion failures detected | PASS negative verification |
| AST/added Markdown whitespace/new relative paths and anchors | 0 validator | PASS |
| Exact prefix/allowed scope/index/refs/git diff --check | 0 validator | PASS |
| Actual RF-02 Docker build/Trivy/package inspection/full CI | Not executed | NOT RUN / image acceptance PENDING |

Initial focused run failed (9 failed, 17 passed, 43 deselected) because a Windows
drive path was placed directly in POSIX PATH; the test fixture now uses cygpath.
Failure cases also assert their injected failure stage was reached, preventing an
early missing-command failure from passing accidentally. Ruff initially found one
C408 dict-literal issue; corrected and rerun. These failures are not hidden or
reported as source/image failures. Final full relevant suite used the corrected file.

Shell behavior was permitted outside sandbox for Git sh child-process support;
only fake commands ran. Full backend/frontend CI remains required on the future
committed candidate. Historical #222 counts are not RF-02 test results.

### 10. Documentation changes

README, SECURITY, docs/security.md, docs/deploy.md and docs/release-v0.13.md now
record #222's six newly fixable records, official DSA/floor, bookworm distinction,
shared three-package checks, retained zstd floors and image PENDING status. They
preserve #218/#220 history, December 3 original decision, unchanged December 9
deadline, P1-17 and deferred operational checks. The current OpenSSL disposition
row supersedes its old unavailable-fix state; no new risk exception is granted.
47 HIGH is only conditional on six removals and no other finding changes.

### 11. Preservation checks — PASS

The original 999-line/140602-byte report is an exact byte prefix with the SHA/blob
recorded above. Earlier reports are not regenerated. Git diff outside the eight
authorized paths is empty. Full staged index listing is unchanged and staging is
empty. Business source, tests outside the one allowed file, migrations, lockfiles,
version metadata, frontend, Compose, Actions workflow and existing scan policy
remain unchanged. All candidate SHA-256 values, exact diffs and before snapshots
are provided separately in the review ZIP; this report does not hash itself.

### 12. Actual image verification plan — NOT RUN

After separate review and Git authorization, existing future Main CI must run the
full required gates and build the actual candidate. Identify suite/architecture,
base ref and whether the new security RUN executed or reused cache. For the default
CI image require final installed-state/version logs for libzstd1 and all three
OpenSSL packages at their applicable floors. Tie build execution/cache evidence
to exported final image identity and its actual unchanged-policy Trivy scan.

Confirm the six exact OpenSSL Package-CVE records disappear and libzstd1 remains
absent; compare every remaining record and any new findings. 47 HIGH is an expected
result only if these six disappear and nothing else changes. Cached reuse alone
is not fresh package-upgrade evidence. Independent image/package/native-linkage
inspection, cache recovery or custom-base verification requires separate authority.
No Docker/WSL/APT/registry/runtime operation is authorized or performed locally.

### 13. Remaining risks and publication gates — BLOCKED

Six newly fixable HIGH records still lack actual candidate remediation evidence;
the old conditional approval does not cover them. Other 47 retain only the original
scope and WmsL2 ownership, re-review before formal publication and no later than
2026-12-09, without renewal. New fixes/findings/exposure changes require stop/review.
RF-02 report/Final Source Review, separate Git authorization and future full CI/
image scan remain pending. Tag and GitHub Release require explicit authorization.

P1-17 global storage/queue/Provider ceilings, Windows packaging PARTIAL, production
Compose/commercial smoke/paired restore/manual demo NOT RUN remain unchanged.
Independent image/native/bundled linkage/custom-base/frontend-image checks remain
unverified. No release-ready, Atomic 8 COMPLETE or publication declaration is made.

### 14. Final Git state

Branch main; HEAD/main/origin/main 6515696cef5619c21dacdc3573c173912e08bbd9 and
tree f9448638139e83b4738034bfbc3a2d5598229916 unchanged. Peeled v0.12.0 remains
6e4cca6bc188d829bc09431080b08ad86e37f3fb. Exactly eight authorized files modified
locally/unstaged; no staged entries/new tracked files, branch switch, commit, push,
merge, PR operation, CI trigger, tag or Release. Review ZIP/evidence are ignored
under .cache/atomic8-rf02-openssl. Actual final stat/status/hashes are packaged.

Await ChatGPT Atomic 8 RF-02 Report Review.

## Stage 4 — RF-02 Review Fix 1

Date: 2026-12-07 (Asia/Shanghai). RF-02 Report Review: REVIEW FIX REQUIRED.
Finding RF02-RV01: incomplete post-transaction target package verification.
**SOURCE REMEDIATION IMPLEMENTED — IMAGE VERIFICATION PENDING**.
Release remains BLOCKED / NOT RELEASED. No Git or release operation is authorized.

### 1. Revised baseline verification — PASS

Accepted the existing RF-02 candidate rather than requiring a clean worktree.
All eight candidate SHA-256 values matched the previous RF-02 manifest before edits.
Branch main; HEAD/main/origin/main 6515696cef5619c21dacdc3573c173912e08bbd9;
tree f9448638139e83b4738034bfbc3a2d5598229916; peeled v0.12.0 remains
6e4cca6bc188d829bc09431080b08ad86e37f3fb. Exactly eight expected unstaged
paths, empty staging. No candidate was reverted or regenerated.

Report before this append: 1261 lines, 157690 bytes, SHA-256
800bdd5820ad615373d9ac9af3ecc57161b0941acfefc8d0ca4ae0e16a83a698.
Those exact bytes remain the prefix, including the original 999-line history.
The previous RF-02 ZIP remains byte-identical with SHA-256
4872eaef561f06b68fb220404ee8d3e6543c9e3c2f45fbc3bb9420c06f498a72.

### 2. RF02-RV01 reproduction — reproduced before source fix

Extended only the controlled fake APT model and tests first. The actual extracted
pre-fix Dockerfile RUN upgraded an old installed libssl3t64 while dependency
resolution introduced initially absent openssl-provider-legacy at 3.5.9-1~deb13u1.
The shell returned 0, omitted final provider verification and the new below-floor
test failed as expected: pytest exit 1, one failed, 72 deselected, 54 warnings.
This is synthetic control-flow evidence, not proof of that actual Debian dependency
combination. No real APT, Docker, WSL or host package operation was performed.

### 3. Minimal source fix

After the existing successful final dpkg-query snapshot, enumerate libzstd1 and
the complete applicable OpenSSL target group instead of only originally installed
rows. Look up the original version to preserve removal and no-downgrade guards.
Every final installed target must pass installed-state validation and its Debian
version floor, including a target introduced by dependencies. An initially absent
optional target may remain absent with an explicit final-absence log; an originally
installed target or mandatory libzstd1 may not disappear. Query failures and
inconsistent states remain fail-closed. No extra snapshot, duplicate floor pass,
explicit optional-package installation or new abstraction is introduced.

Initial inspection, selected upgrade arguments, signature/source/suite constraints,
both libzstd1 floors, the trixie OpenSSL floor and group, all build stages, shared
single RUN, non-root, frozen dependencies, COPY, healthcheck and startup are retained.

### 4. Added behavior tests

All prior 24 cases retained; four added: dependency-at-floor (PASS), dependency-newer
(PASS), dependency-below-floor (abort), dependency-inconsistent-state (abort).
Existing optional-absence cases now require explicit final-absence logs. Successful
introduced targets require package/version-specific final verification output.
All four introduced-target cases assert the provider was not explicitly selected
in the APT transaction. Existing removal, downgrade, floor, and final-query failure
cases remain in the executed suite. Total behavior scenarios: 28.

### 5. Mutation verification — PASS

Repeated all four prior mutations: removed OpenSSL group, weakened floor, bypassed
APT update failure and bypassed APT install failure. Added a fifth mutation reverting
only final enumeration to the original installed inventory, while retaining checks
for originally installed packages. The below-floor dependency test detects it:
mutant shell incorrectly returns 0 and the test assertion fails. All 5/5 detected;
candidate Dockerfile SHA remained unchanged by isolated temporary-copy mutations.

### 6. Actual regression results

```powershell
$env:ATOMIC4_RESULT='rf02-rf1-regression'
python .cache/atomic4-offline/run.py pytest tests/core/test_deployment_contract.py tests/test_version.py tests/core/test_atomic6_security.py tests/core/test_config.py tests/core/test_operational_observability.py -q --tb=short -p no:cacheprovider --basetemp=D:/agent_project/agentforge/.cache/atomic8-rf02-rf1/regression-temp
python .cache/atomic4-offline/run.py ruff.exe check app tests cli
python .cache/atomic4-offline/run.py ruff.exe format --check app tests cli
python .cache/atomic4-offline/run.py ty.exe check
backend/.venv/Scripts/python.exe .cache/atomic8-rf02-rf1/negative_checks.py
backend/.venv/Scripts/python.exe .cache/atomic8-rf02-rf1/finalize.py
git diff --check
git status --short
```

| Check | Actual result | Classification |
| --- | --- | --- |
| Same five-file regression selection | Exit 0; 345 passed, 54 Pydantic warnings | PASS; includes full deployment, all behavior and version tests |
| Ruff check | Exit 0; all checks passed | PASS |
| Ruff format --check | Exit 0; 517 files already formatted | PASS |
| ty check | Exit 0; two existing durability/executor warnings | PASS with warnings |
| Actual extracted RUN / Git sh -n | Exit 0 | PASS syntax only |
| Existing and new mutations | Runner exit 0; 5/5 detected | PASS |
| Scope/index/refs/history/added whitespace/relative links/git diff --check | Final validator exit 0 | PASS |
| Actual Docker/APT/Trivy/runtime/new CI | Not executed | NOT RUN |

Full commands, outputs and exit codes, including the intentional pre-fix failure,
are retained. The prior 341-test result remains historical, not relabeled as this
run. No dependencies were installed/updated and no unrelated test was changed.

### 7. Documentation and historical preservation

Only four existing current contract descriptions changed: SECURITY.md,
docs/security.md, docs/deploy.md and docs/release-v0.13.md now describe complete
final target verification, dependency-introduced targets and explicit final absence.
README.md is byte-identical to the accepted RF-02 candidate. The existing 1261-line
report is preserved as an exact byte prefix; this section alone is appended.
The 2026-12-07 official CVE review remains dated historical evidence, not rerun.
No unrelated security audit, risk exception or deadline extension occurred.

### 8. Updated candidate hashes and review evidence

The seven non-report candidate hashes (including unchanged README) are:

```text
6e00b802a9ceb4d208e0f5e1c1e31a648a136d66b8f0ba70c4ea3e4b4f45b389  README.md
067ff804b950f9f0f6a03dd5559ec3d697ab738b2063d767e2e272a0e6a4e26f  SECURITY.md
d8f3d5156c0858c4b68a5f23e86577ee76619bdda4b329e0869d4782e91ccbc0  backend/Dockerfile
f3e41117c132f53d0524e418506fd57de6f51111f5e8b753643f868d0734f33e  backend/tests/core/test_deployment_contract.py
b931e4bda326dd75d665e15be50f3e4b20420a218aa404a6025a0c340ef7ffaa  docs/deploy.md
f0ea7a604dab0056f944fcd3a0cbd9669430b4194df58ad312b72d9d85927472  docs/release-v0.13.md
0232f27090c52e4f25f0274556d0d50271458993ece72c56cce00d1ff3c4ccab  docs/security.md
```

The final report hash is in SHA256SUMS-candidates.txt and verification.json to
avoid a self-referential hash. The new ignored review ZIP under
.cache/atomic8-rf02-rf1 contains all eight final candidates, before snapshots,
complete cumulative and incremental diffs, full report, baseline/hash manifests,
red reproduction, final tests, shell/mutations, preservation results and the
unchanged prior ZIP. The previous RF-02 ZIP and all previous evidence are retained.

### 9. Final Git state and remaining release gates

All eight cumulative RF-02 candidate paths remain local/unstaged; only seven receive
an incremental change in this review fix. Staging/index and baseline refs are
unchanged; no unrelated tracked diff or new untracked file. No branch/add/commit/
push/merge/PR/Actions/tag/Release operation. No service or real data operation.
Actual image remediation, future full candidate CI/build/unchanged-policy scan and
review remain pending; source/synthetic checks are not image acceptance. The six
OpenSSL records are not covered by the old deferral. The other 47 retain only their
original scope, owner WmsL2 and pre-publication/no-later-than-2026-12-09 review.
No actual 47-HIGH scan or new official CVE re-review is claimed. P1-17 and all
previous operational deferrals remain unchanged. Atomic 8 is NOT COMPLETE.

Await ChatGPT Atomic 8 RF-02 Review Fix 1 Report Review.

## Stage 5 — RF-03 Targeted Python Dependency Security Remediation

Date: 2026-12-07 (Asia/Shanghai). Local lockfile remediation; future PR CI pending.
Release BLOCKED; no commit/push/merge/PR modification/Actions/tag/Release authorized.

### 1. Baseline Verification — PASS

Branch review/v013-atomic8-rf02-openssl; HEAD/origin review branch
1be217bbb7cac3800aabf22b96d18397c5899dbb, tree ce4130e7e0823c75ea5e28be8c46c9756c30cbd4.
main/origin/main 6515696cef5619c21dacdc3573c173912e08bbd9. Initial worktree clean,
staging empty. Connected GitHub metadata confirms PR #49 OPEN, not merged, matching
head/base refs. uv.lock blob 58efd17978106df9bb3345731bd00b187c4a456a.
The existing 1403-line report SHA-256 is
7d39b325f334baf1f5e9bbdac4b567574fdea91791c71af8e8776b198ff09f40 and remains an exact byte prefix.

### 2. CI Failure Evidence

[CI #223](https://github.com/WmsL2/agentforge/actions/runs/47766112632),
[Security job](https://github.com/WmsL2/agentforge/actions/runs/47766112632/job/146451552571):
actual retrieved log reports 30 known vulnerabilities in filelock 4.2.4 and pip-audit
exit 1. 29 records list 4.3.0; CVE-2026-144405 lists 4.2.12. Full original log is
retained without dropping records. This is not RF-02 Dockerfile execution failure.

### 3. Official Advisory Verification — PASS for dated query

Queried official OSV API for filelock 4.2.4 and 4.3.0 on 2026-12-07. The former
returned exactly the same 30 CVE identities as CI; each official affected range
matches the fixed version below. None is withdrawn. The 4.3.0 query returned no
known records. GitHub reviewed database severity fields classify 25 LOW and five
MODERATE; these are not 30 HIGH findings. Complete OSV records and matrix retained.

| CVE | Official OSV/GHSA record | Severity | Fixed version |
| --- | --- | --- | --- |
| CVE-2026-144395 | [GHSA-22wc-j8c9-7gxg](https://osv.dev/vulnerability/GHSA-22wc-j8c9-7gxg) | MODERATE | 4.3.0 |
| CVE-2026-144405 | [GHSA-386w-3w6q-9c53](https://osv.dev/vulnerability/GHSA-386w-3w6q-9c53) | LOW | 4.2.12 |
| CVE-2026-144339 | [GHSA-57mc-wxv7-332q](https://osv.dev/vulnerability/GHSA-57mc-wxv7-332q) | LOW | 4.3.0 |
| CVE-2026-144338 | [GHSA-5qxg-3g64-7g62](https://osv.dev/vulnerability/GHSA-5qxg-3g64-7g62) | LOW | 4.3.0 |
| CVE-2026-144351 | [GHSA-69rv-9gxw-r2jh](https://osv.dev/vulnerability/GHSA-69rv-9gxw-r2jh) | LOW | 4.3.0 |
| CVE-2026-144389 | [GHSA-6hxh-7x44-pwfg](https://osv.dev/vulnerability/GHSA-6hxh-7x44-pwfg) | LOW | 4.3.0 |
| CVE-2026-144403 | [GHSA-6w8w-m5rc-xhvp](https://osv.dev/vulnerability/GHSA-6w8w-m5rc-xhvp) | LOW | 4.3.0 |
| CVE-2026-144382 | [GHSA-7mx6-8qvh-pvc4](https://osv.dev/vulnerability/GHSA-7mx6-8qvh-pvc4) | LOW | 4.3.0 |
| CVE-2026-144388 | [GHSA-8f2v-28m2-26xx](https://osv.dev/vulnerability/GHSA-8f2v-28m2-26xx) | LOW | 4.3.0 |
| CVE-2026-144383 | [GHSA-8gxc-gmm5-cjc4](https://osv.dev/vulnerability/GHSA-8gxc-gmm5-cjc4) | LOW | 4.3.0 |
| CVE-2026-144340 | [GHSA-c7vg-7rqj-fjhq](https://osv.dev/vulnerability/GHSA-c7vg-7rqj-fjhq) | MODERATE | 4.3.0 |
| CVE-2026-144335 | [GHSA-cx2x-xp53-fq3w](https://osv.dev/vulnerability/GHSA-cx2x-xp53-fq3w) | MODERATE | 4.3.0 |
| CVE-2026-144392 | [GHSA-f37p-fqrx-f498](https://osv.dev/vulnerability/GHSA-f37p-fqrx-f498) | LOW | 4.3.0 |
| CVE-2026-144333 | [GHSA-f65c-c2qh-wf3m](https://osv.dev/vulnerability/GHSA-f65c-c2qh-wf3m) | LOW | 4.3.0 |
| CVE-2026-144394 | [GHSA-fff3-xpx8-wvvv](https://osv.dev/vulnerability/GHSA-fff3-xpx8-wvvv) | LOW | 4.3.0 |
| CVE-2026-144334 | [GHSA-fmp2-7mgr-gp5h](https://osv.dev/vulnerability/GHSA-fmp2-7mgr-gp5h) | MODERATE | 4.3.0 |
| CVE-2026-144381 | [GHSA-gqj6-5294-r46r](https://osv.dev/vulnerability/GHSA-gqj6-5294-r46r) | LOW | 4.3.0 |
| CVE-2026-144350 | [GHSA-gvhc-qmqx-22pq](https://osv.dev/vulnerability/GHSA-gvhc-qmqx-22pq) | LOW | 4.3.0 |
| CVE-2026-144384 | [GHSA-h4mc-mqxc-5vrm](https://osv.dev/vulnerability/GHSA-h4mc-mqxc-5vrm) | LOW | 4.3.0 |
| CVE-2026-144353 | [GHSA-hjx8-83j4-9x3q](https://osv.dev/vulnerability/GHSA-hjx8-83j4-9x3q) | LOW | 4.3.0 |
| CVE-2026-144387 | [GHSA-j77v-qg7h-37qr](https://osv.dev/vulnerability/GHSA-j77v-qg7h-37qr) | LOW | 4.3.0 |
| CVE-2026-144349 | [GHSA-jcf5-mpj4-xfg8](https://osv.dev/vulnerability/GHSA-jcf5-mpj4-xfg8) | MODERATE | 4.3.0 |
| CVE-2026-144342 | [GHSA-jcqr-c9r9-vgjh](https://osv.dev/vulnerability/GHSA-jcqr-c9r9-vgjh) | LOW | 4.3.0 |
| CVE-2026-144393 | [GHSA-jw9g-h6rh-jp8v](https://osv.dev/vulnerability/GHSA-jw9g-h6rh-jp8v) | LOW | 4.3.0 |
| CVE-2026-144391 | [GHSA-q5j8-xrw5-8mhf](https://osv.dev/vulnerability/GHSA-q5j8-xrw5-8mhf) | LOW | 4.3.0 |
| CVE-2026-144336 | [GHSA-qg3h-xpfc-449f](https://osv.dev/vulnerability/GHSA-qg3h-xpfc-449f) | LOW | 4.3.0 |
| CVE-2026-144404 | [GHSA-qhq2-c99f-cqjv](https://osv.dev/vulnerability/GHSA-qhq2-c99f-cqjv) | LOW | 4.3.0 |
| CVE-2026-144352 | [GHSA-v72p-9mx4-gh3c](https://osv.dev/vulnerability/GHSA-v72p-9mx4-gh3c) | LOW | 4.3.0 |
| CVE-2026-144385 | [GHSA-vggp-mrgc-7g8j](https://osv.dev/vulnerability/GHSA-vggp-mrgc-7g8j) | LOW | 4.3.0 |
| CVE-2026-144386 | [GHSA-x3f4-g3q6-f985](https://osv.dev/vulnerability/GHSA-x3f4-g3q6-f985) | LOW | 4.3.0 |

Also retrieved [PyPI 4.3.0](https://pypi.org/project/filelock/4.3.0/),
[release notes](https://github.com/tox-dev/filelock/releases/tag/4.3.0), and
[upstream advisories](https://github.com/tox-dev/filelock/security/advisories).
PyPI JSON confirms version/artifacts not yanked, Python >=3.11, no runtime Requires-Dist
and no listed vulnerabilities. Project requires Python >=3.12. Release notes document
Windows timeout/release behavior and POSIX subinterpreter limitations; local imports
and dependency checks below pass, without claiming all platforms/consumers tested.
GitHub unauthenticated API advisory/PR queries hit 403 rate limiting; official OSV
records and the connected GitHub PR metadata supplied the required evidence instead.

### 4. Dependency Graph Analysis

Executed locked dev and no-dev trees. Dev chain remains project dev -> pre-commit
4.6.2 -> virtualenv 21.14.13 -> filelock 4.3.0, with virtualenv -> python-discovery
1.6.3 -> filelock also present. No-dev resolved tree contains no filelock. This is
dependency selection evidence, not proof about any actual production environment.

### 5. Exact Lockfile Changes

Used uv 0.12.5 targeted --upgrade-package "filelock==4.3.0" with the backend project,
trusted https://pypi.org/simple and unchanged TLS/hash verification. uv lock --check
also executed inside backend, exit 0. Only filelock version and its official sdist/
wheel URL/hash/size/upload metadata changed; hashes match retrieved PyPI JSON.
No direct dependency, pyproject.toml or project version change. Full actual patch retained.

### 6. Before/After Package Inventory

Parsed both TOML files: 129 package records before and after. Exactly one record
changed (filelock 4.2.4 -> 4.3.0); other 128 records exactly equal, including version,
dependencies, sources, artifacts and hashes. All non-package top-level lock metadata
unchanged. Project remains 0.13.0. No solver scope expansion.

### 7. Dependency Compatibility

uv sync --locked --dev synchronized the controlled existing backend/.venv. Installed
filelock 4.3.0 matches lock. uv pip check checked 127 packages: all compatible.
Actual imports and version commands pass for pre-commit 4.6.2 and virtualenv 21.14.13;
python-discovery stays 1.6.3. No external hooks installed. Exact sync removed previously
unlocked audit-tool dependencies from the project environment; those were not project
lock changes. pip-audit was run separately in an isolated uvx environment.

### 8. Local Test Results

Same five-file regression: deployment contract, test_version, atomic6 security,
config and operational observability: exit 0, 345 passed, 54 Pydantic warnings.
Ruff check app tests cli: exit 0 PASS. Ruff format --check: exit 0, 517 formatted.
ty check: exit 0 with the same two existing durability/executor warnings.
git diff --check and authorized-scope/prefix checks PASS. All actual outputs retained.
An initial uv tree attempt encountered sandbox cache permission errors and two snapshot
copies used the wrong working-directory-relative path; no source was changed by them.
Snapshots were then captured correctly; successful uv operations used an owned cache
with authorized network access. No dependency gate or TLS check was bypassed.

### 9. Security Audit Results — local PASS, future CI PENDING

CI-matching pip-audit 2.10.1 ran via isolated uvx against actual synchronized project
site-packages: exit 0, No known vulnerabilities found. JSON contains 127 dependencies,
zero vulnerability entries; filelock 4.3.0 explicitly has an empty vulnerability list.
All original 30 CVEs absent; no new local audit findings. This does not establish
future PR CI PASS or an OS/container scan. No audit severity/ignore/exit policy changed.

### 10. Documentation and History Preservation

Only release preparation summary and this append updated besides uv.lock. All prior
1403 report lines preserved byte-for-byte, including RF-02/RV01. Existing review ZIPs
and dated official Debian evidence retained. No repeated OpenSSL implementation.
OpenSSL remains SOURCE REMEDIATION IMPLEMENTED — IMAGE VERIFICATION PENDING.
Original risk review deadline remains 2026-12-09; no renewed exception.

### 11. Actual Diff and SHA-256 Manifest

Review ZIP under .cache/atomic8-rf03-filelock contains candidate files, full report,
original log, all 30 official records, lock inventory comparison, actual patch,
tests/audit/tree evidence and final SHA-256 manifest. Report hash is external to
avoid self-reference. All files outside the six authorized paths unchanged, notably
Dockerfile, deployment tests, pyproject, app, migrations, frontend, Compose and CI.

### 12. Final Git State

Original branch/HEAD/tree/main refs unchanged; staging empty. Only uv.lock,
docs/release-v0.13.md and this report modified locally/unstaged. No Git publication,
Docker, WSL, APT, services, database or commercial Provider operations performed.

### 13. Remaining Release Gates

RF-03 review, separate Git authority and actual future PR Security Scan/full CI must
pass. RF-02 actual image verification remains pending. Original risk deadline and
operational deferrals unchanged. Release BLOCKED / NOT RELEASED; Atomic 8 not complete.

Await ChatGPT Atomic 8 RF-03 Report Review.
