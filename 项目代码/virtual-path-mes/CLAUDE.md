# CLAUDE.md

本仓库的工程口径、环境事实、结构速查与踩坑记录统一维护在 **[`AGENTS.md`](./AGENTS.md)**，该文件是唯一权威来源（数字与架构口径以其「口径表」一节为准）。

补充约定：

1. 仓库内只放工程文档（部署、架构、口径、验证报告）与模块 README；业务分析、求职材料、会议纪要一律不入仓库。
2. 涉及项目架构或数字的表述，先查 `AGENTS.md` 口径表，不要凭记忆写。
3. 提交门槛：`mes-ai-service` 跑 `pytest tests/ -q`（104 用例全绿）；前端跑 `npm run build`。
4. 本仓库基于 Virtual Path MES（MIT）二次开发，`LICENSE` 与 README 致谢保持原样，不要移除署名。
