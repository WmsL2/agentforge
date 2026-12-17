# 架构决定索引

核验日期 2026-12-17，源码统一基于 main `6e725aa106cf29dd4627f78990989b71842a05c2`。本索引固化现有架构与批准设计，来源为现有文档、实际源码和 AUTH-005。历史逐项批准原文未完整迁入的部分保留待查证，后续新提案使用 proposed（提议）状态。[授权记录](authorization-log.md)

| 编号 | 背景、决定及约束 | 生产入口与依据 |
| --- | --- | --- |
| A01 | 复用 Web 工程底座，自研平台核心；保持已有分层与模块所有权 | [BASELINE](../BASELINE.md)、[architecture](../architecture.md) |
| A02 | HTTP 路由调用 Service（服务），Repository（仓库）执行数据访问并 flush；服务或明确的编排边界拥有事务提交 | [分层职责](../architecture.md)、[模式](../patterns.md) |
| A03 | WorkflowEngine（工作流引擎）拥有工作流调度，通过 NodeExecutor（节点执行器）和 AgentRunner 协议连接运行时 | [工作流引擎](../../backend/app/services/workflow/execution/engine/engine.py)、[运行时说明](../agent-runtime.md) |
| A04 | Tool 核心定义与执行协议独立于 MCP SDK；传输、发现、注册和生命周期在集成及组合层 | [工具说明](../tool-platform.md)、[工具组合](../../backend/app/composition/tool_platform.py) |
| A05 | Run 保存定义快照与 revision（版本），追加 Checkpoint（检查点）决定恢复；RunStep/TraceEvent（步骤/追踪事件）记录观测事实 | [持久化](../durable-execution.md)、[观测](../execution-observability.md) |
| A06 | Engine 通过协议使用观察器，SQLAlchemy 位于应用实现层；观察失败按 fail-open（容许观测失败）边界处理 | [观察器实现](../../backend/app/services/workflow/application/observability)、[观测契约](../execution-observability.md) |
| A07 | Workspace/RBAC（工作空间/角色权限）在应用授权边界，当前角色 OWNER/ADMIN/MEMBER；数据库和 HTTP 查询保留租户范围与反枚举行为 | [权限说明](../permissions.md)、[权限策略](../../backend/app/services/workspace/policy.py) |
| A08 | Celery 在应用与基础设施组合层，Engine 保持协议边界；后台写入通过 claim/lease/generation/fencing（领取/租约/代次/执行权保护）校验 | [恢复说明](../recovery.md)、[领取仓库](../../backend/app/repositories/workflow/run/claim.py)、[Worker 组合](../../backend/app/composition/workflow_worker.py) |
| A09 | Knowledge（知识）按 Workspace 隔离，私有文档、索引代次和真实检索来源贯穿工具及工作流组合 | [v0.11 集成说明](../v0.11/atomic8-integration-release-hardening.md)、[Knowledge 服务](../../backend/app/services/knowledge) |
| A10 | Demo 使用已验证固定环境、工作区与数据库时钟；退款载荷不可变，真实审批与业务授权持久绑定 | [业务环境](../../backend/app/demo_business/environment.py)、[审批绑定](../../backend/app/demo_business/approval_binding.py) |
| A11 | Slice 2 根事务同时保存真实业务决定和检查点，成功退出后观察和专用进程内队列派发；队列入队结果只表示已接收任务 | [审批服务](../../backend/app/demo_business/refund_approval_service.py)、[派发器](../../backend/app/demo_business/workflow_composition.py)、[关闭报告](../v0.14/atomic5-slice2-closure.md) |
| A12 | Demo 检查点先按 approval_requests、workflow_checkpoints 顺序取得表写锁，再校验租约与写 Run；业务审批中断优先使用已验证事务扩展 | [持久化事务选择](../../backend/app/services/workflow/application/background/durability.py)、[Demo 组合](../../backend/app/demo_business/workflow_composition.py) |
| A13 | Refund Guard（退款防护）保持默认拒绝；APPROVED 业务申请仍须后续阶段提供实际退款执行授权与幂等验收 | [退款防护](../../backend/app/demo_business/refund_guard.py)、[Slice 2 关闭](../v0.14/atomic5-slice2-closure.md) |
| A14 | 安全扫描、风险接受、版本发布和生产授权分别登记，引用精确候选与时间范围 | [风险决定](../v0.14/security-risk-decision-2026-12-15.md)、[当前状态](current-state.md) |

## 现行执行能力

当前领域类型列举 START（开始）、VALUE（常量）、AGENT（Agent）、KNOWLEDGE（知识）、APPROVAL（审批）、END（结束）六种节点。校验器对非空 edge.condition（边条件）返回 UNSUPPORTED_EDGE_CONDITION。引擎按依赖及声明顺序逐节点执行；有分支的 DAG（有向无环图）拓扑仍须按照实际调度语义描述。[领域类型](../../backend/app/services/workflow/definition/model/domain.py) · [校验器](../../backend/app/services/workflow/definition/validation/validator.py) · [引擎](../../backend/app/services/workflow/execution/engine/engine.py)

长期编译器、原生运行时和策略目标的适用状态见[项目方向](project-direction.md)。库或基础设施可用性仅说明依赖存在，平台能力登记需附具体实现入口和验收。

## 事务与失败恢复约束

审批上下文绑定服务、会话、活跃事务和 actor（操作者），Stage（暂存）复验权限和持久状态。业务根事务成功后才能派发。派发异常保留已提交决定；提交结果不确定时先检查持久化事实。有效旧租约导致首次消费返回 NOT_CLAIMED 时，核对决定后等待释放或到期，再显式入队同一 Run。[通用审批](../../backend/app/services/workflow/application/approval/service.py) · [业务审批](../../backend/app/demo_business/refund_approval_service.py)

变更上述边界时先审查调用方、旧数据、并发/重试路径，提交精确设计和验收合同，取得维护者批准后实施。决定修订保留原来源、日期和 supersedes（替代关系）。[治理](atomic-governance.md)
