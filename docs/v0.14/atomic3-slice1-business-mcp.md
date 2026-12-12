# AgentForge v0.14 — Atomic 3 Slice 1

## 基线和源码核对

本轮从干净的 `main` 开始。HEAD、上游和本地 `origin/main` 均为 `2b46d3ebbbbc804ac74579f529f8c0cb88da5dd5`，tree 为 `e0f8950e2085c18db30969e03f240eb6239fa28e`，`v0.13.0` 标签解析到 `17e54d6b31634d5fb2354c7c979ac24d1915a726`。Atomic 1、2 已关闭，Main CI #235 的 19/19 PASS 和 Security Remediation 03 PASS 为任务提供的基线证据。

- Atomic 2 的 `open_demo_session()` 验证数据库身份和目录，并拥有事务提交和回滚。仓库按固定 Workspace、订单号或 UUID 查找订单，按 Workspace 与订单 UUID 查找付款。
- `WorkspaceAuthorizationService.require_membership()` 通过 Workspace 和用户的复合键查询当前成员记录。已有读取权限分别用于工作流、运行和知识库。维护者已明确授权演示业务按当前合法成员资格判定。
- Seed 内置订单行键为 `sku`、`quantity` 和 `unit_minor`。合成 Customer UUID 与平台操作员 UUID 分开生成，现有 schema 没有客户归属映射。三个操作员账户持续为停用登录、非应用管理员。
- Tool Platform 会在调用参数校验之前通知观察器，现有 Workflow 观察器记录原始参数。通用 MCP 执行器会传递上游错误文本，演示组合使用本地执行适配器和观察器包装器。
- 已检查本地 MCP SDK 2.2.0 的低层 `Server`、stdio transport、`Client` 及工具结果类型。现有 MCP 算术 fixture 用于验证通用接入，业务离线验证使用本轮业务 server 和受控服务通过 SDK 内存连接。

## 身份与查询

可信 launcher 显式提供 actor UUID 和演示配置。composition 固定使用 `DEMO_WORKSPACE_ID`，通过配置白名单启动固定模块入口。MCP 服务进程验证配置和绑定，不从工具参数、ToolExecutionRequest.metadata 或 Trace ID 取身份。进程环境是 launcher 传入绑定的边界，身份真实性由可信调用方负责。合成 actor 是隔离演示的服务侧身份。此 slice 未提供登录、令牌、认证端点、正常 worker 接入或全局工具注册。

每次查询使用独立的已验证演示事务。服务通过 `require_membership()` 重新查询当前成员资格，确认持久化角色为 OWNER、ADMIN 或 MEMBER，再在固定 Workspace 内读取目标订单。三个角色均可以执行此处的只读合成查询。付款查询先完成同一事务中的订单鉴权，再读取该订单的付款记录。无成员记录、撤销、无效角色或跨 Workspace 均拒绝。现有全局权限表及语义保持原样。

## 工具契约

两个 MCP 工具的输入对象只接收必填字符串 `order_id`，`additionalProperties` 为 `false`。接受三位 ASCII 数字的 `DEMO-NNN` 或小写带连字符的非零 UUID。长度上限 36，空白、其他编号格式及额外属性均拒绝。相同输入契约在发现、Tool Platform 和服务端边界均有检查。

| MCP 工具 | Tool Platform 名称 | 输出 |
| --- | --- | --- |
| `get_order` | `demo_business__get_order` | `order_id`、`status`、`total_minor`、`currency` 和 `order_lines` |
| `get_payment_records` | `demo_business__get_payment_records` | `payments`，每项仅 `payment_id`、`captured_minor`、`currency`、`status` |

每个结果最多 32 个行项或付款。行项仅输出 `sku`、`quantity`、`unit_minor`。SKU 限定 `SYNTH-` 后接 1 至 24 个大写 ASCII 字母或数字，数量为 1 至 1000。金额为正的 PostgreSQL BIGINT，币种为 CNY，状态使用 Atomic 2 的 OrderStatus 或 PaymentStatus。额外持久化行项键不会投影到输出。畸形字段、超限列表及付款与订单绑定不一致均安全失败。现有仓库先物化付款列表，32 条上限应用于服务输出。

SDK 业务失败使用 `isError=true` 和仅含 `code` 的结构化对象。composition 只接受已知错误码并重建本地固定消息。非法输入对应 `INVALID_INPUT`。不可访问和不存在的订单同用 `NOT_FOUND_OR_FORBIDDEN`。数据库、超时、协议、配置及不符合契约的上游输出对应 `UPSTREAM_UNAVAILABLE`。成功结果经过封闭输出模型验证。远程文本、业务输入、输出、metadata、异常细节及可信身份均不进入工具追踪。服务器 stdout 用于协议，入口诊断输出固定 stderr 文本。

## Correction 01 — 2026-12-11

开始修正时 Git 引用与原基线一致，原七个文件仍未跟踪，已核对全部 SHA-256。修正范围为 composition、对应测试和本记录。Query Service、MCP Server 及其各自测试保持字节一致。

### 追踪关联

可信 launcher 可以显式传入 `trusted_trace=(run_id, step_id)`。配置必须包含完整的一对非零 UUID，否则在启动前返回 `INVALID_INPUT`。请求的两个 Trace ID 只有与该绑定完全匹配才会产生持久化观察事件，事件使用绑定值。未配置绑定、请求缺项、类型无效或任一值不匹配时，业务鉴权与查询照常执行，观察器不接收该请求的工具事件。绑定仅用于关联，实际 Run/Step 的持久化归属尚未核验。

### 生命周期与限制

源码核对覆盖 MCP SDK 2.2.0 的 `Client.__aenter__`、`Client.__aexit__`、`ClientSession.call_tool` 和 stdio transport，以及 LangGraph 1.2.11 的 ToolNode。SDK transport 和 session 的 AnyIO 任务组由 launcher task 进入和退出。ToolNode 通过 `asyncio.gather()` 执行同一轮的工具调用，现有 `LangGraphToolAdapter` 把工具定义和 trace 上下文传给 execution service。

每次开启 composition 都创建独立客户端及私有 ToolRegistry，只注册精确的两个工具。launcher 将该 scope 独有的无身份令牌绑定到 `ContextVar`。在受信 scope 内启动的 asyncio 子任务可以继承令牌，未继承该上下文的任务即使持有活动 scope 引用也无法调用。launcher 必须控制该上下文的传播范围。并发 actor scope 的令牌与客户端各自独立。

每个 scope 一次只接纳一个执行中的调用。等待执行槽的调用在取得槽后再次检查存活状态和令牌。退出先撤销新调用并重置 launcher 上下文，再等待已接纳的调用结束，随后由原 task 关闭 SDK。launcher 取消时向执行中的子任务传播取消。连接、发现、调用和 SDK 清理预算分别保留为 10、5、10、8 秒，调用预算包含排队和执行。退出等待上限为 10 秒，发生等待超时或在等待期间被取消时，再给收到取消的调用最多 1 秒协作清理。服务端查询预算仍为 8 秒。

官方 stdio 客户端仍会带入 SDK 自身的平台环境白名单。演示层只添加已校验的数据库配置及绑定身份，入口保留隔离的 Python 模式和固定模块路径。超时及排空针对可取消的操作。无法保证拒绝响应取消的代码、真实子进程硬终止或数据库驱动的取消行为。线级字节上限待后续验证，目前输出限额应用于解码后的业务对象。

### 验证与后续范围

- 初始实现离线 suite 为 174 passed。Correction 01 使用现有 `backend/.venv`，隔离套件共 **187 passed**，0 失败、0 错误、0 跳过。覆盖继承调用、借用拒绝、退出排空、排队撤销、取消、操作超时、可信 trace 对照及追踪脱敏。未加载平台根 conftest、外部 pytest 插件或缓存。
- **LangGraph + MCP In-Memory Acceptance: PASS**。真实 `LangGraphAgentRunner → ToolNode → LangGraphToolAdapter → ScopedDemoTools → ToolExecutionService → Business MCP Executor → MCP SDK Client → Business MCP Server` 链路，以确定性模型在一轮发出两种工具调用。两组同时活动的 actor 各使用独立 client。断言两个 `ToolMessage` 的调用 ID、名称和业务 JSON、每次查询收到的实际 actor 和固定 Workspace、持久化事件的可信关联与脱敏、SDK 同 task 退出及关闭后拒绝调用。
- Ruff lint、Ruff format check、Python AST、Git 差异检查和精确新增文件清单检查通过。所有现有 tracked 文件保持原样。
- Real Business stdio Integration: NOT RUN。后续专用验收需验证真实 stdio、隔离 PostgreSQL、受信 actor 绑定及持久化 Run/Step 归属。
- Real PostgreSQL Integration: NOT RUN。
- Refund Guard、Refund Execution、Approval Binding 和其余 slice 尚未实施。Atomic 3 为 IN PROGRESS。
