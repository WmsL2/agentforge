# AgentForge v0.14 Security Remediation 03 — glibc

## 基线与触发证据

修正日期为 2026-12-10（Asia/Shanghai）。本地从干净的 `main` 开始，HEAD 与本地 `origin/main` 均为 `8b36082dc88c80dbbfc611233c2222ab0b57a753`，tree 为 `6dd26d6bf94f74d3fa59e26f06d043d5f10ec6de`。既有 `v0.13.0` 标签解析至 `17e54d6b31634d5fb2354c7c979ac24d1915a726`。PR #52 已合并，PR CI #232 的 18 个适用作业以及 Main CI #233 的 19 个作业通过。Atomic 2 的 PostgreSQL 生命周期和功能验收通过。[PR #52](https://github.com/WmsL2/agentforge/pull/52) · [PR CI #232](https://github.com/WmsL2/agentforge/actions/runs/48272139042) · [Main CI #233](https://github.com/WmsL2/agentforge/actions/runs/48274935521)

对比两个历史 Docker/Trivy 作业中逐条包和 CVE 的组合，Main CI #229 为 47 HIGH、0 CRITICAL、11 个不同 CVE，Main CI #233 为 49 HIGH、0 CRITICAL、12 个不同 CVE。原 47 个组合全部保留，新增的是 glibc 源包对应的两个二进制包 `libc6` 和 `libc-bin`。它们在 Trixie 运行镜像中的安装版本均为 `2.41-12+deb13u5`，扫描报告 `CVE-2026-136270`，并列出修复版本 `2.41-12+deb13u6`。#233 的历史扫描步骤使用信息性退出码，因此作业通过时仍有这些发现。[#229 Docker/Trivy 日志](https://github.com/WmsL2/agentforge/actions/runs/48009676871/job/147285044158) · [#233 Docker/Trivy 日志](https://github.com/WmsL2/agentforge/actions/runs/48274935521/job/148202934751)

## Debian 安全下限

| 发行版 | `libc6` 和 `libc-bin` 下限 | 官方依据 |
| --- | --- | --- |
| Bookworm（Debian 12） | `2.36-9+deb12u15` | [DLA-4975-1](https://security-tracker.debian.org/tracker/DLA-4975-1) · [bookworm-security 包发布记录](https://tracker.debian.org/news/1834822/accepted-glibc-236-9deb12u15-source-into-oldstable-security/) |
| Trixie（Debian 13） | `2.41-12+deb13u6` | [DSA-6693-1](https://security-tracker.debian.org/tracker/DSA-6693-1) · [trixie-security 包发布记录](https://tracker.debian.org/news/1834820/accepted-glibc-241-12deb13u6-source-into-stable-security/) |

公告和发布记录确认最低修复版本。实际安装版本由构建后的镜像验收读取。

## 实现

- `backend/Dockerfile` 扩展 builder 与 runtime 共用的 `security_base`。同一个 RUN 层完成发行版识别、安装状态查询、定向升级、复查和临时 APT 文件清理。Bookworm、Trixie 为支持范围。两个 glibc 包和 `libzstd1` 必须已安装。Trixie 的 OpenSSL 包组沿用可选规则，Bookworm 沿用原规则。运行镜像仍使用非 root 的 `appuser`。
- 升级前检查目录格式、目标包唯一性、安装状态和版本语法。使用 `dpkg --compare-versions` 选择低于各自下限的已安装包，比较返回 1 时才纳入目标，其他错误终止构建。
- APT 仅使用该发行版由 Debian archive keyring 验证的 security 源以及独立列表目录。保留 `--only-upgrade`、`--no-remove` 和更新失败即退出的规则。APT 可以解析兼容依赖并采用更新的安全版本。显式 glibc 目标为 `libc6` 和 `libc-bin`。
- 重新查询包状态，要求必需包仍存在、满足下限且版本未下降。保留 `libzstd1` 和适用 OpenSSL 的下限、安装状态及防降级检查，并继续输出 `security package verified` 日志。

## 离线验证

使用现有 `backend/.venv` 运行 `tests/core/test_deployment_contract.py`，**95 项通过、0 失败、0 错误、0 跳过**。完整运行包含既有 73 项和新增 22 个 glibc 场景。测试从实际 Dockerfile 提取 Shell。包管理命令和清理使用替身，测试 Shell 的 PATH 限于临时包装命令目录。

新增场景覆盖两个发行版的合规及待升级状态、单包和双包定向选择、更高版本及更新候选、必需包缺失、重复和不一致库存、畸形记录、非法版本和异常比较返回、APT 两阶段失败、升级后版本仍低于下限、包移除、依赖引发的降级、与 libzstd1 和 OpenSSL 联合修正，以及不支持的发行版。授权 Python 文件的 Ruff lint、Ruff format check、Python AST、Dockerfile POSIX Shell 语法、CI YAML 和内嵌 Shell 语法，以及 `git diff --check` 均通过。

## PR 与 Main CI 验收

- 在现有 `docker` 作业增加面向 `main` 的普通 PR 条件，保留 main push 条件和 `lint`、`test` 依赖。作业使用只读仓库权限，checkout 不保留凭据，镜像只加载到临时 runner，不发布。仍有 19 个作业定义。Atomic 2 的 108 项单测和 1 项 PostgreSQL 生命周期验收保持原样。
- 使用 Buildx 拉取当前基础镜像并通过 `no-cache-filters: security_base` 重新执行共享层。构建默认运行镜像，并以 `PYTHON_IMAGE=python:3.12-slim-bookworm` 单独构建 `security_base`。两个隔离容器均关闭网络和 healthcheck，用于检查 Debian 身份、包版本和 Python。默认运行镜像额外核对 `appuser` 身份，Bookworm 检查仅覆盖共享层。[Buildx 缓存控制](https://docs.docker.com/reference/cli/docker/buildx/build/#ignore-build-cache-for-specific-stages---no-cache-filter)
- 保留默认运行镜像的 HIGH/CRITICAL 表格。另在干净临时目录对同一镜像执行无严重级别过滤的 Trivy JSON 漏洞扫描，清除外部配置环境且使用空忽略文件。门槛核对报告结构、实际镜像 ID、受支持的 Debian OS 扫描和两个 glibc 包的库存。报告缺失、格式不符、扫描失败或出现 `CVE-2026-136270` 均使作业失败。剩余发现按实际结果报告，不以恰好剩余 47 项作为通过条件。[Trivy JSON 报告格式](https://trivy.dev/docs/latest/guide/configuration/reporting/)

## 治理与剩余验证

根据本轮任务记录，PR #52 在 Atomic 2 正式 Merge Authorization 流程完成前已合并。此处保留该顺序偏差和之后确认的功能验收证据。历史记录保持原样，本记录不追溯补授授权。

既有 47 项 HIGH 的条件接受继续限于隔离开发和合成演示环境，责任人为 WmsL2，复审期限为 2026-12-15。新增发现、可用新修复或暴露范围变化须另行复审。[既有条件接受决定](security-risk-decision-2026-12-08.md)

待审查并单独授权后，由 GitHub CI 完成真实默认镜像构建、Bookworm 共享层兼容性验证和目标 CVE 扫描。离线 harness 未验证安全仓库的实际候选、glibc 依赖解析或安装结果。若 CI 证明其他已安装的 glibc 二进制包需要额外策略，应先记录依赖证据再评审范围。Atomic 2 功能验收为 PASS，正式关闭仍为 BLOCKED。

- Real Docker Image Verification: NOT RUN
- Target CVE Verification: NOT RUN
- Final Source Review: PENDING
- Commit Authorization: NOT GRANTED
- Merge Authorization: NOT GRANTED
