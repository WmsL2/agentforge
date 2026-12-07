# Security

## Reporting a vulnerability

Email: **wenhaoliu03@163.com** (or open a private security advisory on the repo). Please include:

- Affected version / commit
- Steps to reproduce
- Impact assessment (data exposure / privilege escalation / DoS / …)

We aim to acknowledge within 48h and ship a fix within 7 days for high-severity issues.

---

## Security model

### Authentication
- **JWT (`HS256`)** signed with `SECRET_KEY`. Access token TTL = `ACCESS_TOKEN_EXPIRE_MINUTES` (default 30 min). Refresh token TTL = `REFRESH_TOKEN_EXPIRE_MINUTES` (default 7 days).
- **Password hashing:** direct `bcrypt.checkpw` / `bcrypt.hashpw` in `backend/app/core/security.py`. Plain passwords are not persisted.
- **Session management** — DB-backed refresh sessions. Rotation verifies token purpose, expiry and stored ownership, locks matching rows, and persists invalidation and successor in one request transaction. Session logout/revocation removes refresh capability; existing access tokens keep their short expiry, and established WebSockets may continue until disconnected.
- **Admin API key** — static `settings.API_KEY` matched via `X-API-Key` header for service-to-service calls. Constant-time compared with `secrets.compare_digest()`.

### Authorization

- **Application roles** use `RoleChecker` (`UserRole.USER` / `UserRole.ADMIN`).
- **Workspace RBAC** separately checks persisted OWNER / ADMIN / MEMBER membership and permissions at Workspace resource boundaries. Non-members receive anti-enumeration responses; application-admin status does not bypass Workspace membership. Agent writes also require conversation and attachment ownership.

### Transport / network

- **CORS** — origin list from `settings.CORS_ORIGINS`. Restrict to your domains in production.
- **HTTPS** — enforce via reverse proxy (Nginx / Traefik / ALB). Strict-Transport-Security header set in middleware when `ENVIRONMENT=production`.
- **CSP** — frontend sets `frame-ancestors 'none'` by default to prevent click-jacking. See `frontend/next.config.ts` headers block.
- **Cookies** — both auth cookies are HttpOnly and SameSite=Lax. Secure defaults on in production and production Compose explicitly enables it. The isolated HTTP demo override is not a production setting. Exact allowed browser origins and trusted ingress/TLS configuration remain operator responsibilities.

### Data

- **Secrets** — read from environment via `pydantic-settings`. Never committed. See `.env.example` + `ENV_VARS.md`.
- **Audit log** — admin-mutating actions (user updates, deletes, impersonations, role changes) recorded in `app_admin_audit_log` table with actor + IP + payload snapshot.
- **Private storage** — downloads enforce authorization; path and upload/parser controls are bounded. Reconciliation is preview-only. Database and private-media recovery must be paired; RPO/RTO remain unmeasured.
- **Diagnostics** — handler formatters and Celery hooks apply bounded sensitive-field/PII redaction with request correlation. This is not complete redaction of arbitrary secrets or private content. Operational metrics require the machine API key and remain process-local; do not expose the key to browsers.

Implementation details and limits: [security boundaries](docs/security.md),
[deployment](docs/deploy.md), [recovery](docs/recovery.md) and
[v0.13 release preparation](docs/release-v0.13.md).

### Hardening checklist for production

- [ ] Rotate `SECRET_KEY` and `API_KEY` from generated defaults.
- [ ] Set `DEBUG=false` and `ENVIRONMENT=production`.
- [ ] Restrict `CORS_ORIGINS` to your domain(s).
- [ ] Tune `RATE_LIMIT_REQUESTS` / `RATE_LIMIT_PERIOD` in `.env`.
- [ ] Enforce HTTPS at the proxy layer.
- [ ] Preserve the existing CI `pip-audit` gate and review complete image Trivy findings. The current workflow does not establish an executed frontend `bun audit` gate.
- [ ] Configure database backups + restore test schedule.

## Known limitations

- **No 2FA / MFA** out of the box.
- **No SAML / OIDC** beyond Google OAuth. Enterprise SSO needs custom IdP integration.
- **Bounded log redaction** does not establish comprehensive PII protection; avoid logging credentials, raw exceptions and private content.
- **Scoped image remediation:** historical Main #218 reported 54 HIGH / 0 CRITICAL; [Main #220](https://github.com/WmsL2/agentforge/actions/runs/47092921400/job/144207100847) reports 53 HIGH / 0 CRITICAL. libzstd1/CVE-2026-124851 is verified in that build-and-scan scope: security_base installed the fixed trixie version and the same job's final image scan no longer reports the target. Independent final-image dpkg/native-linkage inspection, custom production bases and frontend image scanning remain unverified.
- **Approved with limitations:** on 2026-12-03 the maintainer approved conditional, time-limited deferral of the enumerated remaining 53 records, owned by WmsL2. Re-review is required before formal publication, no later than 2026-12-09. Approval excludes new vulnerabilities, newly confirmed fixes, changed environments, unverified production exposure and automatic extension. The remaining records are not fixed, false positives or inapplicable by this approval.
- **Residual platform limits:** the maintainer accepted deferral of cross-process storage quotas, global queue limits and global Provider spending ceilings; existing local input/execution bounds remain. Production Compose, commercial smoke, complete paired restore and manual local demo stay NOT RUN; Windows standalone packaging stays PARTIAL.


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

## Vulnerability disposition policy

A release with a fixable HIGH/CRITICAL requires verified remediation or an explicit,
time-limited maintainer exception with owner and rationale. Unavailable fixes or
uncertain reachability require enumerated records, exposure, mitigations, owner,
re-review date and an explicit maintainer decision. Trivy is informational;
a successful job can contain vulnerabilities. Preserve its severity, exit-code,
ignore settings and the existing pip-audit/required CI checks. See the
[complete inventory and audit history](docs/v0.13/atomic8-integration-release.md)
and [current scoped maintainer dispositions](docs/release-v0.13.md#security-findings-and-disposition).
