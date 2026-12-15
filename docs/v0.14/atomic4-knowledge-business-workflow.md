# Atomic 4 — Knowledge and business workflow

The reviewed base is main at `74233bc0da01eb89243328cb41e1bd34ac648921` with
tree `cddfcb9f2ae5cc9dfed2e3de4da4ee0bc4abd701`. Atomic 1–3 are closed.
Main CI #238 is prior evidence. This change adds an explicit isolated demo
composition. The default workflow worker and default tool registry retain
their existing composition.

## Workflow execution

| Node | Direct predecessors | Output |
| --- | --- | --- |
| Start | — | Bounded order reference and policy query |
| Intent | Start | Actual order and payment results through scoped read-only MCP |
| Knowledge | Start | Policy text and document/chunk evidence from the existing retrieval service |
| Decision | Start, Intent, Knowledge | Server-prepared request reference or a structured policy denial |
| Approval | Decision | Existing generic workflow interrupt and continuation decision |
| Refund | Start, Decision, Approval | Actual default-denied native result for a prepared request, or the Decision denial |
| Final | Start, Decision, Refund, Knowledge | Safe explanation and trusted refund outcome with policy-version and source references |
| End | Final | Final customer support result |

The demo dispatcher supplies the expected workflow, revision, knowledge base
and synthetic actor separately from model input. The composition compares the
persisted graph digest and Run binding in a verified demo transaction before
claiming. It verifies the binding and the database-issued lease again after
claim. The existing `BackgroundRunExecutor.execute_claimed()` owns execution
and fenced checkpoint persistence. The workflow does not hold a demo
transaction across MCP, model, retrieval or observation calls.

Only Intent can use both read-only tools. Decision and Final have no business
tools. Refund can call only `simulate_refund` with the prepared reference and
its returned status is captured independently of model prose. Atomic 4 passes
no business refund authorization context, so the existing Guard denies.
A policy-denied Decision has no reference to pass to the native tool.
Generic approval uses the original actor for continued workflow execution
and does not bind the approver's decision to a refund. Final exposes a
server-selected explanation of the actual result. Raw model prose is not a
stored business output or step payload.

## Preparation and evidence

[refund-policy-v1](fixtures/refund-policy-v1.md) permits a single captured CNY
payment in positive integer minor units against a paid or fulfilled order,
up to the order total. Policy version and document/chunk IDs are retained as
evidence. Candidate payment and order references do not override the
persisted customer/payment binding, amount, currency, or status. The database
clock sets a 15-minute expiry. Payment age is unrestricted by this policy.
The service records `PREPARED` with the Run's persisted graph digest and the
canonical `RefundPayload` digest. It returns a reference after the verified
session commits.

The same Run may reuse exactly one intact, unexpired `PREPARED` request with
the same payload binding. The expiry stays fixed. Multiple requests, a
mismatched digest or binding, an expired request or a changed request state
prevent replacement. The lease is checked in the preparation transaction,
including after the repository flush and before the session commits.
Same-Run serialization relies on the verified demo transaction and the Run
lock. Acceptance Correction 01 adds PostgreSQL proofs within the existing
opt-in test. Both proofs are **NOT RUN** pending dedicated hosted CI.

Atomic 3's scoped tool observer associates failures with the trusted
Run/Step and keeps their safe tool codes. The isolated Workflow Engine keeps
the standard `node_execution_failed` error and a fixed message. A
demo-local RunStep observer saves neither unredacted workflow inputs nor
model responses. The application still persists whitelisted Run/Checkpoint
outputs needed for the demo to continue.

## Verification

Local tests use the existing backend virtual environment and in-memory MCP.
The OpenAI-compatible client sends requests through a mock transport to the
same fixture logic as the opt-in HTTP test. No real service is required.
The original demo selection passed 343 tests, the new selection passed 27,
and the related workflow, knowledge, agent runtime, composition and prior
Provider selection passed 886. These counts describe local offline runs.
The dedicated job keeps the original 343 demo tests and both existing
PostgreSQL integration tests. It runs 27 Atomic 4 offline cases separately,
then the single opt-in real Atomic 4 test on that job's already-used demo
database. The integration test checks the actual end state of Atomic 3
before creating its policy data. It does not reseed that database.

| Scenario | Local evidence | Real acceptance |
| --- | --- | --- |
| D01 | Memory path pauses with a prepared reference, resumes from an approved fixture checkpoint, and observes the native tool's default denial. Preparation unit tests check immutable payload, retry and fencing. | NOT RUN |
| D06 | Memory path pauses with a policy refusal, continues from a fixture checkpoint and emits the refusal without invoking the native tool. | NOT RUN |
| D11 | In-memory SDK calls return safe business and infrastructure errors; workflow and step observation retain fixed failure text and the tool trace retains its safe code. | NOT RUN |

The hosted test is collected at
`tests/integration/demo_business/test_refund_workflow_postgres.py::test_dedicated_refund_workflow_postgres`.
It requires the existing disposable CI provisioner and the completed prior
integration tests, plus `AGENTFORGE_RUN_V014_REFUND_WORKFLOW=1`. The test
exercises real pgvector retrieval, an opt-in local HTTP fixture and actual
MCP stdio. It checks new ledger counts and target payment state against the
observed prior state. It uses a nonexistent synthetic order for the D11
error path. No real transport timeout is claimed. Do not enable this test
against a reused or production database.

### Acceptance Correction 01

The existing DEMO-003 case starts two actual preparation calls together
using the same persisted Decision step, database-issued lease and payment.
Each enters its own real `open_demo_session()` transaction. PostgreSQL
transaction IDs distinguish the calls and the existing locks serialize them.
Both must return the same `PREPARED` reference. Their observations must
agree on the reference, payload digest and expiry. A separate committed
read verifies one row, the full `RefundPayload`, the original expiry,
the captured payment and the unchanged ledger.

The test intercepts Decision node completion once, after both preparation
transactions have committed and before the real checkpoint writer runs.
The persisted Run must still be running, with Decision pending in the
latest checkpoint and no approval row. In the verified demo database the
test expires only that Run's original lease. It then removes the fault and
calls `execute_demo_job()` again on the same Run. The existing claim path
must issue a newer generation, replay Decision and reach the normal approval
pause with the same request, payload digest and expiry. The Provider counters
must show one extra Decision with no replay of the earlier work. Generic
approval must still lead to the real native tool's default denial, with
the payment and ledger unchanged.

Both proofs use the existing single integration case. The CI contract
remains 343 original business tests, two Atomic 2/3 PostgreSQL cases,
27 Atomic 4 offline cases and one Atomic 4 PostgreSQL case (373 total).

Fixed embeddings demonstrate a repeatable retrieval path. Commercial model
quality, real refund authorization, browser acceptance and production
deployment remain outside this phase. Security review follows the separate
risk decision and its existing 2026-12-15 deadline.

## Hosted CI Acceptance — 2026-12-15

### Reviewed candidate

- HEAD `ca3254a1cc9623ca67a26f68f893dd651adb69ae`
- Tree `b871ea3623d1a2f12ae5d675c62c6a061b76aac2`
- CI #242 passed all 19 jobs. The earlier local results and **NOT RUN**
  entries above record their original validation scope. [CI #242](https://github.com/WmsL2/agentforge/actions/runs/49458784354)

### CI Failure Corrections

These three hosted CI corrections follow the earlier **Acceptance Correction 01**,
which added the concurrent preparation and checkpoint recovery proofs.

| Correction | Commit | Change |
| --- | --- | --- |
| CI Failure Correction 01 | `c1ea0f0464653d7aedf81b0caf7eb04022e7b54f` | Added PostgreSQL failure diagnostics for node state, safe exception chains, Provider activity, preparation transaction counts, and fault-injection status. |
| CI Failure Correction 02 | `b82fdad3de6ad0ee344398178d1cc17078dff8f0` | Gave each model from the PostgreSQL integration test factory its own `httpx.AsyncClient`, resolving Decision's reuse of an already closed client. |
| CI Failure Correction 03 | `ca3254a1cc9623ca67a26f68f893dd651adb69ae` | Retained cleared knowledge scope state within the authentication session, preventing delayed permission results, cache recreation, or remounts from reopening it. Added eight regression tests. |

### Hosted CI history

| CI | Passed jobs | PostgreSQL | Frontend |
| --- | ---: | --- | --- |
| [#239](https://github.com/WmsL2/agentforge/actions/runs/49253920515) | 17/19 | FAIL | FAIL |
| [#240](https://github.com/WmsL2/agentforge/actions/runs/49278279077) | 18/19 | FAIL | PASS |
| [#241](https://github.com/WmsL2/agentforge/actions/runs/49450803954) | 18/19 | PASS | FAIL |
| [#242](https://github.com/WmsL2/agentforge/actions/runs/49458784354) | 19/19 | PASS | PASS |

### Real PostgreSQL acceptance

| Test group | Tests passed |
| --- | ---: |
| Business Unit | 343 |
| Atomic 2 PostgreSQL | 1 |
| Atomic 3 PostgreSQL | 1 |
| Atomic 4 Unit | 27 |
| Atomic 4 PostgreSQL | 1 |
| **Total** | **373** |

The dedicated job recorded **0 failures, 0 errors, and 0 skipped**.
[CI #242 dedicated PostgreSQL job](https://github.com/WmsL2/agentforge/actions/runs/49458784354/job/152250380365)

The real Atomic 4 test exercised MCP order and payment queries, pgvector
policy retrieval, deterministic policy evaluation, and immutable refund
request preparation. Two independent PostgreSQL transactions concurrently
reused the same request. A fault after preparation committed and before the
Decision checkpoint was written exercised recovery under a newly issued lease.
The request ID, payload digest, and expiry remained unchanged. Generic human
approval resumed the workflow, and the native refund tool returned `DENIED`
without business refund authorization. Payment state and the refund ledger
remained intact. The D11 workflow path verified safe error propagation from a
failed MCP call for a nonexistent synthetic order.

### Frontend acceptance

All **43/43 test files** and **1062/1062 tests** passed. The Knowledge
Playground file passed **131/131**, including the preserved original failing
test and eight new regression tests. Frontend lint and type checking passed.
[CI #242 frontend job](https://github.com/WmsL2/agentforge/actions/runs/49458784354/job/152250380164)

### Acceptance boundary

Real refund approval authorization binding, the complete D01–D16 business
flow, real funds operations, commercial model quality validation, Atomic 6
business-specific browser acceptance, production deployment, and the formal
v0.14 release remain outside this acceptance.

Atomic 5 will implement the durable binding between the real approval
record, the immutable refund request, and the workflow execution identity.
It will verify the corresponding business authorization and idempotency.

### Governance status

| Gate | Status |
| --- | --- |
| Atomic 4 Functional Final Source Review | PASS |
| Hosted CI #242 | PASS |
| Maintainer Risk Decision | APPROVED under the [2026-12-15 risk decision](security-risk-decision-2026-12-15.md) |
| Documentation Review | PENDING |
| Merge Authorization | PENDING |
| Main CI for the Atomic 4 candidate | NOT RUN |
| Atomic 4 Closure | PENDING |

CI #242 applies to `ca3254a1cc9623ca67a26f68f893dd651adb69ae` only. Any
subsequent documentation commit will have a separate validation record.
