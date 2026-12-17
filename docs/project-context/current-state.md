# 当前项目状态

本页核验日期为 2026-12-17（Asia/Shanghai）。下面的基线是已存在的合并提交，本轮文档变更处于本地实施完成、等待实施审查阶段。

| 必填字段 | 当前值 |
| --- | --- |
| as_of | 2026-12-17 |
| active_version | v0.14 开发线；最新公开 Release 为 v0.13.0 |
| baseline_main_commit | 6e725aa106cf29dd4627f78990989b71842a05c2 |
| reviewed_head | 815ac063b7ce5f1773d083cdf42a70daeb7a772a，Slice 2 已验收 HEAD |
| main_tree | 8f82a6b7fa8770c04cdbabb85d41c8bc205302e6 |
| current_atomic | 业务路线为 Atomic 5，整体尚未关闭；当前授权任务为 Project Context Persistence（项目上下文持久化） |
| current_slice | Atomic 5 Slice 2 已关闭；当前文档任务独立于 Slice 3 |
| slice_status | Slice 1 已合并，Slice 2 CLOSED / PASS，Slice 3 未授权 |
| evidence | PR #57、PR CI #248、Main CI #249、Slice 2 关闭报告及 AUTH-005 |
| pending_authorizations | 本轮实施审查，其后分支/commit/push（提交/推送）和合并分别待批准 |
| next_allowed_action | 形成并交付本轮核验、实施报告、完整差异及哈希清单后停止，等待实施审查 |

来源为本地 Git、实时远端 main 查询、GitHub PR/CI 和本会话正式批准。分支 main，暂存区在本轮开始时为空；本轮期望一处 AGENTS.md 修改、八份新增文档。接管者需重新执行只读状态核验，保留已存在的修改。[关闭报告](../v0.14/atomic5-slice2-closure.md) · [授权](authorization-log.md)

## 已关闭业务阶段

Slice 1 通过 PR #56 合并到 6e28bd7c367d3a31ecca27710dcb8102c9046754。Slice 2 的合并提交为本页 main 基线，文件树与已审查 HEAD 一致。[PR #56](https://github.com/WmsL2/agentforge/pull/56) · [PR #57](https://github.com/WmsL2/agentforge/pull/57)

Slice 2 的 PR CI #248 和 main CI #249 均 19/19 成功。业务合同为 343 + 27 + 57 + 37 项单元测试及四项真实 PostgreSQL 集成测试，共 468，失败/错误/跳过均零。本地真实 PostgreSQL 保留 NOT RUN，托管真实 PostgreSQL 为 PASS。这些是对应提交的历史验收，本轮仅文档变更。[PR CI #248](https://github.com/WmsL2/agentforge/actions/runs/49764280597) · [Main CI #249](https://github.com/WmsL2/agentforge/actions/runs/49798084945)

## 当前许可与剩余边界

本轮只获批九文件本地文档实施和证据交付，下一步为实施审查。实际退款执行授权及幂等执行仍属于 Atomic 5 后续范围；Refund Guard 默认拒绝，Slice 3 尚未授权。Atomic 6–8 继续保留既定路线，开始时另行授权。[版本路线](version-roadmap.md) · [治理](atomic-governance.md)

2026-12-15 风险决定的负责人为 WmsL2，复审期限 2026-12-22，仅限隔离开发和合成演示。47 HIGH、11 个 CVE、0 CRITICAL 是该决定列举的历史范围；扫描成功与风险处置分别登记。生产部署与正式 v0.14 发布安全批准仍等待单独决定。[原风险决定](../v0.14/security-risk-decision-2026-12-15.md)

v0.13 发布证据仍列出商业 Provider、生产 Compose、完整数据库/媒体配对恢复演练及独立最终镜像原生库链接检查等未验证事项，Windows 独立打包为 PARTIAL（部分完成）。本轮未重跑这些项目，后续如要宣称完成须补充新证据。[v0.13 Release](https://github.com/WmsL2/agentforge/releases/tag/v0.13.0)

## 历史漂移与待查证

README、release-v0.13.md 和早期 v0.14 roadmap 保留准备阶段状态。当前发布事实由已核验 Release 和远端标签解释，当前 Slice 2 状态由 PR #57 与关闭报告解释。原文按历史保留。[发布与路线索引](version-roadmap.md)

早期 Atomic 的逐次原始授权、完整关闭时间线未全部迁入。本索引以可验证合并/发布/CI 事实登记，待查证项不能自动产生新动作批准。[批准与待查证记录](authorization-log.md)
