# Customer Support & Refund Workflow

## Status and Business Scope

未来设计契约；本轮仅文档，全部业务能力及 D01–D16 为 PLANNED / NOT RUN。
基线与源码编号见 [capability audit](atomic1-capability-audit.md)。
仅显式启用的合成电子商务演示环境；不接真实 CRM、银行、支付或账户系统。
默认验收不依赖商业 Provider，不新增生产迁移。优先使用隔离测试 PostgreSQL。

## Business Entities — Planned, Not Existing ORM Tables

所有金额使用整数最小货币单位，币种受允许列表及政策校验；禁止浮点及模型决定金额。
每个对象绑定可信 demo workspace 和合成 customer，不接受模型选择隔离空间。

| 实体 | 最小字段 | 状态及约束 |
| --- | --- | --- |
| Order | id、workspace_id、customer_id、order_lines、total_minor、currency、created_at | PAID/FULFILLED/CANCELLED；订单金额不可由工具覆盖 |
| Payment | id、workspace_id、order_id、customer_id、captured_minor、currency、captured_at | CAPTURED/REFUNDED；一笔演示支付最多一次全额退款，不设计部分退款 |
| Refund Request | id、workspace_id、actor_user_id、customer_id、run_id、workflow_id、workflow_revision、definition_digest、order_id、payment_id、amount_minor、currency、policy_version、payload_digest、expires_at | PREPARED/PENDING_APPROVAL/APPROVED/REJECTED/EXPIRED/EXECUTED；审批前业务载荷不可变，状态由服务转换 |
| Refund Ledger | id、workspace_id、payment_id、refund_request_id、run_id、amount_minor、currency、committed_at | COMMITTED；unique(workspace_id,payment_id)，另 unique(refund_request_id)，仅合成账本无外部支付 |

Workflow Approval 是允许工作流继续执行的审批决定。Refund Authorization 是针对确切不可变
退款申请的业务授权，由服务端验证并持久化绑定。现有通用 APPROVAL 节点本身只产生工作流决定。
业务服务先验证订单、支付和退款资格，再创建不可变申请。业务授权绑定须记录真实 approval_id
及批准决定、申请载荷摘要、Run/revision、退款订单／支付、金额币种和政策版本。
缺少有效申请或绑定失配时，界面只展示工作流审批。Atomic 3 定义业务授权接口，
Atomic 5 落实真实审批绑定及相关状态转换。现有审批表字段须在实施前核实。
Repository 使用 flush；提交由应用服务控制。不得在领域模型中直接引入数据库或 Celery。

## Fixed DAG and Direct Data Dependencies

只使用既有 START、VALUE、AGENT、KNOWLEDGE、APPROVAL、END；本图无需 VALUE。

```text
START -> Intent Agent -----> Decision Agent -> Human Approval -> Refund Agent -> Final Agent -> END
  \----> Knowledge Retrieval ----^
```

必要的额外直接边（均为无条件前驱依赖，不是条件路由）：

| 节点 | 必要直接输入与边 | 未来输出 |
| --- | --- | --- |
| Intent Agent | START：合成订单引用及客服问题 | 分类和只读查询结果；不是授权 |
| Knowledge Retrieval | START 为前驱；query_source=workflow_input，引用输入中独立 policy_query；也可配置 literal | 政策片段及来源 |
| Decision Agent | Intent、Knowledge、START 均直接连接 | 建议；应用保护层确定申请是否可创建，输出申请引用或不合规原因 |
| Human Approval | Decision；START 可直连保留明确引用 | 既有工作流批准／取消语义；业务服务仅对有效申请及真实批准决定建立退款授权绑定 |
| Refund Agent | Approval、Decision、START 均直连 | 调用受保护工具，返回账本引用或结构化业务拒绝 |
| Final Agent | Refund、Decision、START 均直连；需要知识来源时增加 Knowledge 直接边 | 根据实际账本结果或结构化业务拒绝答复 |
| END | Final | 客服结果 |

Agent 请求只接收直接 upstream_outputs。不可依赖全局历史输出自动注入。
分叉表示拓扑依赖，不宣称 Intent 与 Knowledge 并发执行。
首次退款须具备业务退款授权。工作流审批拒绝时 Run 立即进入 CANCELLED，下游 Refund/Final 不运行。
不符合政策或缺少有效退款申请的 Run 仍可按现有引擎语义到达通用审批。通用审批通过只允许流程继续，
不会产生退款授权。UI 只展示工作流审批，Refund Authorization Guard 拒绝退款副作用，
Final Agent 可根据结构化业务拒绝说明原因。固定 DAG 沿用现有节点及无条件前驱依赖，
不引入 CONDITION 或 TOOL Node，也不引入通用条件路由。

## Business Tool Contracts

新实现全部 PLANNED；只在显式演示 composition 中注册。沿用 ToolDefinition 输入 schema、
ToolRegistry、ToolExecutionService 的参数校验、观察和错误传播，不能把观察当授权。

| 工具／实现 | 输入（模型可提交部分） | 输出 | 错误语义 |
| --- | --- | --- | --- |
| get_order / MCP stdio | order_id；禁止额外 workspace/actor 字段 | order_id、合成状态、total_minor、currency、受限行项 | NOT_FOUND_OR_FORBIDDEN、INVALID_INPUT、UPSTREAM_UNAVAILABLE |
| get_payment_records / MCP stdio | order_id | payments 数组：payment_id、captured_minor、currency、status | 同上；不暴露其他租户记录 |
| simulate_refund / protected Native | refund_request_id；不得传入金额、身份、批准结果 | COMMITTED 或 ALREADY_COMMITTED、ledger_id、服务端金额币种 | AUTHORIZATION_REQUIRED、BINDING_MISMATCH、POLICY_REJECTED、EXECUTOR_INVALID、REQUEST_EXPIRED、CONFLICT |

工具 schema 不允许额外字段，错误不泄漏跨租户对象是否存在。MCP 调用限时及输出限额，
失败保留 Tool/Step/Trace 关联而不记录敏感载荷；失败不产生退款。
只读 MCP server 也需受信会话隔离：服务端绑定 demo workspace/actor，验证当前成员及订单
所属关系；不能相信模型参数中的 workspace_id。stdio 子进程协议身份传递和撤销更新
是未来 Atomic 3 的 Source Review 内容，未在本轮实现。

普通 Agent 会绑定基础注册中心全量工具，知识组合也会复制基础工具；Intent 等节点可能
提前调用退款工具。提示词、工具隐藏、图顺序均不能成为安全边界。
simulate_refund 不作为无保护通用 MCP 工具暴露，任何入口都必须经过 Native 业务保护层。

## Refund Authorization Guard — Minimal Business Boundary

不扩展为通用 Tool Policy 框架。确定性业务服务在审批前校验订单、支付、资格、金额、
币种及政策版本，持久化不可变申请与载荷摘要。模型仅提供候选引用及建议。

审批 UI 从服务端读取并展示确切申请的订单／支付、金额币种、申请者、政策版本、Run/revision
及有效期。无有效退款申请时只展示 Workflow Approval，可展示业务拒绝原因。
服务端批准操作校验当前 OWNER/ADMIN 的 APPROVAL_DECIDE。通用 APPROVAL 的批准仅允许工作流继续。
Refund Authorization 还要求服务端将实际 approval_id 及持久化 APPROVED 决定与不可变申请的
payload_digest、Run/revision、订单／支付、金额币种和政策版本绑定。模型构造的批准输出无效。

保护层按以下顺序区分首次业务执行（First Execution）与幂等重放（Idempotent Replay）：

1. 验证服务端可信上下文，包括已认证 actor、当前成员资格、demo workspace、对应 Run、workflow revision、
   定义快照摘要、允许退款的节点／阶段，以及当前有效的后台 job/claim/lease/fencing 执行权。
2. 核验不可变退款申请、实际 approval_id 对应的原持久化批准决定及申请载荷绑定，交叉核对申请与
   同一 Run/revision、workspace、客户、订单／支付、金额币种及政策版本。缺少有效业务绑定、
   授权已撤销、身份或业务绑定失配时 fail-closed。
3. 在同一业务事务内查询已提交退款账本。若账本匹配同一申请和业务操作，且当前调用者仍具备权限及
   执行权，则为幂等重放，返回 ALREADY_COMMITTED 与同一账本结果。Payment 为 REFUNDED、
   Refund Request 为 EXECUTED 或原申请有效期已过，均不因首次执行条件阻断该结果读取。
   若账本属于其他申请，则返回不披露账本详情的 CONFLICT，且不产生退款副作用。
4. 无匹配账本且该支付尚无其他申请的账本时，进入首次执行分支，完整校验首次退款资格、申请有效期、
   当前政策、审批状态和 CAPTURED 支付状态。只有通过全部校验的首次执行才可插入账本并更新支付和
   退款申请状态。提交前再次核验当前执行身份；撤销与执行须有明确的事务串行化边界。

trace_run_id/trace_step_id 只可用于与可信上下文交叉核对，不能单独授予权限。
模型 arguments/metadata、用户可编辑上游输出和图均不是可信上下文来源。
图被修改、申请被篡改、借用其他 Run/对象批准、执行者过期或成员撤销，均 fail-closed。
仅图摘要匹配仍不足；需应用层确认受批准业务阶段，不允许任意编辑图调用退款完成绕过。
已有幂等结果也须先鉴权，不能向无权调用者返回他人账本。

若实现需要扩展 ToolExecutionRequest、AgentExecutionRequest、Approval 展示或 composition，
须在 Atomic 3/5/6 分别重新 Source Review 并明确授权文件。现有协议不自动提供这些保证。

## Recovery, Transactions and Idempotency

工作流恢复使用现有 Checkpoint／Claim／Lease／Fencing；业务幂等独立实现。
在真实隔离 PostgreSQL 中，业务事务锁定支付及申请，按保护层的顺序验证当前权限、执行权及业务绑定，
并查询账本。合法幂等重放读取已提交结果；合法首次执行在同一事务插入唯一账本、将支付和申请
分别更新为 REFUNDED 和 EXECUTED，再统一提交。unique(workspace_id,payment_id) 覆盖跨 Run 竞争，
unique(refund_request_id) 保护同一申请。出现唯一约束冲突时，回滚失败的写事务；若重新读取获胜
结果，须通过同一保护层重新鉴权并校验绑定。同一申请及业务操作返回 ALREADY_COMMITTED，
其他申请返回不披露账本详情的 CONFLICT。

退款事务提交成功但 Checkpoint 尚未提交时，仍有当前权限和执行权的恢复调用返回
ALREADY_COMMITTED 及原 ledger_id，即使支付已 REFUNDED、申请已 EXECUTED 或原申请有效期已过，
也不创建第二笔退款。业务事务回滚且无已提交账本时，恢复须重新执行完整的首次校验才可提交。
需要测试同 Run、跨 Run、并发、撤销／过期执行者及提交后／Checkpoint 前故障注入。
本设计只有同数据库合成副作用；不宣称外部支付 exactly-once，未来真实支付不在范围内。

## Deterministic Provider — Planned Extension

复用本机 HTTP OpenAI-compatible fixture 和隔离测试方式，新增明确命名的退款场景路由。
保留 grass carp/knowledge_search 原响应、原测试及原 Connected Demo 语义。
规划返回 Intent 分类、Decision 申请建议、Refund 工具调用和 Final 对账结果；恶意场景
包括提前调用、篡改金额／对象、借用审批。固定 Provider 只用于可重复协议及业务路径验证。
固定 Embedding 不证明真实检索质量；商业 Provider smoke 仍非默认验收要求。

## Acceptance Matrix

未来证据应包含 HTTP/Worker 结果、真实隔离 PostgreSQL 查询、approval/Run/Step/Trace
和账本计数。只有日志或模型答复不构成退款成功证据。全部状态如下：

| ID | 场景及应验证结果 | 状态 |
| --- | --- | --- |
| D01 | 合法申请持久化并进入待审批；零账本 | PLANNED / NOT RUN |
| D02 | ADMIN 批准恢复同一 Run；唯一退款账本 | PLANNED / NOT RUN |
| D03 | ADMIN 拒绝后 CANCELLED；下游不执行、零退款 | PLANNED / NOT RUN |
| D04 | MEMBER 审批请求后端拒绝；状态不变 | PLANNED / NOT RUN |
| D05 | 审批前直接调用 Native 退款被拒绝；零退款 | PLANNED / NOT RUN |
| D06 | 政策不合规或缺少有效退款申请时，通用审批通过只允许工作流继续；无退款授权，保护层返回结构化业务拒绝且零退款，Final 可说明原因 | PLANNED / NOT RUN |
| D07 | 重复审批被拒绝或返回既有状态；不重复操作 | PLANNED / NOT RUN |
| D08 | 同支付跨 Run 重复申请最多一笔退款 | PLANNED / NOT RUN |
| D09 | 业务提交后／Checkpoint 前注入故障；合法恢复在 Payment 已 REFUNDED、申请已 EXECUTED 时仍返回 ALREADY_COMMITTED 和原 ledger_id，账本数量为一；覆盖原申请有效期已过的重放 | PLANNED / NOT RUN |
| D10 | 无效订单、负数／越额／非整数金额安全拒绝 | PLANNED / NOT RUN |
| D11 | MCP 超时／错误可观测；零非法退款 | PLANNED / NOT RUN |
| D12 | 非演示 Workspace 的只读及退款调用均拒绝 | PLANNED / NOT RUN |
| D13 | 其他 Run 或退款对象的批准记录拒绝 | PLANNED / NOT RUN |
| D14 | 篡改已批准金额、订单、支付、图绑定均拒绝 | PLANNED / NOT RUN |
| D15 | 成员撤销、lease/fencing 失效执行者不能非法退款 | PLANNED / NOT RUN |
| D16 | 并发退款事务最多一笔账本，支付状态一致 | PLANNED / NOT RUN |

## Review Boundary

本设计未授权代码、迁移、服务、Provider 或 Git 操作。实现分配见 [roadmap](roadmap.md)。
Atomic 1 Review Corrections: REPORT READY FOR REVIEW。
v0.14 Risk Acceptance: PENDING MAINTAINER DECISION。
Final Source Review: PENDING。Atomic 1: NOT CLOSED。
