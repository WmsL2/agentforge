# Atomic 5 Slice 2 — Approval binding service

## Baseline and source verification

Implementation started on clean `main` at `6e28bd7c367d3a31ecca27710dcb8102c9046754` with tree
`b47686c138527cd91cfb58a1a37e2346c24b7c27`. Both the local tracking ref and the read-only
remote query matched. Slice 1 historical acceptance is recorded in PR #56, main CI #246
(19/19), and business PostgreSQL acceptance (430/430). The Slice 1 merge commit preceded
formal merge authorization. This record does not confer retroactive authorization.

The source review covered the generic approval service, route, ORM, repository and
serializer, execution and fencing, checkpoint and claim repositories, workspace authorization,
Celery wiring, Demo environment and business repositories, workflow composition, previous
acceptance tests, CI and the v0.14 design and risk documents. The approval serializer lives
under `execution/approval/serialization/serializer.py`.

Ordinary fenced persistence uses a short ordinary session. Demo storage requires its verified
connection and root transaction. The durable run persistence already supports `commit=False`.
Approval decisions and Run cancellation accept explicit timestamps. The approval repository
flushes without committing. Slice 1 requires the refund request to remain PENDING_APPROVAL
when recording the decision. The default worker opens its own platform database and is
independent of the Demo composition. Atomic 4 still expects PREPARED and DENIED.

## Scope

| Change | File | Purpose |
| --- | --- | --- |
| Add | `backend/app/demo_business/approval_binding.py` | Verified interruption hook and exact persisted business checks |
| Add | `backend/app/demo_business/refund_approval_service.py` | Review, approve and reject in verified transactions |
| Modify | `backend/app/demo_business/workflow_composition.py` | Explicit business mode and bound Demo queue |
| Modify | `backend/app/services/workflow/application/background/durability.py` | Transaction factory and post-create approval hook |
| Modify | `backend/app/services/workflow/application/background/executor.py` | Forward optional extension |
| Modify | `backend/app/services/workflow/application/approval/service.py` | Neutral prepare and stage operations with legacy wrappers |
| Add | `backend/tests/demo_business/test_approval_binding.py` | Snapshot, interruption, expiry and failure checks |
| Add | `backend/tests/demo_business/test_refund_approval_service.py` | Service and dispatcher boundaries |
| Modify | `backend/tests/workflow/application/background/test_durability.py` | Hook, lease and exit invariants |
| Modify | `backend/tests/workflow/application/background/test_executor.py` | Extension propagation and lease retention |
| Modify | `backend/tests/workflow/application/approval/test_service.py` | Staging and transaction identity regression |
| Modify | `backend/tests/integration/demo_business/test_refund_workflow_postgres.py` | Separate real database acceptance in the existing file |
| Modify | `.github/workflows/ci.yml` | Suite counts and exact integration identities |
| Add | `docs/v0.14/atomic5-slice2-approval-binding-service.md` | Implementation and verification evidence |

## Transaction ownership and locking

The opt-in `ApprovalInterruptionExtension` combines one transaction factory and one hook.
Only approval interruptions use it. Fenced persistence validates the lease, previous
checkpoint sequence, revision and run, writes the paused Run, checkpoint and actual
approval, invokes the hook on the same AsyncSession, flushes, and validates the lease
again. The sequence and persisted status advance after successful context exit. Hook failures
leave the previous committed Decision checkpoint and claim available for lease recovery.
Other persistence calls use the original short transaction.

The Demo hook uses `open_demo_session` and validates the persisted graph, actor permissions,
approval node, exact previous and current completed node set, outputs, and adjacent checkpoint
sequence. It validates the deterministic Decision output, the only request for the Run,
its independent typed payload and digest, and persisted order and payment. A good request is
bound before changing PREPARED to PENDING_APPROVAL. A verified expired PREPARED request becomes
EXPIRED and retains the generic approval. DENIED with no request retains generic approval.
Integrity failures roll back the new pause, checkpoint, approval, and binding together.

The generic service's `prepare_decision` authorizes and locks the Run, locks and refreshes
the approval, and validates the persisted interruption. Its decision context is scoped to the
issuing service, session, active transaction and actor. Staging rechecks permission and the
actual approval. `stage_approval` writes the decision and resolved checkpoint with
`commit=False`, then compares exact persisted run and revision, sequence, completed nodes,
outputs, pending node and interrupt. `stage_rejection` persists the real rejection and
cancels the Run at its decision time. Generic synchronous approval stages, claims, commits,
records, and executes. Generic asynchronous approval stages, commits, records and dispatches.
Generic rejection stages, commits and records.

The Demo service authorizes the deciding actor and revalidates the original Run actor. The
write path holds the advisory and existing table locks before Run, refund request, binding
and approval row locks. `get_pending_review` returns the immutable validated snapshot.
`approve_refund` checks business intent and current eligibility, reads database time, stages
generic approval, records approval against the original pending snapshot, updates the request,
and verifies committed candidates in the caller's transaction. `reject_refund` follows the
same identity checks, records the actual rejection even after expiry, and preserves the
original interruption checkpoint. The verified context owns commit and rollback. Generic
approval can deliberately leave a pending business binding. A completed generic decision
cannot be upgraded to a business decision.

## Dispatcher Boundary Amendment 01

`DemoWorkflowDispatcher` is final and snapshots the entire environment in a read-only
mapping. It validates the canonical installation identity via `verify_configuration` and
derives its fixed Run binding from the serialized Demo graph. The service checks the exact
concrete type and validates the target at construction and before each decision transaction.
The check has no database effects. Dispatch signals successful in-process enqueue only.
Explicit consumption invokes the fixed Demo entry with `business_approval=True`; empty queues
perform no work. Normal approval records an observer event and enqueues only after the
outer context succeeds. Rejection records its event without enqueueing. Observer failure
is fail-open. A dispatch error reports WORKFLOW_DISPATCH_FAILED and preserves durable
evidence. A known rollback or unconfirmed commit produces no enqueue. A disconnected client
must inspect the persisted record before treating a decision as absent.

Approved paused Runs with the resolved checkpoint remain eligible for the existing claim
mechanism after lease release or expiry. The explicitly bound queue can resume the same Run.
The queue is non-durable, has no automatic retry, and is specific to the isolated Demo runtime.

## Verification

| Scenarios | Coverage | Evidence |
| --- | --- | --- |
| B01–B04 | Prepared binding, exact snapshot, write failure, denial without a request | Offline hook tests; real interruption rollback probe pending |
| B05–B09 | Member denial, approval, rejection, duplicate and competing decisions | Offline transaction boundary tests; real authorization, lock and state checks pending |
| B10–B14 | Foreign approval, incorrect request or digest, expiry, current membership | Offline identity and expiry tests; real cross-Run and revocation probes pending |
| B15–B18 | Authorization/checkpoint failures, transaction exit, post-commit dispatch error | Offline failure paths; independent PostgreSQL state probes pending |
| B19–B20 | Generic approval bypass; same Run recovery with default-deny Guard | Existing offline default-deny cover and new PostgreSQL scenarios pending |
| D01–D07 | Exact concrete type and target, environment snapshot, installation identity | Offline dispatcher tests |
| D08–D11 | Commit visibility and failure/rejection queue behavior | Offline boundaries; real independent visibility and durable rollback probes pending |
| D12–D14 | Fixed consumption, empty queue, real default-deny recovery | Offline entry and empty queue tests; PostgreSQL recovery pending |

Local evidence uses the existing locked environment. 37 new business cases collected and
passed. The full business unit suite passed 464 cases (427 existing and 37 new).
The three changed generic workflow test files passed 74 cases (58 existing and 16 new).
The workflow application suite passed 165. Four PostgreSQL integration identities
collected. All four skipped with the documented opt-in disabled.

Real PostgreSQL remains **NOT RUN**. The Docker Linux daemon was unreachable and no verified
disposable database was available. Independent commit visibility, actual database rollback,
cross-transaction decisions, lease recovery, and persisted business state await real
execution. The CI contract is 430 existing cases plus 37 new unit cases and one new
integration case, for 468. The pre-existing integration identity and all exact-count,
no-skip, credential and security gates are retained.

## Remaining boundaries

Refund Guard still denies actual refunds. Slice 2 adds no refund authorization provider,
stage verifier, execution permission, public business approval API, automatic expiry scan,
production queue, or default worker registration. The prototype does not provide
production exactly-once delivery or protection against arbitrary database administrator
changes.

Risk owner WmsL2. Risk review deadline 2026-12-22. Report review, final source review and
hosted CI are pending.

## 独立实施审查修订

- P1-01：Demo 审批取得已验证事务后，以 `FOR UPDATE NOWAIT` 获取 Run 行锁。若通用审批已持有行锁，PostgreSQL 返回 `55P03`，Demo 服务报告既有的 `APPROVAL_CONFLICT`，根事务随即回滚并释放表锁。集成测试在通用审批取得行锁且尚未写入时发起业务审批，随后确认通用审批可以提交，业务绑定仍为待审批。
- P1-02：离线测试将拒绝时间设在明确的过期时刻之后。一次性数据库用例使用数据库时间为合成申请和绑定设置一致的已过期载荷，依次验证批准拒绝、业务拒绝成功、原检查点保留及无派发。
- P1-03：有效租约可能使首次显式消费返回 `NOT_CLAIMED`，该次消费已移除队列项。运维方核对已提交的决定后，可在租约释放或到期时显式重新入队同一 Run。集成测试保留旧租约并验证该路径，核验恢复获得新租约代次、退款节点拒绝且账本集合保持一致。
- P2-01：更新业务专项 CI 的步骤名称，使其覆盖到 Atomic 5 Slice 2。单元分组、集成测试身份和 468 项合同保持原值。
- P1-04：Demo 后台普通检查点仍使用原执行会话和短事务。事务在校验租约、锁定 Run 行之前，按已验证 Demo 事务的顺序先获取 `approval_requests`、再获取 `workflow_checkpoints` 的 `ROW EXCLUSIVE` 表锁。旧版通用审批中断也可能写入 `approval_requests`，因此两张表都按顺序提前取得。业务审批中断继续使用已有的已验证根事务，纯失败状态写入继续走原短事务。默认执行器不配置此事务工厂。两条真实 PostgreSQL 连接的用例在后台 Run 写入后检查 `pg_locks`，确认不同 Run 的业务审批正在等待，再验证后台检查点和业务审批均提交、后台租约释放、审批恢复继续默认拒绝退款。

上述 PostgreSQL 场景等待一次性数据库实测和 GitHub 托管 CI。
