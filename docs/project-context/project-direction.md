# 项目方向

状态为既定方向索引，核验日期 2026-12-17，适用源码基线见[入口](README.md)。本轮设计及实施批准见 AUTH-005。[授权来源](authorization-log.md)

## 产品与所有权

AgentForge 定位为 Enterprise Agent Workflow Platform（企业级 Agent 工作流平台），目标是提供企业 Agent 工作流的构建、组合、执行、控制及观测能力。沿用成熟 Web Engineering Foundation（Web 工程底座）与自研 Agent Platform Core（Agent 平台核心）的路线。[基础定位](../BASELINE.md)

底座来源为 Vstorm Full-Stack AI Agent Template，生成器 fastapi-fullstack 0.2.19，MIT 许可。复用 FastAPI、Next.js、PostgreSQL、SQLAlchemy/Alembic、认证、Redis/Celery、Docker、测试和 CI 等通用能力。项目核心围绕工作流领域与执行、AgentRunner（Agent 运行器）协议、工具平台、MCP（模型上下文协议）适配、知识检索、持久化恢复、观测和 Workspace（工作空间）权限开展。[底座及核心所有权](../BASELINE.md) · [分层架构](../architecture.md)

## 已有能力与长期目标

已有能力的版本归属见[版本路线](version-roadmap.md)，精确当前限制见[架构决定](architecture-decisions.md)。当前业务开发线为 v0.14 合成客服与退款演示，以真实源码、确定性 Provider（服务提供方）和隔离数据库验收验证平台组合能力。[v0.14 路线](../v0.14/roadmap.md)

长期方向包含工作流编译/ExecutionPlan（执行计划）、条件路由、Native Agent Runtime（原生 Agent 运行时）、细粒度 Tool Policy（工具策略）及更广泛的运行控制。docs/BASELINE.md 将这些列为自研方向，实施状态须逐项检查源码和阶段验收。当前条件边被校验器拒绝，实际调度顺序和支持节点见架构索引。长期条目需要后续详细设计与授权。[方向来源](../BASELINE.md) · [能力边界](architecture-decisions.md)

## 开发与发布目标

按 Atomic（原子开发阶段）及 Slice（切片）逐步推进，优先复用已验收组件。v0.14 固定八个 Atomic，后续版本由维护者决定。每个阶段明确接口、事务所有权、白名单和验收合同后开展实施。[永久规范](atomic-governance.md)

作品集、技术演示和面试讲解使用实际验证的能力及运行证据。商业 Provider、生产部署、完整恢复演练、Windows 打包和原生库链接等边界按各自来源保留实际状态。[v0.13 发布记录](https://github.com/WmsL2/agentforge/releases/tag/v0.13.0)

生产和正式 v0.14 发布安全批准按维护者单独决定登记。当前风险索引见[当前状态](current-state.md)，后续环境或暴露范围变化先重新审查。
