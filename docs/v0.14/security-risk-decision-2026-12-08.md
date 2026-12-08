# AgentForge v0.14 — Atomic 1 Security Risk Decision Record

## 维护者决定

> “同意上述有条件风险接受方案，责任人为 WmsL2，复审期限为2026年12月15日，仅限隔离开发及合成演示环境。”

| 项目 | 记录 |
| --- | --- |
| 决定日期 | 2026-12-08 |
| 风险责任人 | WmsL2 |
| 决定 | CONDITIONAL RISK ACCEPTANCE |
| 原复审期限 | 2026-12-09 |
| 新复审期限 | 2026-12-15 |
| 覆盖范围 | 此前明确记录的 47 项 HIGH 扫描发现，涉及 11 个 CVE |
| 适用环境 | 仅限隔离开发及合成演示环境 |

## 决定基线

- 仓库为 `D:\agent_project\agentforge`，分支为 `main`。
- 合并提交为 `01a34f173c723f0410c6111f82ceef36771df829`，tree 为 `df21a3abed2da35037f180f2978b2613fe52fad2`。
- PR #50 已合并。本地 `main` 和 `origin/main` 指向同一合并提交。新增本记录前工作区及暂存区均为空。[PR #50](https://github.com/WmsL2/agentforge/pull/50)

## 风险清单

| 源包 | HIGH 发现数 |
| --- | ---: |
| util-linux | 36 |
| acl | 1 |
| ncurses | 4 |
| sqlite3 | 3 |
| systemd | 2 |
| perl | 1 |
| **合计** | **47** |

完整 CVE 编号、历史扫描记录编号与既有风险处置见 [Atomic 1 能力审计](atomic1-capability-audit.md) 和 [v0.13 发布记录](../release-v0.13.md)。

## 决定所依据的证据

- 2026-12-07 对 Debian 官方安全资料的复审已记录在能力审计中。[Atomic 1 能力审计](atomic1-capability-audit.md)
- 已提供的验收记录显示 PR CI #226 的 17/17 个适用作业通过，Main CI #227 的 18/18 个作业通过。[PR #50](https://github.com/WmsL2/agentforge/pull/50) · [Main CI #227](https://github.com/WmsL2/agentforge/actions/runs/47975951343)
- 决定所引用的最新 Docker/Trivy 扫描记录为 47 HIGH / 0 CRITICAL。[Docker and Trivy](https://github.com/WmsL2/agentforge/actions/runs/47975951343/job/147173881314)
- Python 依赖扫描原始结论为 `No known vulnerabilities found.`。[Python Security Scan](https://github.com/WmsL2/agentforge/actions/runs/47975951343/job/147173242231)

CI PASS 反映相应作业按当时配置通过。47 项 HIGH 仍记录为残余风险。本次仅持久化既有决定和证据，未重新执行扫描或联网复审。

## 接受条件

- 仅覆盖上述历史漏洞记录，限隔离开发及合成演示环境。真实生产部署不在授权范围内。
- 新增漏洞、新出现的可用修复及风险暴露范围变化均不在接受范围内。出现任一情形即须重新评估。
- P1-17 及其他未解决风险不在本决定范围内，继续按原有风险记录处理。
- 复审期限为 2026-12-15，到期不得自动延长。
- v0.14 正式发布的安全批准须另行决定。

## 治理记录

PR #50 在本风险决定及正式 Merge Authorization 之前已完成合并。这一先合并、后完成授权流程的顺序属于流程偏差。根据已提供的后续复核结论，Final Source Review、PR CI、Main CI、合并身份及本地同步均已通过。本次本地核验确认合并提交、tree 和本地分支同步状态与基线一致。

该记录作为独立的后续证据保留。历史 `PENDING` 记录原样保存，合并前授权不作追溯补记。本决定记录待核验，Atomic 1 尚未关闭。

## 状态

- Maintainer Risk Decision: APPROVED
- Risk Decision Documentation: REPORT READY FOR REVIEW
- Atomic 1 Closure: PENDING RECORD VERIFICATION
