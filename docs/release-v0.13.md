# AgentForge v0.13.0 - Engineering Hardening

**Release preparation — NOT RELEASED**

Prepared 2026-12-02 (Asia/Shanghai). This is an engineering-practice, portfolio and
technical-demo release candidate. No final release commit, tag, candidate CI run
or publication date is assigned here. The source remains local and unstaged on
baseline 4eab6a2d196633814be12e32d519c0ebfdc126cf. Version metadata is not publication.

## Release Scope

The [2026-11-26 maintainer-approved roadmap amendment](v0.13/roadmap.md) governs
acceptance. Atomic 1–7 COMPLETE and Stage 1/2A report review PASS are supplied
maintainer decisions. Atomic 8 remains in release preparation. Final source
review, appropriate regressions, security disposition and maintainer publication
are still required. Production certification is not claimed. Full production
Compose/staging, commercial Provider smoke and a complete restore drill are
optional/deferred rather than default portfolio release gates; missing evidence
remains explicit.

## Architecture

```text
Browser -> Next.js same-origin proxy -> FastAPI
                                      -> Workspace / Workflow / Agent / Tool / MCP / Knowledge
                                      -> PostgreSQL + pgvector / Redis / Celery / private media
Deterministic HTTP Provider <---------- API and Worker (connected test harness)
```

The mature Web Engineering Foundation supplies the application shell,
authentication and administration. The AgentForge-owned Agent Platform Core
retains Workspace authorization, Workflow Engine, Agent Runtime, Tool/MCP,
checkpoints/approval, claim/lease/fencing, execution observation and Knowledge/RAG.
No new execution architecture replaces these boundaries. See
[architecture](architecture.md), [demo](demo.md) and the
[complete integration audit](v0.13/atomic8-integration-release.md).

## Atomic 1–8 Summary

| Atomic | Delivered engineering scope | Evidence boundary |
| --- | --- | --- |
| 1 Architecture Audit | Original 30-finding inventory and acceptance scope | All original IDs mapped in Stage 1; no production certification |
| 2 Configuration & Secrets | Explicit production config, safe errors, capability validation and escaped/canonical URLs | Synthetic contract tests; configured does not mean connected |
| 3 Deployment Infrastructure | Shared release artifact, migration-success gate, project isolation and egress topology | Source/fake-Docker tests; full production runtime NOT RUN |
| 4 Operational Observability | Live/ready/basic health, role probes, request IDs, bounded redaction and protected metrics | Metrics process-local; role container behavior not certified |
| 5 Reliability & Recovery | Existing workflow/index recovery, graceful cleanup, preview-only reconciliation and paired recovery runbook | Dedicated historical DB proofs differ from full restore, which is NOT RUN |
| 6 Security Hardening | JWT/session/Workspace checks, private files, input/parser/agent limits and build-context policy | Per-request bounds do not establish global quotas or complete redaction |
| 7 Full-stack Integration & Demo | Real three-role login, Knowledge, approval/resume, Agent tool/revocation and deterministic HTTP integration | Historical connected CI PASS; local/manual/production/commercial NOT RUN |
| 8 Integration & Release | Full audit, targeted libzstd1 source guard, 0.13.0 metadata and current release documentation | Actual candidate image fix and final release gates pending |

Detailed source locations and all 30 dispositions are preserved in the
[Atomic 8 report](v0.13/atomic8-integration-release.md). Atomic 1–7 reports remain
historical records; their early pending headings do not override later acceptance.

## New Capabilities

- Explicit configuration/secret validation across backend roles, safe diagnostics
  and coherent authenticated Celery URLs.
- One versioned backend image for API, Worker, Beat, Flower and migrations, with
  migration success required before business startup and project-scoped resources.
- Bounded role probes, concurrent DB/Redis readiness, truthful configured
  capabilities, process-local API-key-protected metrics and handler/Celery redaction.
- Existing durability recovery and safe DB/filesystem transaction boundaries;
  orphan reconciliation returns candidates without deleting files.
- Hardened authentication, Workspace/attachment ownership, private downloads,
  bounded ingress/native parsing/Agent turns and preserved browser security defaults.
- Connected CI evidence through real PostgreSQL/Redis/Celery and a deterministic
  HTTP Provider, including independent persistence verification.
- A shared Debian security build stage enforcing release-specific libzstd1 floors.
  **SOURCE REMEDIATION IMPLEMENTED — IMAGE VERIFICATION PENDING**.

These are engineering capabilities, not a claim of no vulnerabilities, exactly-once
external side effects, hard native cancellation, global spend/storage/queue quotas
or fully validated production operation.

## Upgrade Requirements

Use the existing supported [deployment guide](deploy.md), [environment contract](../ENV_VARS.md)
and [security boundaries](security.md). Python remains >=3.12; production follows
Python 3.12 Debian-slim conventions, PostgreSQL 16/pgvector 0.8.7 and Redis 7.
GNU Make/POSIX tooling and Compose >=2.33.1 remain the production lifecycle contract;
this is not a Windows Docker success claim.

Production requires explicit private config and verified compatible image refs.
Keep secure secrets, DEBUG/DB_ECHO false, exact CORS origins, Secure/HttpOnly cookies,
trusted TLS/proxy rules, restricted Flower/metrics and private media. Do not dump
Settings or credentials. Maintain paired DB/media backups and the
[recovery runbook](recovery.md). RPO/RTO are unmeasured.

Use a fresh release identity; all backend roles must select the same built artifact.
Do not treat a prior successful migration container as a new release's gate. No
container, database, volume, private config or deployment is operated by this
preparation task.

The Stage 2A Dockerfile preserves PYTHON_IMAGE/UV_IMAGE and frozen/no-dev builds.
Its current libzstd1 security version contract supports only Debian bookworm and
trixie; other or unrecognized distributions are explicitly rejected at build time.
Builder/runtime derive from security_base. Debian bookworm requires libzstd1 >=
1.5.4+dfsg2-5+deb12u1, trixie >=1.5.7+dfsg-1+deb13u1, using dpkg version semantics.
The conditional official-security-source upgrade retains an already newer package;
unknown release metadata or unsuccessful checks fail the build. Custom image
compatibility and actual package resolution remain unverified. Do not replace the
floor of one distribution with another's, mix sid libraries or weaken signature checks.
An upgrade may require access to the official Debian Security source at
https://security.debian.org/debian-security. A pinned base digest does not freeze
subsequent security-package resolution or make that upgrade fully reproducible.

## Version Metadata

Current candidate fields are 0.13.0 in backend/pyproject.toml,
backend/app/__init__.py, agentforge's editable project entry in backend/uv.lock,
backend/tests/test_version.py and frontend/package.json. FastAPI, CLI and
/api/v1/health/live reuse app.__version__. Current badges/footer/CTA in
frontend/src/app/[locale]/page.tsx and frontend/src/app/[locale]/(auth)/layout.tsx
show v0.13.0; historical v0.8 milestones remain.

No separate version manager is added. frontend/bun.lock has no root version field
and remains unchanged. Only the local project's installed editable metadata is
refreshed offline; third-party manifests, sources, resolved dependency graph and
installed third-party versions must remain unchanged. Verification details are in
the appended Stage 2B report. The [v0.12.0 release](https://github.com/WmsL2/agentforge/releases/tag/v0.12.0)
was published on 2026-11-24; its release-preparation history remains unchanged.

## Database Migration Boundary

Sole Alembic head remains **0046_add_workflow_run_actor_identity** (after
0045_create_knowledge_vector_index). Stage 2A/2B introduces no migration. Static
revision-graph verification does not replace running an approved target's migration.
Keep existing API v1, schema identities, historical versions and migration IDs.

## Security Findings and Disposition

Historical Main CI #218 backend image agentforge:latest (Debian 13.8) reported
**54 HIGH / 0 CRITICAL**, 14 unique CVEs across 22 binary packages: 1 confirmed
fixable record; 46 affected records without confirmed trixie fix excluding 7
fix_deferred records. The last two groups total 53. Displayed Python HIGH/CRITICAL
rows were zero; frontend image was not scanned. Trivy's exit-code 0 is informational.

All original rows V01–V54 remain in the [complete inventory](v0.13/atomic8-integration-release.md).
The following proposal maps every row without deleting, downgrading or accepting
any record. Debian trackers for all 14 listed CVEs were rechecked on 2026-12-02
using their official links in that inventory: no additional confirmed trixie fix
was identified among the remaining 53. This is not a new image scan or a discovery
of all current image vulnerabilities. Updated sid/forky versions are not a verified
trixie fix. Proposed dates and owners do not constitute approval.

| Group (records) | Package/CVE identity and exact inventory mapping | Current fixability | Relevant application exposure | Existing mitigations | Unconfirmed reachability | Proposed disposition | Proposed responsible owner | Proposed re-review deadline | Explicit approval status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| libzstd (1) | libzstd1; CVE-2026-124851; records V35 | Official trixie/bookworm fixes exist; source guard implemented, image verification pending | Crafted compressed input may disclose native decompression buffers | Same-release version floor, shared security_base, non-root and input bounds | Actual installed version and native/bundled copies not verified | Require actual image evidence; otherwise explicit time-limited exception | WmsL2 + designated security reviewer (proposed) | 2026-12-09 or earlier release | PENDING MAINTAINER APPROVAL |
| util-linux (36) | bsdutils, libblkid1, liblastlog2-2, libmount1, libsmartcols1, libuuid1, login, mount, util-linux; CVE-2026-76642, CVE-2026-78408, CVE-2026-78409, CVE-2026-78410; records V01, V02, V03, V04, V06, V07, V08, V09, V10, V11, V12, V13, V14, V15, V16, V17, V19, V20, V21, V22, V31, V32, V33, V34, V36, V37, V38, V39, V40, V41, V42, V43, V51, V52, V53, V54 | No confirmed trixie fix; 4 CVEs remain vulnerable/no-dsa | Privileged mount/nsenter operations; no direct application command path identified | Non-root, scoped containers; no host mount workflow in source | Effective SUID/capabilities, indirect invocation and local attacker access unverified | Propose bounded deferral only after explicit enumerated decision | WmsL2 + designated security reviewer (proposed) | 2026-12-09 or earlier release | PENDING MAINTAINER APPROVAL |
| acl (1) | libacl1; CVE-2026-54369; records V05 | No confirmed trixie fix; sid 2.4.0 is not a trixie patch | Privileged pathname ACL operations; no direct application ACL call identified | Private storage path guards, non-root | Native/transitive ACL consumers and hostile path races unverified | Review distribution backport/ABI; no sid mixing; decision pending | WmsL2 + designated security reviewer (proposed) | 2026-12-09 or earlier release | PENDING MAINTAINER APPROVAL |
| ncurses (4) | libncursesw6, libtinfo6, ncurses-base, ncurses-bin; CVE-2025-69720; records V18, V29, V44, V45 | No confirmed trixie fix; no-dsa | infocmp CLI overflow, no direct invocation identified | Non-root; bounded application inputs | Effective terminfo inputs and indirect tooling unverified | Propose bounded deferral pending reachability review and approval | WmsL2 + designated security reviewer (proposed) | 2026-12-09 or earlier release | PENDING MAINTAINER APPROVAL |
| sqlite3 (3) | libsqlite3-0; CVE-2026-119373, CVE-2026-119374, CVE-2026-119379; records V23, V24, V25 | No confirmed trixie fix; 3 CVEs remain vulnerable/no-dsa | FTS5/session changesets; main DB is PostgreSQL, Beat/transitive SQLite remains possible | Workspace/private-input controls, bounded uploads | Actual SQLite linkage/options, database and changeset provenance unverified | Inspect actual usage; no blanket not-applicable decision | WmsL2 + designated security reviewer (proposed) | 2026-12-09 or earlier release | PENDING MAINTAINER APPROVAL |
| openssl (6) | libssl3t64, openssl, openssl-provider-legacy; CVE-2026-107494, CVE-2026-124709; records V26, V27, V46, V47, V48, V49 | fix_deferred/postponed; no confirmed trixie fix | QUIC memory DoS; ordinary HTTP/TCP paths identified | Non-root and input/time bounds do not prevent all memory DoS | QUIC enablement and native/bundled linkage unverified | Review Debian updates and exposure; pending explicit decision | WmsL2 + designated security reviewer (proposed) | 2026-12-09 or earlier release | PENDING MAINTAINER APPROVAL |
| systemd (2) | libsystemd0, libudev1; CVE-2026-16742; records V28, V30 | No confirmed trixie fix; no-dsa | homed-managed local-user privilege path; no homed launch in role commands | Non-root and container separation | Actual homed installation, services and host integration unverified | Propose bounded deferral only with reviewed environment evidence | WmsL2 + designated security reviewer (proposed) | 2026-12-09 or earlier release | PENDING MAINTAINER APPROVAL |
| perl (1) | perl-base; CVE-2026-9538; records V50 | fix_deferred/postponed; no confirmed trixie fix | Archive::Tar attacker-controlled entry sizes; no direct Perl archive path found | Bounded app parsers and private inputs | Indirect Perl/tools and effective module contents unverified | Review input paths/update availability; decision pending | WmsL2 + designated security reviewer (proposed) | 2026-12-09 or earlier release | PENDING MAINTAINER APPROVAL |

For fixable HIGH/CRITICAL, policy requires verified remediation or an explicit,
time-limited maintainer exception with owner/rationale. Unavailable fixes or
uncertain reachability still require an explicit enumerated decision. No exception
is granted by this document. Non-root, isolation or portfolio positioning does not
prove inapplicability. Preserve pip-audit, Trivy severity/exit-code/ignore settings
and all required CI. Current libzstd1 source implementation must not be called an
actual verified image fix. See [security policy](security.md) and [SECURITY](../SECURITY.md).

## Verification Matrix

| Evidence layer | Actual evidence / status | What it does not prove |
| --- | --- | --- |
| Historical Main #218 at baseline 4eab6a2 | 18/18 jobs succeeded; backend 1669 passed, 136 skipped, 150 warnings; coverage 84.39% | Skips are not PASS; no current-candidate CI |
| Historical frontend unit/coverage | 1054 passed / 43 files | Not production services or a frontend image scan |
| Historical Foundation Chromium | 42 passed with controlled HTTP fixtures | Not connected backend/worker proof |
| Historical connected #217 / #218 | 3 connected tests, zero failures/errors/skips in #218; persistence 5/5; real three-role authentication and Provider HTTP | Not a repeated local/manual demo, production Compose or commercial model |
| Stage 2A offline | Priority 424, Atomic 7 focused 110, backend focused 346, broad 1586 passed; controlled mutations detected | Source/synthetic contracts do not verify package contents |
| Historical #218 Docker / Trivy | Backend build PASS; 54 HIGH / 0 CRITICAL | Built merged Atomic 7 baseline, not patched 0.13.0 candidate; no frontend image scan |
| Current Stage 2B offline | Results below, recorded separately | No new real-service/browser E2E or Docker execution |
| Current candidate image/version/rescan | NOT RUN | libzstd1 remains IMAGE VERIFICATION PENDING |
| Current local full demo / manual demo / production Compose / commercial smoke / paired restore | NOT RUN; RPO/RTO unmeasured | No production certification or disaster-recovery readiness claim |

Historical runs: [PR #217](https://github.com/WmsL2/agentforge/actions/runs/46659556523)
(maintainer-supplied, ChatGPT-verified), [Main #218](https://github.com/WmsL2/agentforge/actions/runs/46800364629)
(independently read in Stage 1). #218 persistence groups: document_index,
membership_revocation, explicit_workflow, tool_workflow, provider_protocol. Provider
counters: embeddings 5, plain_answers 1, tool_calls 2, tool_answers 2.

### Stage 2B local results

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

All final pytest selections have zero failures/errors/skips. ESLint has 12 existing
source warnings plus one warning in coverage/block-navigation.js generated by the
requested coverage run. ty retains two existing warnings. The build warning is a
Windows symlink privilege limitation in the isolated node_modules reuse path, not
a verified runnable standalone artifact. No service/browser/Docker execution is
inferred from compilation or collection. These results do not pre-approve Stage 3.

## Demo Guide

Follow [docs/demo.md](demo.md) for the isolated dedicated ports, empty DB/Redis
requirements, synthetic users, deterministic Provider and 5–10 minute manual plan.
Current preparation does not start the harness or browsers. Playwright --list
collects tests only. OWNER/ADMIN/MEMBER authentication, Knowledge lifecycle,
explicit approval/resume, Agent tool/revocation and independent DB assertions are
historical connected CI evidence. Commercial model quality/compatibility is outside
that deterministic protocol evidence.

## Known Limitations

- The current security build contract covers Debian bookworm/trixie only, not all
  custom images. Actual candidate and custom production base images are unverified;
  actual image remediation is PENDING. Final compatibility scope and remaining-risk
  approval are still pending maintainer confirmation.
- Actual patched image build, effective package version, native linkage, full rescan
  and any new fixable records remain to be verified against the exact candidate.
- Remaining 53 historical records and P1-17 global resource-limit residuals need
  maintainer decisions; no automatic acceptance or risk exception exists.
- Storage soft caps are unenforced across processes; no global queue/spend ceiling.
  Anonymous login/register limiter fails open on Redis failure; cancellation of
  native parsing/Provider work may be cooperative.
- Redaction is bounded; metrics are process-local; access tokens/established sockets
  are not instantly invalidated by refresh-session revocation.
- Filesystem and DB transactions are separate; ambiguous commit retains files.
  Reconciliation previews cannot prove an orphan safe to delete.
- Production Compose/egress/TLS/proxy/role health/image-layer tests, manual local
  demo, commercial smoke and paired restore remain unexecuted/deferred. Production
  staging and a full restore are not default portfolio blockers under the amendment.

### Candidate image verification plan — not executed

After separate authorization, identify the exact candidate commit (or explicitly
hashed source export while still uncommitted), platform and immutable selected
PYTHON_IMAGE/UV_IMAGE. Distinguish registry index digest, selected platform manifest,
final image manifest and config/image ID. Build one backend release artifact in an
isolated project with no private inputs and record its actual identity. No digest,
final commit or run ID is invented here.

Against that exact artifact, obtain /etc/os-release, dpkg-query libzstd1 version and
successful dpkg --compare-versions against the matching release floor. Run a complete
unchanged-policy Trivy scan against its digest and preserve the output. Compare the
specific libzstd1/CVE-2026-124851 row and every other package/CVE/version/status,
including newly introduced/fixable HIGH/CRITICAL. A lower total is insufficient.
Inspect bundled native copies separately if relevant.

Existing Main CI builds backend and scans it; its cached build/table output may
lack actual installed package evidence. If insufficient, request the minimum
separate isolated image inspection and scan tied to that digest. No CI change,
Docker/WSL start or image build is authorized by this plan. Frontend image scanning
is a separate evidence gap for the maintainer's release-candidate decision.

## Release Checklist

- [x] Stage 1 review PASS and Stage 2A review PASS supplied by maintainer.
- [x] Preserve Stage 1/2A report bytes and source remediation.
- [x] Align current source metadata and displayed version to 0.13.0.
- [x] Prepare current documentation with explicit historical/runtime boundaries.
- [x] Execute current Stage 2B offline regression/dependency checks; record the frontend packaging limitation below.
- [ ] Review/resolve the Windows standalone packaging limitation if a runnable local artifact is required; actual release images remain separately unverified.
- [ ] Obtain Stage 2B review and Final Source Review; no PASS is prefilled.
- [ ] Verify the actual candidate image/package/Trivy target or receive an explicit policy-compliant time-limited exception.
- [ ] Record maintainer decisions for all remaining security records and residual scope limits.
- [ ] Complete Stage 3 full-version acceptance and required candidate CI gates; offline evidence is not candidate CI.
- [ ] Maintainer authorizes final commit/merge/tag/GitHub Release after all mandatory gates.
- [ ] Record actual publication identity/date only after publication.

Deferred runtime items above remain NOT RUN. This document does not declare
Release Ready, Atomic 8 COMPLETE, Final Source Review PASS or v0.13.0 RELEASED.
