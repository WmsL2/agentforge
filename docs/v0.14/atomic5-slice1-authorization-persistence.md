# Atomic 5 Slice 1 — Demo refund authorization persistence

Baseline main and origin/main at `8070dadb23f3c6ddacbb1e5c372091f3f5db2c86`
with tree `0b096f40bf49fbbbda2904e220cc8ed5622890ff`. Atomic 1–4 and Main CI
#244 are historical acceptance evidence. Slice 1 implements storage only.

## Source review

- Reviewed the demo model, domain, environment, seed, business and refund
  repositories, authorization contract, preparation service, Refund Guard,
  and workflow composition in `backend/app/demo_business`. Demo metadata
  is isolated. The verified session owns the outer transaction. The existing
  payload is frozen and the existing binding and provider contracts remain
  available. The guard still defaults to denial.
- Reviewed the platform approval ORM, service, domain, and repository in
  `backend/app/db/models/workflow/approval`, `backend/app/services/workflow/application/approval`,
  `backend/app/services/workflow/execution/approval`, and
  `backend/app/repositories/workflow/approval`. The approval table has a
  primary key and a unique Run/node pair. Its constraints do not support
  an approval ID/Run/revision composite foreign key.
- Reviewed `test_models.py`, `test_environment.py`, `test_seed.py`, and
  `test_refund_repository.py` in `backend/tests/demo_business`, all three
  dedicated PostgreSQL tests in `backend/tests/integration/demo_business`,
  the existing provisioner, and the dedicated job in `.github/workflows/ci.yml`.
  Atomic 3 reads the model and seed inventories dynamically and depends on
  Atomic 2's committed repository fixture. Atomic 4 verifies Atomic 3's
  committed rows. The new storage probes run before Atomic 2 commits its
  existing handoff fixture.

## Model and immutability

`agentforge_demo.demo_refund_authorizations` is on `DemoBase`. The row key
is the refund request ID. The snapshot uses the existing canonical
`RefundPayload`; its SHA-256 is an integrity digest. The snapshot does not
provide protection against an administrator who can rewrite all evidence.

| Column | PostgreSQL type | Nullable |
| --- | --- | --- |
| refund_request_id | UUID | No |
| approval_id | UUID | No |
| decision | VARCHAR(16) | No |
| decided_by | UUID | Yes |
| decided_at | TIMESTAMPTZ | Yes |
| bound_at | TIMESTAMPTZ | No |
| workspace_id | UUID | No |
| actor_user_id | UUID | No |
| run_id | UUID | No |
| workflow_id | UUID | No |
| workflow_revision | INTEGER | No |
| definition_digest | VARCHAR(64) | No |
| customer_id | UUID | No |
| order_id | UUID | No |
| payment_id | UUID | No |
| amount_minor | BIGINT | No |
| currency | VARCHAR(3) | No |
| policy_version | VARCHAR(64) | No |
| expires_at | TIMESTAMPTZ | No |
| payload_digest | VARCHAR(64) | No |

`uq_demo_authorization_approval` enforces one binding per approval.
`fk_demo_authorization_request` references the existing unique request tuple
in Workspace, payment, request, Run, amount, and currency order.
`fk_demo_authorization_approval` and `fk_demo_authorization_decider` point
to the platform approval and user primary keys. They have no delete action
that silently erases evidence.

| Check constraint suffix under `ck_demo_authorization_` | Enforced condition |
| --- | --- |
| decision | Pending, approved, or rejected |
| decision_fields | Both decision fields are null when pending and both are non-null when resolved |
| money | Positive integer minor-unit amount in CNY |
| revision | Positive workflow revision |
| payload_digest | Exactly 64 lowercase hexadecimal characters |
| definition_digest | Exactly 64 lowercase hexadecimal characters |
| decision_time | Resolved decision at or after binding |
| approval_expiry | Approval strictly before expiry |

## Storage operations

All four methods require the original verified session and fixed Workspace
and validate identifiers before SQL. Matching writes use request, binding,
then approval lock order. Fresh reads use `populate_existing`; verified
demo transactions also hold the existing advisory and table locks.
Approval Run, revision, and node `approval` are compared with the request.
A scoped join verifies the persisted Run, Workflow, actor and revision.
The hashed Run snapshot must contain that approval node.
The existing refund contract imports platform workflow services. The new
module defers that dependency until after isolation and Workspace checks;
the cold-import regression test verifies that importing storage alone
does not load the platform session module or create an engine.

| Method | Contract |
| --- | --- |
| `create_pending_binding` | Locks the request, checks either binding key for duplicates, and locks the actual pending approval. Verifies the prepared payload and database-clock expiry. Inserts an independent pending snapshot and flushes. The request remains PREPARED. |
| `lock_binding` | Selects by Workspace, request ID and approval ID under `FOR UPDATE`. Absence returns `None`. |
| `record_decision` | Flushes the caller's in-transaction changes before refreshing, then compares the pending binding, PENDING_APPROVAL request, actual approval and expected digest. Checks decision identity and time. Approval must be timely both historically and at recording, while rejection keeps its evidence after expiry. Only decision, decided_by and decided_at change. |
| `load_approved_binding` | Reads by Workspace, Run and request. Missing or non-approved bindings return `None`. Compares the independent snapshot with the live request and actual approved decision. APPROVED and EXECUTED requests can supply valid historical evidence after expiry. First execution authorization remains a separate guard responsibility. |

Business rejection messages use fixed codes for invalid input, missing rows,
invalid state, identity or payload mismatch, duplicates, and expiry.
Invalid isolation raises `DemoIsolationError`. The repository propagates
database and cancellation exceptions to the transaction owner. It never
commits, rolls back, creates a session or dispatches a workflow. Pending
may transition to approved or rejected once through the repository. No
payload replacement, upsert or deletion interface is exposed.

## Schema v2 and fixtures

The schema marker is `agentforge-v014-demo:v2`. Alembic remains at
`0046_add_workflow_run_actor_identity`. The existing identity, ownership,
relation inventory and transaction checks still apply. Bootstrap accepts a
fresh migrated dedicated database, and repeat initialization requires exact
v2 schema and seed contents. A v1 or partial v2 is rejected. There is no
in-place upgrade. Existing seed rows and their digests are preserved.
Both authorization and generic approval start with zero rows.

## Validation

The unit matrix uses the following evidence in
`test_refund_authorization_repository.py`.

| IDs | Coverage |
| --- | --- |
| A01, A02 | All four public methods reject invalid scope, isolation or identifiers before SQL |
| A03 | Full independent snapshot and row locks |
| A04–A09 | Missing request/approval, cross-Run, revision, node, digest and duplicate binding |
| A10–A14 | Real decision fields supplied by the storage fixture, pending or terminal state rejection, actor and timestamp checking |
| A15, A16 | Independent snapshot and jointly modified request/digest detection |
| A17, A18 | No approved evidence for missing/pending/rejected rows, historical evidence for EXECUTED |
| A19 | Expired binding or first approval rejects; late rejection is retained |
| A20 | No repository commit/rollback, database exception propagation |

- **LOCAL PASS** — 57 new cases collected and passed. All 427 business unit
  cases passed. The legacy unit contract retains 343 original cases and
  27 Atomic 4 cases, both of which passed independently.
- **NOT RUN** — real PostgreSQL. The Docker Linux daemon was unavailable.
  All three dedicated cases collected and skipped with opt-in disabled.
  The integration test includes catalog checks, savepoint constraint probes
  with SQLSTATE and constraint-name checks, independent committed visibility
  and outer rollback, and exact probe cleanup. These behaviors remain
  **PENDING HOSTED CI**. PostgreSQL dialect compilation is a static check.
- The dedicated CI contract is `343 + 1 + 1 + 27 + 1 + 57 = 430`. The
  original three integration identities, JUnit gates and security gates
  remain in place.
- **NOT IMPLEMENTED** — business approval entry point, approval/checkpoint
  transaction integration, runtime provider or stage verifier, authorized
  tool execution, and the complete D01–D16 workflow. Generic approval alone
  still leaves the refund tool on the default-deny path.

The risk review deadline remains 2026-12-22. Slice 1 awaits report review,
final source review and hosted CI.
