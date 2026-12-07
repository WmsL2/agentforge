# AgentForge

Enterprise Agent Workflow Platform

中文：企业级 Agent 工作流平台。

> AgentForge 使用成熟的 FastAPI + Next.js 全栈工程能力作为 Web Engineering Foundation。当前开发线的 Backend、Frontend 与运行时展示元数据统一为 v0.13.0，状态为发布准备，尚未发布。正式发布状态以仓库 Tag 和 GitHub Release 为准。

---

## 项目定位

AgentForge 的目标不是简单封装一个聊天机器人，而是构建面向企业场景的 Agent 工作流平台。

v0.1 建设并验证了稳定的工程基础，包括：

- FastAPI Backend
- Next.js Frontend
- PostgreSQL
- SQLAlchemy
- Alembic
- JWT Authentication
- Redis
- Celery
- Docker
- Test / CI 基础能力

## Release boundaries

- **v0.1 — Foundation:** FastAPI, Next.js, PostgreSQL, Redis, authentication,
  Docker, Celery, and the Repository + Service baseline.
- **v0.2 — Workflow Core:** workflow definitions, DAG validation, persistence,
  deterministic execution, run lifecycle, and run history API.
- **v0.3 — Agent Runtime Integration:** `AGENT` nodes, Agent Runtime contracts,
  dispatching, LangGraph runtime execution, generic OpenAI-compatible runtime
  configuration, production DI, PostgreSQL E2E, and opt-in live smoke coverage.
- **v0.4 — Tool Platform:** framework-independent Tool contracts, JSON Schema
  validation, `ToolExecutor` SPI, `ToolRegistry`, native callable execution,
  `ToolExecutionService`, production composition, LangGraph adaptation, and
  Agent tool calling.
- **v0.5 — MCP Integration & Tool Discovery:** framework-independent MCP
  contracts, stdio discovery and registration, MCP execution, lifecycle
  composition, registry read surface, and dynamic LangGraph tool binding.
- **v0.6 — Durable Execution & Human-in-the-Loop:** durable workflow runs,
  append-only checkpoints, checkpoint-aware resume, immutable definition
  snapshots, `APPROVAL` interruption and decision APIs, resolution checkpoints,
  and real PostgreSQL restart recovery verification.
- **v0.7 — Execution Observability:** `RunStep` execution-attempt summaries,
  append-only `TraceEvent` history, the `WorkflowExecutionObserver` boundary,
  a durable SQLAlchemy observer, fail-open observation, node/agent/tool/approval
  lifecycle traces, authenticated Steps and Trace query APIs, and PostgreSQL
  restart/crash verification.
- **v0.8 — Workspace & RBAC:** Workspace persistence and membership, OWNER /
  ADMIN / MEMBER roles, `WorkspacePermission`, non-null Workflow workspace
  scope, Workspace-scoped CRUD/run/observability/approval authorization,
  404 anti-enumeration for non-members, and opt-in PostgreSQL security proofs.
- **v0.9 — Background Execution & Recovery:** asynchronous run submission,
  Celery background execution, PostgreSQL claim / lease / fencing, recovery
  scanning, asynchronous approval resume, and real PostgreSQL / Redis / Celery
  E2E proof gates.
- **v0.10 — Workflow Frontend:** cookie-authenticated frontend
  API integration, Workspace and Workflow management, a React Flow canvas,
  node configuration, saved-revision execution, Run Inspector, human approval,
  and controlled-API Chromium integration coverage. Publication status is
  determined by the repository's tags and GitHub Releases, not this description.

## v0.13 — Engineering Hardening

中文：工程加固。本版本面向 Agent 工程实践、求职作品集、技术演示和面试准备，
沿用成熟 Web Engineering Foundation 与自研 Agent Platform Core 的边界，
保留 Workflow、Agent Runtime、Tool/MCP、Workspace 和 Knowledge 的已有架构。

- Architecture Audit（架构审查）：追踪 30 项原始问题及各验证层的交付边界。
- Configuration & Secrets（配置与密钥管理）：显式生产配置、密钥校验、URL 编码及一致的 Celery 配置。
- Deployment Infrastructure（部署基础设施）：共享版本化后端镜像、迁移成功门禁及项目资源隔离。
- Operational Observability（运行可观测性）：分层健康检查、请求关联、受保护指标和有限范围的日志脱敏。
- Reliability & Recovery（可靠性与恢复）：复用 claim/lease/fencing、检查点恢复及安全文件清理边界，提供配对恢复指引。
- Security Hardening（安全加固）：认证与 Workspace 授权、私有文件及输入资源边界；libzstd1 目标修复已在 Main CI #220 的构建与扫描范围内验证。
- Full-stack Integration & Demo（真实全栈集成与演示）：历史 CI 已通过真实登录、Knowledge、Workflow 审批恢复和确定性 Provider HTTP 链路验证。

Atomic 8 实现已通过 [PR #47](https://github.com/WmsL2/agentforge/pull/47) 合并；
[PR CI #219](https://github.com/WmsL2/agentforge/actions/runs/47091006012) 成功，
[Main CI #220](https://github.com/WmsL2/agentforge/actions/runs/47092921400) 18/18 jobs 成功。
收尾文档已通过 [PR #48](https://github.com/WmsL2/agentforge/pull/48) 集成；
[Main CI #222](https://github.com/WmsL2/agentforge/actions/runs/47305666591) 18/18 jobs 成功，仍报告 53 HIGH / 0 CRITICAL。
其中 6 条既有 OpenSSL 记录由 fix_deferred 变为 fixed（已有修复版本，镜像仍安装旧版本）。
RF-02 为 trixie 的 libssl3t64、openssl、openssl-provider-legacy 增加 3.5.10-1~deb13u1 定向升级及最终检查，
保留 bookworm/trixie 各自 libzstd1 契约；bookworm 不受这两个特定 CVE 影响，不套用 trixie OpenSSL 要求。
依据 [DSA-6682-1](https://security-tracker.debian.org/tracker/DSA-6682-1)，当前状态为 **SOURCE REMEDIATION IMPLEMENTED — IMAGE VERIFICATION PENDING**。
这 6 条新可修复记录不在此前延期批准范围内，发布仍 BLOCKED；47 HIGH 仅是它们消失且其他发现不变时的预期值。
当前为 **Release preparation — NOT RELEASED**，RF-02 本地候选仍待审查及未来实际 CI。
历史 #218 扫描为 54 HIGH / 0 CRITICAL；#220 为 53 HIGH / 0 CRITICAL，指定 libzstd1/CVE 记录已消除。
2026-12-03 维护者曾对当时枚举的剩余 53 条批准有条件、限时延期，负责人 WmsL2，正式发布前复核且最迟 2026-12-09；
不覆盖新漏洞、新修复、变化环境或自动延期，不能将 CI 成功等同于无漏洞或生产认证。
实际生产 Compose、商业 Provider smoke 和配对恢复演练仍未完成；它们不作为默认
作品集发布门槛，但须如实保留状态。参见 [v0.13 发布准备](docs/release-v0.13.md)、
[演示指引](docs/demo.md)、[完整集成记录](docs/v0.13/atomic8-integration-release.md)
及 [安全边界](docs/security.md)。

## v0.12 — Knowledge Frontend

v0.11 提供 Knowledge backend 与 RAG 执行能力；v0.12 将已有后端能力接入浏览器，
不替换 Agent Platform Core、Workflow Engine 或持久化执行模型。

- Workspace 范围内的知识库 CRUD、私有文档上传、解析预览、原文件下载与删除。
- 索引任务提交、状态轮询、重建确认，以及失败重建仍保留旧有效索引的展示。
- Search 与单轮 Knowledge Agent Ask，显示真实检索结果、回答及后端 Sources。
- React Flow Knowledge 节点和可选 Agent Knowledge Binding，保留 Draft / Apply /
  服务端 Validate-before-Save 与 revision conflict 保护。
- 根据 Run 的 definition_snapshot 展示 Knowledge / Agent 执行结果，保留 Raw JSON，
  隔离认证会话、延迟响应及已确认 403/404 后的缓存正文。
- 新增浏览器集成测试使用真实页面与受控 HTTP fixtures；它们不等于真实全栈 Staging 验证。

**v0.12.0 已于 2026-11-24 正式发布**，参见
[GitHub Release](https://github.com/WmsL2/agentforge/releases/tag/v0.12.0)。
[v0.12 发布准备历史记录](docs/release-v0.12.md) 与
[Atomic 8 集成记录](docs/v0.12/atomic8-integration-release.md) 保留当时的验证、未执行项目和发布检查清单。
Web Engineering Foundation 与自研 Agent Platform Core 的边界保持不变。

## v0.10 — Workflow Frontend

v0.10 brings the existing Workspace, Workflow, execution and approval backend
contracts into the Next.js application without replacing the durable execution
model introduced in v0.6-v0.9.

- Same-origin Next.js API routes proxy Workspace, Workflow, Run, Steps, Trace
  and Approval calls to FastAPI using the authenticated cookie session.
- Workspace and Workflow screens support Workspace selection, membership and
  role administration, Workflow CRUD and role-aware destructive controls.
- The React Flow editor adapts `WorkflowGraph` without changing its business
  schema, validates graph rules, preserves saved revisions and protects dirty
  graphs and unapplied node drafts.
- Node configuration covers VALUE, AGENT and APPROVAL data with JSON numeric
  safety and explicit Apply semantics.
- The execution panel submits input against the saved Workflow revision, shows
  Run history, Steps and Trace data, and exposes pending approval decisions only
  to trusted OWNER / ADMIN memberships.
- Browser integration coverage uses real Chromium and real Next.js components
  with controlled Workflow API responses. It is distinct from the backend CI
  jobs that use real PostgreSQL, Redis and Celery.

See the [v0.10 Release Notes](docs/release-v0.10.md) for the reviewed
scope, verification matrix, known limitations and deployment checks.

## v0.9 — Background Execution & Recovery

v0.9 keeps the v0.6 durable checkpoint model and v0.8 Workspace RBAC boundary,
then adds safe background execution for accepted runs. A worker must atomically
obtain a PostgreSQL-issued claim token, generation and lease before it writes
state. Fencing rejects stale holders after expiry or takeover. Recovery scanning
uses bounded, fair `FOR UPDATE SKIP LOCKED` selection and may redeliver work;
this is at-least-once dispatch, not exactly-once external side effects.

- `POST /runs/async` commits a PENDING run before publishing it to Celery.
- Approved asynchronous approvals commit their decision and resolution
  checkpoint before dispatch; a publication failure returns a safe error while
  preserving the recoverable database state.
- PostgreSQL-backed CI verifies Claim / Lease / Fencing, recovery behavior, and
  Atomic 5 and Atomic 6 Redis/Celery flows with isolated disposable services.
- Run snapshots and append-only checkpoints remain the recovery truth; current
  Workflow edits never rewrite an existing Run definition.

Read [Durable Execution & Human-in-the-Loop](docs/durable-execution.md) for the
durability contract and [v0.9 Release Notes draft](docs/release-v0.9.md) for
configuration and deployment checks.

## v0.8 — Workspace & RBAC

v0.8 introduced the Workspace RBAC boundary retained by v0.9. Authentication
establishes identity; Workspace membership and role-derived permissions
authorize resource access. A global application admin does not bypass Workspace
membership.

```text
WorkflowRun
├── WorkflowCheckpoint — recovery truth
├── RunStep            — one NodeExecutor execution attempt
└── TraceEvent         — append-only execution history
```

- Checkpoints decide where recovery resumes. RunSteps and TraceEvents explain
  what happened, but never schedule resume work.
- The SQLAlchemy observer records node lifecycle events and agent, tool, and
  approval lifecycle facts in independent short transactions. Observation is
  fail-open for workflow execution.
- Authenticated APIs expose ordered execution history:
  `GET /api/v1/workflows/{workflow_id}/runs/{run_id}/steps` and
  `GET /api/v1/workflows/{workflow_id}/runs/{run_id}/trace`.
- Workflow `workspace_id` is the non-null resource scope; nullable `user_id`
  records creator provenance only.
- PostgreSQL restart/crash integration tests prove cross-connection durability,
  no duplicate completed attempts, sequence continuation, and the permitted
  stale `RUNNING` RunStep after a process crash.

Read [Execution Observability](docs/execution-observability.md) for the full
contract and [Durable Execution & Human-in-the-Loop](docs/durable-execution.md)
for the v0.6 recovery contract.

## v0.6 — Durable Execution & Human-in-the-Loop

- `WorkflowRun` has an explicit durable lifecycle, while an append-only
  `WorkflowCheckpoint` records the completed-node set and exact resume point.
- Every successful node persists run state plus a checkpoint and commits before
  the engine schedules the next node. Checkpoint is the recovery source of truth.
- `APPROVAL` interrupts execution: the run becomes PAUSED, an interruption
  checkpoint and PENDING `ApprovalRequest` are durably committed, and the
  approval node is not yet completed.
- Approve writes APPROVED state and a resolution checkpoint before
  `WorkflowEngine.resume()` continues downstream; reject cancels the paused run
  without executing downstream work.
- `definition_snapshot` preserves the exact workflow revision used by a run,
  even if the current workflow definition is later edited.

```text
WorkflowDefinition
  -> WorkflowEngine -> node execution -> successful node
  -> Run state + Checkpoint -> COMMIT -> next node
```

```text
APPROVAL node -> INTERRUPTED -> Run PAUSED -> interruption checkpoint
  -> ApprovalRequest(PENDING) -> COMMIT

Human Approve -> ApprovalRequest(APPROVED) -> resolution checkpoint -> COMMIT
  -> Engine.resume() -> continue downstream
```

Detailed documents: [Workflow Core](docs/workflow-core.md),
[Agent Runtime](docs/agent-runtime.md), and
[Tool Platform / MCP](docs/tool-platform.md), and
[Durable Execution & Human-in-the-Loop](docs/durable-execution.md).

### Crash recovery

After a service process ends, Python objects disappear but PostgreSQL durable
state remains. A new Session, Engine, and Service can deserialize the
`WorkflowRun`, its `definition_snapshot`, and the latest `WorkflowCheckpoint`
to resume without re-running completed nodes. v0.6 provided these recovery
primitives and real PostgreSQL restart tests. v0.9 now supplies the automatic
recovery scanner and background worker while preserving this recovery model.

### v0.6 historical non-goals

At the v0.6 boundary, automatic recovery scanning, a background workflow worker
and Workspace/RBAC had not yet shipped. v0.7 added RunStep and Trace history,
v0.8 added Workspace/RBAC, and v0.9 added the scanner and background worker.
Retry or timeout frameworks, conditional/loop/parallel execution, a Workflow
TOOL Node or tool-call approval, LangGraph internal durable-thread integration,
token/cost accounting, an observability dashboard, a frontend Workflow Editor,
and MCP HTTP/OAuth remain outside v0.9.

```text
Observability Dashboard / Telemetry / Token and Cost Accounting
Tool Policy and Workflow TOOL Node
Retry / Timeout / Idempotency
Condition / Loop / Parallel
Frontend Workflow Editor
MCP HTTP / OAuth
```

Future model-construction extraction may be considered only if the current
`LangGraphAgentRunner` model-factory seam gains broader responsibilities.

---

## 技术栈

| 模块 | 技术 |
|---|---|
| Backend | FastAPI + Pydantic v2 |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| Migration | Alembic |
| Authentication | JWT + Refresh Token + API Key |
| Cache / Broker | Redis |
| Background Tasks | Celery |
| Frontend | Next.js 15 + React 19 |
| Language | TypeScript |
| Styling | Tailwind CSS |
| AI Framework Reference | LangGraph |
| Container | Docker / Docker Compose |
| Python Package Manager | uv |
| Frontend Package Manager | Bun |

---

## 开发环境要求

| 工具 | 建议版本 |
|---|---|
| Docker | Desktop / Engine 24+ |
| Python | 3.12 |
| uv | 最新稳定版 |
| Bun | 1.x |
| Node.js | 22.x |
| Git | 2.x |
| GNU Make | 4.x |

Windows 环境下，由于 Makefile 中部分命令依赖 Bash，推荐使用 Git Bash 或 WSL2。

如果需要在 PowerShell 中执行 Makefile，可以使用：

```powershell
& "D:\Tool\Git\Git-2.41.0.3-64\Git\bin\bash.exe" -lc "cd /d/agent_project/agentforge && make <target>"
```

例如：

```powershell
& "D:\Tool\Git\Git-2.41.0.3-64\Git\bin\bash.exe" -lc "cd /d/agent_project/agentforge && make dev"
```

---

## 本地开发运行方式

AgentForge 日常开发采用混合运行模式：

```text
Docker
├── FastAPI Backend
├── PostgreSQL
├── Redis
├── Celery Worker
├── Celery Beat
└── Flower

Host
└── Next.js Frontend
```

Backend Stack 由根目录：

```text
docker-compose.yml
```

统一管理。

Backend application source 通过 bind mount 挂载到 Backend 和 Celery Container 中。

Uvicorn 开启 reload，因此普通：

```text
backend/app/*
```

源码修改后通常不需要重新构建 Docker Image。

Frontend 日常开发直接在 Host 上运行：

```bash
bun run dev
```

这样可以保证浏览器始终运行当前 Working Tree 中最新的 Frontend 源码。

`docker-compose.frontend.yml` 仅用于 Frontend Container Verification，不作为日常 Frontend 开发方式。

---

## 为什么 Frontend 日常开发不运行在 Docker 中？

Frontend Dockerfile 在 Build 阶段会复制源码：

```text
Frontend Source
        ↓
docker build
        ↓
Docker Image
```

假设：

```text
上午构建 Frontend Image
        ↓
下午修改 frontend/src
        ↓
仍然运行上午的 Container
```

那么浏览器看到的仍可能是旧代码。

这会造成：

```text
Local Source
        ≠
Running Frontend
```

为了避免 Stale Frontend Image，日常 Frontend 开发统一使用：

```bash
bun run dev
```

---

## 首次启动

在项目根目录执行：

```bash
make bootstrap
```

`make bootstrap` 会完成：

1. 构建 Backend Docker Image；
2. 启动 Backend Stack；
3. 启动 PostgreSQL；
4. 启动 Redis；
5. 启动 Celery Worker；
6. 启动 Celery Beat；
7. 启动 Flower；
8. 等待 PostgreSQL Ready；
9. 执行 Alembic Migration；
10. 创建默认开发管理员（如果不存在）。

然后打开第二个终端启动 Frontend：

```bash
make frontend-dev
```

或者：

```bash
cd frontend
bun run dev
```

---

## 日常启动

启动 Backend Stack：

```bash
make dev
```

启动 Frontend：

```bash
make frontend-dev
```

或者：

```bash
cd frontend
bun run dev
```

---

## 本地服务地址

| 服务 | 地址 |
|---|---|
| Frontend | <http://localhost:3000> |
| Backend API | <http://localhost:8000> |
| Swagger Docs | <http://localhost:8000/docs> |
| Flower | <http://localhost:5555> |
| PostgreSQL | `localhost:5432` |
| Redis | `localhost:6379` |

---

## 常用开发命令

```bash
make dev
make frontend-dev
make dev-down
make dev-logs
make dev-restart-workers
make dev-rebuild
```

### `make dev`

负责：

```text
启动 Docker Backend Stack
        ↓
等待 PostgreSQL Ready
        ↓
执行 Alembic Upgrade
```

普通：

```text
backend/app/*
```

源码已经通过 bind mount 挂载到 Container，因此通常不需要重新 Build Image。

---

### `make frontend-dev`

执行：

```bash
cd frontend && bun run dev
```

这是 AgentForge 日常 Frontend 开发的标准方式。

---

### `make dev-restart-workers`

Celery 不会像 Uvicorn 一样自动重新加载 Python Module。

因此修改：

```text
Celery Task
Worker Logic
Background Task
```

以后执行：

```bash
make dev-restart-workers
```

它会重启：

```text
celery_worker
celery_beat
flower
```

---

### `make dev-rebuild`

如果修改以下内容：

```text
backend/pyproject.toml
backend/uv.lock
backend/Dockerfile
Python Dependencies
System Dependencies
```

执行：

```bash
make dev-rebuild
```

这类内容属于 Docker Image Build Layer，不能单靠 bind mount 更新。

---

## Frontend Container 验收

Frontend Docker 仅用于验证生产风格 Container 是否可以正常构建和运行。

首先停止：

```bash
bun run dev
```

确保：

```text
localhost:3000
```

没有被本地 Next.js 占用。

然后执行：

```bash
make docker-frontend
```

该命令会：

```text
Current Frontend Source
        ↓
Fresh Docker Build
        ↓
Force Recreate Container
        ↓
localhost:3000
```

验收完成后：

```bash
make docker-frontend-down
```

不要长期保留 Frontend Verification Container。

---

## 为什么删除 `docker-compose.dev.yml`？

以前项目同时存在：

```text
docker-compose.yml
docker-compose.dev.yml
```

两份 Backend Development Compose。

两份长期独立维护容易产生：

```text
Configuration Drift
```

例如：

```text
docker-compose.yml
已经修改 WebSocket 配置

docker-compose.dev.yml
仍然保留旧配置
```

最终可能导致：

```text
不同启动命令
        ↓
不同运行环境
```

因此 AgentForge v0.1 开始统一：

```text
docker-compose.yml
        ↓
Single Backend Development Compose
```

不再维护单独的：

```text
docker-compose.dev.yml
```

---

## 当前开发运行环境

| 服务 | 开发运行方式 | 端口 |
|---|---|---:|
| Next.js Frontend | Host / Bun | 3000 |
| FastAPI Backend | Docker | 8000 |
| PostgreSQL | Docker | 5432 |
| Redis | Docker | 6379 |
| Flower | Docker | 5555 |
| Celery Worker | Docker | - |
| Celery Beat | Docker | - |

---

## 停止开发环境

停止 Backend Docker Stack：

```bash
make dev-down
```

该操作不会删除 Named Volume。

因此 PostgreSQL 数据仍然保留。

---

## 清空本地 Docker 数据

只有明确需要重新初始化本地环境时才执行：

```bash
make docker-clean
```

这个命令会删除：

```text
PostgreSQL Volume
Redis Volume
Uploaded File Volume
Containers
Networks
```

也就是说：

**本地数据库数据会被删除。**

日常开发不要因为普通 Container 错误就执行：

```bash
docker compose down -v
```

---

## Backend 本机调试

如果需要 IDE Debug 或 Breakpoint，可以让 Backend 在 Host 上运行。

首先停止 Docker Backend：

```bash
make dev-down
```

只启动 PostgreSQL 和 Redis：

```bash
docker compose up -d db redis
```

安装 Backend Dependency：

```bash
make install
```

执行 Migration：

```bash
make db-upgrade
```

运行 Backend：

```bash
make run
```

注意不要同时运行：

```text
Docker FastAPI
+
Local FastAPI
```

否则都会尝试占用：

```text
8000
```

端口。

---

## Backend 架构分层

主要调用链：

```text
API Route
    ↓
Service
    ↓
Repository
    ↓
SQLAlchemy Model
    ↓
PostgreSQL
```

### API Route

负责：

- HTTP Request / Response
- Dependency Injection
- 参数接收
- 调用 Service

不负责复杂业务逻辑。

### Service

负责：

- Business Logic
- Business Rule
- 权限判断
- 调用多个 Repository
- Domain Exception

### Repository

负责：

- SQLAlchemy Query
- CRUD
- Database Access

### Model

负责：

- ORM Mapping
- Table Definition
- Relationship

---

## 数据库 Migration

查看当前 Revision：

```bash
make db-current
```

升级：

```bash
make db-upgrade
```

查看历史：

```bash
make db-history
```

创建 Migration：

```bash
make db-migrate
```

回退：

```bash
make db-downgrade
```

原则：

```text
Historical Migration
        ↓
Preserve

New Schema Change
        ↓
New Migration
```

不要为了修改当前 Schema 去直接改已经执行过的历史 Migration。

---

## Backend 测试与代码质量

运行测试：

```bash
make test
```

Coverage：

```bash
make test-cov
```

Lint / Type Check：

```bash
make lint
```

格式化：

```bash
make format
```

---

## Frontend 开发验证

进入：

```bash
cd frontend
```

推荐依次运行：

```bash
bun run lint
bun run type-check
bun run test:run
bun run build
```

修改重要功能后，还需要进行 Browser Manual Test。

例如 Authentication 修改至少验证：

```text
Successful Login
Failed Login
Logout
Refresh Token
```

---

## Frontend HTTP 请求链路

普通 HTTP 请求：

```text
Browser
    ↓
Next.js API Route
    ↓
FastAPI
    ↓
Service
    ↓
Repository
    ↓
PostgreSQL
```

例如 Login：

```text
Browser

POST /api/auth/login
        ↓
Next.js
src/app/api/auth/login/route.ts
        ↓
FastAPI
POST /api/v1/auth/login
```

这样 Authentication Cookie 和 Server-side Proxy Logic 可以统一由 Next.js Server 管理。

---

## WebSocket 请求链路

Chat WebSocket 与普通 HTTP 不同：

```text
Browser
    ↓
FastAPI WebSocket
```

因此：

```text
NEXT_PUBLIC_WS_URL
```

必须是 Browser 可以直接访问的地址。

本地通常为：

```text
ws://localhost:8000
```

---

## 项目目录结构

```text
agentforge/
│
├── backend/
│   ├── app/
│   │   ├── agents/
│   │   ├── api/
│   │   ├── clients/
│   │   ├── commands/
│   │   ├── core/
│   │   ├── db/
│   │   ├── repositories/
│   │   ├── schemas/
│   │   ├── services/
│   │   └── worker/
│   │
│   ├── alembic/
│   ├── tests/
│   ├── pyproject.toml
│   └── Dockerfile
│
├── frontend/
│   ├── src/
│   │   ├── app/
│   │   ├── components/
│   │   ├── hooks/
│   │   ├── lib/
│   │   ├── stores/
│   │   └── types/
│   │
│   ├── messages/
│   ├── package.json
│   └── Dockerfile
│
├── docs/
├── docker-compose.yml
├── docker-compose.frontend.yml
├── docker-compose.prod.yml
├── Makefile
└── README.md
```

---

## Backend 环境变量

Backend：

```text
backend/.env
```

示例：

```text
backend/.env.example
```

典型开发配置：

```text
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_USER=postgres
POSTGRES_PASSWORD=postgres
POSTGRES_DB=agentforge
```

其他主要配置包括：

```text
REDIS_HOST
REDIS_PORT
SECRET_KEY
OPENAI_API_KEY
```

生产环境禁止将真实 Secret 提交到 Git。

---

## Frontend 环境变量

本地 Frontend：

```text
frontend/.env.local
```

常用：

```text
BACKEND_URL
NEXT_PUBLIC_API_URL
NEXT_PUBLIC_WS_URL
NEXT_PUBLIC_SITE_URL
NEXT_PUBLIC_MAX_UPLOAD_SIZE_MB
```

其中：

```text
NEXT_PUBLIC_*
```

属于 Build-time Browser Environment。

修改以后需要重新执行 Frontend Build。

---

## 生产部署

Production Compose：

```text
docker-compose.prod.yml
```

启动：

```bash
make prod
```

日志：

```bash
make prod-logs
```

停止：

```bash
make prod-down
```

生产环境还需要正确配置：

```text
PostgreSQL
Redis
JWT Secret
LLM API Key
Domain
HTTPS
Nginx
CORS
```

---

## AgentForge 架构边界

AgentForge 使用成熟的 Full-Stack 工程能力作为 Web Engineering Foundation。

继承和保留的基础能力包括：

```text
Authentication
Database Integration
Redis
Celery
Docker
CI
Repository / Service Layer
Frontend Application Shell
```

AgentForge 已自研并交付：

```text
Workflow Engine
Workflow Definition / Run Persistence
Agent Runtime
Tool Platform / MCP Integration
Durable Checkpoints / Pause / Resume / Human Approval
RunStep / Trace Execution Observability
Workspace / RBAC
Background Execution / Claim / Lease / Fencing / Recovery
```

后续将继续自研：

```text
Observability Dashboard / Telemetry Ecosystem
Frontend Workflow Editor
```

可以理解为：

```text
Full-Stack Foundation
解决：
“How to build a modern Web system”

AgentForge
解决：
“How to define, execute, pause, resume, observe,
audit and manage enterprise Agent workflows”
```

---

## Attribution

AgentForge 的 Web Engineering Foundation 最初由：

[Full-Stack AI Agent Template](https://github.com/vstorm-co/full-stack-ai-agent-template)

生成。

Template version:

```text
v0.2.19
```

AgentForge 在此基础上持续进行功能裁剪、架构重构以及 Agent Platform Core 的独立设计与实现。
