# AgentForge security and deployment boundaries

## Identity and authorization

Passwords use direct bcrypt hashing and verification in `backend/app/core/security.py`,
without passlib. Auth cookies are HttpOnly and SameSite=Lax; Secure defaults on in
production and is explicitly enabled by production Compose. Retain these defaults
outside the separately isolated HTTP demo.

REST and WebSocket authenticate access JWTs with the configured key and algorithm.
Issued tokens require expiration, string subject and a recognized purpose. UUIDs are
required at user boundaries. Disabled and missing accounts cannot authenticate.
Reset and magic-link epochs continue to govern single-use redemption. New refresh
tokens carry a random token ID. Valid legacy refresh tokens may omit it. Refresh
validates the signature, purpose, expiry and stored owner, then locks matching
session rows before consuming an active session. Ambiguous matches are rejected.
Invalidation and successor persistence share a request transaction. Logout removes
refresh capability. Existing access tokens retain their short expiry, and an
established socket may continue until disconnected.

Workspace authorization evaluates persisted membership and the existing permission
matrix on each Workspace resource boundary. Agent writes independently require
strict conversation ownership. Ownerless conversations are ineligible for Agent
writes. Existing administrator read paths follow their existing contract.

The authenticated actor is passed through Agent persistence. Attachment association
validates the target conversation and message under database locks, locks candidate
files by ID and validates the entire owned batch before updating it. Duplicate IDs
collapse to one ID. Association with the same message is idempotent. A link to another
message is rejected. Missing and foreign attachments use one safe error. A rejected
association rolls back the new user message. Historical associations remain subject
to separate review if a data issue is discovered.

After commit, `user_message_saved` reconciles the optimistic client ID with the
persisted message UUID. Client IDs are bounded correlation metadata. Regeneration
accepts the conversation and original user-message UUIDs. The server checks that the
target is the latest user message, has a later assistant answer, and has only owned
attached files. Ordering uses creation time with UUID as a deterministic tie-breaker.
Regeneration preserves the user message, files and previous answers and writes a
new assistant reply. Ownership and eligibility are checked again before writing it.
The Agent builds bounded model history from the persisted transcript prefix. For
consecutive assistant replies the most recent reply is used in effective context.
Prior versions remain visible in the transcript. Attachment authorization does not
add multimodal inference. Provider work takes place between short database
transactions, so a concurrent user turn can make an in-flight regeneration stale
before it saves.

## Browser, media and resource controls

WebSocket browser origins must be exact configured HTTP(S) origins. Explicit
token subprotocol authentication is required when Origin is absent. Cookie
authentication requires an approved origin. The application may echo the
`chat` subprotocol. Query parameters are outside the authentication contract.

Private file downloads verify ownership, stream content, use private no-store and
nosniff, and apply a sandboxed CSP. Image and PDF previews require recognized byte
signatures. HTML, script and XML text is served inertly, and the HTML viewer shows
escaped source. Explicit download selects attachment disposition with UTF-8 filename
encoding. New chat uploads require a safe basename of at most 255 characters
before parsing or writing. The physical name, including its unique prefix, is
limited to 255 UTF-8 bytes. Text extraction containing a NUL is omitted from
metadata while the original download bytes are preserved. The chat storage resolver protects an operator-controlled root, rejects
unsafe path components and aliases, checks regular files, and creates files exclusively.
Operating-system races involving hostile access to storage require deployment isolation.
Knowledge downloads retain their existing policy and preview-only reconciliation.

The request transaction owns the chat upload commit. When metadata creation
fails after an exclusive file save, including cancellation, the upload service
attempts rollback and deletes only the newly saved file after rollback returns
successfully. A failed or interrupted rollback keeps that file. Cleanup
failures use fixed diagnostics and the original error or cancellation propagates.
After metadata creation returns, the file stays if the outer commit fails or
its acknowledgement is lost. A successful flush leaves the commit outcome
unresolved. PostgreSQL and filesystem writes have separate transaction boundaries.

Upload routes accept at most 10 MiB of file data and 10 MiB plus 256 KiB of HTTP body.
The body guard checks declared size and counts actual bytes before multipart parsing.
A bounded multipart upload contains one file and zero extra fields at ingress.
Frontend proxies buffer within the same request budget before parsing FormData.
PDF and DOCX extraction reuse bounded document parsing with four shared slots,
200 PDF pages, 2 million extracted characters, 10,000 archive entries and 50 MiB
of expanded DOCX payload with a 100:1 ratio. A timed-out or cancelled thread holds
its slot until completion.

Agent text frames are bounded at 128 KiB, prompts at 32,000 characters and
attachments at 10 UUIDs. Persisted model history uses at most 32 messages and
32,000 characters. Each connection runs one turn at a time. The browser submits a bounded turn
correlation ID. Output and assistant commit acknowledgements leave admission
closed. The server emits the correlated completion message after releasing the
turn slot, including after validation failure or stop cleanup. Existing Knowledge
Agent, embedding and workflow resource controls apply at their respective entry
points. Native parsing and Provider cancellation may be cooperative.

The anonymous Redis rate limiter is attached to password login and registration,
with a default five attempts per IP per 15 minutes. Its storage fails open on
Redis errors. The reusable authenticated dependency supports app-admin bypass
and category-specific limits. Category definitions alone do not enforce admission.
Storage soft limits, worker concurrency and per-request limits do not establish
cross-process storage quotas, global queue quotas or commercial spending ceilings.

## Deployment and release

Keep credentials in production configuration inputs, preserve secure cookies
and use HTTPS/WSS with an explicit public frontend origin in CORS. Terminate
TLS at an operator-managed reverse proxy. Permit forwarded headers only from
enumerated proxy addresses or trusted internal proxy networks, and strip incoming
forwarded headers at the public boundary. Align public URL, origin, cookie and
WebSocket settings. The Compose defaults bind API, frontend and Flower to loopback,
and PostgreSQL and Redis use the internal backend network. Keep Flower and admin
routes restricted to operator networks. Restrict health and readiness at the
public proxy while preserving internal probes. Metrics remains API-key protected.
Keep the key server-side. Limit backup and private-media access as described in
[Recovery](recovery.md).

Production settings guard secret loading. Application diagnostics use bounded
messages and request IDs. Avoid logging authentication headers, token-bearing
WebSocket protocols, raw response exceptions and private file content.

Build contexts exclude runtime media, local environments, databases, caches,
archives and common credential files. Backend copies explicit source and migration
inputs. Docker context and image-layer exclusion require runtime evidence.

Use the existing pip-audit gate and review the Trivy HIGH/CRITICAL report for every
release candidate. A release with a fixable CRITICAL or HIGH record requires
verified remediation or an explicit, time-limited maintainer exception with owner
and rationale. For unavailable fixes or uncertain reachability, document the
records, exposure assessment, mitigations, re-review date and explicit maintainer
decision. Preserve any unresolved evidence in the release record. The Trivy job
is informational and a successful run can report vulnerabilities.

Authorized PostgreSQL ownership and refresh-concurrency checks run in dedicated CI.
Historical connected browser/worker/DB/deterministic-Provider integration passed in
[PR CI #217](https://github.com/WmsL2/agentforge/actions/runs/46659556523) and
[Main CI #218](https://github.com/WmsL2/agentforge/actions/runs/46800364629).
[Main CI #220](https://github.com/WmsL2/agentforge/actions/runs/47092921400/job/144206292465)
also passed the three connected scenarios and all five independent persistence
groups on the integrated v0.13.0 implementation. Earlier #217/#218 remain historical
Atomic 7 evidence. #220 is not a CI run for these later closeout documentation edits.
Current local full-stack/manual demo, effective image layers, production Compose,
public TLS/DNS/proxy/firewall and commercial Provider validation remain NOT RUN.

Historical #218 has 54 HIGH / 0 CRITICAL; historical #220 has **53 HIGH / 0 CRITICAL**.
libzstd1 is **TARGETED REMEDIATION VERIFIED IN MAIN CI #220 BUILD AND SCAN SCOPE**:
the security_base trixie package check succeeded and the same job's final-image
scan removed only libzstd1/CVE-2026-124851 (V35). This is not an independent
final-image dpkg/native-linkage check, custom-base validation or frontend image scan.

The maintainer's 2026-12-03 closeout authorization approves bookworm/trixie support,
the scoped target evidence and conditional time-limited deferral of the explicitly
enumerated 53 remaining HIGH records. Risk owner: **WmsL2**. Re-review **before
formal publication, no later than 2026-12-09**. This excludes new vulnerabilities,
newly confirmed fixes, changed environments, unverified production exposure and
automatic extension. Remaining records are not fixed, false positives or inapplicable.
The 2026-12-03 official tracker re-review found no confirmed trixie fix/status change
among those 13 CVEs; sid fixes are not trixie remediation.


### RF-02 OpenSSL update — 2026-12-07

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

P1-17 cross-process storage, global queue and global Provider spending ceilings are
accepted deferrals; local request/parser/Agent bounds remain. The maintainer also
accepts Windows packaging PARTIAL and production Compose/commercial smoke/complete
paired restore/manual local demo NOT RUN, without relabeling them PASS. These are
recorded maintainer decisions, not new exceptions approved by Codex. See the
[complete audit history](v0.13/atomic8-integration-release.md) and
[record-mapped dispositions and re-review](release-v0.13.md#security-findings-and-disposition).
