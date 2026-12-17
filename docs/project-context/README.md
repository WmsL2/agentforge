# AgentForge 项目上下文

本目录将已批准方向、架构约束、版本路线和阶段授权关联到可核验来源。核验日期为 2026-12-17，源码基线为 main `6e725aa106cf29dd4627f78990989b71842a05c2`。本目录处于本地实施完成、等待实施审查阶段。

## 接管顺序

1. 阅读 [AGENTS.md](../../AGENTS.md) 和[当前状态](current-state.md)，明确目标、真实基线和下一允许动作。
2. 阅读[永久 Atomic 规范](atomic-governance.md)与[授权记录](authorization-log.md)，核对本轮动作是否获批。
3. 按任务阅读[项目方向](project-direction.md)、[架构决定](architecture-decisions.md)、[版本路线](version-roadmap.md)及对应阶段设计、报告。
4. 只读检查分支、HEAD、暂存区、工作区和相关远端对象，再执行获批工作。未提交实现按实际状态保留。

## 证据与冲突处理

授权按当前明确用户指令及适用正式批准记录核对；实现能力按实际源码及 Git/CI 对象核对；当前索引指向带日期的历史报告。会话摘要只提供检索线索。用户决定授权，源码和验收证明实现及测试结果，分别登记。

每项当前事实附来源、适用提交和核验日期。源码基线统一为本页 SHA，某项历史来源另列其原提交。实现、合并、验收、发布、生产批准各有状态。PASS 表示对应合同通过，FAIL 表示失败，BLOCKED 表示具体依赖阻塞，NOT RUN 表示未执行。缺少证据时保持待核验。

发现冲突时记录具体对象、时间和影响。旧报告保留历史正文，在当前索引解释较晚的证据。只阻塞依赖该差异的写操作。敏感配置和凭据留在既有安全存储中，文档只保存脱敏身份。

## 索引维护

| 文档 | 作用 | 更新时机 |
| --- | --- | --- |
| [project-direction](project-direction.md) | 产品方向与长期目标 | 维护者批准方向变更后 |
| [architecture-decisions](architecture-decisions.md) | 决定、约束、实现入口 | 对应设计与源码变更获批后 |
| [version-roadmap](version-roadmap.md) | 全版本能力演进与后续路线 | 版本/阶段验收或发布事实变化时 |
| [current-state](current-state.md) | 当前基线、阶段、门禁 | 获批实施、审查、推送、合并后 |
| [atomic-governance](atomic-governance.md) | 十八步规范 | 用户明确调整流程后 |
| [authorization-log](authorization-log.md) | 批准与流程偏差 | 每个批准、执行结果或纠正事件后 |
| [Slice 2 关闭报告](../v0.14/atomic5-slice2-closure.md) | 已关闭阶段证据 | 以历史快照保留 |

文档更新纳入对应阶段白名单和审查。状态记录已知前序基线与 PR，提交对象生成后通过审查证据关联；每次独立写操作按授权执行。当前八份新增文档及 AGENTS.md 导航共九文件，批准记录见 AUTH-005。
