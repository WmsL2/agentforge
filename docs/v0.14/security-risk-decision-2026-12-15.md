# AgentForge v0.14 — 2026-12-15 安全风险决定

## 维护者决定

> 同意上述有条件风险接受方案，责任人为 WmsL2，复审期限为2026年12月22日，仅限隔离开发及合成演示环境。

| 项目 | 记录 |
| --- | --- |
| Decision Date | 2026-12-15 |
| Risk Owner | WmsL2 |
| Decision | CONDITIONAL RISK ACCEPTANCE |
| Previous Review Deadline | 2026-12-15 |
| New Review Deadline | 2026-12-22 |
| Residual HIGH Findings | 47 |
| Distinct CVEs | 11 |
| CRITICAL Findings | 0 |
| Authorized Environment | 仅限隔离开发及合成演示环境 |
| Production Deployment | NOT AUTHORIZED |
| v0.14 Release Security Approval | PENDING SEPARATE DECISION |

本次决定对应 PR #55 的 Atomic 4 候选提交
`ca3254a1cc9623ca67a26f68f893dd651adb69ae`，tree 为
`b871ea3623d1a2f12ae5d675c62c6a061b76aac2`。旧记录按原文保留。
[原风险决定](security-risk-decision-2026-12-08.md) · [Atomic 4 验收](atomic4-knowledge-business-workflow.md#hosted-ci-acceptance--2026-12-15)

## 残余风险清单

| Debian 源包 | HIGH 发现数 | CVE |
| --- | ---: | --- |
| util-linux | 36 | CVE-2026-76642, CVE-2026-78408, CVE-2026-78409, CVE-2026-78410 |
| acl | 1 | CVE-2026-54369 |
| ncurses | 4 | CVE-2025-69720 |
| sqlite3 | 3 | CVE-2026-119373, CVE-2026-119374, CVE-2026-119379 |
| systemd | 2 | CVE-2026-16742 |
| perl | 1 | CVE-2026-9538 |
| **合计** | **47** | **11 个不同的 CVE** |

## 安全证据与复审限制

- 历史 Docker／Trivy 日志和 CI #242 的 Docker／Trivy 日志均记录 **47 HIGH、0 CRITICAL**。逐项比较可见扫描表中的软件包与 CVE 组合，11 个不同的 CVE 与历史清单一致，可见记录中未识别到额外组合。[历史 Docker／Trivy](https://github.com/WmsL2/agentforge/actions/runs/47975951343/job/147173881314) · [CI #242 当前 Docker／Trivy](https://github.com/WmsL2/agentforge/actions/runs/49458784354/job/152251223241)
- CI #242 的 Docker 构建与软件包验证通过，Trivy 未报告此前定向检查的 `CVE-2026-136270`。Python 依赖审计报告 `No known vulnerabilities found`。[CI #242](https://github.com/WmsL2/agentforge/actions/runs/49458784354) · [Docker 与软件包验证](https://github.com/WmsL2/agentforge/actions/runs/49458784354/job/152251223241) · [Python Security Scan](https://github.com/WmsL2/agentforge/actions/runs/49458784354/job/152250380247)
- 据本轮提供的 ChatGPT 安全复审记录，未确认新增的 Debian Trixie 官方可用修复。部分官方详情页面访问受限，索引时效性存在限制，且未直接核验全部当前 APT 候选版本。该结论仅反映复审所见，无法据此判定所有漏洞是否可修复。Codex 核对了托管 CI 证据并归档所提供的复审记录。[Debian util-linux](https://security-tracker.debian.org/tracker/source-package/util-linux) · [Debian acl](https://security-tracker.debian.org/tracker/source-package/acl) · [Debian ncurses](https://security-tracker.debian.org/tracker/source-package/ncurses) · [Debian sqlite3](https://security-tracker.debian.org/tracker/source-package/sqlite3) · [Debian systemd](https://security-tracker.debian.org/tracker/source-package/systemd) · [Debian perl](https://security-tracker.debian.org/tracker/source-package/perl)

CI 通过仅反映候选提交满足当时的检查门槛。上述 47 项 HIGH 仍为残余风险，生产环境安全批准须单独评估。

## 风险接受条件

1. 仅覆盖表中既有 47 项 HIGH 和 11 个 CVE。
2. 仅限隔离开发和合成业务演示。
3. 新漏洞必须重新审查。
4. 出现可用安全修复必须重新评估。
5. 风险暴露范围变化必须重新评估。
6. 不得降低安全门禁或新增漏洞忽略规则。
7. 不得混装不受支持的 Debian 软件包以规避扫描。
8. 到期不得自动延期。
9. P1-17 和其他未解决风险不在本决定覆盖范围内。
10. 正式 v0.14 Release 安全批准必须另行决定。
