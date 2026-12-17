# Atomic 5 Slice 2 Closure（阶段关闭）

结论为 **CLOSED / PASS**。维护者在本会话正式批准合并 PR #57、同步基线及关闭 Slice 2，随后批准九文件文档实施纳入本历史快照。来源见 AUTH-004/005，核验日期为 2026-12-17。[授权记录](../project-context/authorization-log.md)

## 精确身份

| 对象 | 记录 |
| --- | --- |
| PR | #57，merged=true、closed |
| 实施提交 | 8c9a8badf38ac70e0d51b6db3d5f293b2789402d |
| 修复后审查 HEAD | 815ac063b7ce5f1773d083cdf42a70daeb7a772a |
| 合并提交 | 6e725aa106cf29dd4627f78990989b71842a05c2 |
| 合并时间 | 2026-12-16T12:36:13Z，即北京时间 20:36:13 |
| 第一父提交 | 6e28bd7c367d3a31ecca27710dcb8102c9046754 |
| 第二父提交 | 815ac063b7ce5f1773d083cdf42a70daeb7a772a |
| 合并树 | 8f82a6b7fa8770c04cdbabb85d41c8bc205302e6 |
| 基线同步 | 关闭时本地 main、origin/main 与实时远端 main 均为合并提交 |
| 审查范围 | 9 个修改、5 个新增，共 14 文件；16 个受保护对象核验一致 |
| 树一致性 | 合并树与已审查 HEAD 树完全一致 |
| 工作区 | 关闭时清洁；后续当前文档实施状态见 current-state |
| review 分支 | codex/review-v014-atomic5-slice2，保留 |

[PR #57](https://github.com/WmsL2/agentforge/pull/57) · [合并提交](https://github.com/WmsL2/agentforge/commit/6e725aa106cf29dd4627f78990989b71842a05c2)

## 实际验收

PR CI #248 对应审查 HEAD，main CI #249 对应合并提交，两次均 19/19 作业成功。业务专项的一次性数据库配置、迁移和身份验证通过，之后运行精确测试合同。[PR CI #248](https://github.com/WmsL2/agentforge/actions/runs/49764280597) · [Main CI #249](https://github.com/WmsL2/agentforge/actions/runs/49798084945)

| 分组 | 通过 | 失败 | 错误 | 跳过 |
| --- | --- | --- | --- | --- |
| 原业务单元 | 343 | 0 | 0 | 0 |
| Atomic 4 单元 | 27 | 0 | 0 | 0 |
| Slice 1 单元 | 57 | 0 | 0 | 0 |
| Slice 2 单元 | 37 | 0 | 0 | 0 |
| Atomic 2 PostgreSQL | 1 | 0 | 0 | 0 |
| Atomic 3 PostgreSQL | 1 | 0 | 0 | 0 |
| Atomic 4 PostgreSQL | 1 | 0 | 0 | 0 |
| Slice 2 PostgreSQL | 1 | 0 | 0 | 0 |
| 合计 | 468 | 0 | 0 | 0 |

四项集成身份为 test_dedicated_demo_postgres_lifecycle、test_dedicated_demo_business_tools、test_dedicated_refund_workflow_postgres、test_dedicated_refund_approval_binding_postgres。托管 PostgreSQL 为 PASS，本地真实 PostgreSQL 为 NOT RUN。[Main 业务专项日志](https://github.com/WmsL2/agentforge/actions/runs/49798084945/job/153422729361)

本地实施阶段 629 项离线回归通过，PR CI #248 后端 2200 passed、140 skipped，前端 1062 passed，浏览器 42 passed。数字按各自阶段/套件保存，业务专项跳过为零。独立实施审查、最终源码审查、合并就绪审查均 PASS，维护者已接受合并就绪结论。[PR CI #248](https://github.com/WmsL2/agentforge/actions/runs/49764280597) · [授权记录](../project-context/authorization-log.md)

## 完成内容及生产调用链

execute_demo_job（Demo 执行入口）验证固定环境、Run 绑定、输入和执行租约。BackgroundRunExecutor（后台运行执行器）将事务配置传入持久化层。普通 Demo 检查点先按审批表、检查点表顺序取得写锁，再校验租约和写 Run；业务审批中断优先进入已验证 Demo 根事务。

审批中断保存暂停 Run、检查点、真实 ApprovalRequest（审批请求）和待审批业务授权绑定。钩子校验真实申请、完整载荷和对象关系，刷新后再次验租约。成功退出事务后才推进本地序号。[组合入口](../../backend/app/demo_business/workflow_composition.py) · [审批绑定](../../backend/app/demo_business/approval_binding.py)

DemoRefundApprovalService（业务审批服务）复验审批人权限、原发起人运行权限、pending 真实审批、申请、授权快照、摘要和数据库时间。通用 prepare_decision（准备决定）上下文绑定服务/会话/事务/操作者，stage_approval 与 stage_rejection（批准/拒绝暂存）保持事务中立。批准在一个根事务中保存真实决定、解除中断检查点和 APPROVED 申请；拒绝同步拒绝业务记录并取消 Run，保留原检查点。[通用审批](../../backend/app/services/workflow/application/approval/service.py) · [业务审批](../../backend/app/demo_business/refund_approval_service.py)

最外层事务成功提交后记录观察并入 Demo 专用队列。显式消费通过固定 Demo 入口恢复同一 Run。派发失败保留已提交决定，旧租约下未取得执行权时，核对持久状态并等待租约释放/到期后显式重入队。Refund Guard（退款防护）继续默认拒绝，实际 PostgreSQL 测试核对恢复后的 DENIED、付款状态和原账本集合。[派发与恢复](../../backend/app/demo_business/workflow_composition.py) · [退款防护](../../backend/app/demo_business/refund_guard.py)

P1-01 至 P1-04 的审批竞争、过期拒绝、旧租约恢复和跨 Run 表锁顺序均完成修订及对应托管验收。P2-01 的 CI 步骤标题已更新。关闭时没有已发现但未审查的 P0/P1。

## 失败、偏差与保留边界

CI #247 在 Slice 2 初始化知识库时因前序用例同名而失败。815ac06 仅修改白名单集成测试，为知识库名称增加 UUID，后续完整 CI #248 和 #249 通过。CI 修复 commit/push 缺少单独对应批准，流程偏差 D01 已记录，维护者要求保留既有结果，随后正式批准合并。[失败 CI #247](https://github.com/WmsL2/agentforge/actions/runs/49763818245) · [修复提交](https://github.com/WmsL2/agentforge/commit/815ac063b7ce5f1773d083cdf42a70daeb7a772a) · [D01](../project-context/authorization-log.md)

实际退款执行授权和幂等执行仍属于后续阶段，Atomic 5 整体尚未关闭，Slice 3 未授权。风险责任人 WmsL2、2026-12-22 复审期限、隔离环境限制和单独生产/发布批准继续按原决定保存。[风险原文](security-risk-decision-2026-12-15.md) · [当前状态](../project-context/current-state.md)
