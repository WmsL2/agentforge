# AgentForge v0.14 — Atomic 3 Slice 2

## 基线与源码核对

实施日期为 2026-12-11（Asia/Shanghai）。`main`、本地 `origin/main` 和上游为 `2b46d3ebbbbc804ac74579f529f8c0cb88da5dd5`，tree 为 `e0f8950e2085c18db30969e03f240eb6239fa28e`，`v0.13.0` 解析至 `17e54d6b31634d5fb2354c7c979ac24d1915a726`。暂存区为空，七个 Slice 1 文件在实施前后均未跟踪，SHA-256 与 Correction 01 报告一致。Atomic 1、2 已关闭，Slice 1 源码审查及 Correction 01 通过属于任务提供的基线证据。

- Atomic 2 的 `open_demo_session` 校验专用数据库身份、关系清单、迁移和固定 Workspace，持有事务级 advisory lock 和平台、演示表的 `SHARE ROW EXCLUSIVE` 锁。外层连接拥有提交或回滚，内部 session 采用 `rollback_only` 加入模式。
- `WorkflowRun` 持久化 actor、Workflow ID、Run revision 和 JSONB 定义快照。Workspace 归属从 Workflow 行核验。Run 固定 revision 用于校验，当前可编辑 Workflow revision 可以已推进。实际序列化器保存 `schema_version`、`entry_node_id`、有序 `nodes` 与 `edges`、`metadata`，节点种类为小写。
- Run 和 RunStep 的执行态均为 `running`。步骤以 UUID、Run ID 和节点 ID 关联，步骤表没有独立的 lease generation 字段。现有 `lock_and_validate_execution_lease` 先锁 Run 行，再以数据库 `clock_timestamp()` 核对 token、generation 和过期时间。后台执行器从持久化快照恢复，也未提供自动 heartbeat。
- 审批记录包含实际 ID、Run/revision、审批节点、`approved` 等小写决定、决定者和决定时间。现有通用审批负责工作流继续或取消。退款业务授权需要额外的持久化关联证据。角色策略授予当前合法成员 `WORKFLOW_RUN`，`APPROVAL_DECIDE` 则要求 ADMIN 或 OWNER。Seed 中服务侧操作员的停用登录设置保留。

## 授权契约

`RefundExecutionContext` 由可信服务侧调用方提供，包含固定 Workspace、actor、Run、Workflow、revision、快照摘要、明确的执行阶段、节点和步骤，以及数据库签发的 `WorkflowExecutionLease`。保护层要求 Run 和持久化 Agent 步骤处于运行状态，使用快照验证 Agent 和审批节点的类别，并调用独立的 `RefundStageVerifier` 验证受信执行阶段。未来集成必须把 stage verifier 绑定到真实运行位置与当前执行权。模型参数、metadata、Trace ID 和可编辑图字段均无法提供该证据。

`RefundAuthorizationProvider.load_binding` 接收调用方已验证的同一 session、执行上下文和确切的退款申请 UUID。真实实现须在该事务中读取当前持久化业务授权且遵循调用方的提交和回滚边界。返回的不可变 `RefundAuthorizationBinding` 包含申请 ID、实际审批 ID、批准决定、决定者与时间、完整业务载荷及其摘要。保护层独立读取实际审批行，校验 Run/revision、受信审批节点、状态、决定者及时间，并查询决定者当前的 `APPROVAL_DECIDE` 权限。批准时间必须位于审批创建时间与数据库当前时间之间。

`RefundEligibilityPolicy` 只参与首次退款，接收不可变业务载荷及订单状态和金额事实。默认阶段验证器、业务授权 provider 和首次资格策略均拒绝。正向实现只存在于测试替身，真实绑定由 Atomic 5 实现，完整业务政策与申请准备由 Atomic 4 实现。此 slice 没有工具注册、worker 集成、审批 API 或真实资金操作。

## 规范摘要

两个摘要都使用 SHA-256，结果为 64 位小写十六进制。对 `{"contract": "...", "value": ...}` 使用 Python JSON 排序键、保留数组顺序、紧凑分隔符 `,` 和 `:`、`ensure_ascii=False`、`allow_nan=False`，然后显式 UTF-8 编码。快照使用 `agentforge.demo.workflow-definition.v1` 与实际持久化 JSONB 对象，拒绝非 JSON 类型、非字符串对象键和非有限数值。未来准备代码应基于同一持久化快照形态计算摘要。

申请使用 `agentforge.demo.refund-payload.v1`。载荷字段为 `workspace_id`、`actor_user_id`、`run_id`、`workflow_id`、`workflow_revision`、`definition_digest`、`customer_id`、`order_id`、`payment_id`、`amount_minor`、`currency`、`policy_version`、`expires_at`。UUID 为规范小写字符串，期限以 UTC、六位微秒和 `Z` 表示，金额严格为正的 PostgreSQL BIGINT 整数且币种为 CNY。可变状态和摘要本身没有参与计算。现有 `prepare_refund` 在插入时分配 UUID，Atomic 4 可在此前计算摘要，Atomic 5 必须另行绑定确切申请 UUID。Atomic 2 合成历史及其原摘要保持原样。

## 事务、顺序与结果

保护层先核验运行者成员权限与 Run 租约，随后校验 Workflow、Run、快照、步骤和受信阶段。仓库依次锁申请、锁付款、按 Workspace 查订单。只有业务授权、真实审批及当前决定者权限通过后，才按 Workspace/付款查询并锁已有账本。无账本时，已锁付款行与既有 Atomic 2 表锁构成事务内的串行化边界，联合外键和两条唯一约束仍提供数据库约束。仓库仅 flush 和 refresh，不直接提交或回滚。

已有账本属于同一申请时，验证账本身份、金额币种和 `EXECUTED`/`REFUNDED` 一致性，返回原始 `ALREADY_COMMITTED` 结果。重放仍需当前授权和执行权，原申请过期不阻断合法重放。另一申请占有该付款时返回 `CONFLICT`。首次执行要求 `APPROVED` 申请、`CAPTURED` 付款、全额金额、数据库时钟下未过期及策略通过。插入 `COMMITTED` 账本、更新付款和申请，在同一事务中 flush，刷新并复核三行，最后重新校验租约。成功结果仅在事务 context 成功退出后返回。

事务退出后，仅 SQLSTATE `23505` 与 `uq_demo_ledger_payment` 或 `uq_demo_ledger_request` 的组合转换为安全 `CONFLICT`。本轮不在该次调用内重读或重试，后续调用需重新完成全部核验。其他基础设施和完整性异常返回固定安全错误。取消保持传播。既有宽表锁限制了并发，租约检查发生在事务结束前，真实数据库回滚、并发裁决、到达 commit 时的精确租约有效性和外部资金操作仍无验收证据。

## 验证

- 新增退款离线测试 **120 passed**。受控正向场景验证事务操作顺序、首次退款和过期后重放。负向场景覆盖默认拒绝、身份/审批/阶段/租约失败、金额与摘要篡改、冲突、错误脱敏、取消、回滚、flush 后漂移和 commit 故障。仓库测试编译 PostgreSQL SQL 核对范围、行锁和数据库时钟，并确认无仓库级提交或回滚。
- 完整演示业务隔离 suite **307 passed，0 失败、0 错误、0 跳过**，包含既有 187 项和 Slice 1 的真实 LangGraph 与 MCP 内存链路。使用现有 `backend/.venv`，禁用外部 pytest 插件和缓存，不加载平台根 conftest。
- Ruff lint、Ruff format check、Python AST、文件范围、Git 差异和 Slice 1 原始哈希复核通过。
- Default Runtime Refund Authorization: DENIED。Native Refund Tool / Real Approval Binding: NOT IMPLEMENTED。Real PostgreSQL Integration: NOT RUN。Atomic 3: IN PROGRESS。
