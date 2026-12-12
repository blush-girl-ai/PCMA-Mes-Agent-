# V24 PCBA 场景语义转换 — 验证报告

- **脚本**：`sql/V24__pcba_scenario.sql`（1023 行，UTF-8）
- **目标库**：容器 `mes-mysql` → `mes_db`（已应用 init.sql + V2~V23）
- **执行日期**：2026-12-11
- **转换语义**：衢州鹏辉「锂电池电芯/PACK」→ 北京华尔科创「大尺寸 PCBA 加工（SMT / 插件波峰焊 / 测试线）」
- **应用状态**：✅ 已应用并复验通过（连续两次执行结果字节一致）

---

## 1. 硬约束达成情况

| 约束 | 结果 | 证据 |
|---|---|---|
| ① 主键/编码一律不变（device_code、WS-*、LINE-*、工单 id、物料 id、BOM id） | ✅ | 设备仍 DEV-001~022/B001~B003，工位 WS-001~017，产线 LINE-001~005，工单 id 1~24，物料 id 1~31，BOM id 1~11 全部保留；仅改名称/规格/单位/型号/工序/参数/缺陷/告警文案/批次号文本 |
| ② 幂等（双条件 IN / 按 id·code 定位 / 纯函数批次重写） | ✅ | 见 §5「幂等性证明」——第二次执行输出与第一次逐字节相同 |
| ③ 逐字一致（product_name=material_name，product_model=spec） | ✅ | 24/24 逐字匹配（§4），BomMatchMapper 齐套口径全部命中非空 BOM |
| ④ 数量类数值不动（报工/run_time/OEE/生产统计） | ✅ | 改前改后 SUM/COUNT 完全一致（§3），Java 复算偏差 = 0 |
| ⑤ 写作红线（无 demo/演示/示例；公司/产品口径正确） | ✅ | 红线扫描 6 处全部 = 0（§6.2）；文案统一为「初始化数据/种子数据」，公司为北京华尔科创，产品为大尺寸 PCBA |

---

## 2. 语义映射落地（库内实际行）

### 2.1 产线（LINE-001~005，编码不变）
SMT贴片一线（大尺寸板） / SMT贴片二线 / 插件波峰焊线 / 测试线（ICT/FCT） / 三防涂覆与组装线

### 2.2 工位（WS-001~017，编码与产线归属不变）
锡膏印刷→SPI检测→高速贴片→多功能贴片（大尺寸）→回流焊接→AOI光学检测→X-Ray检测→分板路由→插件→波峰焊接→切脚后检→ICT在线测试→FCT功能测试→老化测试→三防涂覆→固化组装→包装检验。
`is_bottleneck` 按 PCBA 实际瓶颈重设（回流焊接/插件/波峰焊接/FCT/老化/包装）；`capacity_per_hour` 数值保持不动。

### 2.3 设备（25 台，device_code 不变，重绑到语义匹配工位）
| code | 名称 | 类型 | code | 名称 | 类型 |
|---|---|---|---|---|---|
| DEV-001/010 | 锡膏印刷机01/02 | PRINTER | DEV-014/015 | ICT测试仪01/02 | ICT |
| DEV-002/011 | SPI锡膏检测仪01/02 | SPI | DEV-016/017 | FCT测试台01/02 | FCT |
| DEV-003 | 贴片机01高速 | MOUNTER | DEV-018 | 老化架01 | BURN_IN |
| DEV-019 | 贴片机02大尺寸 | MOUNTER | DEV-021 | 三防涂覆机01 | CONFORMAL |
| DEV-004/**DEV-013** | 回流焊炉01/**02** | REFLOW | DEV-022 | 固化炉01 | CURING |
| DEV-005 | AOI光学检测仪01 | AOI | DEV-B001 | 包装检验线01 | PACKING |
| DEV-006 | X-Ray检测仪01 | XRAY | DEV-B002 | 贴标机01 | LABELING |
| DEV-007 | 分板机01 | DEPANEL | DEV-B003 | 称重打包台01 | PACKING |
| DEV-008 | 自动插件机01 | INSERTION | DEV-009/020 | 波峰焊机01/02 | WAVE |
| DEV-012 | 切脚机01 | TRIMMING | | | |

> **第 25 台设备**：SELECT 确认为 **DEV-013**（原「模组激光焊接线 01」，V21 补录的模组段设备），按任务映射 → **回流焊炉02（REFLOW）**，与 DEV-004 同挂 WS-005 回流焊接工位。PRD 告警样例「REFLOW-02 炉温偏差」→ ALM-PCBA-0014「回流焊炉02 温区5温度上偏差 248℃」；「FCT-02 通信中断」→ ALM-PCBA-0015「FCT测试台02 通信中断」。

### 2.4 物料（31 行逐一映射，id 不变）
- **成品 8 种（FINISHED，id 13~20）**：储能BMS控制板PCBA、PCS功率转换板PCBA、光伏逆变器控制板PCBA、工业控制主板PCBA、大尺寸LED驱动板PCBA、电动汽车充电桩控制板PCBA、服务器背板PCBA、医疗监护仪主板PCBA
- **半成品 3 种（SEMI，id 11/12/24）**：SMT贴片半成品板、波峰焊后半成品板、三防涂覆后成品板
- **原材料/元器件（RAW/SUPPLY，id 1~10、21~23、25~31）**：PCB光板FR-4 TG150、铝基板、SAC305锡膏、助焊剂、红胶、三防漆（聚氨酯）、MCU STM32H743、IGBT功率模块、功率MOSFET、电解电容450V680μF、MLCC电容、片式电阻、板对板连接器、继电器、晶振、LED器件、散热器、锡条Sn99.3Cu0.7、绝缘垫片、防静电包装袋（单位按块/kg/L/支/pcs/个 合理化）
- 成品 spec 示例：`620×520×1.6mm FR-4 TG150 沉金`，与对应工单 product_model 逐字相同

### 2.5 工艺模板/工序/参数
- **模板 1~5**（id 不变）：SMT贴片工艺 / 插件波峰焊工艺 / 测试工艺 / 三防涂覆工艺 / 组装包装工艺；模板 6 IQC-STD 保留 DRAFT
- **工序 16 道**（先删后插，模板 6 不动）：模板1 五道、模板2 四道、模板3/4/5 各按定义
- **参数 14 项**：param_code 双条件 IN 重写 + NOT EXISTS 守卫新增；规格限按 PCBA 工艺（如 reflow_peak_temp 235~245/240℃、wave_solder_temp 255~265/260℃、ict_test_voltage 3.0~5.5/5.0V、coating_thickness 30~80/50μm 等）

### 2.6 缺陷类型（qms_quality_record）
ICT短路 / FCT功能失效 / 涂覆气泡 / 板面划伤 / 缺件（另含立碑/虚焊/偏移/极性反/锡珠的兜底映射），并同步 defect_desc 为 PCBA 语境。

### 2.7 告警（20 条，编码 ALM-PCBA-0001~0020）
覆盖回流焊炉温区偏差、贴片机吸嘴真空不足、飞达卡料、印刷机刮刀压力异常、钢网张力衰减、波峰焊锡渣超标、预热温度异常、AOI误报率超标、SPI锡膏体积偏移、ICT治具接触不良、FCT通信中断、三防涂覆机气流异常、固化炉超温等，与设备名一一对应。

---

## 3. 数值不变性（改前 vs 改后，逐字节比对）

方法：应用前后各执行一次 `snap.sql`（SUM/COUNT 快照），提取全部数字后 `diff`。

| 表 | 指标 | 改前 | 改后 | 结论 |
|---|---|---|---|---|
| wo_work_report | 行数 | 4414 | 4414 | ✅ 不变 |
| | SUM(report_quantity) | 67365 | 67365 | ✅ 不变 |
| | SUM(qualified_quantity) | 67256 | 67256 | ✅ 不变 |
| | SUM(defective_quantity) | 109 | 109 | ✅ 不变 |
| | SUM(device_id) | 81737 | 81737 | ✅ 不变（device_id 引用未动） |
| dash_oee_data | 行数 | 792 | 792 | ✅ 不变 |
| | SUM(run_time) | 2647800000 | 2647800000 | ✅ 不变 |
| | SUM(total/good/defective) | 67363/67254/109 | 67363/67254/109 | ✅ 不变 |
| | SUM(availability/performance/quality/oee) | 735.4887/604.4/790.6921/560.4532 | 同左 | ✅ 不变 |
| dash_production_stats | 行数 | 100 | 100 | ✅ 不变（无重复行） |
| | SUM(plan/completed/qualified/defective) | 345571/67365/67256/109 | 同左 | ✅ 不变 |
| | SUM(oee/avail/perf/qual rate) | 70.0575/91.9389/75.55/99.8354 | 同左 | ✅ 不变 |
| wo_work_order | SUM(plan/completed) | 74611/67095 | 74611/67095 | ✅ 不变 |
| inventory | SUM(quantity/locked) | 58073/890 | 58073/890 | ✅ 不变 |
| inventory_transaction | SUM(quantity/balance) | 62307/1233376 | 62307/1233376 | ✅ 不变 |
| qms_quality_record | 行数 | 60 | 60 | ✅ 不变 |

> **两处语义层 ID/行数变化（均非受保护数值，符合约束）**：
> - `qms_traceability` SUM(equipment_id) 3345→3654：按 V20 §9.5 方法将追溯节点设备归属重绑到真正执行该 PCBA 工序的设备（ID 重指向，行数 210 不变、operator/quantity 不变）。
> - `wo_schedule` 行数 83→77：新工艺模板工序数变化（5+4+3+2+2=16 道，对应 24 工单展开 77 行），属排产计划重建；`wo_schedule_log` 引用的 schedule_id 2201/2301/2401 全部仍存在（完整性校验通过）。

---

## 4. 齐套 JOIN 验证（BomMatchMapper 口径）

- **逐字匹配数**：`product_name=material_name AND product_model=spec` → **24 / 24**
- **BOM 命中**：24 张工单 `matched_bom_id` 全部非空——
  - WO1~5 → BOM 9（SMT贴片半成品板）
  - WO6~9 → BOM 11（波峰焊后半成品板）
  - WO10/14/23 → BOM 1（储能BMS控制板）；WO11 → BOM 2；WO12 → BOM 4；WO13 → BOM 3
  - WO15~18/22 → BOM 6（充电桩控制板）
  - WO19/20/24 → BOM 7（服务器背板）；WO21 → BOM 8（医疗监护仪主板）
- **修正历史漂移**：BOM 1 原 `product_id=8`（错位到集流体铝箔），本次改回 `product_id=13`（储能BMS控制板），否则齐套校验对 WO10/14/23 失配。

---

## 5. 幂等性证明

- 连续执行两次 `V24__pcba_scenario.sql`，第 18 节核对输出 `diff` **无差异**（`apply2.txt == apply3.txt`）。
- 两次执行后再取数值快照 `diff` **无差异**（`after.txt == after2.txt`）。
- 关键幂等手法：批次号为「旧串→新串纯函数」（`LIKE 'LOT-________'`/`LIKE 'PACK-%'` 守卫，转换后不再命中）；param_code / defect_type / order_no 均用 `IN('旧','新')` 双条件；proc_step / bom_item / wo_schedule 先删后插；新增参数用 `NOT EXISTS` 守卫；乱码修复用 `REGEXP` 守卫（还原后不再命中）。

---

## 6. 残留扫描（逐表 REGEXP，MySQL 8）

### 6.1 电池语义残留 = 0（28 个位置全 0）
正则：`电芯|涂布|极片|卷绕|化成|浆料|电池|分容|注液|叠片|铝壳|模组|\bPACK\b|WO-BAT|ALM-BAT|TX-BAT|DEMO-BAT|BAT0|LFP|石墨|负极|正极|隔膜|电解液|集流体|铝箔|铜箔|极耳|汇流排|蓝膜|铝塑膜|气密|辊压|分切|极卷|1P52S|417kWh|314Ah|280Ah|100Ah|60Ah|JR-314`
- 覆盖：产线/工位/设备(name·type·code)/物料(code·name·spec·desc)/BOM/BOM明细/模板/工序/参数/工单(no·name·model·remark)/排产/排产日志/报工(sn_start·remark)/质检(no·defect·desc·remark)/追溯(step·batch·snapshot)/首件/告警(code·msg·device·remarks)/库存(batch·warehouse)/流水(no·batch·remark)/点检/维修单/AI会话·消息·分析/菜单/权限 → **全部 0**
- `\bPACK\b` 用词边界，避免误伤枚举值 `PACKING`（DEV-B001/B003 的 device_type）；`化成` 未误伤任何 PCBA 文案（固化/三防等不含「化成」二字连用）。

### 6.2 写作红线残留 = 0
`演示|示例|DEMO` 对 工单.remark / 报工.remark / 流水.remark / 告警.message·remarks / 排产日志.action_desc / 首件.remark → **全部 0**。报工标记由 `DEMO-BAT-REPORT` → `SEED-PCBA-REPORT`，工单备注 → 「PCBA 场景初始化数据工单」。

### 6.3 历史乱码残留 = 0
V11/V16/V22 时代 latin1 误写（`REGEXP '[âãäåæçèéêëìíîïðñòóôõö]'`）在 库存.warehouse / 流水.remark / 菜单.menu_name / 权限.permission_name / 用户.real_name·nickname·department·position / 告警.message·remarks → **全部 0**（`CONVERT(BINARY(CONVERT(col USING latin1)) USING utf8mb4)` 逆向还原）。

---

## 7. 映射表未覆盖、库内实际发现的电池语义行（已按同风格处理并记录）

转换前对 192 个字符列做了全库 REGEXP 排查，发现任务映射表未点名、但含电池/旧场景语义或历史脏数据的行，均已按 PCBA 风格合理映射：

| 位置 | 发现 | 处理 |
|---|---|---|
| `eq_repair_order`（维修单，8 行） | device_name 为涂布机/卷绕机/激光焊接机/模组测试台/BMS装配台/叠片机02 | 按 device_code JOIN 设备表刷新为对应 PCBA 设备名（锡膏印刷机01/回流焊炉01/波峰焊机01/ICT测试仪01/FCT测试台01/包装检验线01）；fault_desc/suggestion 已通用，保留 |
| `mes_inspection`（点检单，71 行） | 同上 device_name 为旧电池设备名 | 按 device_code JOIN 刷新；items_json（外观/运行/安全/参数点检，ICT 探针/治具项）本就通用，保留 |
| `qms_first_article`（首件，22 行） | work_order_no = WO-BAT-*；items_json 已是锡膏厚度/贴装偏移/ICT/FCT（V23 已 PCBA 化） | work_order_no REPLACE 为 WO-PCBA-*；items_json/remark 保留 |
| `dash_alarm_event` 旧 ALM-DEMO-*（8 行，V16/V18/V20 遗留，含乱码「激光刻蚀机/CNC加工中心B2/质量检测台B」及电池文案） | 与 20 条 ALM-BAT 语义重复且含乱码 | `DELETE WHERE alarm_code LIKE 'ALM-DEMO-%'` 清理，仅保留重写后的 20 条 ALM-PCBA |
| `inventory` / `inventory_transaction` PACK-* 批次（V16 消费电子成品批，PACK 属锂电 PACK 语义命中项） | PACK-IP16-0920 等 8+10 行 | 纯函数重写为 `FG-<后4位>`（成品批），去除 PACK 语义 |
| `inventory_transaction` 旧工序备注（CNC/喷涂/涂布/卷绕/注液/化成 工序产出入库） | V16/V20 遗留工序名 | REPLACE 为 SMT/插件波峰焊/ICT测试/组装包装 工序产出入库 |
| `sys_menu`/`sys_permission`/`sys_user` 乱码名（生产调度/知识库管理/排产查看/排产编辑/知识库上传/知识库删除/张伟/系统管理员/信息技术部） | latin1 误写 | 逆向 CONVERT 还原为正确中文 |
| `wo_work_report.sn_start` = `BAT…` | SN 前缀含电池段 BAT | 保持原结构，仅换含电池词的段：`BAT…` → `PCBA…`（如 `PCBA002126112700490001`） |
| `qms_traceability.material_batch_no` = `LOT-…-A/-B` | 通用批号 | A 段 → `PCB-YYMM-0DD-A`（PCB光板批），B 段 → `SP-YYMM-0DD-B`（锡膏批）；param_snapshot 整行重建为对应工序真实采集参数 |

> 说明：另有 1 条报工记录 remark=「移动端联调」、sn_start=NULL（id 2131385928300294146），系 V24 应用后经 API 端到端联调新增，非电池/演示语义，未处理；数量类快照已含该行，改前改后一致。

---

## 8. 关联完整性

- `wo_schedule_log`（4 行）引用的 `schedule_id` 2201/2301/2401 在 wo_schedule 重建后全部仍存在（step_no=1 行 id 公式 `工单id*100+step_no` 与 V21 一致）。
- `dash_production_stats.workstation_id` 已随工单主工位重绑，与 `wo_work_order.workstation_id` **0 处不一致**——保证 `ProductionStatsAggregationServiceImpl.findStats(日期+工位+工单)` 复算时命中既有行，不产生重复。
- 设备 id / 工单 id / 物料 id / BOM id 未变，历史报工的 `device_id`、追溯的 `work_order_id`、库存流水的 `reference_id`、维修单 `alarm_id` 引用全部有效。

---

## 9. 结论

V24 已将 `mes_db` 从锂电池电芯语义**完整、幂等、数值无损**地转换为大尺寸 PCBA 加工语义：
- 齐套 JOIN **24/24** 命中；
- 电池语义残留、写作红线残留、历史乱码残留 **全部 = 0**；
- 报工/OEE/生产统计/库存/工单等**受保护数值改前改后逐字节一致**（Java 复算偏差为 0）；
- 编码体系与外部引用（WPF 模拟器 MQTT topic、告警/追溯/库存/点检/维修单关联）完整保留。
