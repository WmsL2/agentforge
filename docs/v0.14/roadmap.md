# v0.14 Roadmap — Customer Support & Refund Demo

## Governance and Architecture

固定八个 Atomic，不重新制定版本方向。以成熟工程底座 + 自研 Agent Platform Core 为边界：
Workflow Engine 与 Runtime 通过协议解耦；Tool Platform 不依赖 MCP SDK；Checkpoint
属于 Workflow Engine；Engine 不直接依赖 Celery；Workspace/RBAC 不污染核心领域模型；
Repository、Service、Domain 保持清晰。不重写平台核心。

以下文件区域均为候选，只有开始对应 Atomic、完成 Source Review 并获得明确文件授权后
才可修改。本路线不授权未来代码、数据库、基础设施、商业 Provider 或 Git 操作。
所有未来验收 PLANNED / NOT RUN；不得降低既有测试、安全扫描或验收门禁。

## Atomic 1 — Capability Audit & Demo Design

- Objective：核对真实平台能力并确定安全业务演示契约。
- Existing Implementation：v0.13 平台及历史 CI；见 [audit](atomic1-capability-audit.md)。
- Planned Scope：仅本目录三份规划文档。
- Out-of-scope：代码、测试运行、风险接受及后续 Atomic 实施。
- Dependencies：精确 release/tag 基线及此前 Source Review。
- Implementation Contracts：现有 tracked file 不变；六节点、直接依赖、安全状态如实记录。
- Acceptance Criteria：文档提交审查；不自行关闭 Atomic。
- Evidence Requirements：本地身份、源码引用、独立新文件文本检查与 Git 状态。
- Remaining Risks：v0.14 风险接受及 Final Source Review 待决定。

## Atomic 2 — Demo Business Environment

- Objective：建立可隔离、可复现的合成订单／支付／退款数据环境。
- Existing Implementation：项目配置、Workspace、测试数据库基础设施。
- Planned Scope：候选 demo fixtures／隔离 PostgreSQL 配置与合成实体；具体文件待 Source Review。
- Out-of-scope：真实支付／CRM、默认生产迁移、生产数据和应用运行授权。
- Dependencies：Atomic 1 审查通过并获本 Atomic 实施授权。
- Implementation Contracts：显式启用、固定演示空间、金额整数、秘密不入库；不影响既有 fixture。
- Acceptance Criteria：隔离边界、实体状态和金额约束可验证；清理仅作用于明确拥有的测试数据。
- Evidence Requirements：未来获授权后提供数据库结构／约束、合成数据和隔离测试证据。
- Remaining Risks：迁移方案及环境操作须另行批准；尚无业务实体实现。

## Atomic 3 — Business Tools, MCP & Refund Guard

- Objective：完成业务工具、只读 MCP、Native 退款保护层及业务授权接口契约。
- Existing Implementation：ToolRegistry、ToolExecutionService、MCP stdio、Runtime composition。
- Planned Scope：候选 demo business services、MCP server、Native guard；协议／composition 扩展须重新审查。
- Out-of-scope：通用 Tool Policy 框架、独立 TOOL Node、无保护退款 MCP、真实资金操作。
- Dependencies：Atomic 2 的隔离业务环境和数据约束；消费由本阶段定义的业务授权接口。
- Implementation Contracts：只读工具隔离租户；保护层校验 Run/revision、业务绑定、审批和执行权，并使用原子事务及唯一约束。真实审批绑定由 Atomic 5 完成；在此之前，运行路径默认拒绝退款，禁止临时授权绕过。
- Acceptance Criteria：验证 get_order/get_payment_records/simulate_refund 契约。D05、D10–D14 仅按实际完成情况记录工具级、服务级结果；可用受控测试数据验证服务级授权及数据库约束。
- Evidence Requirements：schema、注册调用链、错误与 Trace、真实隔离 PostgreSQL 约束证据；标明受控测试数据及验证层级。
- Remaining Risks：现有 trace 身份不够；工具全量绑定可能提前调用，保护层必须独立生效。

## Atomic 4 — Knowledge & Business Workflow

- Objective：完成政策知识库、固定工作流定义、确定性 Provider 和退款申请准备路径。
- Existing Implementation：六节点、literal/workflow_input、知识 Agent 组合与画布配置。
- Planned Scope：候选合成政策文档、工作流定义、独立确定性退款 Provider fixture 和退款申请准备路径。
- Out-of-scope：条件路由、并发调度、自动跳审批、真实模型质量宣称。
- Dependencies：Atomic 2 的业务环境与 Atomic 3 的工具、保护层及授权接口契约。
- Implementation Contracts：采用 [demo design](demo-design.md) 的显式直接依赖；依据确定性资格判断准备不可变申请或返回结构化业务拒绝。真实审批绑定接入前，退款保护层默认拒绝退款。
- Acceptance Criteria：验证节点直接依赖、知识检索、政策判断、申请准备和 MCP 错误传播（D11 工作流层）。D01、D06 的完整真实审批集成验收归 Atomic 5；本阶段不宣称端到端退款闭环通过。
- Evidence Requirements：定义快照、Run 输出、来源标识及政策版本；保留草鱼 fixture 原测试。
- Remaining Risks：固定 Embedding 不证明质量，Prompt/上游输出不得成为授权。

## Atomic 5 — Approval, Recovery & Idempotency

- Objective：完成真实审批记录、不可变退款申请及工作流执行身份之间的持久化绑定，并验证恢复后的业务幂等。
- Existing Implementation：approval resolution checkpoint、同 Run 恢复、reject 取消、后台恢复框架。
- Planned Scope：候选审批应用服务／绑定、事务串行化、失效身份与故障注入测试；字段及文件另审。
- Out-of-scope：外部系统 exactly-once、引擎重写或默认 heartbeat 新架构。
- Dependencies：Atomic 3 的保护层、授权接口和数据库约束，以及 Atomic 4 的固定工作流及申请准备路径。
- Implementation Contracts：服务端持久化绑定实际 approval_id、批准决定、申请摘要、Run/revision、退款对象、金额币种和政策版本，并验证工作流执行身份。先查已提交账本再校验首次退款资格；提交边界校验执行权，支付级唯一约束覆盖跨 Run。
- Acceptance Criteria：完成 D01–D16 中所有适用的后端完整业务集成场景。覆盖合法申请与真实审批绑定、拒绝、通用审批通过时的业务拒绝、权限撤销、跨 Run 幂等、并发，以及合法故障重放返回原账本。
- Evidence Requirements：在真实隔离 PostgreSQL 中验证审批、拒绝、撤销、跨 Run 幂等、并发和提交后／Checkpoint 前故障重放；保留持久化绑定、账本与 Run/Step/Trace 证据。
- Remaining Risks：撤销与提交竞态、无自动 heartbeat、业务提交与 Checkpoint 非同事务。

## Atomic 6 — Demo Experience

- Objective：完成动态业务审批展示、不同角色体验及 Connected E2E。
- Existing Implementation：工作流编辑／执行界面、审批 API、Step/Trace 和权限基础。
- Planned Scope：候选演示页面、动态退款申请详情、审批结果和失败展示；前后端范围另审。
- Out-of-scope：真实客户界面、支付平台、大规模 UI 重构。
- Dependencies：Atomic 3–5；服务端申请及审批绑定必须先正确。
- Implementation Contracts：界面明确区分工作流审批与具体退款授权。有有效申请时读取服务端不可变对象、金额币种和政策版本；无有效申请时只展示工作流审批。后端始终鉴权。
- Acceptance Criteria：通过 Connected E2E 验证 OWNER/ADMIN/MEMBER 差异、两类审批展示，以及拒绝、业务不合规和幂等结果的准确呈现。
- Evidence Requirements：未来获运行授权后采集浏览器 Connected E2E 和 HTTP/数据库/Trace 交叉证据；前序工具级、服务级或后端集成结果不能计作浏览器端到端通过。
- Remaining Risks：静态 prompt 不够；界面失效、刷新与并发决定需验证。

## Atomic 7 — Portfolio & Interview Documentation

- Objective：把已验证能力整理为作品集和可追溯的面试讲解。
- Existing Implementation：现有 README、架构文档和历史演示记录。
- Planned Scope：候选 README、架构图、重点源码导读、调用链、面试问答、真实运行截图/GIF。
- Out-of-scope：伪造运行资产、删除历史 PENDING、以图代替测试证据。
- Dependencies：前序实际验证及相应运行／截图授权；最终发布事实与历史状态区分。
- Implementation Contracts：架构图遵循既有边界，讲解区分已有／新增／未完成；更新当前摘要不改写历史。
- Acceptance Criteria：源码入口、审批 guard、事务幂等、MCP 和恢复链路可追踪；资产与实际版本一致。
- Evidence Requirements：获授权后真实截图/GIF、版本身份和复现步骤；未经运行保持 NOT RUN。
- Remaining Risks：文档发布前状态漂移，固定 Provider 不等于真实模型能力。

## Atomic 8 — Integration & Release

- Objective：对 v0.14 自身候选完成集成、安全及发布验收。
- Existing Implementation：既有 CI、pip-audit、Docker/Trivy 和 connected 门禁。
- Planned Scope：候选 v0.14 元数据／发布记录、全量适用回归、实际候选扫描及证据整理；文件另审。
- Out-of-scope：未经授权 commit/push/merge/tag/Release、弱化门禁、自动继承 v0.13 风险批准。
- Dependencies：Atomic 1–7 所需审查和实际证据；WmsL2 明确的风险接受／发布决定。
- Implementation Contracts：只使用 v0.14 真实候选 SHA/tree/CI/扫描；所有跳过、未执行和生产限制如实记录。
- Acceptance Criteria：适用 CI 与 D01–D16 有实际证据；修复／明确决策安全风险；Final Source Review 和发布授权。
- Evidence Requirements：CI Jobs/日志、真实数据库证据、扫描清单、版本/tag/Release 身份；历史 CI 仅作历史。
- Remaining Risks：47 HIGH 不能自动接受；原期限 2026-12-09 不自动延长，届时需新事实及维护者决定。

## Current Acceptance Boundary

Atomic 1 Review Corrections: REPORT READY FOR REVIEW。
v0.14 Risk Acceptance: PENDING MAINTAINER DECISION。
Final Source Review: PENDING。
Atomic 1: NOT CLOSED。
本轮所有应用／前端／数据库／E2E／镜像测试 NOT RUN；完成文档后停止等待 Report Review。
