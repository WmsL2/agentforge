# v0.14 Atomic 1 — Capability Audit

## 1. Objective

以已发布 v0.13.0 为基线，为合成客服与退款审批演示建立可审查的能力边界。
本轮仅新增规划文档，不实现业务、运行系统或开始 Atomic 2。

- Atomic 1 Documentation Implementation: REPORT READY FOR REVIEW
- v0.14 Risk Acceptance: PENDING MAINTAINER DECISION
- Final Source Review: PENDING
- Atomic 1: NOT CLOSED

## 2. Baseline & Release Identity

2026-12-07 本地只读核验：main；工作区及暂存区在实施前为空。
HEAD 及 v0.13.0 peeled commit：`17e54d6b31634d5fb2354c7c979ac24d1915a726`。
Tree：`d62284de5904e964c6ba6b55c9a54cddee25a24c`。
Annotated tag object：`4d11a351a9e4c02d19ca0fed2a373f90ef6c0689`。

维护者提供的正式发布证据：[v0.13.0 Release](https://github.com/WmsL2/agentforge/releases/tag/v0.13.0)，
Release ID 471993973，Published 2026-12-07。Release API/CI 身份已由此前
ChatGPT Source Review 核验；本轮未重新请求 Release API 或执行 CI。
维护者历史 Final Source Review: PASS 不等于本轮 Final Source Review。

## 3. Source Evidence Inventory

以下路径相对仓库根目录；符号及所述关键分支已在本地核对。

| 编号 | 源码路径 | 符号／核对点 |
| --- | --- | --- |
| S01 | `backend/app/services/workflow/definition/model/domain.py` | WorkflowNodeKind、WorkflowEdge.condition |
| S02 | `backend/app/services/workflow/definition/validation/validator.py` | WorkflowValidator；UNSUPPORTED_EDGE_CONDITION；query_source 校验 |
| S03 | `backend/app/services/workflow/execution/engine/engine.py` | WorkflowEngine._next_ready_node、_run_from_state |
| S04 | `backend/app/services/workflow/execution/executor/agent/executor.py` | AgentNodeExecutor；直接 upstream_outputs 构造请求 |
| S05 | `backend/app/services/workflow/execution/executor/knowledge/executor.py` | KnowledgeNodeExecutor；literal/workflow_input |
| S06 | `backend/app/services/agent_runtime/execution/domain.py` | AgentExecutionRequest |
| S07 | `backend/app/services/agent_runtime/runner/implementations/langgraph.py` | LangGraphAgentRunner；bind_tools、ToolNode |
| S08 | `backend/app/services/tool/execution/domain.py` | ToolExecutionRequest；arguments、metadata、trace identity |
| S09 | `backend/app/services/tool/execution/service.py` | ToolExecutionService；resolve、校验、执行、观察 |
| S10 | `backend/app/composition/tool_platform.py` | open_tool_platform；Native 注册及 MCP 生命周期 |
| S11 | `backend/app/integrations/mcp/registration/service.py` | MCPToolRegistrationService |
| S12 | `backend/app/integrations/mcp/transport/stdio.py` | open_stdio_mcp_client |
| S13 | `backend/app/services/workflow/execution/executor/agent/knowledge.py` | WorkflowAgentKnowledgeComposition；复制基础注册、可信检索身份 |
| S14 | `backend/app/services/workflow/application/approval/service.py` | approve、approve_async、reject；resolution checkpoint、run.cancel |
| S15 | `backend/app/services/workspace/policy.py` | permissions_for_role、has_workspace_permission |
| S16 | `backend/app/services/workflow/application/background/executor.py` | BackgroundRunExecutor；无自动 heartbeat |
| S17 | `backend/app/composition/workflow_worker.py` | open_workflow_worker；注册中心全量工具适配 |
| S18 | `backend/app/worker/tasks/workflow.py` | Celery 工作流任务适配边界 |
| S19 | `backend/app/api/routes/v1/workflow/approval.py` | API 审批入口；应用层权限检查 |
| S20 | `frontend/src/types/workflow.ts` | WorkflowNodeKind 六种联合类型、WorkflowEdge |
| S21 | `frontend/src/components/workflow/workflow-execution-panel.tsx` | 审批、执行与结果展示；尚无退款申请展示契约 |
| S22 | `frontend/src/lib/workflow/workflow-api.ts` | 工作流 API 客户端 |
| S23 | `backend/tests/integrations/demo/provider.py` | respond；固定 grass carp/knowledge_search、Embedding |
| S24 | `frontend/e2e-connected/demo.connected.ts` | 串行 connected 场景与合成草鱼数据 |
| S25 | `scripts/atomic7/run.py` | summarize_junit、summarize_persistence；受控集成编排 |
| S26 | `scripts/atomic7/evidence.py` | verified_group、database；独立持久化证据 |
| S27 | `.github/workflows/ci.yml` | security、docker、connected job；pip-audit/Trivy |

相关测试引用（仅检查文件存在及契约用途，本轮 NOT RUN）：

- `backend/tests/workflow/definition/validation/test_validator.py`：节点与条件校验。
- `backend/tests/workflow/application/approval/test_service.py`：审批和恢复。
- `backend/tests/workflow/application/background/test_executor.py`：后台执行。
- `backend/tests/workflow/execution/executor/agent/test_executor.py`：Agent 输入。
- `backend/tests/workflow/execution/executor/agent/test_knowledge.py`：知识组合。
- `backend/tests/workspace/test_policy.py`、`backend/tests/workspace/test_authorization.py`：权限。
- `backend/tests/knowledge/test_retrieval_service.py`：检索服务。
- `backend/tests/integrations/mcp/full/test_full_stdio_integration.py`：stdio 集成。
- `backend/tests/composition/test_tool_platform.py`：注册与生命周期。
- `frontend/src/components/workflow/workflow-execution-panel.test.tsx`：前端执行界面。
- `frontend/src/lib/workflow/workflow-api.test.ts`：API 客户端。
- S24–S27：connected E2E、独立数据库证据和 CI 入口。

## 4. Existing Platform Capability Matrix

分类描述可复用边界，不是对未来退款演示的验收。

| 能力 | 分类 | 证据及限制 |
| --- | --- | --- |
| 六种节点、固定 DAG、直接前驱数据 | Already Implemented | S01–S05；无条件路由及并发节点调度 |
| Agent 模型及既有工具绑定 | Already Implemented | S06–S09、S17；不自带退款授权 |
| 合成只读 MCP 服务接入 | Reusable with Configuration | S10–S12；新业务 server 本身仍需开发 |
| 既有文档导入、Embedding、知识检索 | Already Implemented | S05、S13、knowledge 测试；不证明业务知识质量 |
| 配置退款政策知识库及固定查询 | Reusable with Configuration | 仅 literal/workflow_input；政策数据需新增 |
| 审批、同 Run 恢复及拒绝取消 | Already Implemented | S14、S19；尚无动态退款申请绑定 |
| Workspace 权限、后台持久化执行 | Already Implemented | S15–S18；无自动 heartbeat |
| 工作流编辑、执行、Step/Trace 界面 | Already Implemented | S20–S22；不等于退款产品界面 |
| 订单、支付、退款账本和可信上下文保护 | Minimal Extension Required | S08–S09 当前不足；见 demo-design |
| 动态审批展示与不可变申请绑定 | Minimal Extension Required | S14、S21；静态 prompt 不足 |
| 新退款 deterministic Provider 场景 | Minimal Extension Required | S23–S24 只覆盖原有固定业务 |
| 条件节点、独立 TOOL 节点、通用授权框架 | Out of Scope | 不重写引擎，不引入新节点 |
| 真实支付、CRM、商业模型质量、生产认证 | Out of Scope | 合成环境；不接入真实业务 |

## 5. Workflow Execution Semantics

WorkflowNodeKind 仅 START、VALUE、AGENT、KNOWLEDGE、APPROVAL、END（S01）。
WorkflowEdge 虽有 condition，WorkflowValidator 对非 None 条件拒绝（S02）。
WorkflowEngine 等待所有直接前驱完成，并逐个选取 ready node 执行（S03）。
因此支持 DAG 分叉／汇合，不意味着条件选择、并发节点执行或自动跳过审批。
不存在独立 Workflow TOOL Node。LangGraph 内部工具循环不改变这个结论。

## 6. Agent Runtime & Tool Platform

引擎通过执行协议协作，LangGraphAgentRunner 内部绑定工具并使用 ToolNode。
AgentNodeExecutor 仅把 context.upstream_outputs 作为请求 input，不自动提供全部
历史输出（S04、S06–S07）；设计必须显式声明直接依赖。
普通 Runner 适配注册中心中的工具（S17），所以提示词和节点顺序不能作为工具授权。
ToolExecutionService 提供查找、参数校验、执行与观察事件，没有完整通用业务审批策略。
ToolExecutionRequest 的 arguments、metadata、trace_run_id、trace_step_id 不构成授权凭据。

## 7. MCP Integration

Tool Platform 的领域及执行协议不依赖 MCP SDK；SDK 适配位于 integrations/mcp。
S10 管理注册与客户端生命周期，S11–S12 管理服务发现、注册和 stdio。
可复用协议接入合成只读业务，但必须由可信 composition 隔离演示空间和身份。
新业务 MCP server、权限隔离、错误语义及测试仍属未来扩展，不是配置已完成。

## 8. Knowledge & RAG

现有知识服务覆盖文档、索引、检索及 Agent 组合。
KnowledgeNodeExecutor 只接受 literal/workflow_input 查询源（S02、S05）。
WorkflowAgentKnowledgeComposition 复制基础注册工具，再增加受可信身份约束的
知识检索工具（S13）；不能假定知识 Agent 无法访问基础业务工具。
政策检索结果仅供建议，退款资格必须由确定性服务校验。固定 Embedding 不证明检索质量。

## 9. Approval & Durable Execution

approve/approve_async 持久化批准及 resolution checkpoint，然后恢复同一 Run；
拒绝调用 run.cancel()，不会执行 Refund/Final Agent（S14）。
现有审批不自动绑定动态金额、支付对象或政策版本。
Checkpoint 属于 Workflow Engine；不保证外部业务副作用 exactly-once。
业务提交后、Checkpoint 前故障必须由业务幂等保护处理。

## 10. Workspace & RBAC

MEMBER 可创建、编辑和运行工作流，没有 APPROVAL_DECIDE。
OWNER、ADMIN 可审批（S15、S19）。退款执行还需当前有效成员身份和批准对象绑定，
不能用用户可编辑图、模型输出、trace ID 或历史审批代替授权。
授权位于应用服务／composition，不能把 Workspace/RBAC 注入核心调度领域模型。

## 11. Background Execution

后台 Claim、Lease、Fencing 和恢复编排可复用；BackgroundRunExecutor 没有自动 heartbeat。
工作流核心不直接依赖 Celery，worker/composition 为适配边界（S16–S18）。
长任务需验证租约失效行为，过期执行者不能产生新的退款。租约不是外部副作用幂等机制。

## 12. Frontend Capability

现有六种节点类型、画布、配置、运行、审批及 Step/Trace 可作为基础（S20–S22）。
未来需要准确展示持久化退款申请、金额、币种、政策与状态；现有静态 approval prompt
不会自动完成动态业务绑定。不得把本轮设计写成已上线界面。

## 13. Existing Connected Demo

S23–S26 使用本机 HTTP deterministic Provider 和固定草鱼知识场景。
既有 Provider 不直接覆盖订单／退款；不是实际大模型推理能力证明。
未来只能增加隔离业务响应契约，保留原响应、测试、独立持久化验证和场景语义。

## 14. Historical CI Evidence

以下均为任务提供、此前 ChatGPT Source Review 核验的 v0.13 历史证据，非本轮新测试：

| 历史项目 | 结果 |
| --- | --- |
| Final Source Review | PASS（历史维护者审查） |
| [PR #49](https://github.com/WmsL2/agentforge/pull/49) | MERGED |
| [PR CI #224](https://github.com/WmsL2/agentforge/actions/runs/47769173204) | 17/17 applicable jobs passed |
| [Main CI #225](https://github.com/WmsL2/agentforge/actions/runs/47774981723) | 18/18 jobs passed |
| Backend | 1698 passed、136 skipped、150 warnings；coverage 84.39% |
| Frontend | 1054 passed、43 files |
| Foundation Playwright | 42 passed |
| Connected Chromium / Independent Persistence | 3/3、5/5 |
| Python Dependency Security Scan | No known vulnerabilities found |
| [Backend Docker / Trivy](https://github.com/WmsL2/agentforge/actions/runs/47774981723/job/146480579631) | Build PASS；47 HIGH / 0 CRITICAL |

历史 skips 不计为 PASS；历史 CI 不覆盖 v0.14 新实现。

## 15. Security Re-review

记录 ChatGPT 于 2026-12-07 完成的 Debian 官方核对，非 Codex 本轮联网复审。
截至该次官方页面索引查询，未确认以下 11 个目标 CVE 新增 trixie 可用修复。

| 源包／记录数 | CVE | 官方汇总来源 |
| --- | --- | --- |
| util-linux / 36 | CVE-2026-76642、CVE-2026-78408、CVE-2026-78409、CVE-2026-78410 | https://security-tracker.debian.org/tracker/source-package/util-linux |
| acl / 1 | CVE-2026-54369 | https://security-tracker.debian.org/tracker/source-package/acl |
| ncurses / 4 | CVE-2025-69720 | https://security-tracker.debian.org/tracker/source-package/ncurses |
| sqlite3 / 3 | CVE-2026-119373、CVE-2026-119374、CVE-2026-119379 | https://security-tracker.debian.org/tracker/source-package/sqlite3 |
| systemd / 2 | CVE-2026-16742 | https://security-tracker.debian.org/tracker/source-package/systemd |
| perl / 1 | CVE-2026-9538 | https://security-tracker.debian.org/tracker/source-package/perl |

证据限制：此前 8 个独立 CVE 详情页直接读取失败，对应状态采用官方 source-package
汇总页核对。不是详情页全部直接读取成功，也不是新的 Trivy 扫描。
47 条记录不因开始新版本而自动接受或延期。

- Risk Owner: WmsL2
- Original Re-review Deadline: 2026-12-09
- v0.14 Risk Acceptance: PENDING MAINTAINER DECISION

没有明确维护者决定前，v0.14 安全门禁不得标记 PASS。

## 16. Documentation Consistency Findings

README.md、SECURITY.md、docs/security.md、docs/release-v0.13.md 及历史 Atomic 8
保留发布前 PENDING/BLOCKED/NOT RELEASED 描述。本地已核对这些状态及历史上下文。
正式 Release API 与最终 CI 补充最终发布事实，不能删除或把历史未执行检查改为 PASS。
本轮不修改任何上述文件；当前摘要更新建议交 Atomic 7/8。

## 17. Remaining Risks

- P1-17 cross-process storage quotas incomplete；global queue limits incomplete；global Provider spending ceilings incomplete。
- Windows standalone packaging: PARTIAL。
- Independent final-image native-library inspection: NOT RUN。
- Actual production Compose、commercial Provider smoke、complete paired restore、full local manual demonstration: NOT RUN。
- Custom production image and frontend image security verification: unverified。
- 新退款授权上下文、动态审批、数据库幂等与演示工具均待实现、测试和 Source Review。
- 维护者需决定 v0.14 风险接受；原有风险不自动转移批准。

## 18. Acceptance Status

Atomic 1 Documentation Implementation: REPORT READY FOR REVIEW。
Final Source Review: PENDING。Atomic 1: NOT CLOSED。
本轮仅进行文档及引用检查；应用、前端、E2E、数据库及镜像测试全部 NOT RUN。
后续设计见 [demo-design](demo-design.md)，实施拆分见 [roadmap](roadmap.md)。
