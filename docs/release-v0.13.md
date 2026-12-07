# AgentForge v0.13.0 - Engineering Hardening

**Release preparation — NOT RELEASED**

RF-03 (2026-12-07): PR #49 CI #223 Security Scan failed on 30 filelock 4.2.4
records (25 LOW, five MODERATE per official OSV/GHSA records). The local lock now
selects 4.3.0 only; other 128 package records are unchanged. Local pip-audit 2.10.1
reports no known vulnerabilities; actual future PR CI remains PENDING. RF-02
OpenSSL image verification remains PENDING; release remains BLOCKED and the
2026-12-09 risk re-review deadline is unchanged.

Closeout prepared 2026-12-03 (Asia/Shanghai), integrated through PR #48 at main
6515696cef5619c21dacdc3573c173912e08bbd9; Main #222 succeeded (18/18 jobs).
RF-02 prepared 2026-12-07 is a local, unstaged security candidate, not covered by
#222. Its review, actual image build/scan and future CI remain pending. Release is
BLOCKED by six newly fixable OpenSSL records. No v0.13.0 tag or GitHub Release
exists at the verified baseline; version metadata and CI success are not publication.

## Release Scope

The [2026-11-26 maintainer-approved roadmap amendment](v0.13/roadmap.md) governs
acceptance. Atomic 1–7 COMPLETE and Stage 1/2A/2B/RF-01 report review PASS are supplied
maintainer decisions. Atomic 8 implementation is merged; its release closeout
review and publication gates remain pending. Final source
review, appropriate regressions, security disposition and maintainer publication
are still required. Production certification is not claimed. Full production
Compose/staging, commercial Provider smoke and a complete restore drill are
optional/deferred rather than default portfolio release gates; missing evidence
remains explicit.

## Integrated Source Identity

[PR #47](https://github.com/WmsL2/agentforge/pull/47) was web-merged by the maintainer
on 2026-12-03 at 11:07:58 UTC using a GitHub merge commit, rather than the originally
planned local fast-forward merge. Merge commit:
`43acc15cce69208cdd5604e1d5114a2be703f21c`; parents are prior main
`4eab6a2d196633814be12e32d519c0ebfdc126cf` and reviewed candidate
`ea6c696c9f4065aca78abb9842004021199d25dd`. Candidate and merge share tree
`8d791c52bacf6d32c983fff12e5d7069d7c5c29a`, with no file-content difference.
The supplied sequence is maintainer web merge first, ChatGPT's subsequent identity/
source-tree checks and local fast-forward synchronization next. This closeout
independently corroborated PR metadata, equal trees, empty diff and clean synchronized
main. No nonexistent pre-merge Final Source Review sign-off is backfilled.

[PR CI #219](https://github.com/WmsL2/agentforge/actions/runs/47091006012) at the
reviewed candidate succeeded: 17 jobs successful, Docker skipped by existing PR
policy. [Main CI #220](https://github.com/WmsL2/agentforge/actions/runs/47092921400)
at the merge SHA succeeded: all 18 jobs successful, no skipped jobs. These are
actual completed integration runs, not future CI for the closeout documentation.
No local or remote v0.13.0 tag or published GitHub Release existed at baseline.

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
| 8 Integration & Release | Audit, targeted libzstd1 remediation, metadata/docs and PR #47 integration | Target accepted in Main #220 build/scan scope; closeout review/CI/publication pending |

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
  **TARGETED REMEDIATION VERIFIED IN MAIN CI #220 BUILD AND SCAN SCOPE**.

These are engineering capabilities, not a claim of no vulnerabilities, exactly-once
external side effects, hard native cancellation, global spend/storage/queue quotas
or fully validated production operation.

## Upgrade Requirements

Use the existing supported [deployment guide](deploy.md), [environment contract](../ENV_VARS.md)
and [security boundaries](security.md). Python remains >=3.12; production follows
Python 3.12 Debian-slim conventions, PostgreSQL 16/pgvector 0.8.7 and Redis 7.
GNU Make/POSIX tooling and Compose >=2.33.1 remain the production lifecycle contract;
this is not a Windows Docker success claim. The maintainer accepted bookworm/trixie
as the current security build scope on 2026-12-03; other distributions stay fail-closed.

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
unknown release metadata or unsuccessful checks fail the build. Main #220 verified
the trixie/amd64 build-and-scan path; other custom production image compatibility
and independent final-image package inspection remain unverified. Do not replace the
floor of one distribution with another's, mix sid libraries or weaken signature checks.
An upgrade may require access to the official Debian Security source at
https://security.debian.org/debian-security. A pinned base digest does not freeze
subsequent security-package resolution or make that upgrade fully reproducible.

On trixie, RF-02 also requires installed libssl3t64, openssl and
openssl-provider-legacy >=3.5.10-1~deb13u1. The shared stage inspects status/version,
upgrades installed below-floor targets together and rechecks floors, no removal
and no downgrade. Absent optional packages are logged, not installed for this fix.
Bookworm is not affected by these two specific CVEs and receives no trixie OpenSSL
floor/list. Existing libzstd1 floors remain unchanged. Actual RF-02 image acceptance
is PENDING; see [deployment contract](deploy.md).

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

Historical Main #218 reported **54 HIGH / 0 CRITICAL** (14 CVEs, 22 binary packages).
Historical [Main #220 Docker job](https://github.com/WmsL2/agentforge/actions/runs/47092921400/job/144207100847)
reports **53 HIGH / 0 CRITICAL**. Independent complete-grid comparison found added=0,
removed=1, changed remaining=0. The sole removal is libzstd1/CVE-2026-124851, V35.
The #220 remaining records were 46 affected and 7 fix_deferred across 13 CVEs; none
has a displayed trixie fixed version in that scan. Severity remains HIGH.
Trivy exit-code 0 stays informational, not a zero-vulnerability gate.

### Actual targeted remediation evidence

**TARGETED REMEDIATION VERIFIED IN MAIN CI #220 BUILD AND SCAN SCOPE**

The trixie/amd64 security_base log shows libzstd1 1.5.7+dfsg-1 upgraded to
1.5.7+dfsg-1+deb13u1, configured successfully, then the mandatory dpkg comparison
prints `libzstd1 security check: trixie 1.5.7+dfsg-1+deb13u1`. Builder/runtime share
this stage. The same job exports, loads and scans agentforge:latest and no longer
reports V35. It is the designated record, not just a lower total, that is removed.

| Build object | Observed identity / boundary |
| --- | --- |
| BuildKit Python base reference | python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 |
| Exported image manifest | sha256:deab7b556bd21b396a3825b69fbd75dd75e89a376866de3b2fa49aaed602623f; descriptor is an OCI image manifest |
| Exported config | sha256:70f6a2834c91253951909589a830614ff7cf0462c24ac44b5850c5141a4e7c37 |
| Trivy scan target | agentforge:latest, built and loaded in the same job |
| Unverified identities/paths | Base registry index versus platform manifest/runtime image ID not independently resolved; no independent final-image dpkg execution, complete native/bundled linkage check, other custom production-base verification or frontend production-image scan |

The maintainer explicitly accepted this evidence and its limits for the engineering/
portfolio release. It is not comprehensive production-image security certification.
No Docker build, package install or fresh Trivy execution occurred locally in closeout.

### Record-mapped maintainer dispositions

All historical V01–V54 remain unmodified in the [complete inventory and history](v0.13/atomic8-integration-release.md).
V35 is the resolved target evidence row below and is **not** counted among the current
53. The seven other groups map all 53 remaining records once, with original identities,
exposure uncertainty and mitigations preserved. Historical PENDING/NOT RUN statements
in earlier report stages are not rewritten as past approvals or executions.

| Group (records) | Package/CVE identity and exact inventory mapping | Current fixability | Relevant application exposure | Existing mitigations | Unconfirmed reachability | Current disposition | Risk owner | Re-review boundary | Maintainer decision |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| libzstd (1) | libzstd1; CVE-2026-124851; records V35 | Fixed trixie version installed/checked in security_base; target absent in Main #220 final-image scan | Crafted compressed input may disclose native decompression buffers | Same-release version floor, shared security_base, non-root and input bounds | Independent final-image dpkg/native linkage and other production bases not checked | TARGETED REMEDIATION VERIFIED IN MAIN CI #220 BUILD AND SCAN SCOPE | WmsL2 | Evidence retained; no residual-risk deferral for V35 | ACCEPTED SCOPED EVIDENCE — 2026-12-03 |
| util-linux (36) | bsdutils, libblkid1, liblastlog2-2, libmount1, libsmartcols1, libuuid1, login, mount, util-linux; CVE-2026-76642, CVE-2026-78408, CVE-2026-78409, CVE-2026-78410; records V01, V02, V03, V04, V06, V07, V08, V09, V10, V11, V12, V13, V14, V15, V16, V17, V19, V20, V21, V22, V31, V32, V33, V34, V36, V37, V38, V39, V40, V41, V42, V43, V51, V52, V53, V54 | No confirmed trixie fix; 4 CVEs remain vulnerable/no-dsa | Privileged mount/nsenter operations; no direct application command path identified | Non-root, scoped containers; no host mount workflow in source | Effective SUID/capabilities, indirect invocation and local attacker access unverified | Conditional time-limited deferral of these exact records; not fixed/false-positive/inapplicable | WmsL2 | Before formal publication; no later than 2026-12-09 | APPROVED WITH LIMITATIONS — 2026-12-03 |
| acl (1) | libacl1; CVE-2026-54369; records V05 | No confirmed trixie fix; sid 2.4.0 is not a trixie patch | Privileged pathname ACL operations; no direct application ACL call identified | Private storage path guards, non-root | Native/transitive ACL consumers and hostile path races unverified | Conditional time-limited deferral of these exact records; not fixed/false-positive/inapplicable | WmsL2 | Before formal publication; no later than 2026-12-09 | APPROVED WITH LIMITATIONS — 2026-12-03 |
| ncurses (4) | libncursesw6, libtinfo6, ncurses-base, ncurses-bin; CVE-2025-69720; records V18, V29, V44, V45 | No confirmed trixie fix; no-dsa | infocmp CLI overflow, no direct invocation identified | Non-root; bounded application inputs | Effective terminfo inputs and indirect tooling unverified | Conditional time-limited deferral of these exact records; not fixed/false-positive/inapplicable | WmsL2 | Before formal publication; no later than 2026-12-09 | APPROVED WITH LIMITATIONS — 2026-12-03 |
| sqlite3 (3) | libsqlite3-0; CVE-2026-119373, CVE-2026-119374, CVE-2026-119379; records V23, V24, V25 | No confirmed trixie fix; 3 CVEs remain vulnerable/no-dsa | FTS5/session changesets; main DB is PostgreSQL, Beat/transitive SQLite remains possible | Workspace/private-input controls, bounded uploads | Actual SQLite linkage/options, database and changeset provenance unverified | Conditional time-limited deferral of these exact records; not fixed/false-positive/inapplicable | WmsL2 | Before formal publication; no later than 2026-12-09 | APPROVED WITH LIMITATIONS — 2026-12-03 |
| openssl (6) | libssl3t64, openssl, openssl-provider-legacy; CVE-2026-107494, CVE-2026-124709; records V26, V27, V46, V47, V48, V49 | #220 fix_deferred; #222 fixed, available trixie fix 3.5.10-1~deb13u1, installed 3.5.9-1~deb13u1 | QUIC memory DoS; ordinary HTTP/TCP paths identified | Non-root and input/time bounds do not prevent all memory DoS | QUIC enablement and native/bundled linkage unverified; RF-02 candidate image unverified | SOURCE REMEDIATION IMPLEMENTED — IMAGE VERIFICATION PENDING; release BLOCKED | WmsL2 | Verify remediation before publication; original 2026-12-09 deadline not extended | Historical 2026-12-03 approval excludes newly confirmed fixes; these six need remediation, no new exception |
| systemd (2) | libsystemd0, libudev1; CVE-2026-16742; records V28, V30 | No confirmed trixie fix; no-dsa | homed-managed local-user privilege path; no homed launch in role commands | Non-root and container separation | Actual homed installation, services and host integration unverified | Conditional time-limited deferral of these exact records; not fixed/false-positive/inapplicable | WmsL2 | Before formal publication; no later than 2026-12-09 | APPROVED WITH LIMITATIONS — 2026-12-03 |
| perl (1) | perl-base; CVE-2026-9538; records V50 | fix_deferred/postponed; no confirmed trixie fix | Archive::Tar attacker-controlled entry sizes; no direct Perl archive path found | Bounded app parsers and private inputs | Indirect Perl/tools and effective module contents unverified | Conditional time-limited deferral of these exact records; not fixed/false-positive/inapplicable | WmsL2 | Before formal publication; no later than 2026-12-09 | APPROVED WITH LIMITATIONS — 2026-12-03 |

The **2026-12-03 maintainer authorization**, rather than Codex, approves conditional,
time-limited deferral of these exact 53 records. Owner: **WmsL2**. Rationale: the
engineering/portfolio/demo scope, absence of listed trixie fixes in #220, retained
non-root/isolation/input controls, avoiding unverified cross-distribution upgrades,
and unresolved actual attack-surface/native reachability. This is not unconditional
acceptance based on portfolio positioning. Re-review before formal publication,
**no later than 2026-12-09**. It excludes new vulnerabilities, newly confirmed fixes,
changed environments, unverified production exposure and automatic extension beyond
the deadline. Remaining records are not fixed, false positives or inapplicable.

The maintainer also accepts the current bookworm/trixie fail-closed support scope,
the target evidence limits, P1-17 cross-process storage/global queue/global Provider
spending-ceiling deferrals and the actual deferred runtime states below. Local
request/input/parser/Agent controls stay enforced; no quota/billing platform is added.

The existing policy still requires verified remediation or an explicit time-limited
maintainer exception for a fixable HIGH/CRITICAL; unavailable fixes/uncertain exposure
need explicit enumerated decisions. Preserve pip-audit, Trivy severity/exit-code/
ignore settings and all required CI. See [security policy](security.md) and
[SECURITY](../SECURITY.md). Newly confirmed fixes trigger a stop/review, not an
extension of this approval.


### RF-02 OpenSSL remediation — 2026-12-07

[Main CI #222](https://github.com/WmsL2/agentforge/actions/runs/47305666591/job/144948645321)
still reports **53 HIGH / 0 CRITICAL**. Compared with #220, no Package-CVE identity
was added or removed; six existing records (V26/V27/V46/V47/V48/V49) changed from
fix_deferred to fixed. All three packages still installed 3.5.9-1~deb13u1; scanner
fixed means a fix is available, not installed. The other 47 records are unchanged;
libzstd1/CVE-2026-124851 remains absent. #222 reused the prior security_base layer.

[DSA-6682-1](https://security-tracker.debian.org/tracker/DSA-6682-1) and the official
[CVE-2026-107494](https://security-tracker.debian.org/tracker/CVE-2026-107494) /
[CVE-2026-124709](https://security-tracker.debian.org/tracker/CVE-2026-124709) pages
were rechecked on 2026-12-07: trixie is fixed in **3.5.10-1~deb13u1**; bookworm is
not affected by these two specific CVEs. This does not clear all bookworm OpenSSL
vulnerabilities. The other 11 CVEs showed no new confirmed trixie fix or relevant
disposition change in this dated review.

RF-02 retains shared security_base and both libzstd1 floors, checking installed
state and Debian package versions for trixie's libssl3t64, openssl and
openssl-provider-legacy. It upgrades only installed targets below their floors in
one signed same-release transaction, then verifies the complete applicable target
set, including targets introduced by dependency resolution. Originally installed
targets must remain installed without downgrade; all final installed targets must
meet their floors. Still-absent optional targets are explicitly logged at final
verification, not installed solely for remediation. Unknown releases and failed
queries, inconsistent states or failed checks abort.

**SOURCE REMEDIATION IMPLEMENTED — IMAGE VERIFICATION PENDING**.
Local static/simulated tests are not image acceptance. Future Main CI must show
executed versus cached security-layer checks, the exported image identity and an
actual unchanged-policy Trivy scan. 47 HIGH is only conditional on removal of the
six target records with no other changes; no candidate scan has established it.

The 2026-12-03 approval remains historical and excludes these six newly fixable
records. The other 47 retain only their original conditional scope, owner WmsL2
and re-review before publication, no later than **2026-12-09**; no renewal or new
exception is granted here. Release remains **BLOCKED / NOT RELEASED** pending
actual remediation evidence, security disposition, source review and authorized
publication. P1-17 and all previously deferred runtime states remain unchanged.

Official package metadata also retrieved on 2026-12-07:
[openssl source](https://packages.debian.org/trixie/source/openssl),
[libssl3t64](https://packages.debian.org/trixie/libssl3t64),
[openssl CLI](https://packages.debian.org/trixie/openssl),
[legacy provider](https://packages.debian.org/trixie/openssl-provider-legacy).
All three derive from openssl; libssl3t64 depends on the legacy provider and the
CLI/provider depend on libssl3t64. Same-release dependency resolution remains
necessary; local command simulations do not prove repository availability.

| Historical records | Package | #222 installed | #222 status / available fix |
| --- | --- | --- | --- |
| V26, V27 | libssl3t64 | 3.5.9-1~deb13u1 | fixed / 3.5.10-1~deb13u1 |
| V46, V47 | openssl | 3.5.9-1~deb13u1 | fixed / 3.5.10-1~deb13u1 |
| V48, V49 | openssl-provider-legacy | 3.5.9-1~deb13u1 | fixed / 3.5.10-1~deb13u1 |

Each row covers CVE-2026-107494 and CVE-2026-124709. The remaining 47 records are
46 affected and one fix_deferred in #222. The 2026-12-03 re-review table below is
dated historical evidence; its OpenSSL disposition is superseded by this RF-02
block and the updated disposition row above. No earlier decision is erased or broadened.

### Historical pre-release security re-review — 2026-12-03

All 13 remaining CVE official Debian tracker pages were retrieved anew in this
closeout, not inferred from 2026-12-02 checks. The source-package versions and
trixie disposition below remain vulnerable/no confirmed same-release fix; there
was no change that triggers the stop condition. Debian sid/unstable/forky fixes
are not trixie fixes. Source versions may differ from a binary rebuild suffix.
The 46 affected / 7 fix_deferred classification remains scanner status; no-dsa /
postponed are distribution decisions, not maintainer approval.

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

This dated review does not discover all new image vulnerabilities. The approval
must remain valid at actual publication, with fresh confirmation if facts change,
and cannot extend automatically beyond 2026-12-09. Retrieval excerpts, source URLs,
date, full normalized scan comparison and local verification are in the review ZIP.

## Verification Matrix

| Evidence layer | Actual evidence / status | Boundary |
| --- | --- | --- |
| PR #219 / ea6c696c9f4065aca78abb9842004021199d25dd | SUCCESS: 17 jobs succeeded, Docker skipped by original policy | Not a Docker PASS or closeout-doc CI |
| Main #220 / 43acc15cce69208cdd5604e1d5114a2be703f21c | SUCCESS: 18/18 jobs; no skipped jobs | Test-level backend skips still exist; no closeout-doc CI yet |
| Main #220 backend | 1670 passed, 136 skipped, 150 warnings; 84.39% coverage | Skips are not PASS; dedicated real-service jobs provide their own evidence |
| Main #220 frontend | Vitest 1054 passed / 43 files; Foundation Chromium 42 passed | Foundation uses controlled HTTP fixtures; not commercial production |
| Main #220 connected | 3 tests, zero failures/errors/skips; OWNER/ADMIN/MEMBER login HTTP 200; persistence 5/5 | Real HTTP/DB/Redis/Celery, not mock-only; not production Compose/manual/commercial smoke |
| Main #220 security | pip-audit no known vulnerabilities; Docker Build PASS; Trivy execution PASS, 53 HIGH / 0 CRITICAL | pip-audit is not OS scan; Trivy execution PASS does not mean zero findings |
| Historical #218 | Backend 1669/136 skipped/150 warnings, 84.39%; frontend 1054/43; Foundation 42; Connected 3, persistence 5/5; Docker 54 HIGH / 0 CRITICAL | Older Atomic 7 baseline; V35 present then |
| Historical Stage 2A | Priority 424; Atomic 7 110; focused 346; broad 1586; controlled mutations detected | Earlier local source/synthetic evidence, not rerun in closeout |
| Historical Stage 2B | Offline results retained below | Not rerun locally in closeout; collections are not E2E execution |
| Closeout docs candidate | Static checks only; Final Source Review PENDING; future commit/CI NOT RUN | These documentation edits were not present in #219/#220 |
| Accepted deferred runtime | Windows standalone PARTIAL; production Compose, commercial smoke, full paired restore, manual local demo NOT RUN; RPO/RTO unmeasured | Maintainer acceptance does not turn these into PASS |

Sources: [PR #219](https://github.com/WmsL2/agentforge/actions/runs/47091006012),
[Main #220](https://github.com/WmsL2/agentforge/actions/runs/47092921400),
[connected job](https://github.com/WmsL2/agentforge/actions/runs/47092921400/job/144206292465),
[Docker job](https://github.com/WmsL2/agentforge/actions/runs/47092921400/job/144207100847).
#220 independent persistence groups: document_index, membership_revocation,
explicit_workflow, tool_workflow, provider_protocol, all PASS. Provider counters:
embeddings=5, plain_answers=1, tool_calls=2, tool_answers=2. Older
[#217](https://github.com/WmsL2/agentforge/actions/runs/46659556523) and
[#218](https://github.com/WmsL2/agentforge/actions/runs/46800364629) remain dated history.

### Historical Stage 2B local results — 2026-12-02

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
inferred from compilation or collection. These historical results did not pre-approve Stage 3 and are not new closeout tests.

## Demo Guide

Follow [docs/demo.md](demo.md) for the isolated dedicated ports, empty DB/Redis
requirements, synthetic users, deterministic Provider and 5–10 minute manual plan.
Current preparation does not start the harness or browsers. Playwright --list
collects tests only. OWNER/ADMIN/MEMBER authentication, Knowledge lifecycle,
explicit approval/resume, Agent tool/revocation and independent DB assertions are
actual historical connected CI evidence, including integrated Main #220. Commercial model quality/compatibility is outside
that deterministic protocol evidence.

## Known Limitations

- Main #220 target remediation is accepted only in its observed build/scan scope.
  Independent final-image dpkg/native/bundled linkage checks, other custom production
  bases and frontend image scanning remain unverified; no registry index/platform
  or runtime image ID inference is made from action labels.
- Main #222 still has 53 HIGH / 0 CRITICAL: six OpenSSL records now have fixes
  available and block release pending actual RF-02 build/scan verification. The
  other 47 retain only the original conditional decision scope, with re-review
  before publication and no later than 2026-12-09. No automatic exception/extension.
- Bookworm/trixie support is accepted; other releases remain fail-closed. Acceptance
  does not certify every custom image, production deployment or bit-for-bit rebuild.
- P1-17 global storage/queue/Provider spending ceilings remain accepted deferrals.
  Existing local bounds persist; anonymous Redis limiter fails open and native/Provider
  cancellation may be cooperative. Redaction is bounded and metrics process-local.
- Refresh revocation does not instantly invalidate access tokens/established sockets.
  DB/filesystem transactions remain separate, ambiguous commit retains files and
  reconciliation is a preview, not authorization to delete orphans.
- Windows standalone packaging remains PARTIAL. Production Compose, commercial smoke,
  complete paired DB/media restore and manual local demo remain NOT RUN. These exact
  states are accepted as deferred under the roadmap amendment; RPO/RTO remain unmeasured.

### Remaining independent image verification — NOT RUN

The maintainer accepts #220 evidence without an independent final-image package or
complete native-linkage inspection for this engineering release. Additional inspection
would require separate authorization and must tie the exact image digest to actual
release/package/linkage data and unchanged-policy full scan; it is not silently run
by closeout. New confirmed fixes/findings require review before publication. Future
closeout-document CI is also pending; no build, scan, service or registry operation
was launched in this task.

## Release Checklist

- [x] Record supplied Stage 1/2A/2B/RF-01 report review PASS decisions.
- [x] Preserve complete Stage 1/2A/2B/RF-01 history and integrated implementation.
- [x] Align implementation metadata to 0.13.0; migration head remains 0046.
- [x] Independently confirm PR #47 merge identity, equal reviewed/merge trees and synchronized clean baseline.
- [x] Read PR #219 and Main #220 actual CI evidence, keeping backend test skips explicit.
- [x] Record targeted libzstd1 remediation and 54-to-53 comparison accepted in Main #220 build/scan scope.
- [x] Record maintainer bookworm/trixie, 53-record conditional deferral, P1-17 and deferred-runtime decisions.
- [x] Recheck all 13 remaining official CVE tracker pages on 2026-12-03; no trixie fix/status change found.
- [x] Prepare closeout evidence/docs with explicit historical/current/unverified boundaries.
- [ ] Obtain Final Source Review of this closeout documentation candidate; no sign-off backfilled.
- [ ] Obtain separate authorization for closeout commit/push or PR operations; none performed here.
- [x] Record PR #48/Main #222 integration; the six newly fixable OpenSSL records reopen the security gate.
- [ ] Obtain RF-02 report/source acceptance and separate commit/push authorization.
- [ ] Run full existing CI and actual Docker/Trivy against the future RF-02 candidate; #222 does not cover it.
- [ ] Confirm security disposition remains valid immediately before publication, by 2026-12-09 at latest; stop for new fixes/findings or changed exposure.
- [ ] Obtain explicit maintainer Tag/GitHub Release authorization; NOT AUTHORIZED in this task.
- [ ] Record actual final closeout commit, CI, tag and publication date only after they exist.

Release preparation remains **NOT RELEASED**. Closeout review and publication gates
are pending; no Atomic 8 COMPLETE, Release Ready or Final Source Review PASS declaration.
