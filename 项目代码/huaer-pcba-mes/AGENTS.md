# AGENTS.md

> 本文件供编码 agent 自动加载，也是本仓库工程口径的唯一权威来源（`CLAUDE.md` 指向本文件）。
> 冲突时：**数字与架构口径以本文件「口径表」一节为准**。

---

## 0. 项目出处（署名）

本仓库基于开源项目 **Virtual Path MES**（MIT License, Copyright (c) 2026 xianshi3 and Virtual Path MES contributors，github.com/Virtual-Path/virtual-path-mes）二次开发：完成 PCBA 领域化改造（语义迁移 V24、知识库重建、多 Agent AI 服务、移动端 H5、全栈容器编排、测试与评测体系）。`LICENSE` 保留原 MIT 声明；README「致谢」与前端「关于」页同步署名。

## 1. 仓库构成

| 目录 | 说明 |
|---|---|
| `mes-gateway` / `mes-auth` / `mes-workorder` / `mes-process` / `mes-quality` / `mes-dashboard` | Java 17 + Spring Boot 3.2.5 服务，端口 9090 / 8081–8085 |
| `mes-common` | 公共库（`Result` / `PageResult` / 安全注解 / 实体基类），**不是可部署服务** |
| `mes-ai-service` | Python 3.12 + FastAPI + LangGraph，端口 8087（多 Agent / 预测 / SPC / 能耗 / RAG 知识库） |
| `mes-vision-service` | Python + anomalib PatchCore 视觉质检，端口 8088，CPU 推理 |
| `mes-frontend` | Vue 3.5 + TS + Vite 6 + Element Plus 管理端，端口 3000（工业深蓝+青视觉体系） |
| `mes-mobile` | Vue 3 + Vant 4 移动端 H5（报工/点检/首件/告警），端口 3001 |
| `mes-device-gateway` | .NET 8 + MQTTnet + Kafka 设备接入网关，容器内 5000 |
| `mes-device-simulator-wpf` | WPF 设备数据模拟器（PCBA 产线工况） |
| `sql/` | `init.sql` 全量安装 + `V2…V26` 增量迁移（V24=PCBA 语义转换，V26=移动端点检授权） |
| `scripts/` | 仓库级运维脚本（`telemetry_feeder.py` 遥测喂数等） |
| `deploy/` | 全栈容器编排（`docker-compose.control.yml` + `control.ps1` + 各服务 Dockerfile + `postgres/init/`） |
| `data/models/` | 本地模型权重（bge-m3 / bge-reranker-v2-m3），**gitignored，不入库** |

## 2. 常用命令

```bash
# ===== 容器化全栈（演示/交付路径）=====
docker compose --env-file .env -f deploy/docker-compose.control.yml up -d   # 17+ 容器
powershell -File deploy/control.ps1 up                                      # Windows 封装

# ===== 宿主机开发模式 =====
make docker            # 基础设施（MySQL/Redis/Kafka/EMQX/InfluxDB/PostgreSQL/Milvus）
make backend           # 6 个 Java 服务
make ai                # = cd mes-ai-service && .venv/Scripts/python.exe -m src.main
make frontend          # npm install && npm run dev

# ===== AI 服务 =====
cd mes-ai-service && .venv/Scripts/python.exe -m pytest tests/ -q     # 测试（104 用例）
.venv/Scripts/python.exe scripts/rebuild_kb_index.py                  # 重建 bge-m3 向量索引（约 2 分钟）
.venv/Scripts/python.exe evals/retrieval_eval.py --backend bgem3      # 检索评测（40 题）
.venv/Scripts/python.exe loadtest/agent_loadtest.py                   # Agent 压测（需 LLM key）

# ===== 设备遥测喂数 =====
./mes-ai-service/.venv/Scripts/python.exe scripts/telemetry_feeder.py --direct   # 兜底：直写 InfluxDB+MySQL
# 完整链路：WPF 模拟器 → EMQX(MQTT) → mes-device-gateway → Kafka → Java 消费 → InfluxDB
```

- Python 一律用 `mes-ai-service/.venv/Scripts/python.exe`（Windows），系统 `python` 没装 langgraph/torch。
- RAG 精排依赖在 `requirements-rag.txt`（torch CPU + FlagEmbedding）；容器构建由 `deploy/docker/ai.Dockerfile` 的 `INSTALL_RAG` ARG 控制。
- **Windows 控制台是 GBK**：脚本 `print` 中文易乱码，需要输出时写 UTF-8 文件再读。
- 模型权重从 ModelScope 拉（hf-mirror 对大文件限速）；github.com 直连被墙时用 `https://ghproxy.net/https://github.com/...` 前缀。

## 3. 口径表（汇报/文档/注释都必须与此一致）

**架构说法**：「网关前置的多模块服务化架构」——7 个 Maven 模块，`mes-common` 是公共库，**6 个可部署服务**（auth/workorder/process/quality/dashboard/gateway，端口 8081–8085 + 9090）。**不是完整微服务**：没有 Nacos、没有 OpenFeign、没有 Sentinel；服务间只有 `StockCheckClient` 一处 RestTemplate 直连。被问起必须答"没用"。

**关键数字**

| 项 | 值 | 依据 |
|---|---|---|
| AI Agent 工具 | **22 个唯一工具 / 23 个绑定**（`create_repair_draft` 跨生产/设备子图复用），按 PRD 编号分区：生产 01-05+21 / 设备 06-11+21 / 质量 12-15 / 知识 16-18+22 / 图纸 19-20 | `tools.py` `TOOL_DEFINITIONS`；`agents/registry.py` `SPECIALISTS` |
| Agent 编排 | **LangGraph 1.2.22 多 Agent**：Supervisor（单 `delegate_tasks` 工具）+ 5 张专家子图；`Send` 并行扇出**最多 8 任务**，sequential 依赖队列**最多挂起 4**（超出截断记 `queue_overflow`）；旧单图 `agent ⇄ tools` 保留为降级路径 | `supervisor_graph.py`、`agent_graph.py` |
| 模型 | 默认**通义千问 `qwen-max`**（DashScope OpenAI 兼容端点）；无 `DASHSCOPE_API_KEY` 回退 DeepSeek `deepseek-chat`；两者皆无走规则兜底。token 用量按天记 Redis（TTL 8 天） | `llm_service.py` |
| Agent 超时 | 单工具 HTTP 8s / 全局预算 100s（Supervisor 18s / 专家 30s / 汇总 20s）/ **外层硬超时 105s，超时保留已完成步骤快照**（`snapshot_steps()`） | `config.py`、`orchestrator.py` |
| 会话上下文 | 历史窗口最近 **8 条**；语义记忆 900 字注入预算；会话焦点 Redis 1800s；限流 60 次/分钟 | `llm_service.py`、`memory.py` |
| Agent 存储 | 检查点三级降级 **PostgreSQL → MySQL → 内存**（`ai_agent_checkpoints` + `_writes`，7 天 / 每 thread 50 条）；语义记忆 PG/MySQL 双方言 + Redis 镜像 | `checkpoint_mysql.py`、`memory.py` |
| 流式接口 | `POST /api/v1/agent/stream`，12 类事件（agent_start/supervisor/dispatch/agent_step/tool_call/tool_result/need_confirm/agent_result/report/done/error + `: ping` 心跳 15s）；前端 AI 工作台三栏可视化 | `router/agent.py`、`views/ai/workbench/` |
| 意图 | **8 类**（健康总览/设备监控/告警诊断/工单/知识检索/分析/库存/闲聊） | `task_planner.py` |
| 知识库 RAG | **9 篇** PCBA 文档（SMT/回流焊×2/波峰焊/IPC-A-610×2/SPC/设备保养/工单规范）；**bge-m3 稠密 1024 维 + 稀疏双通道**，**BGE-Reranker-v2-m3 精排**；父子分块（子 320 / 父 1200 token）带**页码元数据**（`get_manual_parent_chunk` 回传）；Milvus 集合 `mes_knowledge_chunks_bm3`；RRF 融合；六级降级（bge-m3 → 哈希向量 → TF-IDF → JSON 关键词）；检索评测 40 题 Top3 命中 100% | `embeddings.py`、`reranker.py`、`knowledge_base.py`、`evals/` |
| AI 安全边界 | **AI 不直写业务表**：生产专家唯一写操作 `create_repair_draft` → Redis 草稿 → SSE `need_confirm` 人工确认 → 经 Java 维修工单流程落库；设备专家只诊断（`closes_alert` 恒 False，不下发参数/不远程复位/不关告警） | `specialist_production.py`、`specialist_device.py` |
| 设备专家流程 | 固定四步证据门控：收集证据 → 写原因（必须引用 `[证据N]`）→ 核对引用 → 出报告；无证据不出诊断 | `specialist_device.py` |
| 数据库 | **40 张表**（`init.sql` 30 + V22 `ai_kb_documents` + V23 五张 + V25 `mes_inspection`/`eq_repair_order`/`qms_first_article` + `ai_kb_parents`） | `sql/` |
| 设备遥测链路 | WPF 模拟器 → MQTT(EMQX 1883) → .NET 网关 → Kafka(9094) → Java 消费 → InfluxDB `mes_metrics` + MySQL 告警；兜底 `scripts/telemetry_feeder.py --direct`；AI 侧 `query_iot_timeseries` 读近 2h | `scripts/`、`tools.py` |
| 前端 | 管理端 **5 组 22 项菜单**（权威清单 `MainLayout.vue`）；驾驶舱 = **PCBA 九工序流程画布**（锡膏印刷→SPI→贴片→回流焊→AOI→DIP→波峰焊→三防涂覆→ICT/FCT，真实设备 API 喂状态）；**three.js 3D 已移除**，设备页为 2D 状态墙；视觉体系 = 工业深蓝（`--bg-app:#08131f`）+ 青色主色（`--accent:#06b6d4`），全站 CSS 变量 | `styles/global.scss`、`components/dashboard/ProcessFlowCanvas.vue` |
| 移动端 | H5 **8 路由**（登录/工作台/报工/点检/首件/告警/工单/我的），容器端口 3001 | `mes-mobile/src/router` |
| 容器化 | `deploy/docker-compose.control.yml`：MySQL/Redis/Kafka/EMQX/InfluxDB/PostgreSQL(宿主 5433)/Milvus 三件套 + 6 Java + AI + 前端 + 移动端 | `deploy/` |

**产品**：北京华尔科创的 **PCBA MES**（大尺寸板）。1 个厂房、5 条 PCBA 产线（SMT 贴片 → 回流焊 → AOI → 插件波峰焊 → 三防涂覆 → 测试包装）。物料口径：**FR-4 / 铝基板 / CEM-3 基材**的 PCBA 板卡（不是锂电池、不是电芯）。工单按 BOM 拆 SMT/DIP/测试子工单，一天一批，结批回传完工。历史沿革：仓库 V20/V21 曾是锂电语义，**V24 已幂等转换为 PCBA 语义**（主键/编码不变、数值不动，只改语义字段），验证报告 `sql/V24_verification_report.md`。

**上下游**：上游 ERP（收工单/物料主数据，回传生产结果）；下游 PLC/SCADA、WMS；旁挂 QMS/OA/PLM。表述时要能说清每个系统**传什么数据**。

## 4. 文档存放规矩

- 仓库内只放**工程文档**（部署、架构、口径、验证报告）；模块说明放模块 README。
- **业务分析、求职材料、会议纪要一律不入仓库**（写到仓库外的本机目录）。
- 涉及项目架构或数字的表述，以本文件「口径表」为唯一口径来源。

## 5. 写作红线

这是**真实的面试项目**，文档与注释按真实项目正面表述。不要写「Demo」「演示」「未接」「展示型」，也不要写自我标注式的红线说明。要写就写：已打通 / 已落地 / 配套设施 / 初始化数据 / 种子数据。

（文件名 `V21__battery_full_demo_data.sql` 是既有迁移路径，引用时保持原样；语义已由 V24 转换。）

## 6. 数据脚本约束

- 顺序：`init.sql`（全新）或 `V2 → … → V26`（既有库）。
- **V16/V17/V18/V19 内部写了 `USE mes_db;`**：想隔离验证要把脚本里的库名 sed 掉再跑。
- V20/V21/V24 是**幂等**的。V24 语义转换三原则：**主键与编码一律不变**（`device_code`、`WS-*`、`LINE-*`、工单/物料/BOM id）；**数值不动**；`wo_work_order.product_name` 必须与 `material.material_name` **逐字一致**，否则齐套校验匹配不到 BOM。
- 负数表达式不要用 `CAST(... AS UNSIGNED)`（ERROR 1690 下溢），用 `AS SIGNED`。
- `bom_item` 无唯一键，必须按 `bom_id` 整段先删后插。
- 报工 → 生产统计 → OEE 由 Java 侧 `ProductionStatsAggregationServiceImpl` 复算，脚本数值必须与之一致（`run_time = 10 分钟桶数 × 10min`、`performance = min(1, 30s × 产量 / run_time)`、`oee = A × P × Q`），复算后偏差必须为 0。

## 7. mes-ai-service 结构速查

```
src/
├── app.py                  create_app()：JWT 中间件、路由注册、init_db/init_kb_db
├── main.py                 入口（先加载根 .env）
├── security.py             HS256 JWT 校验 + contextvar 持有 token（供工具透传）
├── router/                 agent / llm / analysis / prediction / knowledge（前缀 /api/v1/kb）
└── services/
    ├── agent_service.py    门面：multi_agent 开 → 委托 MultiAgentOrchestrator
    ├── agent_graph.py      旧单 Agent 图（agent⇄tools），降级路径
    ├── agents/             多 Agent 协同
    │   ├── config.py          agent.* + AGENT_* 环境变量（扇出 8 / 队列 4）
    │   ├── events.py          contextvar 事件发射器
    │   ├── registry.py        专家定义 / 工具分区（22 工具 23 绑定）/ REPEATABLE_TOOLS / 兜底路由
    │   ├── state.py           SupervisorState + merge_results + pending reducer
    │   ├── supervisor_graph.py 父图：路由 → Send 扇出 → merge → synthesize + snapshot_steps
    │   ├── specialist_production.py ReAct 查询 + create_repair_draft 人工确认门控
    │   ├── specialist_device.py     四步证据门控诊断（并行取数 + 因果关联）
    │   ├── specialist_quality.py    并行取数（quality_summary + defects）
    │   ├── specialist_knowledge.py  固定检索链（文档+页图并行，不 bind_tools）
    │   ├── specialist_drawing.py    固定图纸链（search_drawings → get_drawing_page）
    │   ├── tool_runtime.py    工具执行器（事件/去重/kb 兜底/步骤缓冲）
    │   ├── checkpoint_mysql.py 自研 BaseCheckpointSaver：PostgresBackend + MySQLBackend + 内存三级降级
    │   ├── memory.py          语义记忆（PG/MySQL + Redis 镜像，规则抽取按新工具名）
    │   └── orchestrator.py    分级超时 / 105s 硬超时保快照 / 报告 / 记忆回写 / 用量记账
    ├── task_planner.py     规则意图/实体/计划 + Redis 会话焦点（兼作路由兜底）
    ├── report_builder.py   LLM JSON 报告 + 规则兜底（工具结果→要点/表格）
    ├── tools.py            22 个 OpenAI function 工具 + TOOL_DISPATCH + execute_tool（地址走 env）
    ├── knowledge_base.py   检索门面：双通道向量 + 精排 + RRF + 父子块 + 页码元数据 + 六级降级
    ├── documents.py        上传解析/切块/入库（ai_kb_documents / ai_kb_parents / synthetic_page_spans）
    ├── embeddings.py       bge-m3（稠密 1024 + 稀疏）→ 哈希向量降级；权重目录三级探测
    ├── reranker.py         BgeReranker（BGE-Reranker-v2-m3 cross-encoder），权重缺失自动旁路
    ├── vector_store.py     MilvusClient：server → Lite → disabled；建集合后显式 load_collection
    ├── conversation_store.py  MySQL 会话/消息/分析历史
    ├── redis_store.py      Redis 封装（含 incrby 用量累计），连不上静默降级
    ├── quality_predictor.py / inference_service.py  LightGBM 预测（Redis 走 REDIS_HOST env）
    └── llm_service.py      qwen-max/deepseek 双供应商 + 用量记账 + langchain 双句柄
scripts/rebuild_kb_index.py    全量重建 bm3 集合（父块+子块+稀疏向量+页码 spans）
evals/                          检索评测（40 题三类）与报告
loadtest/                       Agent 并发压测
```

**已 know 的坑**：

1. `tools.py` 后端地址全走 `os.getenv`（`MES_BASE_URL` / `AUTH_BASE_URL` / `WORKORDER_BASE_URL` / `PROCESS_BASE_URL` / `QUALITY_BASE_URL`，超时 `TOOL_HTTP_TIMEOUT`），本地默认 `localhost:80xx`，容器内由 compose 注入服务名。新增工具沿用 env，不要硬编码。**Redis 同理**：任何自建 `redis.Redis(...)` 必须 `os.getenv("REDIS_HOST"/"REDIS_PORT")` 优先，只读 config.yaml 会在容器内连 localhost 失败。
2. `create_work_order` 保留在 `TOOL_DISPATCH` 做兼容，但**不在 `TOOL_DEFINITIONS`**——不向 LLM 暴露；AI 的唯一写路径是 `create_repair_draft`。
3. 工具的 JWT 透传靠 `src/security.py` 的 contextvar，由 `app.py` 的 HTTP 中间件写入。**不要**改成 FastAPI `Depends`——依赖与端点之间 contextvar 不传播，会 401。
4. `httpx` 客户端一律 `trust_env=False`，否则被系统代理劫持。
5. 持久化 checkpointer 与 `add_messages` 叠加会导致历史重复追加。需要「每轮重建上下文」时用 `RemoveMessage(id=REMOVE_ALL_MESSAGES)` 重置。
6. 自定义 `BaseCheckpointSaver` 必须实现异步方法（`aget_tuple/aput/alist/aput_writes`）。
7. **MilvusClient 带 schema 建集合后不保证自动 load**——released 状态下 search 静默返回空。`vector_store._load_collection()` 在 ensure/重建后显式 load，别删。
8. `get_stream_writer()` 的 custom 事件传不出子图（v3 协议作用域限制），一律走 `events.emit()`（contextvar）。
9. 碰 Milvus 集合名的脚本（重建/评测）必须与 API 服务同一 embedding profile：bgem3 → `mes_knowledge_chunks_bm3`，hash → `mes_knowledge_chunks`。跑错 profile 命中 0 条。
10. PostgreSQL 容器**只在数据卷首次初始化时**应用 `POSTGRES_PASSWORD` 与 `docker-entrypoint-initdb.d`；卷已存在时改 .env 不生效，需 `ALTER USER` 改密码、手动灌 `deploy/postgres/init/01_agent_schema.sql`。
11. Windows 下 `DASHSCOPE_API_KEY` 注意 User 级环境变量会遮蔽 `.env`——排查时对比 User/Process 两个作用域。

## 8. 编码与测试约定

- Python：类型标注 + 中文 docstring；服务层方法不抛异常到编排层（返回 `{success, error}` 结构）。
- AI 服务测试不依赖真实 LLM/后端/权重：`ScriptedModel` 假模型 + `monkeypatch` 替换 `execute_tool`；知识库测试用 `FakeVectorStore`；embedding 测试用哈希后端。**104 用例全绿是提交门槛**。
- 测试夹具的工具名必须与 `TOOL_DEFINITIONS` 同步（改工具名要全仓 grep 旧名，含 tests/、memory.py、report_builder.py、task_planner.py）。
- Java：Controller 返回 `Result<T>`；权限用 `@RequirePermission("domain:action")`，由 `SecurityInterceptor` 校验；新增权限码要补 `sys_role_permission` 种子（参照 V26）。
- 前端：API 封装在 `src/api/*.ts`，axios 全局实例解包 `{code,message,data}`——SSE 用原生 `fetch`；样式一律引用 `global.scss` CSS 变量，不硬编码色值。
- 提交前至少跑：AI 服务 `pytest tests/ -q`；前端 `npm run build`。

## 9. 多 Agent 协同（已落地）

已实现：Supervisor + **5 个业务子智能体（生产 / 设备 / 质量 / 知识 / 图纸）**，各子图**流程各自定制**——设备是四步证据门控 + 并行取数，生产是 ReAct 查询 + 维修草稿人工确认（`need_confirm` SSE 事件 + `context.confirmed` 回传），质量是并行取数，知识/图纸是固定检索链（不 bind_tools）。工具按业务绑定、允许跨子图复用（22 唯一 / 23 绑定）。另有：PostgreSQL 检查点（三级降级）、会话语义记忆（900 字预算 + Redis 镜像）、SSE 流式（12 类事件）、token 用量按天记账、前端多 Agent 工作台（专家泳道/工具时间线/确认卡/报告卡/来源父块）。

改这块前注意：

1. **`Send` 扇出的分支合并顺序不保证** → `results` 用按 `index` 排序的 `merge_results` reducer，别改成 `operator.add`。
2. **并行分支会同时写 `pending`** → 用「后者覆盖」语义的 `merge_pending`；改成「非空者胜」会让某个分支的队列循环，触发 `GraphRecursionError`。
3. **直接回答的分支必须回 `finalize`**（不能回 `END`），否则 `final_content` 为空。
4. 关闭开关 `agent.multi_agent: false` / `AGENT_MULTI_AGENT=false` 时走旧单图，`/stream` 返回 501。
5. sequential 队列超出 `max_queued`（4）会截断并在 steps 里记 `dropped`/`queue_overflow`——调大扇出时同步检查这里。
6. 生产专家的写路径**只能**是 `create_repair_draft`（Redis 草稿 + 人工确认）；不要给它加直写业务表的工具，这是产品的安全边界，也是面试叙事的一部分。
7. `done` 事件 orchestrator 与 router 各发一条，前端已做首条去重——改流协议时两边同步。

## 10. 演示日 checklist（面试现场）

1. `deploy/control.ps1 up`（或 compose up -d），等全部容器 healthy（约 2-3 分钟）。
2. **`.env` 里 `DASHSCOPE_API_KEY` 必须已填**——无 Key 时多 Agent 编排器不构建（`_get_multi` 门禁），AI 助手只显示错误条，对话演示不可用。填好后 `docker compose ... up -d mes-ai-service` 重建生效。
3. 遥测喂数：`scripts/telemetry_feeder.py --direct` 跑 5 分钟以上，`query_iot_timeseries` 才有近 2h 数据。
4. 健康检查：`curl http://localhost:8087/api/v1/health`；登录 `admin / admin123`（前端 :3000，移动端 :3001）。
5. 知识库/页码改动过才需要：`scripts/rebuild_kb_index.py`（约 2 分钟，bge-m3 CPU 推理）。
6. 演示动线：登录页（品牌）→ 驾驶舱九工序画布 → AI 工作台（健康总览/告警诊断/知识检索三个意图，展示专家泳道+工具时间线+来源页码）→ 维修草稿 need_confirm 确认卡 → 工单/质量页 → 移动端报工/点检。
