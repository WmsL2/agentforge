# AgentForge v0.14 — Atomic 2 Demo Business Environment

## 范围与状态

本阶段为合成订单、支付、退款申请和历史退款账本提供独立的 PostgreSQL 模型、数据访问与初始化。平台用户和 Workspace 数据与四张演示表可在同一专用数据库中提交。后续 Atomic 负责工具、工作流、退款授权与退款执行。

- Corrected Business Source Review: PASS
- Dedicated PostgreSQL CI Implementation: REPORT READY FOR REVIEW
- PostgreSQL Integration Verification: NOT RUN
- Final Source Review: PENDING
- Atomic 2: NOT CLOSED

本轮以 `main` 提交 `a66024f9a4bb7f178ea46e96c3582ea6485f082c` 和 tree `9e593e8ab01bba54cd91ce44139601102bb10ae3` 为基线。PR #50、#51 的合并记录已在本地核对。Main CI #229 的 18/18 PASS 属于维护者提供的基线证据。既有 47 项 HIGH 的有条件风险接受仅适用于隔离开发与合成演示环境，复审期限为 2026-12-15。[风险决定](security-risk-decision-2026-12-08.md)

## 模块

| 路径 | 职责 |
| --- | --- |
| `backend/app/demo_business/domain.py` | 状态、严格金额校验和不可变退款准备数据 |
| `backend/app/demo_business/models.py` | 独立 `DemoBase`、四个 PostgreSQL ORM 模型和约束 |
| `backend/app/demo_business/repository.py` | Workspace 限定查询，以及最小订单、支付和申请创建接口 |
| `backend/app/demo_business/environment.py` | 连接配置、数据库归属、迁移及目录核验、应用事务 |
| `backend/app/demo_business/seed.py` | 稳定合成数据及受保护的原子初始化 |
| `backend/tests/demo_business/` | 离线单元测试 |
| `backend/tests/integration/demo_business/` | 单独授权启用的 PostgreSQL 生命周期测试 |

包入口仅定义文档字符串。领域代码依赖 Python 标准库。演示模块没有注册到 API、worker、通用数据库 Session 或生产 Alembic。设计依据见 [Atomic 1 能力审计](atomic1-capability-audit.md)、[演示设计](demo-design.md) 和 [路线图](roadmap.md)。

## 实体、Metadata 与约束

`DemoBase.metadata` 使用独立的 `agentforge_demo` schema，四张表均未加入生产 `Base.metadata`。跨 Metadata 外键直接引用现有 SQLAlchemy 平台列对象。连接使用固定 `pg_catalog,public` 搜索路径，因此这些外键解析到同库 `public` 平台表。生产迁移 head 保持 `0046_add_workflow_run_actor_identity`。

| 表 | 字段和约束 |
| --- | --- |
| `demo_orders` | UUID、Workspace、合成 Customer、业务编号、JSONB 行项、正 BIGINT 金额、CNY、订单状态和创建时间。Workspace 外键，业务编号在同一 Workspace 内唯一。 |
| `demo_payments` | UUID、Workspace、Customer、订单、捕获金额币种、支付状态和捕获时间。联合外键要求 Workspace、Customer、订单和币种属于同一订单记录。 |
| `demo_refund_requests` | UUID、Workspace、Customer、订单、支付、金额币种、申请状态、到期时间、actor、Run、workflow、revision、定义摘要、申请摘要和政策版本。联合外键将申请的对象、金额币种绑定到确切支付捕获记录。actor、Run、workflow 分别引用平台行。 |
| `demo_refund_ledger` | UUID、Workspace、支付、申请、Run、金额币种、COMMITTED 状态和提交时间。联合外键绑定同一申请及其 Run、支付、金额币种。`(workspace_id, payment_id)` 和 `refund_request_id` 分别唯一。 |

所有实体使用 UUID、带时区时间和状态检查。领域层要求 `type(amount_minor) is int` 且值为 1 至 2⁶³−1，币种仅 CNY。数据库使用 BIGINT 和金额币种约束，对存储值实施正数检查。支付可以有多个捕获记录，退款申请必须匹配所选支付的全额。

申请准备通过仓库查询核对 Run、workflow、revision、actor 与 Workspace 的关系，数据库单列平台外键只保证对应行存在。业务摘要的真实性、当前成员与执行权、审批绑定、资格、状态转换、事务重放及并发业务裁决由后续 Atomic 实现。本阶段的账本记录只由受控合成初始化路径写入。

## 环境身份与事务

连接前逐项校验下列固定配置，并从独立环境输入显式接收数据库密码。连接 URL 由结构化字段构造，拒绝 URL、服务名与危险驱动参数覆盖。

| 变量 | 值 |
| --- | --- |
| `AGENTFORGE_V014_DEMO` | `1` |
| `AGENTFORGE_ENV_FILE` | `none` |
| `ENVIRONMENT` | `local` |
| `POSTGRES_HOST` | `127.0.0.1` |
| `POSTGRES_PORT` | `18804` |
| `POSTGRES_DB` | `agentforge_v014_demo_verify` |
| `POSTGRES_USER` | `agentforge_v014_demo` |
| `AGENTFORGE_V014_DEMO_INSTALLATION_ID` | 单次授权配置时生成的非零 UUID |
| `POSTGRES_PASSWORD` | 运行时显式输入 |

初次配置须在另行授权后建立专用空数据库，由专用角色拥有，配置者在数据库注释中写入 `agentforge-v014-demo:<installation UUID>`，再使用同一专用角色应用既有平台迁移。现有主数据、已有环境或未知数据禁止复用。归属标识是经授权的配置约定，权限边界仍依赖隔离数据库及其配置者。

初始化事务核对 `current_database`、`current_user`、`session_user`、数据库所有者及数据库注释。随后使用事务级 advisory lock 串行化初始化，核对 schema、常规表清单及唯一的 Alembic head 记录，并持有表锁直到事务结束。初次初始化还要求所有平台业务表为空。schema、四张表、平台行、演示行及 schema 版本标识在同一事务中提交，任一步失败全部回滚。

重复调用核对 schema 所有者和版本、关系清单及全部业务行的确切合成值。完全一致时返回 `False`，首次成功返回 `True`。未知关系、部分集合、额外或变更的行均拒绝，且没有删除或覆盖路径。初始化比对适用于固定版本的初始数据，后续写入业务数据后再次调用初始化会拒绝。目录检查覆盖 schema、关系类别、表名和迁移版本，未逐一证明存量索引、触发器或任意手工 DDL 的定义。

所有仓库读写均要求 `open_demo_session()` 提供的已验证 Session。完成数据库核验后，入口还须确认固定 Workspace `6d841f50-b37c-52c2-922a-da44bc1a2a0e` 存在。领域模块与 fixture 共用该 UUID5 身份。仓库在发出 SQL 前拒绝其他 Workspace，查询仍显式按 Workspace 过滤。订单支持业务编号或内部 UUID，支付同时限定订单。模型提供的标识不能授予权限，固定 Workspace 检查只建立演示环境边界。

内部验证上下文绑定原始 Session、AsyncConnection、同步 Connection、数据库根事务及 Session 事务。身份变化、事务结束或上下文移除时，仓库在发出 SQL 前拒绝。同一根事务内可以使用 savepoint。上下文退出时清除标记，外层环境事务负责提交或回滚。该标记约束仓库调用，不限制任意 Python 或直接 SQL。仓库只执行 `flush()`，退款准备只创建 PREPARED 记录并返回 UUID，没有既有申请载荷或任意状态的更新接口。

## 合成数据

同一 fixture 版本使用稳定 UUID、业务编号及时间。三个用户均使用 `example.invalid`、普通全局 `user` 角色和停用账户，无登录凭据。Workspace 角色分别为 Owner／OWNER、Supervisor／ADMIN、Support Agent／MEMBER。合成客户标识与平台操作员标识独立。

| 订单 | 金额（CNY minor units） | 持久化场景 |
| --- | ---: | --- |
| DEMO-001 | 29900 | 两笔捕获支付 |
| DEMO-002 | 89900 | 两笔捕获支付 |
| DEMO-003 | 19900 | 一笔正常捕获 |
| DEMO-004 | 39900 | 一笔 REFUNDED 支付、同额 EXECUTED 申请及 COMMITTED 合成账本 |
| DEMO-005 | — | 不建记录 |
| DEMO-006 | 59900 | 一笔捕获，保留给后续 MCP 故障路径 |

DEMO-004 引用隔离的合成 Workflow 和已完成 Run，用于满足真实外键。空节点图、无执行 claim、无 Checkpoint、无 ApprovalRequest，历史记录不提供运行时退款授权。

## 验证

| 检查 | 本轮结果 |
| --- | --- |
| 全部演示业务离线单元测试 | 上一轮 106 passed，修正前为 55 passed。本轮未重跑 |
| Ruff lint、Ruff format check | PASS |
| Python 源码解析及 PostgreSQL DDL 离线编译 | PASS |
| 真实 PostgreSQL 集成、迁移执行、容器或平台服务、Redis、Connected E2E、商业 Provider | NOT RUN |
| Git 写操作及新远程 CI | NOT RUN |

单测使用现有 `backend/.venv`，未加载平台根 conftest、外部 pytest 插件或缓存。单测中的 SQL 编译、mock 调用和事务模拟只提供离线证据。

独立 PostgreSQL 测试还要求 `AGENTFORGE_RUN_V014_DEMO_POSTGRES=1`。显式启用后，配置、连接、迁移或隔离检查失败会使测试失败。首次未知行或部分 schema 探针前，测试先验证配置、数据库身份及归属、迁移、关系清单和未初始化状态，再确认所有平台业务表为空。探针在同一已核验事务中运行并回滚。

测试保留初始化原子回滚、联合外键、唯一键、非法金额／币种／状态和精确重复初始化断言。正常仓库调用走 `open_demo_session()`，约束探针不在持锁事务内开启第二个演示 Session。测试还覆盖未验证 Session、非固定 Workspace、错误 Run／Workflow／revision／actor 和已结束事务。最后由仓库提交订单、支付和 PREPARED 申请，再以独立 Session 检查持久化、关联及审批与账本计数。提交场景安排在重复初始化之后，因此完整生命周期需要另行授权的全新已迁移数据库。

## 专用 PostgreSQL CI

`v014-atomic2-demo-business-postgres` 使用 GitHub-hosted `ubuntu-latest`、Python 3.12、现有 uv 安装方式和冻结依赖。Job 的唯一服务为 `pgvector/pgvector:0.8.7-pg16-bookworm`，宿主机连接固定为 `127.0.0.1:18804`，总超时 15 分钟。沿用现有 workflow 触发条件，Job 直接纳入验收，无路径过滤或失败放行。

1. 配置脚本要求 GitHub-hosted Actions、`AGENTFORGE_V014_CI_PROVISION=1` 和固定演示连接配置。临时服务使用 `agentforge_v014_ci_admin` 与 `agentforge_v014_ci_bootstrap`，脚本核验管理员、bootstrap 库所有权及空服务形态。目标库或角色已存在时失败。
2. 管理员创建无超级用户、建库、建角色、复制及绕过 RLS 权限的演示角色 `agentforge_v014_demo`，并以它为所有者从 `template0` 创建 `agentforge_v014_demo_verify`。管理员写入 `agentforge-v014-demo:<installation UUID>` 注释，并在 `public` 预装 `vector` 0.8.7。数据库密码和 Installation UUID 均在运行时生成，密码先在 Actions 中掩码，再经 `GITHUB_ENV` 传递。
3. 脚本用演示角色核验 `public` 访问和建表权限。原 Alembic 链使用该角色运行 `upgrade head`。预装扩展让 `0045` 的 `CREATE EXTENSION IF NOT EXISTS vector` 沿用同库扩展；迁移和业务测试均使用专用角色。
4. 迁移后核验 `public` 中的扩展及库归属，并通过现有演示保护检查 head `0046_add_workflow_run_actor_identity`、关系清单、平台业务表为空及 `agentforge_demo` 尚未创建。演示运行时沿用固定 `pg_catalog,public` 搜索路径。生命周期测试负责首次初始化。
5. 使用项目正常 pytest 配置运行 `tests/demo_business`，验收为 106 项通过。再执行专用 PostgreSQL 生命周期用例，验收为指定用例恰好执行一次并通过。两个阶段在 runner 私有临时目录生成 JUnit，核对实际用例数及 0 failures、0 errors、0 skips。配置、迁移、连接、pytest 退出码或 JUnit 验证失败均使 Job 失败。

GitHub Actions 在 Job 结束后销毁其临时 PostgreSQL 服务。配置脚本没有数据库或角色删除、清空或覆盖路径，Job 不启动 Redis、Celery、应用、前端或商业 Provider。本轮对上述流程只做离线检查，未执行配置脚本、迁移、正常 pytest 或新 CI Job。PostgreSQL Integration Verification 仍为 NOT RUN。

## 剩余验证与风险

- 环境核验目前会对较广范围的平台及演示表加锁。接入业务工具和审批前须重新评估锁粒度。
- 关系清单核验不构成完整 DDL 指纹认证。
- `RefundPreparation` 和合成历史记录均不提供运行时退款授权。申请摘要真实性、当前 actor 权限、审批绑定、执行权和退款幂等由后续 Atomic 实现。
- 真实 PostgreSQL 与常规 pytest／CI 集成验证均为 NOT RUN。独立 CI Job 待审查和实际执行。

## 2026-12-09 CI Failure Correction 01

[PR #52](https://github.com/WmsL2/agentforge/pull/52) 的 [CI #230](https://github.com/WmsL2/agentforge/actions/runs/48215678125) 有 17 个作业通过、1 个失败、1 个 Docker 作业按条件跳过。专用作业 `v014-atomic2-demo-business-postgres` 成功配置 PostgreSQL、安装 pgvector 0.8.7，并将 Alembic 升级至 `0046_add_workflow_run_actor_identity`。紧接着，`verify-migrated` 在关系清单比较处报出 `verify-migrated rejected: Unknown or partially initialized relation inventory`。后续常规单测和 PostgreSQL 生命周期用例均未执行。[作业日志](https://github.com/WmsL2/agentforge/actions/runs/48215678125/job/148002739540)

CI 使用 asyncpg 0.31.0 和 SQLAlchemy 2.0.52，与 `backend/uv.lock` 一致。PostgreSQL 16 的 `pg_class.relkind` 是内部 `char`。asyncpg 将其 OID 注册到返回 `bytes` 的二进制 codec，而现有清单和旧单测都使用 Python `str`。因此即使表名一致，`b'r'` 与 `'r'` 也会使严格比较失败。日志未记录实际关系三元组，尚无法排除彼时数据库中还有其他差异。[PostgreSQL 16 目录定义](https://www.postgresql.org/docs/16/catalog-pg-class.html) · [asyncpg 0.31.0 codec 源码](https://raw.githubusercontent.com/MagicStack/asyncpg/v0.31.0/asyncpg/protocol/codecs/pgproto.pyx)

按 `down_revision` 静态追踪至 `0046` 的 44 个迁移版本。扣除已删除的 `user_slash_commands`、`message_ratings` 和 `conversation_shares`，计入 Alembic 管理的 `alembic_version` 后，19 张平台表的名称与 `PLATFORM_TABLES` 完全一致。目录查询将投影中的 `relkind` 转为 `TEXT`，保留 schema 范围、索引类别过滤及严格集合比较。关系不匹配时保留 `DemoIsolationError` 及原消息前缀，追加缺失和意外关系的总数以及每组最多 10 个按确定顺序输出的三元组。

使用现有 `backend/.venv` 离线收集并通过了全部 108 个演示业务单测，0 失败、0 错误、0 跳过。回归覆盖 SQL 转型、匹配清单、缺表、额外关系、关系类别错误、诊断内容及拒绝后无进一步表锁、schema 创建或写入。专用 CI 的单测验收计数由 106 调整至 108，原有 0 失败、0 错误、0 跳过要求继续适用。已有的 PostgreSQL 生命周期用例添加了真实驱动返回字符串关系类别的断言，生命周期验收仍为 1 项。

静态解析确认基线与修正后的 CI 文件均定义 19 个作业，其中包括 1 个按条件执行的 Docker 作业。CI 文件仅修改专用单测验收计数。

本轮真实 PostgreSQL 验证为 NOT RUN。修正后的 `verify-migrated` 和生命周期均待在专用 CI 环境验证。

## 2026-12-09 CI Failure Correction 02

PR #52 的 CI #231 成功配置 PostgreSQL、安装 pgvector 0.8.7、迁移至 `0046_add_workflow_run_actor_identity` 并完成迁移后的目录核验。Correction 01 已在真实 CI 验证。常规 pytest 通过 108 项，单测 JUnit 记录 0 失败、0 错误、0 跳过。专用 PostgreSQL 生命周期执行 1 项并失败，其余 17 个适用作业通过，Docker 按条件跳过。[CI #231](https://github.com/WmsL2/agentforge/actions/runs/48245413895) · [作业日志](https://github.com/WmsL2/agentforge/actions/runs/48245413895/job/148102562604)

失败位于 `_verify_constraints()` 的账本金额探针。原探针复制已提交的 DEMO-004 账本，虽然更换了账本主键并修改了金额，但仍复用已有账本的付款和请求。该插入同时违反 `fk_demo_ledger_request` 和两个账本唯一键。此次 PostgreSQL 先报告 `uq_demo_ledger_payment`，实际 SQLSTATE 为 `23505`，外键探针预期为 `23503`。

修正后的探针选取 DEMO-001 的一笔已捕获付款，建立使用其完整金额的新 `PREPARED` 请求，沿用既有合成 Run、Workflow 和 actor。测试确认该付款与新请求均无账本。同一笔全额 `COMMITTED` 合成账本先在独立 savepoint 内验证并回滚，再只减少 1 个最小货币单位，要求 `23503` 和 `fk_demo_ledger_request` 同时匹配。约束名取自异常链中 asyncpg 的 `constraint_name` 字段。

DEMO-004 仍用于重复账本测试。同一请求的重复账本要求 `23505`。相同付款配不同有效请求时要求 `23505` 和 `uq_demo_ledger_payment`。生命周期同时用 `pg_constraint` 核对付款和请求两个唯一约束及其列。拒绝探针使用 savepoint，临时 Workspace、请求和账本均在外层回滚范围内。回滚后以独立 Session 核对原有计数，随后保留精确重复初始化断言。探针不创建审批或退款授权。

本地使用现有 `backend/.venv` 运行隔离单测，108 项通过，0 失败、0 错误、0 跳过。授权测试文件的 Ruff lint、Ruff format check、Python AST 和 `git diff --check` 通过。CI 配置未修改，门槛仍为 108 项单测和 1 项生命周期。PostgreSQL 生命周期重新验证为 NOT RUN。
