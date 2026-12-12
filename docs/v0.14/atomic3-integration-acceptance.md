# AgentForge v0.14 — Atomic 3 Integration Acceptance

## 基线与范围

验收实现日期为 2026-12-12（Asia/Shanghai）。`main`、上游和本地 `origin/main` 为 `2b46d3ebbbbc804ac74579f529f8c0cb88da5dd5`，tree 为 `e0f8950e2085c18db30969e03f240eb6239fa28e`，`v0.13.0` 指向 `17e54d6b31634d5fb2354c7c979ac24d1915a726`。开始时暂存区为空，十八个未跟踪文件的 SHA-256 和 Git Blob 与 A3-S3 报告完全一致，离线基线为 335 项。此次只修改四份授权的 Slice 3 文件和现有 CI 作业步骤，并新增本记录及一个集成用例。

## 剩余契约修正

- 业务 scope 同时配置 `refund_context` 与 `trusted_trace` 时，在开启 MCP 前要求 Run/Step 完全匹配。不匹配使用固定 `INVALID_INPUT`，可选无绑定模式及请求层的追踪过滤保留。Trace 不提供业务授权。
- 只对已经接纳的调用尝试超时失败观察。调用返回固定 `UPSTREAM_UNAVAILABLE`，观察器的脱敏调用各自拥有 1 秒协作预算。工具调用在尝试终态观察前记录标记，终态观察中超时也不会补写相反的终态。未进入执行槽的请求不会产生超时工具事件，外部取消继续传播。退款调用超时时，提交结果可能未知。
- Native 工具显式验证 Guard 的 `RefundResult` 实例及允许的成功字段。畸形成功结果为 `UPSTREAM_UNAVAILABLE`，Guard 的 `INVALID_INPUT` 保持固定工具错误。默认业务拒绝仍为结构化 `DENIED`。
- 真实 LangGraph 内存测试的确定性模型以实际 `ToolMessage` 的退款状态生成最终回复，验证 `DENIED` 后工具循环仍能继续，且受控重放产生 `ALREADY_COMMITTED`。

## 待托管运行的验收

新增的唯一用例 `test_dedicated_demo_business_tools` 使用既有 `AGENTFORGE_RUN_V014_DEMO_POSTGRES` 和专用数据库归属检查。在任何测试写入前核对 Atomic 2 结束后的所有平台及演示表、原 fixture 和额外提交的订单、付款、PREPARED 请求。测试不会调用 seed 初始化。

- **真实业务 MCP。** 通过真实 transport 启动实际业务 MCP stdio server，使用已验证 PostgreSQL 查询。直接发现两项只读工具并验证 Native 退款不可从 MCP 调用。业务 scope 读取确定性订单和两笔付款，拒绝缺失订单、非法参数及伪造 actor。删除当前 actor 的成员关系后，已打开的 stdio scope 即时拒绝读取，恢复后通过真实 LangGraph 和确定性模型完成订单查询。测试在独立事务持锁时检查真实 stdio 安全超时。Linux 子进程检查只读取进程命令行，验证正常退出和 launcher 协作取消时的退出。
- **真实数据库 Refund Guard。** 测试在专用数据库持久化合成 Workflow、Run、RunStep、ApprovalRequest 和请求，并通过原 claim 仓库取得数据库签发的租约。阶段证明、业务绑定和资格政策使用仅测试可见的受控实现。测试验证默认和通用批准路径拒绝、actor/审批者成员撤销、旧租约、其他 Run 审批、篡改绑定及保护后的竞争。通过真实 Guard 和仓库刷新后注入提交前故障，用新连接查询确认账本和两项状态均回滚。并发调用各自开启验证事务，预期只写一笔账本，之后独立观察 EXECUTED、REFUNDED、原账本重放及另一受控申请冲突。

| 场景 | 已有工具或服务层证据 | 托管用例新增断言 |
| --- | --- | --- |
| D05 | Native 默认 `DENIED`，通用批准无法单独授权，离线 LangGraph 继续执行 | 向原 PREPARED 请求直接调用 Native 工具，独立查询确认申请状态和账本数保持原样 |
| D10 | 缺单、非法引用及非正整数或越界金额拒绝 | 实际数据库缺单和真实 stdio 输入拒绝 |
| D11 | 受控调用超时、安全错误、脱敏失败观察及终态去重 | 实际 stdio 查询遇专用数据库持锁，验证安全超时和 scope 恢复 |
| D12 | 独立 scope、外部 Workspace 与伪造身份拒绝 | 实际服务的 Workspace 拒绝、真实 stdio actor 成员撤销 |
| D13 | 其他 Run/审批或请求的关联拒绝 | 持久化其他 Run 的审批不能授权退款 |
| D14 | 摘要、金额和订单/付款关联篡改拒绝 | 实际数据库执行检查拒绝篡改的金额、订单、付款或定义摘要绑定 |

表中托管断言均为 **NOT RUN**。受控重放、撤销与并发为服务层验收范围。整个 D01–D16 工作流未验收。实际审批绑定、业务流程接入及完整政策属于 Atomic 4/5。

## CI 与本地证据

现有 `v014-atomic2-demo-business-postgres` 作业维持原服务、角色、权限、超时和 provisioning 步骤。验收步骤先运行 343 项普通单测，接着执行原 Atomic 2 生命周期一项，最后执行独立 Atomic 3 用例一项。原 JUnit 凭据检查、零失败/错误/跳过、精确数量和 Atomic 2 用例身份检查保留。新增门禁检查 Atomic 3 的确切测试名和模块名。

使用既有 `backend/.venv` 完成 **343 passed，0 失败、0 错误、0 跳过** 的隔离演示业务回归，包含现有及更新的真实 LangGraph / MCP SDK 内存用例。新增真实集成测试在本地准确收集一项，`opt-in=0` 时按预期跳过。Ruff lint、Ruff 格式检查、Python AST、CI YAML/Bash/JUnit 静态门禁以及 Git 差异和精确文件范围检查均通过。

默认运行时退款授权保持 DENIED。真实 stdio、PostgreSQL 和托管 CI 均未运行。真实驱动取消、子进程硬取消和生产规模并发仍无验收证据。现有宽表锁与数据库内账本唯一性适用于专用合成环境。

- Real Business stdio Integration / Real PostgreSQL Integration / Dedicated Hosted CI: NOT RUN
- Commit Authorization / Merge Authorization: NOT GRANTED
- Atomic 3: IN PROGRESS
