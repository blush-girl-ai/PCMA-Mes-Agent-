# 前端使用指南（华尔 PCBA MES 智控平台）

> 适用版本：`mes-frontend` v1.0.50　·　控制层部署　·　2026-12-06
> 访问地址：**http://localhost:3000**

---

## 一、登录

| 项 | 说明 |
|---|---|
| 地址 | http://localhost:3000 （nginx 已反代到 API 网关 :9090） |
| 账号 | `admin` |
| 密码 | `admin123` |
| 图形验证码 | 4 位，字符集 `ABCDEFGHJKLMNPQRSTUVWXYZ23456789`（不含易混的 I/O/0/1），**不区分大小写**；点击画布可换一张 |

**快捷登录**：点击登录页下方的「管理员 admin」标签，账号密码会自动填好，
只需再输入画布上的 4 位验证码即可。

> 登录后 token 存在浏览器 localStorage，路由守卫（`router/index.ts`）会校验 token 与权限码，
> 无权访问的页面会提示「无权限访问该页面」并自动跳回工作台。

---

## 二、菜单总览（5 组 22 项）

| 分组 | 菜单 | 直达 URL | 权限码 | 页面职责 |
|---|---|---|---|---|
| **生产监控** | 工作台 | `/dashboard` | — | 全厂总览：KPI、PCBA 工艺流程画布、工单进度、告警流、AI 洞察 |
| | 设备监控 | `/device` | `device:view` | 设备列表/详情/历史曲线 + 4 类 AI 分析 |
| | 报警中心 | `/alarm` | — | 告警列表、确认、解决 |
| | AI 生产助理 | `/ai-assistant` | — | 多 Agent 工作台（SSE 事件流 / 5 专家泳道 / 维修草稿人工确认） |
| **生产管理** | 工单管理 | `/workorder` | `workorder:view` | 工单全生命周期 + 报工 |
| | 生产调度看板 | `/planning-board` | `planning:view` | 排产甘特/看板、冲突检测、下发 |
| | 工艺管理 | `/process` | `process:view` | 工艺模板 + 工序 + 参数 + 校验 |
| | 质量管理 | `/quality` | `quality:view` | 质检记录、判定、正向追溯 |
| | 视觉质检 | `/vision-inspect` | `quality:view` | 视觉模型训练/预测（需视觉质检服务） |
| | 生产报表 | `/report` | `report:view` | 产量/良品/OEE 统计与重算 |
| **基础数据** | 生产线 | `/production-line` | — | 产线增删改查 |
| | 工位管理 | `/workstation` | — | 工位增删改查（归属产线） |
| | 物料管理 | `/material` | — | 物料档案 + 库存 |
| | BOM管理 | `/bom` | — | BOM 头 + 工序明细 + 校验 |
| | 库存管理 | `/inventory` | — | 库存查询、调整、出入库流水 |
| **系统管理** | 角色管理 | `/role` | `role:manage` | 角色 + 权限分配 |
| | 菜单管理 | `/menu` | `role:manage` | 菜单/路由维护 |
| | 权限管理 | `/permission` | `permission:manage` | 权限码维护 |
| | 知识库管理 | `/knowledge` | — | 文档上传、向量化、检索 |
| | 系统设置 | `/settings` | — | 版本信息、更新检查 |
| | 个人中心 | `/profile` | — | 资料修改、改密 |

> 侧边栏会按当前用户的权限码过滤菜单（`MainLayout.vue` 的 `visibleMenuGroups`），
> 没配权限码的菜单任何角色都可见。

---

## 三、背景与口径

**产品**：北京华尔科创的 PCBA MES（大尺寸板）。范围是 1 个厂房、5 条 PCBA 产线（SMT 贴片 → 回流焊 → AOI → 插件波峰焊 → 三防涂覆 → 测试包装）。物料口径：FR-4 / 铝基板 / CEM-3 基材的 PCBA 板卡，不是锂电池电芯。工单按 BOM 拆 SMT/DIP/测试子工单，一天一批，结批回传完工。历史沿革：V20/V21 曾是锂电语义，V24 已幂等转换为 PCBA 语义（编码不变、数值不动），验证报告见 `sql/V24_verification_report.md`。

**上下游**：上游 ERP（收工单/物料主数据，回传生产结果）；下游 PLC/SCADA、WMS；旁挂 QMS/OA/PLM。

**上游参照**：基于 Virtual Path MES（MIT）二次开发，署名见 LICENSE 与 README 致谢。

## 四、逐页说明

### 1. 工作台 `/dashboard`

登录后的落地页，五层信息：

1. **欢迎栏** — 姓名 + 「华尔 PCBA 大尺寸板 · 日期 · 时间」，右上角「AI 洞察」按钮 + 刷新按钮
2. **KPI 指标条** — 设备总数 / 运行中 / 空闲 / 告警（数据源 `dash_device_status`）
3. **PCBA 工艺流程画布** — 锡膏印刷→SPI→贴片→回流焊→AOI→插件→波峰焊→三防涂覆→ICT/FCT 九工序，每工序实时设备状态与告警角标，点击下钻设备/质量页
4. **工单进度 + 告警实时流** — `getWorkOrderPage` / `getAllAlarms` + WebSocket 推送
5. **AI 生产智能洞察** — 可开「自动」开关自动刷新；右上角显示 `LIVE`（AI 服务在线）或「AI 服务未连接」

> 「AI 洞察」调用 `llmChat`；**未配置 `DASHSCOPE_API_KEY` 时会降级为规则兜底**，
> 仍能出结论，但不如大模型推理完整。配置后执行
> `.\deploy\control.ps1 restart -Service mes-ai-service` 生效。

---

### 2. 设备监控 `/device`

| 区域 | 说明 |
|---|---|
| 统计条 | 设备总数 / 运行中 / 空闲 / 故障 |
| 状态筛选 | 全部 / 运行 / 空闲 / 故障 |
| 状态分布 | 饼图（运行中·空闲·故障·维护） |
| 设备卡片 | 每台设备一张卡，右上角有 **故障预测**、**SPC 分析** 两个快捷按钮 |
| 设备详情弹窗 | 温度/转速/利用率等实时值 + **启动 / 停止**（经 MQTT 下发到 `mes/device/{code}/command`）+ 历史曲线 |
| 历史曲线 | 时间范围 6 小时 / 24 小时 / 3 天 / 7 天 |

**4 类 AI 分析**（都在弹窗或卡片按钮里触发）：

| 分析 | 接口 | 产出 |
|---|---|---|
| 故障预测 | `predictDeviceFault` | 故障概率与时间窗口 |
| SPC 过程能力 | `analyzeSPC` | Cp/Cpk/Pp/Ppk 等制程能力指标 |
| 能耗优化 | `optimizeEnergy` | 节能建议 |
| 产能预测 | `predictCapacity` | 产能与瓶颈预测 |

分析结果会**落库**（`listAnalyses` / `saveAnalysis` / `deleteAnalysis`），
在弹窗右侧「分析记录」里可回看和删除。

> 设备状态由 **Kafka** 汇入：设备端（.NET 网关 / MQTT）→ Kafka `mes-device-data` →
> 看板 `KafkaDeviceDataConsumer` → `dash_device_status` + 自动建/结告警 + 写 InfluxDB。
> 没设备端时设备列表是静态历史数据。

---

### 3. 报警中心 `/alarm`

- 列：告警编码 / 告警信息 / 级别（INFO·WARNING·CRITICAL）/ 状态 / 发生时间
- 操作：**确认**（ACK）→ **解决**（可填处理说明）；列表页有「重试」「取消」
- 告警**自动产生**：设备状态由正常变 `ALARM` 时，看板消费端自动建一条 ACTIVE 告警；
  状态恢复时自动置为 `RESOLVED` 并写「设备状态恢复正常，自动解决」
- 级别按温度推断：>85°C → CRITICAL，>70°C → WARNING，其余 INFO
- 看板重启时会跑一次兜底扫描：设备已是 ALARM 但没有活跃告警的，自动补建

---

### 4. AI 生产助理 `/ai-assistant`（多 Agent 工作台）

三栏布局：左侧会话列表（可搜索、可新建），中间对话流，右侧「专家动态」。走 SSE 流式（`POST /api/v1/agent/stream`），Supervisor 把问题派给 生产/设备/质量/知识/图纸 5 个专家子图，右栏实时渲染：派发徽章（×N 并行 / 串行队列）、每个专家的状态（待命/执行中/完成/失败）、工具调用时间线（工具名 / 参数摘要 / 耗时 ms / 成功失败，tool_call↔tool_result 按 call_id 配对）。

- 直接自然语言提问（如「全厂设备健康度怎么样」「回流焊炉温区告警什么原因」「连锡超差了怎么办」）
- 知识检索回答带**来源卡片**（文档标题 + 页码，点击展开父块内容）
- **唯一写操作 = 维修单草稿**：`need_confirm` 确认卡（设备 / 故障描述 / 优先级）→ 人工「确认提交」后才生成 Redis 草稿并走维修工单流程，AI 不直写业务表；「取消」不产生任何写入
- 顶栏显示模型徽标（qwen-max / deepseek / 规则兜底）与本轮耗时；未配置 LLM Key 时自动走规则兜底，事件流仍完整可视化

---

### 5. 工单管理 `/workorder`

**状态流转**：`草稿 → 已下发 → 生产中 → 已完工 → 已关闭`

| 操作 | 接口 | 说明 |
|---|---|---|
| 查询 / 重置 | `getWorkOrderPage` | 按工单号、产品、数量、状态查 |
| 新建 / 编辑 | `createWorkOrder` / `updateWorkOrder` | 新建时会带出工位列表 |
| **提交** | — | 保存草稿 |
| **下发** | `issueWorkOrder` | 草稿 → 已下发，进入排产 |
| **开始** | `startWorkOrder` | 已下发 → 生产中 |
| **完工** | `completeWorkOrder` | 生产中 → 已完工 |
| **关闭** | `closeWorkOrder` | 已完工 → 已关闭（终态） |
| **报工** | `submitReport` | 生产中状态下录入产量/工时/不良 → 写 `wo_work_report` |
| 库存校验 | `checkStockShortage` | 新建/下发时预检物料够不够 |
| 详情 | `getWorkOrderDetail` | 看工序执行明细 |

报工是**生产统计、OEE、报表的数据源**，没报工报表就是空的。

---

### 6. 生产调度看板 `/planning-board`

页面最大的一块（2800+ 行），三个页签：

- **详情** — 排产任务列表 / 甘特视图
- **变更日志** — 每次调整的记录（`clearPlanningLogs` 可清）
- **冲突** — 资源/时间冲突检测结果

**动作**：

| 按钮 | 接口 | 说明 |
|---|---|---|
| 自动排产 | `autoPlanOrders` | 按现有工单自动生成排产计划 |
| 调整时间 | `movePlanningTask` | 拖动/改单任务时间 |
| 整单移动 | `movePlanningTask` | 整张工单平移 |
| 下发 | `releasePlanning` | 排产结果下发到车间 |
| 取消排产 | `unassignPlanningOrder` | 把工单从排产里摘出来 |
| 冻结 / 解冻 | `freezePlanning` / `unfreezePlanning` | 冻结期间不接受调整 |
| 撤销 | `undoPlanning` | 回退最近一次排产操作 |

---

### 7. 工艺管理 `/process`

三层结构：**工艺模板 → 工序 → 参数**

- 模板级：查询 / 新增 / 编辑 / 复制 / **发布**（`publishTemplate`）/ 删除
- 工序级（`getTemplateDetailInfo` 里维护）：新增工序 / 编辑 / 删除，字段有工序号、工序名、描述、**工时(分)**
- 参数级：`getTemplateParameters` + 增改删，字段有参数编码、参数名、默认值、顺序
- **开始校验**（`checkParameters`）——检查模板必填项是否齐全，模板才能发布

---

### 8. 质量管理 `/quality`

| 操作 | 接口 | 说明 |
|---|---|---|
| 查询 / 重置 | `getQualityPage` | 按批次、工单、产品、时间筛 |
| 创建 | `createQualityRecord` | 手工补录质检记录 |
| **合格 / 不合格** | `passQuality` / `failQuality` | 判定，直接影响合格率统计 |
| **追溯** | `forwardTrace` | 正向追溯：由批次查上游工序/物料批次/设备/操作员/参数快照/质量结果 |
| 删除 | `deleteQualityRecord` | 仅对录错的记录 |

---

### 9. 视觉质检 `/vision-inspect`

模型训练与预测页面：`createModel` / `listModels` / `deleteModel`、`uploadSamples` / `listSamples` / `deleteSample`、
`trainModel` / `getTrainStatus`、`predict`。

> **本机未部署视觉质检服务**（`mes-vision-service` 未构建，体积 3~4GB），
> 这个页面目前会报接口连接失败。需要时：`.\deploy\control.ps1 up -Vision`。

---

### 10. 生产报表 `/report`

- 维度：按日（day）/ 按周 / 按月
- 列：日期 / 产量 / 良品数 / 不良数 / **OEE**
- 数据源：`wo_work_report` + `qms_quality_record`，由看板每 10 分钟定时聚合（也可在页面「重置」手动重算 `rebuildProductionStats`）
- **报表空 → 先去工单管理报工**，报表是报工的聚合结果

---

### 11~15. 基础数据（生产线 / 工位 / 物料 / BOM / 库存）

这 5 页是整条生产链的底座，**建议按这个顺序建**：

1. **生产线 `/production-line`** — 产线编码、名称、状态（当前 5 条）
2. **工位管理 `/workstation`** — 工位编码、名称、**所属产线**、状态（当前 17 个）
3. **物料管理 `/material`** — 物料编码、名称、单位、规格、单价、状态（当前 31 条）
4. **BOM管理 `/bom`** — BOM 头（编号/名称/**产出数量**/版本/状态）+ 工序明细（序号/工序名/备注）
   - 操作：新增/编辑/删除、**验证**（`validateBom`，检查产出数量与工序是否自洽）、**物料**（查看该 BOM 用到的物料）
   - 注意：`bom_item` 没有唯一键，删除是**按 bom_id 整段删后重插**，别手工改库
5. **库存管理 `/inventory`** — 按物料/仓库/批次查库存
   - **调整**（`adjustInventory`）走库存变更，**流水**（`getInventoryTransactions`）看每一笔出入库

---

### 16~21. 系统管理

| 页面 | 主要操作 | 接口 |
|---|---|---|
| **角色管理 `/role`** | 增删改角色；给角色勾选权限（树形） | `getRoleList` / `getRolePermissionsTree` / `assignRolePermissions` |
| **菜单管理 `/menu`** | 菜单、路由路径、组件、排序、启停 | `getMenuList` / `createMenu` / `updateMenu` |
| **权限管理 `/permission`** | 权限码、类型、接口路径、排序、启停 | `getPermissionList` / `createPermission` / … |
| **知识库管理 `/knowledge`** | 上传文档 → 自动切片向量化（Milvus）→ 检索 | `uploadKnowledgeDocument` / `getVectorStatus` / `searchKnowledge` |
| **系统设置 `/settings`** | 版本号、检查更新、系统文档、技术支持 | — |
| **个人中心 `/profile`** | 改资料、改密码、查看登录设备并强制下线 | `updateProfile` / `changePassword` |

> **知识库**当前用的是 **Milvus 服务端模式**（`http://milvus:19530`，
> 集合 `mes_knowledge_chunks`，向量维度 512），检索能返回真实结果。
> 左侧还能看到「向量库状态」和按分类检索。

---

## 五、五条典型业务流程

### 流程 A：生产主链路（最常用）

```
基础数据（产线→工位→物料→BOM→库存）
   ↓
工艺管理：建模板 → 加工序 → 加参数 → 开始校验 → 发布
   ↓
工单管理：新建工单 → 提交 → 下发
   ↓
生产调度看板：自动排产 → 看冲突 → 调整时间 → 下发
   ↓
工单管理：开始 → 报工（录产量/工时/不良）
   ↓
质量管理：建质检记录 → 合格/不合格判定
   ↓
生产报表：产量 / 良品 / 不良 / OEE
```

### 流程 B：设备遥测（现在 Kafka 已打通）

```
设备端（.NET 网关 或 MQTT 直发 EMQX）
   ↓
Kafka topic mes-device-data
   ↓
看板 KafkaDeviceDataConsumer
   ├→ dash_device_status   设备状态（工作台统计、设备监控列表）
   ├→ dash_alarm_event     状态突变自动建/结告警（报警中心）
   └→ InfluxDB              历史遥测（设备监控的历史曲线）
```

手动造一条消息验证链路：

```powershell
'{"deviceCode":"DEV-001","status":"RUNNING","data":{"temperature":63.5,"speed":118.0}}' |
  Out-File -Encoding utf8NoBOM .\msg.json
docker cp .\msg.json mes-kafka:/tmp/msg.json
docker exec mes-kafka sh -c "/opt/kafka/bin/kafka-console-producer.sh --bootstrap-server 127.0.0.1:9092 --topic mes-device-data < /tmp/msg.json"
```

消息进去后：设备监控页会出现 `DEV-001`，工作台「设备总数 +1」，
温度栏变 `ALARM` 的话报警中心会多一条告警。

> 用 `docker cp` 投递文件，不要用 PowerShell 管道直接灌——管道会带 BOM，
> 看板会报 `Unexpected character ('\ufeff')`。

### 流程 C：AI 辅助决策

```
工作台「AI 洞察」            → 全厂口径的 AI 总结（自动/手动刷新）
AI 生产助理 → 多 Agent 工作台 → 健康总览 / 告警诊断（证据门控）/ 知识检索（来源+页码）/ 维修草稿（人工确认）
设备监控 → 卡片上的按钮      → 单台设备的故障预测 / SPC / 能耗优化 / 产能预测
```

### 流程 D：知识库问答

```
知识库管理 → 上传 PDF/文档 → 系统切片 + 向量化（bge-m3 稠密 1024 维 + 稀疏双通道，Milvus）
   ↓
AI 生产助理提问 → 双路召回 + BGE-Reranker 精排 → 回答带来源卡片（标题 + 页码，可展开父块）
```

### 流程 E：权限调整

```
权限管理 → 建权限码（如 report:view）
   ↓
角色管理 → 给角色勾权限
   ↓
用对应账号登录 → 菜单按权限过滤、路由守卫拦截无权限页面
```

---

## 六、页面 ↔ 后端接口对照（排查用）

| 页面 | 后端服务 | 关键接口前缀 |
|---|---|---|
| 工作台 / 设备监控 | `mes-dashboard` :8085 | `/api/v1/dashboard/**`、`/api/v1/services/**` |
| 工单 / 工艺 / 质量 / 报表 | `mes-workorder` / `mes-process` / `mes-quality` | `/api/v1/**` |
| 视觉质检 | `mes-vision-service` :8088 | `/api/v1/vision/**`（未部署） |
| AI 对话 / 分析 | `mes-ai-service` :8087 | `/api/v1/chat/**`、`/api/v1/knowledge/**` |
| 知识库 | `mes-ai-service` | `/api/v1/knowledge/**` |
| 角色 / 菜单 / 权限 / 用户 | `mes-auth` :8081 | `/api/v1/system/**`、`/api/v1/auth/**` |

网关统一入口 **http://localhost:9090**，前端 nginx 已把 `/api` 代理过去；
Knife4j 接口文档在 `http://localhost:8081~8085/doc.html`。

---

## 七、常见问题

| 现象 | 原因 / 处理 |
|---|---|
| 登录页一直转圈 | 先看 `.\deploy\control.ps1 health`；认证服务 (:8081) 不通则前端 `probeSystem()` 也测不出来 |
| 提示「无权限访问该页面」 | 账号缺该页面的权限码，去「角色管理」勾权限 |
| 设备监控没有实时变化 | 设备端没在发消息；Kafka 链路见流程 B |
| 报表没数据 | 没报工（报表是 `wo_work_report` 的聚合） |
| AI 回答很浅 | 没配 `DEEPSEEK_API_KEY`，当前是规则兜底 |
| 视觉质检页报错 | 视觉质检服务未部署，`.\deploy\control.ps1 up -Vision` |
| 知识库检索没结果 | 先确认文档已上传且「向量库状态」正常 |

**看日志**：

```powershell
.\deploy\control.ps1 logs -Follow -Service mes-dashboard
.\deploy\control.ps1 logs -Follow -Service mes-kafka
docker logs mes-kafka --tail 100
```

---

## 八、已知缺口

- **用户管理页未接入**：后端接口可用（`/api/v1/system/users`，当前 5 个用户），
  前端 `views/user/UserView.vue` 写好了，但**没有路由也没有菜单入口**，目前只能在「角色管理」里改权限。
- **AGENTS.md 里写的「19 项菜单」已过时**：侧边栏实际是 **4 组 21 项**（见第二节）。
- 视觉质检服务默认不部署，相关页面与 AI 的视觉能力不可用。
