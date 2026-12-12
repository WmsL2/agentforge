# AgentForge v0.14 — Atomic 3 Slice 3

## 基线与范围

`main`、上游及本地 `origin/main` 均为 `2b46d3ebbbbc804ac74579f529f8c0cb88da5dd5`，tree 为 `e0f8950e2085c18db30969e03f240eb6239fa28e`，`v0.13.0` 解析至 `17e54d6b31634d5fb2354c7c979ac24d1915a726`。开始时暂存区为空，十四个 Slice 1/2 文件均未跟踪且与各自报告哈希一致，离线回归基线为 307 项。Slice 1/2 源码审查通过为任务提供的基线结论。实施范围以本次 Start A3-S3 指令及仓库已有演示设计、Slice 1 和 Slice 2 契约为依据。

- `refund_guard.py` 在读取付款、订单或业务授权前，核对申请所属的 Workspace、actor、Run、Workflow 和 revision。不存在或不属于该执行上下文的申请统一返回 `AUTHORIZATION_REQUIRED`。通过归属检查后的业务绑定仍由 Guard 校验。
- `refund_tool.py` 提供原生 `simulate_refund`。模型输入只能传入必填的 `refund_request_id`，须为小写、带连字符的非零 UUID。schema 和本地执行器均拒绝额外字段。原生执行器始终通过 Refund Guard，执行身份来自可信 launcher 构造的 `RefundExecutionContext`。
- `mcp_composition.py` 提供显式 `open_scoped_business_tools`，在同一隔离 scope 注册 `demo_business__get_order`、`demo_business__get_payment_records` 和 `simulate_refund`。可选退款上下文的 actor 和 Workspace 必须与 scope 匹配。原 `open_scoped_demo_tools` 的签名及两个只读 MCP 工具保持原样，真实 MCP server 仍只发现两项只读工具。原生工具不发送给 MCP，也不进入全局 registry。

## 返回、追踪与默认拒绝

Guard 成功返回时，工具只输出 `status`、`ledger_id`、`amount_minor` 和 `currency`。状态为 `COMMITTED` 或 `ALREADY_COMMITTED`。预期业务拒绝通过 `{"status":"DENIED","code":"…"}` 返回，允许的业务码为 `AUTHORIZATION_REQUIRED`、`BINDING_MISMATCH`、`POLICY_REJECTED`、`EXECUTOR_INVALID`、`REQUEST_EXPIRED` 和 `CONFLICT`。无效输入和基础设施异常分别使用固定的 `INVALID_INPUT` 与 `UPSTREAM_UNAVAILABLE` 工具错误。取消继续传播。

退款执行上下文与工具参数、调用 metadata 和 Trace 独立。组合沿用 Slice 1 的 capability、串行调用、协作式超时和退出排空。持久化观察事件仍要求请求中的 Run/Step 与 launcher 绑定一致，观察器不接收业务参数、结果、退款状态、身份、远程 metadata 或原始错误。结构化 `DENIED` 是正常工具结果，追踪只记脱敏后的工具生命周期。

业务 scope 直接构造默认拒绝的 Refund Guard。真实阶段验证、业务审批绑定和完整政策仍待后续实现，当前调用无法依靠模型、Trace 或通用审批获得授权。受控正向执行仅在测试中替换可信依赖，沿用实际 Guard、退款仓库和 Tool Platform。

## 验证与限制

- 隔离演示业务 suite 为 **335 passed，0 失败、0 错误、0 跳过**。包含原有 307 项和本轮 28 项。Ruff lint、Ruff format check、Python AST、Git 差异和精确文件范围核对通过。十一份既有未授权文件保持字节一致，所有 tracked 文件保持原样。
- 真实 LangGraph + MCP + Native 内存验收分别覆盖默认拒绝和受控提交/重放。确定性模型同轮调用三个业务工具，并在后续轮次重复请求退款。测试核对实际 `ToolMessage` 的调用 ID、名称和 JSON、MCP actor、无退款 MCP 暴露、默认 `DENIED`、受控 `COMMITTED` 和 `ALREADY_COMMITTED`、只写一笔账本、脱敏追踪及 scope 关闭。
- 本轮未启动真实 stdio、PostgreSQL 或外部服务。真实审批绑定、运行时集成、数据库并发与持久化、真实子进程清理仍待验证。

- Default Runtime Refund Authorization: DENIED
- A3-S4 Authorization / Commit Authorization: NOT GRANTED
- Atomic 3: IN PROGRESS
