# 版本路线与发布身份

核验日期 2026-12-17，源码基线见[当前状态](current-state.md)。方向依据为 BASELINE、README、各版文档与 v0.14 roadmap，正式发布身份来自当日 GitHub Releases 查询及实时远端标签查询。逐次阶段授权另见[授权记录](authorization-log.md)。

## 全项目能力演进

| 版本 | 既定方向 | 详细依据 |
| --- | --- | --- |
| v0.1 | Foundation（工程底座），FastAPI/Next.js、PostgreSQL、认证、Redis/Celery、Docker 与 CI | [BASELINE](../BASELINE.md) |
| v0.2 | Workflow Core（工作流核心），领域、DAG 校验、确定性执行与历史 | [workflow-core](../workflow-core.md) |
| v0.3 | Agent Runtime（Agent 运行时）协议及 LangGraph 适配 | [agent-runtime](../agent-runtime.md) |
| v0.4 | Tool Platform（工具平台），注册、参数校验和执行协议 | [tool-platform](../tool-platform.md) |
| v0.5 | MCP（模型上下文协议）发现、stdio 传输、执行与生命周期 | [tool-platform](../tool-platform.md) |
| v0.6 | Durable Execution（持久化执行）、审批中断和恢复 | [durable-execution](../durable-execution.md) |
| v0.7 | Execution Observability（执行观测），步骤与追踪 | [execution-observability](../execution-observability.md) |
| v0.8 | Workspace/RBAC（工作空间/角色权限） | [permissions](../permissions.md) |
| v0.9 | 后台执行、租约、执行权保护与恢复扫描 | [release-v0.9](../release-v0.9.md)、[recovery](../recovery.md) |
| v0.10 | 工作流编辑、执行、审批前端 | [release-v0.10](../release-v0.10.md) |
| v0.11 | Knowledge（知识）后端、文档索引、检索与工作流集成 | [release-v0.11](../release-v0.11.md)、[集成记录](../v0.11/atomic8-integration-release-hardening.md) |
| v0.12 | 知识库前端、检索/问答、节点配置和结果展示 | [release-v0.12](../release-v0.12.md)、[路线](../v0.12/atomic8-integration-release.md) |
| v0.13 | Engineering Hardening（工程加固），架构、配置、部署、观测、恢复、安全、全栈演示与发布 | [v0.13 roadmap](../v0.13/roadmap.md)、[正式 Release](https://github.com/WmsL2/agentforge/releases/tag/v0.13.0) |
| v0.14 | 合成客服与退款业务验证，按八个 Atomic 推进 | [v0.14 roadmap](../v0.14/roadmap.md)、[当前状态](current-state.md) |
| v0.15 及以后 | 待维护者决定 | 后续设计及批准后登记 |

长期能力与已有实现的边界以[架构决定](architecture-decisions.md)为准。

## 标签和正式发布

当日公开 Release 列表在一页内返回下列十项，均有 published_at（发布时间）。时间采用 API 原始 UTC。已有本地和远端标签 v0.1.0 至 v0.13.0；v0.1.0、v0.3.0、v0.4.0 未列入该公开 Release 列表，发布对象状态记为待核验。[GitHub Release 列表](https://github.com/WmsL2/agentforge/releases)

| Release | 对象 ID | published_at（UTC） | 本轮核验 |
| --- | --- | --- | --- |
| [v0.13.0](https://github.com/WmsL2/agentforge/releases/tag/v0.13.0) | 471993973 | 2026-12-07T08:26:35Z | 已公开，draft=false |
| [v0.12.0](https://github.com/WmsL2/agentforge/releases/tag/v0.12.0) | 456516799 | 2026-11-24T09:05:39Z | 已公开，draft=false |
| [v0.11.0](https://github.com/WmsL2/agentforge/releases/tag/v0.11.0) | 449453137 | 2026-11-18T02:36:11Z | 已公开，draft=false |
| [v0.10.0](https://github.com/WmsL2/agentforge/releases/tag/v0.10.0) | 432407793 | 2026-11-03T07:56:13Z | 已公开，draft=false |
| [v0.9.0](https://github.com/WmsL2/agentforge/releases/tag/v0.9.0) | 423802285 | 2026-10-26T02:26:21Z | 已公开，draft=false |
| [v0.8.0](https://github.com/WmsL2/agentforge/releases/tag/v0.8.0) | 405456542 | 2026-10-07T06:40:48Z | 已公开，draft=false |
| [v0.7.0](https://github.com/WmsL2/agentforge/releases/tag/v0.7.0) | 392360082 | 2026-09-20T08:14:30Z | 已公开，draft=false |
| [v0.6.0](https://github.com/WmsL2/agentforge/releases/tag/v0.6.0) | 389678494 | 2026-09-16T06:19:39Z | 已公开，draft=false |
| [v0.5.0](https://github.com/WmsL2/agentforge/releases/tag/v0.5.0) | 387770263 | 2026-09-13T02:31:10Z | 已公开，draft=false |
| [v0.2.0](https://github.com/WmsL2/agentforge/releases/tag/v0.2.0) | 381825021 | 2026-09-03T07:38:20Z | 已公开，draft=false |

v0.13.0 远端 annotated tag（附注标签）对象为 4d11a351a9e4c02d19ca0fed2a373f90ef6c0689，解析提交为 17e54d6b31634d5fb2354c7c979ac24d1915a726，与 Release 的身份记录一致。README 和 release-v0.13.md 中的准备期 PENDING/BLOCKED 为当时报告，当前索引采用更晚的正式 Release 证据。v0.14 的公开 Release 尚未列出，当前按开发线登记。[v0.13 Release](https://github.com/WmsL2/agentforge/releases/tag/v0.13.0)

## v0.14 固定八阶段

| Atomic | 既定目标 | 当前证据及后续边界 |
| --- | --- | --- |
| 1 | 能力审计与 Demo 设计 | [历史能力审计](../v0.14/atomic1-capability-audit.md)；逐次关闭批准待完整迁入 |
| 2 | 隔离 Demo 业务环境 | [实施记录](../v0.14/atomic2-business-environment.md)，main CI #249 实际数据库生命周期验收通过 |
| 3 | 业务工具、MCP、退款防护 | [集成记录](../v0.14/atomic3-integration-acceptance.md)，main CI #249 工具验收通过 |
| 4 | 知识与业务工作流、申请准备 | [实施记录](../v0.14/atomic4-knowledge-business-workflow.md)，main CI #249 原工作流验收通过 |
| 5 | 审批、恢复及幂等 | Slice 1 已合并，Slice 2 已关闭；整体尚未关闭，Slice 3 未授权 |
| 6 | Demo 体验及角色差异、真实全栈验收 | 保留路线，开始阶段待授权 |
| 7 | 作品集、架构图、源码导读与面试讲解 | 保留路线，内容以已验证事实为据，开始待授权 |
| 8 | v0.14 集成、安全与正式发布 | 保留路线，发布及风险批准另行决定 |

Atomic 5 的目标仍包含实际退款执行授权、恢复后的业务幂等和适用业务场景的完整验收。Slice 2 已批准绑定和恢复路径继续保持 Refund Guard 默认拒绝，后续具体切片按详细设计授权。[既定路线](../v0.14/roadmap.md) · [Slice 2 关闭](../v0.14/atomic5-slice2-closure.md)

当前文档任务 Project Context Persistence（项目上下文持久化）获批九文件本地实施，处于待实施审查状态。该任务的批准见 AUTH-005。[授权记录](authorization-log.md)
