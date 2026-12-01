# AgentForge v0.13 作品集演示

AgentForge 是企业 Agent Workflow Platform 的工程演示项目。演示重点是把 Knowledge、
业务流程和人工审批接到同一套持久化执行链上。模型端使用本机确定性 Provider，
无需付费订阅。固定向量仅用于验证调用和检索链路。

## 架构与数据

```mermaid
flowchart LR
  C[Chromium] --> N[Next.js 同源代理]
  N --> A[FastAPI]
  A --> P[PostgreSQL / pgvector]
  A --> M[私有原文件存储]
  A --> R[Redis]
  R --> W[Celery Worker]
  W --> P
  W --> D[本机 deterministic Provider]
  A --> D
```

测试账户是普通应用用户。演示通过真实 Workspace API 授予 OWNER、ADMIN 和 MEMBER
权限。数据集只有一个 `growth.txt`，内容为
`Grass carp growth is related to body length and body weight.`
查询和问答使用同一主题。页面显示的来源来自检索返回的 chunk 和 document 标识。

## 执行前提

自动化连接验证由专用 CI job `v013-atomic7-connected-demo-e2e` 执行。它使用已锁定的依赖、
Python 3.12、uv、Node.js、Bun、Chromium、现有 PostgreSQL/pgvector 和 Redis 镜像。
脚本会迁移空数据库并核对修订 `0046_add_workflow_run_actor_identity`，然后创建合成账户。

实际本机执行需要另行授权，并使用临时 POSIX 环境和空白 checkout。后端、前端和
Provider 分别绑定 `127.0.0.1:18702`、`localhost:18701`、`127.0.0.1:18703`。
前端统一使用 `http://localhost:18701`；端口预检解析并检查适用的 IPv4/IPv6 回环地址，
拒绝非回环解析及无法安全检查的端口。登录就绪必须直接返回 200 和预期登录表单，
重定向只输出脱敏分类，不自动跟随。
脚本要求一个全新的空数据库及三个空 Redis 逻辑库。现有开发 Compose 的固定容器、
持久卷和真实 dotenv 不适合作为这一演示的目标。依赖和 Chromium 已就绪、隔离服务
已由操作者单独启动后，可从仓库根目录执行以下与 CI 一致的自动化验证入口。
这些命令已做静态接口审查，本轮实际运行仍为 NOT RUN。

```sh
export AGENTFORGE_ATOMIC7_CONNECTED=1 AGENTFORGE_ENV_FILE=none ENVIRONMENT=local
export POSTGRES_HOST=127.0.0.1 POSTGRES_PORT=18704 POSTGRES_DB=agentforge_v013_atomic7_demo_verify
export POSTGRES_USER=atomic7 POSTGRES_PASSWORD=synthetic-atomic7-db
export REDIS_HOST=127.0.0.1 REDIS_PORT=18705
python3 scripts/atomic7/run.py
```

PostgreSQL 目标必须没有 public 表。Redis DB 12 用于应用，DB 13 用于 Celery broker，
DB 14 用于 result backend。所有 URL 和账号均为合成环境设定，安装依赖和服务准备
参照该 CI job。脚本拒绝活跃前端 dotenv 和已占用的应用端口。测试沿用真实登录和
HttpOnly Cookie，HTTP 测试才显式关闭 Secure。正式部署仍使用原有安全默认。

脚本退出时仅关闭它创建的进程组，并移除它创建的临时目录。CI 负责释放服务容器。
本机操作者负责处置自己创建的临时数据库和 Redis 实例。再次执行应使用一套新实例，
避免清空或复用开发数据。日志只报告阶段与状态。运行失败时从最后一个阶段判断是
迁移、Worker 注册、浏览器还是持久化断言失败，再在同样的隔离目标检查对应界面和
服务。浏览器轨迹、Cookie 和凭据不会作为资产上传。

## 5–10 分钟人工演示计划

以下是人工演示计划。现场操作需要另行授权并持续运行的隔离环境。上面的自动化
入口会在验证完成或失败后关闭其创建的服务，因此该次调用结束后无法继续现场交互。
本轮人工浏览器演示为 NOT RUN。

| 时间 | 操作与讲解 |
| --- | --- |
| 0–1 分钟 | 登录并选择 Workspace。展示后端 readiness 和 Worker 注册的区别。 |
| 1–3 分钟 | 创建 Knowledge Base，上传 growth.txt，打开解析文本与 SHA-256，下载原件。提交 index 并等待活跃 generation，然后运行 Search 和 Ask，按 document ID 与 chunk ID 追溯来源。 |
| 3–6 分钟 | 打开已验证保存的显式 Knowledge Workflow。RUN 后观察 KNOWLEDGE 检索、AGENT 输出以及 APPROVAL 处的 PAUSED。切换 ADMIN 批准，在同一 run ID 上观察恢复到 COMPLETED。 |
| 6–8 分钟 | 打开 Agent Knowledge Tool Workflow。查看绑定的 Knowledge Base、Run Inspector 显示的回答和来源，以及 TraceEvent 的 tool_completed。 |
| 8–10 分钟 | 以 MEMBER 验证审批被拒绝，再由 OWNER 撤销成员资格。已知 UUID 的会话也不能继续读取或发起 Run。介绍各验证层和待验项目。 |

连接测试用浏览器界面执行登录、Knowledge Base 创建、原件上传与下载、index、
Search、Ask、审批及结果展示。Workspace 创建、成员变更、Workflow graph 校验、
保存和异步 Run 提交使用登录浏览器关联的 Next.js 同源 API 请求。显式图为
START → KNOWLEDGE → AGENT → APPROVAL → END。Tool 图为 START → 绑定
Knowledge Base 的 AGENT → END。两张图均可在现有 editor 打开。

证据入口是 Run Inspector 的详情、Steps、Trace 和 Knowledge Agent Answer。
测试还用独立数据库会话核对 document、index job、chunk、run snapshot、
approval 和 checkpoint 时间序列。撤销成员资格后检查 Run 数量。Provider 计数只
记录请求类别，用于确认调用经过本机真实 HTTP 协议。MCP stdio 和恢复机制由各自
已存在的集成用例验证。

本阶段已实现自动化定义，连接运行仍为 **NOT RUN**。只有专用 CI 的 Chromium、
JUnit 和独立持久化断言全部执行成功后，方可将对应连接场景记录为 PASS。


## 阅读自动化 CI 证据

CI 输出结构化阶段、子进程退出码或超时、三个固定场景的结果，以及 JUnit 的
tests、failures、errors、skipped 精确计数。Playwright 返回非零时仍尝试读取
专用报告，缺失和无效报告会明确标记。独立持久化验证按 document_index、
membership_revocation、explicit_workflow、tool_workflow 和 provider_protocol 分组。
Provider 输出只含四个固定类别的计数。原始服务输出、XML 失败详情与凭据持续受抑制。

单个浏览器场景 PASS 表示该测试中的断言已执行成功。全链路验收还要求 Chromium
进程退出零、精确的三场景门禁通过，以及独立数据库验证进程与所有分组成功。
以实际 CI 输出为准。本轮只执行了离线合成报告和无需浏览器的 reporter 验证。
