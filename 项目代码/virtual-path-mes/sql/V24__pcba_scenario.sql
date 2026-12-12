-- ========================================
-- V24: PCBA 场景数据（把种子数据从「锂电池电芯/PACK」切换为「大尺寸 PCBA 加工」）
-- 日期: 2026-12-11
--
-- 设计原则（沿用 V20 的方法论）:
--   1. **主键 / 编码一律不变**（设备 device_code DEV-*、工位 WS-*、产线 LINE-*、
--      工单 id、物料 id、BOM id）
--      → WPF 模拟器的 MQTT topic、告警/追溯/库存/维修单/点检单引用全部保持有效
--   2. **只改语义层**（名称、规格、单位、型号、工序名、参数名、缺陷类型、告警文案、批次号文本）
--      → 这是「同一套 MES 模型换到 PCBA 行业」的正确做法，不是重写
--   3. **工单 product_name 与成品物料 material_name 逐字一致、
--      product_model 与 material.spec 逐字一致**
--      → 否则 BomMatchMapper 的齐套校验匹配不到 BOM
--   4. **报工产量 / run_time / OEE / 生产统计的数值一律不动**
--      → ProductionStatsAggregationServiceImpl 复算偏差必须为 0；
--        wo_work_order.workstation_id 与 dash_production_stats.workstation_id
--        必须同步重绑（findStats 按 日期+工位+工单 三元组定位，不同步会产生重复行）
--
-- 制造业态说明（面试口径）:
--   北京华尔科创科技有限公司，大尺寸 PCBA 加工（SMT、插件波峰焊、测试线），
--   面向储能/新能源/工控/汽车电子等行业客户。离散制造，
--   追溯链为多跳谱系：PCB 光板批/锡膏批 → SMT 贴片半成品板 → 波峰焊后半成品板
--   → 测试完成品板 → 三防涂覆后成品板 → 组装包装出货。
--
-- 幂等: 全部为 UPDATE（双条件 WHERE col IN ('旧值','新值') 或按 id/code 定位）
--       与「先删后插」（proc_step / bom_item / wo_schedule，按固定业务键重建），
--       可安全重复执行。批次号重写是旧串→新串的纯函数，天然收敛。
-- 依赖: 需先执行 init.sql + V2~V23
-- 用法: mysql -u root -p --default-character-set=utf8mb4 mes_db < V24__pcba_scenario.sql
-- ========================================

USE mes_db;
SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;

-- =====================================================
-- 1. 生产线（5 条，PCBA 四段产线 + SMT 双线）
--    line_code 不变，仅换 line_name
-- =====================================================
UPDATE mes_production_line SET line_name = 'SMT贴片一线（大尺寸板）' WHERE line_code = 'LINE-001';
UPDATE mes_production_line SET line_name = 'SMT贴片二线'             WHERE line_code = 'LINE-002';
UPDATE mes_production_line SET line_name = '插件波峰焊线'            WHERE line_code = 'LINE-003';
UPDATE mes_production_line SET line_name = '测试线（ICT/FCT）'       WHERE line_code = 'LINE-004';
UPDATE mes_production_line SET line_name = '三防涂覆与组装线'        WHERE line_code = 'LINE-005';

-- =====================================================
-- 2. 工位（17 个，编码 WS-001~017 与产线归属不变）
--    LINE-001: 印刷/SPI/贴片前段   LINE-002: 回流/检测后段
--    LINE-003: 分板/插件/波峰焊    LINE-004: ICT/FCT/老化
--    LINE-005: 涂覆/固化组装/包装
--    is_bottleneck 按 PCBA 产线实际瓶颈重设（回流焊/插件/波峰焊/FCT/老化/包装），
--    capacity_per_hour 数值保持不动
-- =====================================================
UPDATE mes_workstation SET workstation_name = '锡膏印刷工位',           is_bottleneck = 0 WHERE workstation_code = 'WS-001';
UPDATE mes_workstation SET workstation_name = 'SPI检测工位',            is_bottleneck = 0 WHERE workstation_code = 'WS-002';
UPDATE mes_workstation SET workstation_name = '高速贴片工位',           is_bottleneck = 0 WHERE workstation_code = 'WS-003';
UPDATE mes_workstation SET workstation_name = '多功能贴片工位（大尺寸）', is_bottleneck = 0 WHERE workstation_code = 'WS-004';
UPDATE mes_workstation SET workstation_name = '回流焊接工位',           is_bottleneck = 1 WHERE workstation_code = 'WS-005';
UPDATE mes_workstation SET workstation_name = 'AOI光学检测工位',        is_bottleneck = 0 WHERE workstation_code = 'WS-006';
UPDATE mes_workstation SET workstation_name = 'X-Ray检测工位',          is_bottleneck = 0 WHERE workstation_code = 'WS-007';
UPDATE mes_workstation SET workstation_name = '分板路由工位',           is_bottleneck = 0 WHERE workstation_code = 'WS-008';
UPDATE mes_workstation SET workstation_name = '插件工位',               is_bottleneck = 1 WHERE workstation_code = 'WS-009';
UPDATE mes_workstation SET workstation_name = '波峰焊接工位',           is_bottleneck = 1 WHERE workstation_code = 'WS-010';
UPDATE mes_workstation SET workstation_name = '切脚后检工位',           is_bottleneck = 0 WHERE workstation_code = 'WS-011';
UPDATE mes_workstation SET workstation_name = 'ICT在线测试工位',        is_bottleneck = 0 WHERE workstation_code = 'WS-012';
UPDATE mes_workstation SET workstation_name = 'FCT功能测试工位',        is_bottleneck = 1 WHERE workstation_code = 'WS-013';
UPDATE mes_workstation SET workstation_name = '老化测试工位',           is_bottleneck = 1 WHERE workstation_code = 'WS-014';
UPDATE mes_workstation SET workstation_name = '三防涂覆工位',           is_bottleneck = 0 WHERE workstation_code = 'WS-015';
UPDATE mes_workstation SET workstation_name = '固化组装工位',           is_bottleneck = 0 WHERE workstation_code = 'WS-016';
UPDATE mes_workstation SET workstation_name = '包装检验工位',           is_bottleneck = 1 WHERE workstation_code = 'WS-017';

-- =====================================================
-- 3. 设备主数据（编码保持 DEV-*，仅换名称/类型，并重绑到语义匹配的工位）
--    保持编码不变的原因：告警、追溯、点检、维修单、WPF 模拟器 topic 都按 code 关联
-- =====================================================
UPDATE dash_device_status SET device_name = '锡膏印刷机01',     device_type = 'PRINTER'    WHERE device_code = 'DEV-001';
UPDATE dash_device_status SET device_name = 'SPI锡膏检测仪01',  device_type = 'SPI'        WHERE device_code = 'DEV-002';
UPDATE dash_device_status SET device_name = '贴片机01高速',     device_type = 'MOUNTER'    WHERE device_code = 'DEV-003';
UPDATE dash_device_status SET device_name = '回流焊炉01',       device_type = 'REFLOW'     WHERE device_code = 'DEV-004';
UPDATE dash_device_status SET device_name = 'AOI光学检测仪01',  device_type = 'AOI'        WHERE device_code = 'DEV-005';
UPDATE dash_device_status SET device_name = 'X-Ray检测仪01',    device_type = 'XRAY'       WHERE device_code = 'DEV-006';
UPDATE dash_device_status SET device_name = '分板机01',         device_type = 'DEPANEL'    WHERE device_code = 'DEV-007';
UPDATE dash_device_status SET device_name = '自动插件机01',     device_type = 'INSERTION'  WHERE device_code = 'DEV-008';
UPDATE dash_device_status SET device_name = '波峰焊机01',       device_type = 'WAVE'       WHERE device_code = 'DEV-009';
UPDATE dash_device_status SET device_name = '锡膏印刷机02',     device_type = 'PRINTER'    WHERE device_code = 'DEV-010';
UPDATE dash_device_status SET device_name = 'SPI锡膏检测仪02',  device_type = 'SPI'        WHERE device_code = 'DEV-011';
UPDATE dash_device_status SET device_name = '切脚机01',         device_type = 'TRIMMING'   WHERE device_code = 'DEV-012';
UPDATE dash_device_status SET device_name = '回流焊炉02',       device_type = 'REFLOW'     WHERE device_code = 'DEV-013';
UPDATE dash_device_status SET device_name = 'ICT测试仪01',      device_type = 'ICT'        WHERE device_code = 'DEV-014';
UPDATE dash_device_status SET device_name = 'ICT测试仪02',      device_type = 'ICT'        WHERE device_code = 'DEV-015';
UPDATE dash_device_status SET device_name = 'FCT测试台01',      device_type = 'FCT'        WHERE device_code = 'DEV-016';
UPDATE dash_device_status SET device_name = 'FCT测试台02',      device_type = 'FCT'        WHERE device_code = 'DEV-017';
UPDATE dash_device_status SET device_name = '老化架01',         device_type = 'BURN_IN'    WHERE device_code = 'DEV-018';
UPDATE dash_device_status SET device_name = '贴片机02大尺寸',   device_type = 'MOUNTER'    WHERE device_code = 'DEV-019';
UPDATE dash_device_status SET device_name = '波峰焊机02',       device_type = 'WAVE'       WHERE device_code = 'DEV-020';
UPDATE dash_device_status SET device_name = '三防涂覆机01',     device_type = 'CONFORMAL'  WHERE device_code = 'DEV-021';
UPDATE dash_device_status SET device_name = '固化炉01',         device_type = 'CURING'     WHERE device_code = 'DEV-022';
UPDATE dash_device_status SET device_name = '包装检验线01',     device_type = 'PACKING'    WHERE device_code = 'DEV-B001';
UPDATE dash_device_status SET device_name = '贴标机01',         device_type = 'LABELING'   WHERE device_code = 'DEV-B002';
UPDATE dash_device_status SET device_name = '称重打包台01',     device_type = 'PACKING'    WHERE device_code = 'DEV-B003';

-- 设备 → 工位重绑（设备名与工位语义对齐；编码/id 不变，历史报工的 device_id 引用不受影响）
UPDATE dash_device_status d JOIN mes_workstation w ON w.workstation_code = 'WS-001'
   SET d.workstation_id = w.id, d.production_line_id = w.production_line_id WHERE d.device_code IN ('DEV-001','DEV-010');
UPDATE dash_device_status d JOIN mes_workstation w ON w.workstation_code = 'WS-002'
   SET d.workstation_id = w.id, d.production_line_id = w.production_line_id WHERE d.device_code IN ('DEV-002','DEV-011');
UPDATE dash_device_status d JOIN mes_workstation w ON w.workstation_code = 'WS-003'
   SET d.workstation_id = w.id, d.production_line_id = w.production_line_id WHERE d.device_code IN ('DEV-003');
UPDATE dash_device_status d JOIN mes_workstation w ON w.workstation_code = 'WS-004'
   SET d.workstation_id = w.id, d.production_line_id = w.production_line_id WHERE d.device_code IN ('DEV-019');
UPDATE dash_device_status d JOIN mes_workstation w ON w.workstation_code = 'WS-005'
   SET d.workstation_id = w.id, d.production_line_id = w.production_line_id WHERE d.device_code IN ('DEV-004','DEV-013');
UPDATE dash_device_status d JOIN mes_workstation w ON w.workstation_code = 'WS-006'
   SET d.workstation_id = w.id, d.production_line_id = w.production_line_id WHERE d.device_code IN ('DEV-005');
UPDATE dash_device_status d JOIN mes_workstation w ON w.workstation_code = 'WS-007'
   SET d.workstation_id = w.id, d.production_line_id = w.production_line_id WHERE d.device_code IN ('DEV-006');
UPDATE dash_device_status d JOIN mes_workstation w ON w.workstation_code = 'WS-008'
   SET d.workstation_id = w.id, d.production_line_id = w.production_line_id WHERE d.device_code IN ('DEV-007');
UPDATE dash_device_status d JOIN mes_workstation w ON w.workstation_code = 'WS-009'
   SET d.workstation_id = w.id, d.production_line_id = w.production_line_id WHERE d.device_code IN ('DEV-008');
UPDATE dash_device_status d JOIN mes_workstation w ON w.workstation_code = 'WS-010'
   SET d.workstation_id = w.id, d.production_line_id = w.production_line_id WHERE d.device_code IN ('DEV-009','DEV-020');
UPDATE dash_device_status d JOIN mes_workstation w ON w.workstation_code = 'WS-011'
   SET d.workstation_id = w.id, d.production_line_id = w.production_line_id WHERE d.device_code IN ('DEV-012');
UPDATE dash_device_status d JOIN mes_workstation w ON w.workstation_code = 'WS-012'
   SET d.workstation_id = w.id, d.production_line_id = w.production_line_id WHERE d.device_code IN ('DEV-014','DEV-015');
UPDATE dash_device_status d JOIN mes_workstation w ON w.workstation_code = 'WS-013'
   SET d.workstation_id = w.id, d.production_line_id = w.production_line_id WHERE d.device_code IN ('DEV-016','DEV-017');
UPDATE dash_device_status d JOIN mes_workstation w ON w.workstation_code = 'WS-014'
   SET d.workstation_id = w.id, d.production_line_id = w.production_line_id WHERE d.device_code IN ('DEV-018');
UPDATE dash_device_status d JOIN mes_workstation w ON w.workstation_code = 'WS-015'
   SET d.workstation_id = w.id, d.production_line_id = w.production_line_id WHERE d.device_code IN ('DEV-021');
UPDATE dash_device_status d JOIN mes_workstation w ON w.workstation_code = 'WS-016'
   SET d.workstation_id = w.id, d.production_line_id = w.production_line_id WHERE d.device_code IN ('DEV-022');
UPDATE dash_device_status d JOIN mes_workstation w ON w.workstation_code = 'WS-017'
   SET d.workstation_id = w.id, d.production_line_id = w.production_line_id WHERE d.device_code IN ('DEV-B001','DEV-B002','DEV-B003');

-- =====================================================
-- 4. 物料主数据（31 行逐一映射，id 不变；code/名称/单位/规格/描述换为 PCBA 语义）
--    RAW = PCB 光板/锡膏/助焊剂/元器件，SEMI = 三段半成品板，
--    FINISHED = 8 种大尺寸 PCBA 成品（13~20），SUPPLY = 辅料
--    成品 material_name/spec 必须与 §7 工单 product_name/product_model 逐字一致
-- =====================================================
-- 原材料（板材 / 焊接与涂覆辅料）
UPDATE material SET material_code='RAW-PCB-FR4620', material_name='PCB光板 FR-4 TG150', material_type='RAW', unit='块',
       spec='620×520×1.6mm FR-4 TG150 沉金',
       description='大尺寸 FR-4 光板，沉金工艺，储能/工控类控制板基材' WHERE id=1;
UPDATE material SET material_code='RAW-PCB-ALU600', material_name='铝基板', material_type='RAW', unit='块',
       spec='600×400×2.0mm 铝基板 导热1.0W/mK',
       description='LED 驱动板用铝基板，散热性能好' WHERE id=2;
UPDATE material SET material_code='RAW-PASTE-SAC305', material_name='SAC305锡膏', material_type='RAW', unit='kg',
       spec='SAC305 4号粉 500g/瓶',
       description='Sn96.5Ag3.0Cu0.5 无铅锡膏，冷藏储存，SMT 印刷用' WHERE id=3;
UPDATE material SET material_code='RAW-FLUX-NC', material_name='助焊剂', material_type='RAW', unit='L',
       spec='低固含量免清洗 比重0.82',
       description='波峰焊用免清洗助焊剂' WHERE id=4;
UPDATE material SET material_code='RAW-GLUE-RED', material_name='红胶', material_type='RAW', unit='支',
       spec='环氧红胶 30ml/支',
       description='波峰焊工艺中贴片元件底部固定用红胶' WHERE id=5;
UPDATE material SET material_code='RAW-COAT-PU', material_name='三防漆（聚氨酯）', material_type='RAW', unit='L',
       spec='聚氨酯三防漆 透明 UL94 V-0',
       description='三防涂覆工艺用料，防潮/防盐雾/防霉' WHERE id=6;
-- 元器件
UPDATE material SET material_code='ELE-MCU-H743', material_name='MCU芯片 STM32H743', material_type='RAW', unit='pcs',
       spec='STM32H743VGT6 LQFP100',
       description='主控 MCU，ARM Cortex-M7 480MHz' WHERE id=7;
UPDATE material SET material_code='ELE-IGBT-1200', material_name='IGBT功率模块', material_type='RAW', unit='pcs',
       spec='1200V 300A 半桥',
       description='1200V 300A 半桥功率模块，PCS 与光伏逆变器功率级用' WHERE id=8;
UPDATE material SET material_code='ELE-MOS-100', material_name='功率MOSFET', material_type='RAW', unit='pcs',
       spec='N沟道 100V 40A TO-247',
       description='低压功率开关器件' WHERE id=9;
UPDATE material SET material_code='ELE-CAP-E450', material_name='电解电容450V680μF', material_type='RAW', unit='pcs',
       spec='450V 680μF 105℃ 5000h',
       description='高压滤波电解电容' WHERE id=10;
-- 半成品（PCBA 三段中间形态）
UPDATE material SET material_code='SEMI-WAVE-620', material_name='波峰焊后半成品板', material_type='SEMI', unit='块',
       spec='620×520mm 双面插装焊接完成',
       description='插件波峰焊完成、待测试的半成品板' WHERE id=11;
UPDATE material SET material_code='SEMI-COAT-620', material_name='三防涂覆后成品板', material_type='SEMI', unit='块',
       spec='620×520mm 聚氨酯三防涂覆固化完成',
       description='三防涂覆固化完成、待组装包装的成品板' WHERE id=12;
-- 成品（8 种大尺寸 PCBA，material_name/spec 与工单逐字一致）
UPDATE material SET material_code='FIN-PCBA-BMS620', material_name='储能BMS控制板PCBA', material_type='FINISHED', unit='块',
       spec='620×520×1.6mm FR-4 TG150 沉金',
       description='大尺寸储能 BMS 控制板，面向储能行业客户' WHERE id=13;
UPDATE material SET material_code='FIN-PCBA-PCS420', material_name='PCS功率转换板PCBA', material_type='FINISHED', unit='块',
       spec='420×320×2.0mm FR-4 TG170 厚铜2oz',
       description='PCS 功率转换板，厚铜工艺大电流承载' WHERE id=14;
UPDATE material SET material_code='FIN-PCBA-IPC400', material_name='工业控制主板PCBA', material_type='FINISHED', unit='块',
       spec='400×300×1.6mm FR-4 TG135 沉金',
       description='工业控制主板，面向工控行业客户' WHERE id=15;
UPDATE material SET material_code='FIN-PCBA-PV500', material_name='光伏逆变器控制板PCBA', material_type='FINISHED', unit='块',
       spec='500×400×2.0mm FR-4 TG150 沉金',
       description='光伏逆变器控制板，面向新能源行业客户' WHERE id=16;
UPDATE material SET material_code='FIN-PCBA-LED600', material_name='大尺寸LED驱动板PCBA', material_type='FINISHED', unit='块',
       spec='600×400×1.2mm 铝基板 沉金',
       description='大尺寸 LED 驱动板，铝基板散热' WHERE id=17;
UPDATE material SET material_code='FIN-PCBA-EVC600', material_name='电动汽车充电桩控制板PCBA', material_type='FINISHED', unit='块',
       spec='600×450×1.6mm FR-4 TG150 沉金',
       description='电动汽车充电桩控制板，三防涂覆防护，面向汽车电子行业客户' WHERE id=18;
UPDATE material SET material_code='FIN-PCBA-SRV800', material_name='服务器背板PCBA', material_type='FINISHED', unit='块',
       spec='800×450×2.4mm FR-4 TG170 沉金',
       description='大尺寸高层数服务器背板' WHERE id=19;
UPDATE material SET material_code='FIN-PCBA-MED350', material_name='医疗监护仪主板PCBA', material_type='FINISHED', unit='块',
       spec='350×250×1.6mm FR-4 TG150 沉金',
       description='医疗监护仪主板，医疗行业客户' WHERE id=20;
-- 元器件 / 辅料
UPDATE material SET material_code='ELE-CAP-MLCC', material_name='MLCC电容', material_type='RAW', unit='pcs',
       spec='0805 10μF 25V X5R',
       description='片式多层陶瓷电容' WHERE id=21;
UPDATE material SET material_code='ELE-RES-0603', material_name='片式电阻', material_type='RAW', unit='pcs',
       spec='0603 ±1% 厚膜',
       description='片式厚膜电阻' WHERE id=22;
UPDATE material SET material_code='ELE-CONN-BTB', material_name='板对板连接器', material_type='RAW', unit='pcs',
       spec='80P 0.5mm间距 卧式',
       description='大电流板对板连接器' WHERE id=23;
UPDATE material SET material_code='SEMI-SMT-620', material_name='SMT贴片半成品板', material_type='SEMI', unit='块',
       spec='620×520mm 单面贴装回流完成',
       description='SMT 贴片回流完成、待插件的半成品板' WHERE id=24;
UPDATE material SET material_code='ELE-RLY-10A', material_name='继电器', material_type='RAW', unit='pcs',
       spec='250VAC 10A 功率继电器',
       description='功率控制继电器' WHERE id=25;
UPDATE material SET material_code='ELE-XTAL-8M', material_name='晶振', material_type='RAW', unit='pcs',
       spec='8MHz 3225 ±10ppm',
       description='MCU 系统时钟晶振' WHERE id=26;
UPDATE material SET material_code='ELE-LED-2835', material_name='LED器件', material_type='RAW', unit='pcs',
       spec='2835 白光 0.5W 6500K',
       description='LED 驱动板发光器件' WHERE id=27;
UPDATE material SET material_code='HS-ALU-120', material_name='散热器', material_type='RAW', unit='pcs',
       spec='铝挤型 120×80×30mm',
       description='功率器件散热用铝挤散热器' WHERE id=28;
UPDATE material SET material_code='RAW-BAR-SN993', material_name='锡条Sn99.3Cu0.7', material_type='RAW', unit='kg',
       spec='Sn99.3Cu0.7 无铅锡条',
       description='波峰焊锡炉用无铅锡条' WHERE id=29;
UPDATE material SET material_code='SUP-MICA-M4', material_name='绝缘垫片', material_type='SUPPLY', unit='pcs',
       spec='云母绝缘垫片 M4',
       description='功率器件绝缘安装垫片' WHERE id=30;
UPDATE material SET material_code='SUP-ESD-BAG700', material_name='防静电包装袋', material_type='SUPPLY', unit='个',
       spec='防静电屏蔽袋 700×600mm',
       description='成品板防静电包装' WHERE id=31;

-- =====================================================
-- 5. BOM（id 不变；成品 BOM 1~8，半成品 BOM 9~11）
--    修正历史遗留的 product_id 漂移：BOM1 应指向物料 13（储能BMS控制板PCBA），
--    BOM10 重新指向物料 12（三防涂覆后成品板）——否则齐套校验匹配不到
-- =====================================================
UPDATE bom SET bom_code='BOM-PCBA-BMS620-V1', bom_name='储能BMS控制板PCBA BOM', product_id=13,
       description='大尺寸储能 BMS 控制板，涂覆固化后总装成品' WHERE id=1;
UPDATE bom SET bom_code='BOM-PCBA-PCS420-V1', bom_name='PCS功率转换板PCBA BOM', product_id=14,
       description='厚铜 2oz 功率转换板' WHERE id=2;
UPDATE bom SET bom_code='BOM-PCBA-IPC400-V1', bom_name='工业控制主板PCBA BOM', product_id=15,
       description='工业控制主板标准 BOM' WHERE id=3;
UPDATE bom SET bom_code='BOM-PCBA-PV500-V1', bom_name='光伏逆变器控制板PCBA BOM', product_id=16,
       description='光伏逆变器控制板 BOM' WHERE id=4;
UPDATE bom SET bom_code='BOM-PCBA-LED600-V1', bom_name='大尺寸LED驱动板PCBA BOM', product_id=17,
       description='铝基板 LED 驱动板 BOM' WHERE id=5;
UPDATE bom SET bom_code='BOM-PCBA-EVC600-V1', bom_name='电动汽车充电桩控制板PCBA BOM', product_id=18,
       description='充电桩控制板 BOM（三防涂覆工艺）' WHERE id=6;
UPDATE bom SET bom_code='BOM-PCBA-SRV800-V1', bom_name='服务器背板PCBA BOM', product_id=19,
       description='大尺寸高层数服务器背板 BOM' WHERE id=7;
UPDATE bom SET bom_code='BOM-PCBA-MED350-V1', bom_name='医疗监护仪主板PCBA BOM', product_id=20,
       description='医疗监护仪主板 BOM' WHERE id=8;
UPDATE bom SET bom_code='BOM-SEM-SMT620-V1', bom_name='SMT贴片半成品板 BOM', product_id=24,
       description='SMT 贴片段投料 BOM' WHERE id=9;
UPDATE bom SET bom_code='BOM-SEM-COAT620-V1', bom_name='三防涂覆后成品板 BOM', product_id=12,
       description='三防涂覆段投料 BOM' WHERE id=10;
UPDATE bom SET bom_code='BOM-SEM-WAVE620-V1', bom_name='波峰焊后半成品板 BOM', product_id=11,
       description='插件波峰焊段投料 BOM' WHERE id=11;

-- BOM 明细：先删后插（bom_item 无唯一键，重复执行会叠加，必须整段重建）
-- 板级配方：光板/铝基板 + 锡膏 + 元器件；半成品板逐段向下卷积
DELETE FROM bom_item WHERE bom_id BETWEEN 1 AND 11;

INSERT INTO bom_item (bom_id, material_id, quantity, unit, scrap_rate, sequence, remark, deleted) VALUES
-- 1. 储能BMS控制板PCBA
(1, 12, 1.0000, '块',   0.50, 10, '三防涂覆后成品板', 0),
(1,  8, 4.0000, 'pcs',  1.00, 20, 'IGBT 功率模块', 0),
(1, 28, 4.0000, 'pcs',  1.00, 30, '散热器', 0),
(1, 23, 2.0000, 'pcs',  1.50, 40, '板对板连接器', 0),
(1, 30, 8.0000, 'pcs',  0.50, 50, '绝缘垫片', 0),
(1, 31, 1.0000, '个',   0.50, 60, '防静电包装袋', 0),
-- 2. PCS功率转换板PCBA
(2, 12, 1.0000, '块',   0.50, 10, '三防涂覆后成品板', 0),
(2,  8, 8.0000, 'pcs',  1.00, 20, 'IGBT 功率模块', 0),
(2, 10, 16.000, 'pcs',  1.50, 30, '电解电容 450V680μF', 0),
(2, 28, 4.0000, 'pcs',  1.00, 40, '散热器', 0),
(2, 29, 0.0200, 'kg',   2.00, 50, '锡条', 0),
(2, 31, 1.0000, '个',   0.50, 60, '防静电包装袋', 0),
-- 3. 工业控制主板PCBA
(3, 12, 1.0000, '块',   0.50, 10, '三防涂覆后成品板', 0),
(3,  7, 2.0000, 'pcs',  0.50, 20, 'MCU STM32H743', 0),
(3, 21, 60.000, 'pcs',  2.00, 30, 'MLCC 电容', 0),
(3, 22, 40.000, 'pcs',  2.00, 40, '片式电阻', 0),
(3, 23, 4.0000, 'pcs',  1.00, 50, '板对板连接器', 0),
(3, 31, 1.0000, '个',   0.50, 60, '防静电包装袋', 0),
-- 4. 光伏逆变器控制板PCBA
(4, 12, 1.0000, '块',   0.50, 10, '三防涂覆后成品板', 0),
(4,  7, 2.0000, 'pcs',  0.50, 20, 'MCU STM32H743', 0),
(4,  8, 4.0000, 'pcs',  1.00, 30, 'IGBT 功率模块', 0),
(4,  9, 8.0000, 'pcs',  1.50, 40, '功率 MOSFET', 0),
(4, 10, 12.000, 'pcs',  1.50, 50, '电解电容', 0),
(4, 28, 2.0000, 'pcs',  1.00, 60, '散热器', 0),
-- 5. 大尺寸LED驱动板PCBA
(5,  2, 1.0000, '块',   0.50, 10, '铝基板', 0),
(5, 27, 96.000, 'pcs',  2.00, 20, 'LED 器件', 0),
(5,  9, 8.0000, 'pcs',  1.50, 30, '功率 MOSFET', 0),
(5, 21, 40.000, 'pcs',  2.00, 40, 'MLCC 电容', 0),
(5, 22, 30.000, 'pcs',  2.00, 50, '片式电阻', 0),
(5,  3, 0.0150, 'kg',   2.00, 60, 'SAC305 锡膏', 0),
-- 6. 电动汽车充电桩控制板PCBA
(6, 12, 1.0000, '块',   0.50, 10, '三防涂覆后成品板', 0),
(6,  7, 1.0000, 'pcs',  0.50, 20, 'MCU STM32H743', 0),
(6, 25, 8.0000, 'pcs',  1.00, 30, '继电器', 0),
(6, 23, 6.0000, 'pcs',  1.50, 40, '板对板连接器', 0),
(6, 10, 4.0000, 'pcs',  1.50, 50, '电解电容', 0),
(6, 30, 12.000, 'pcs',  0.50, 60, '绝缘垫片', 0),
(6, 31, 1.0000, '个',   0.50, 70, '防静电包装袋', 0),
-- 7. 服务器背板PCBA
(7, 12, 1.0000, '块',   0.50, 10, '三防涂覆后成品板', 0),
(7, 23, 12.000, 'pcs',  1.50, 20, '板对板连接器', 0),
(7, 21, 200.00, 'pcs',  2.00, 30, 'MLCC 电容', 0),
(7, 22, 150.00, 'pcs',  2.00, 40, '片式电阻', 0),
(7, 31, 2.0000, '个',   0.50, 50, '防静电包装袋', 0),
-- 8. 医疗监护仪主板PCBA
(8, 12, 1.0000, '块',   0.50, 10, '三防涂覆后成品板', 0),
(8,  7, 1.0000, 'pcs',  0.50, 20, 'MCU STM32H743', 0),
(8, 26, 2.0000, 'pcs',  1.00, 30, '晶振', 0),
(8, 21, 80.000, 'pcs',  2.00, 40, 'MLCC 电容', 0),
(8, 22, 60.000, 'pcs',  2.00, 50, '片式电阻', 0),
(8, 31, 1.0000, '个',   0.50, 60, '防静电包装袋', 0),
-- 9. SMT贴片半成品板
(9,  1, 1.0000, '块',   0.50, 10, 'PCB 光板 FR-4 TG150', 0),
(9,  3, 0.0200, 'kg',   2.00, 20, 'SAC305 锡膏', 0),
(9,  7, 2.0000, 'pcs',  0.50, 30, 'MCU STM32H743', 0),
(9, 21, 120.00, 'pcs',  2.00, 40, 'MLCC 电容', 0),
(9, 22, 80.000, 'pcs',  2.00, 50, '片式电阻', 0),
(9, 23, 2.0000, 'pcs',  1.00, 60, '板对板连接器', 0),
(9, 26, 1.0000, 'pcs',  1.00, 70, '晶振', 0),
(9,  9, 4.0000, 'pcs',  1.50, 80, '功率 MOSFET', 0),
-- 10. 三防涂覆后成品板
(10, 11, 1.0000, '块',  0.30, 10, '波峰焊后半成品板', 0),
(10,  6, 0.0200, 'L',   2.00, 20, '三防漆（聚氨酯）', 0),
-- 11. 波峰焊后半成品板
(11, 24, 1.0000, '块',  0.30, 10, 'SMT 贴片半成品板', 0),
(11, 29, 0.0300, 'kg',  2.00, 20, '锡条 Sn99.3Cu0.7', 0),
(11,  4, 0.0100, 'L',   2.00, 30, '助焊剂', 0),
(11, 10, 12.000, 'pcs', 1.50, 40, '电解电容', 0),
(11, 25, 4.0000, 'pcs', 1.00, 50, '继电器', 0),
(11, 23, 4.0000, 'pcs', 1.00, 60, '板对板连接器', 0),
(11,  5, 0.0100, '支',  1.00, 70, '红胶', 0);

-- =====================================================
-- 6. 工艺模板 / 工序 / 工艺参数
--    模板 id 与 wo_work_order.process_template_id 的引用保持一致
-- =====================================================
UPDATE proc_template SET template_name='SMT贴片工艺', template_code='SMT-ASSY',
       product_model='大尺寸多层板', status='PUBLISHED',
       description='锡膏印刷→SPI检测→贴片→回流焊接→AOI检测，产出 SMT 贴片半成品板' WHERE id=1;
UPDATE proc_template SET template_name='插件波峰焊工艺', template_code='THT-WAVE',
       product_model='双面插装板', status='PUBLISHED',
       description='插件→波峰焊接→切脚后检→波峰后AOI，产出波峰焊后半成品板' WHERE id=2;
UPDATE proc_template SET template_name='测试工艺', template_code='TEST-ICT-FCT',
       product_model='通用', status='PUBLISHED',
       description='ICT在线测试→FCT功能测试→老化测试，产出测试完成品板' WHERE id=3;
UPDATE proc_template SET template_name='三防涂覆工艺', template_code='CONFORMAL-COAT',
       product_model='通用', status='PUBLISHED',
       description='涂覆→固化，产出三防涂覆后成品板' WHERE id=4;
UPDATE proc_template SET template_name='组装包装工艺', template_code='FINAL-ASSY',
       product_model='通用', status='PUBLISHED',
       description='组装→包装检验，产出包装出荷成品' WHERE id=5;
UPDATE proc_template SET template_name='来料检验工艺', template_code='IQC-STD',
       product_model='通用', status='DRAFT',
       description='PCB光板/元器件/锡膏/三防漆来料检验标准' WHERE id=6;

-- 工序：先删后插（proc_step 无唯一键；「先删后插」保证任何环境下结果一致且可重复执行）
-- 只重建模板 1~5，模板 6（来料检验，DRAFT）不动
DELETE FROM proc_step WHERE template_id BETWEEN 1 AND 5;

INSERT INTO proc_step (template_id, step_no, step_name, step_desc, duration_min, sequence, deleted) VALUES
-- 模板 1：SMT贴片工艺
(1, 1, '锡膏印刷',   '钢网印刷锡膏于 PCB 光板，控制锡膏厚度与印刷偏移', 60,  1, 0),
(1, 2, 'SPI检测',    '3D 锡膏检测，判定锡膏体积/面积/高度偏移',         30,  2, 0),
(1, 3, '贴片',       '高速与多功能贴片机组装片式元件，控制贴装精度',     180, 3, 0),
(1, 4, '回流焊接',   '十温区回流焊接，控制峰值温度与液相以上时间',       90,  4, 0),
(1, 5, 'AOI检测',    '回流后在线光学检测焊点质量',                       45,  5, 0),
-- 模板 2：插件波峰焊工艺
(2, 1, '插件',       '自动插件机与人工补插通孔元器件',                   120, 1, 0),
(2, 2, '波峰焊接',   '无铅波峰焊接，控制锡炉温度与预热温度',             90,  2, 0),
(2, 3, '切脚后检',   '切脚至标准留脚长度并目检焊点',                     45,  3, 0),
(2, 4, '波峰后AOI',  '波峰焊接后在线光学复检',                           30,  4, 0),
-- 模板 3：测试工艺
(3, 1, 'ICT在线测试', '在线电气测试，检查开短路与阻容值',                60,  1, 0),
(3, 2, 'FCT功能测试', '模拟上电功能测试，监控一次通过率',                120, 2, 0),
(3, 3, '老化测试',    '高温老化筛除早期失效板',                          240, 3, 0),
-- 模板 4：三防涂覆工艺
(4, 1, '涂覆',       '选择性三防涂覆，控制湿膜厚度与覆盖率',              60,  1, 0),
(4, 2, '固化',       '隧道炉固化，控制固化温度与时间',                    90,  2, 0),
-- 模板 5：组装包装工艺
(5, 1, '组装',       '散热器、结构件与附件组装，控制锁附扭矩',            90,  1, 0),
(5, 2, '包装检验',   '终检、防静电包装、称重贴标入库',                    60,  2, 0);

-- 工艺参数（质量判定与 SPC 规格限的来源；PCBA 工艺规格）
-- param_code 变更一律用双条件 WHERE param_code IN ('旧','新')，可重复执行
-- 模板 1：SMT贴片工艺
UPDATE proc_parameter SET param_name='锡膏厚度',     param_code='solder_paste_thickness', min_value=0.12, max_value=0.18, param_value='0.15',  unit='mm',   sort_order=1 WHERE template_id=1 AND param_code IN ('areal_density','solder_paste_thickness');
UPDATE proc_parameter SET param_name='贴装精度',     param_code='placement_accuracy',     min_value=0.0,  max_value=0.05, param_value='0.025', unit='mm',   sort_order=2 WHERE template_id=1 AND param_code IN ('coating_speed','placement_accuracy');
UPDATE proc_parameter SET param_name='回流峰值温度', param_code='reflow_peak_temp',       min_value=235,  max_value=245,  param_value='240',   unit='°C',   sort_order=3 WHERE template_id=1 AND param_code IN ('compaction_density','reflow_peak_temp');
UPDATE proc_parameter SET param_name='液相以上时间', param_code='tal_seconds',            min_value=60,   max_value=90,   param_value='75',    unit='s',    sort_order=4 WHERE template_id=1 AND param_code IN ('burr_height','tal_seconds');
-- 模板 2：插件波峰焊工艺（3 改 + 1 增）
UPDATE proc_parameter SET param_name='波峰焊锡炉温度', param_code='wave_solder_temp', min_value=255,  max_value=265,  param_value='260',  unit='°C',    sort_order=1 WHERE template_id=2 AND param_code IN ('winding_tension','wave_solder_temp');
UPDATE proc_parameter SET param_name='预热温度',       param_code='preheat_temp',     min_value=90,   max_value=110,  param_value='100',  unit='°C',    sort_order=2 WHERE template_id=2 AND param_code IN ('weld_power','preheat_temp');
UPDATE proc_parameter SET param_name='传送带速度',     param_code='conveyor_speed',   min_value=1.0,  max_value=1.8,  param_value='1.4',  unit='m/min', sort_order=3 WHERE template_id=2 AND param_code IN ('moisture','conveyor_speed');
INSERT INTO proc_parameter (id, template_id, param_name, param_code, min_value, max_value, param_value, unit, sort_order, deleted, version)
SELECT 11, 2, '助焊剂比重', 'flux_density', 0.80, 0.84, '0.82', 'g/cm³', 4, 0, 0 FROM DUAL
 WHERE NOT EXISTS (SELECT 1 FROM proc_parameter WHERE id = 11 OR (template_id = 2 AND param_code = 'flux_density'));
-- 模板 3：测试工艺
UPDATE proc_parameter SET param_name='ICT测试电压',  param_code='ict_test_voltage', min_value=3.0, max_value=5.5, param_value='5.0', unit='V', sort_order=1 WHERE template_id=3 AND param_code IN ('electrolyte_weight','ict_test_voltage');
UPDATE proc_parameter SET param_name='FCT一次通过率', param_code='fct_first_pass',  min_value=95,  max_value=100, param_value='99',  unit='%', sort_order=2 WHERE template_id=3 AND param_code IN ('formation_current','fct_first_pass');
UPDATE proc_parameter SET param_name='老化时长',     param_code='burn_in_hours',    min_value=2,   max_value=8,   param_value='4',   unit='h', sort_order=3 WHERE template_id=3 AND param_code IN ('formation_temp','burn_in_hours');
-- 模板 4：三防涂覆工艺（新增参数，带 NOT EXISTS 守卫保证幂等）
INSERT INTO proc_parameter (id, template_id, param_name, param_code, min_value, max_value, param_value, unit, sort_order, deleted, version)
SELECT 12, 4, '涂覆厚度', 'coating_thickness', 30, 80, '50', 'μm', 1, 0, 0 FROM DUAL
 WHERE NOT EXISTS (SELECT 1 FROM proc_parameter WHERE id = 12 OR (template_id = 4 AND param_code = 'coating_thickness'));
INSERT INTO proc_parameter (id, template_id, param_name, param_code, min_value, max_value, param_value, unit, sort_order, deleted, version)
SELECT 13, 4, '固化温度', 'cure_temp', 55, 75, '65', '°C', 2, 0, 0 FROM DUAL
 WHERE NOT EXISTS (SELECT 1 FROM proc_parameter WHERE id = 13 OR (template_id = 4 AND param_code = 'cure_temp'));
-- 模板 5：组装包装工艺
INSERT INTO proc_parameter (id, template_id, param_name, param_code, min_value, max_value, param_value, unit, sort_order, deleted, version)
SELECT 14, 5, '组装扭矩', 'assembly_torque', 0.8, 1.2, '1.0', 'N·m', 1, 0, 0 FROM DUAL
 WHERE NOT EXISTS (SELECT 1 FROM proc_parameter WHERE id = 14 OR (template_id = 5 AND param_code = 'assembly_torque'));

-- =====================================================
-- 7. 工单（id 不变；product_name 与 material.material_name、
--    product_model 与 material.spec 逐字一致）
-- =====================================================
-- 模板 1（SMT贴片工艺）：WO1~5 → SMT贴片半成品板
UPDATE wo_work_order SET product_name='SMT贴片半成品板', product_model='620×520mm 单面贴装回流完成' WHERE id IN (1,2,3,4,5);
-- 模板 2（插件波峰焊工艺）：WO6~9 → 波峰焊后半成品板
UPDATE wo_work_order SET product_name='波峰焊后半成品板', product_model='620×520mm 双面插装焊接完成' WHERE id IN (6,7,8,9);
-- 模板 3（测试工艺）：WO10/14/23、WO11、WO12、WO13 → 四种测试完成品板
UPDATE wo_work_order SET product_name='储能BMS控制板PCBA',       product_model='620×520×1.6mm FR-4 TG150 沉金'  WHERE id IN (10,14,23);
UPDATE wo_work_order SET product_name='PCS功率转换板PCBA',       product_model='420×320×2.0mm FR-4 TG170 厚铜2oz' WHERE id IN (11);
UPDATE wo_work_order SET product_name='光伏逆变器控制板PCBA',    product_model='500×400×2.0mm FR-4 TG150 沉金'  WHERE id IN (12);
UPDATE wo_work_order SET product_name='工业控制主板PCBA',        product_model='400×300×1.6mm FR-4 TG135 沉金'  WHERE id IN (13);
-- 模板 4（三防涂覆工艺）：WO15~18/22 → 充电桩控制板
UPDATE wo_work_order SET product_name='电动汽车充电桩控制板PCBA', product_model='600×450×1.6mm FR-4 TG150 沉金' WHERE id IN (15,16,17,18,22);
-- 模板 5（组装包装工艺）：WO19/20/24 → 服务器背板；WO21 → 医疗监护仪主板
UPDATE wo_work_order SET product_name='服务器背板PCBA',     product_model='800×450×2.4mm FR-4 TG170 沉金' WHERE id IN (19,20,24);
UPDATE wo_work_order SET product_name='医疗监护仪主板PCBA', product_model='350×250×1.6mm FR-4 TG150 沉金' WHERE id IN (21);

-- 工单号 WO-BAT-xxxx → WO-PCBA-xxxx（双条件，可重复执行）
UPDATE wo_work_order SET order_no='WO-PCBA-0001' WHERE order_no IN ('WO-BAT-0001','WO-PCBA-0001');
UPDATE wo_work_order SET order_no='WO-PCBA-0002' WHERE order_no IN ('WO-BAT-0002','WO-PCBA-0002');
UPDATE wo_work_order SET order_no='WO-PCBA-0003' WHERE order_no IN ('WO-BAT-0003','WO-PCBA-0003');
UPDATE wo_work_order SET order_no='WO-PCBA-0004' WHERE order_no IN ('WO-BAT-0004','WO-PCBA-0004');
UPDATE wo_work_order SET order_no='WO-PCBA-0005' WHERE order_no IN ('WO-BAT-0005','WO-PCBA-0005');
UPDATE wo_work_order SET order_no='WO-PCBA-0006' WHERE order_no IN ('WO-BAT-0006','WO-PCBA-0006');
UPDATE wo_work_order SET order_no='WO-PCBA-0007' WHERE order_no IN ('WO-BAT-0007','WO-PCBA-0007');
UPDATE wo_work_order SET order_no='WO-PCBA-0008' WHERE order_no IN ('WO-BAT-0008','WO-PCBA-0008');
UPDATE wo_work_order SET order_no='WO-PCBA-0009' WHERE order_no IN ('WO-BAT-0009','WO-PCBA-0009');
UPDATE wo_work_order SET order_no='WO-PCBA-0010' WHERE order_no IN ('WO-BAT-0010','WO-PCBA-0010');
UPDATE wo_work_order SET order_no='WO-PCBA-0011' WHERE order_no IN ('WO-BAT-0011','WO-PCBA-0011');
UPDATE wo_work_order SET order_no='WO-PCBA-0012' WHERE order_no IN ('WO-BAT-0012','WO-PCBA-0012');
UPDATE wo_work_order SET order_no='WO-PCBA-0013' WHERE order_no IN ('WO-BAT-0013','WO-PCBA-0013');
UPDATE wo_work_order SET order_no='WO-PCBA-0014' WHERE order_no IN ('WO-BAT-0014','WO-PCBA-0014');
UPDATE wo_work_order SET order_no='WO-PCBA-0015' WHERE order_no IN ('WO-BAT-0015','WO-PCBA-0015');
UPDATE wo_work_order SET order_no='WO-PCBA-0016' WHERE order_no IN ('WO-BAT-0016','WO-PCBA-0016');
UPDATE wo_work_order SET order_no='WO-PCBA-0017' WHERE order_no IN ('WO-BAT-0017','WO-PCBA-0017');
UPDATE wo_work_order SET order_no='WO-PCBA-0018' WHERE order_no IN ('WO-BAT-0018','WO-PCBA-0018');
UPDATE wo_work_order SET order_no='WO-PCBA-0019' WHERE order_no IN ('WO-BAT-0019','WO-PCBA-0019');
UPDATE wo_work_order SET order_no='WO-PCBA-0020' WHERE order_no IN ('WO-BAT-0020','WO-PCBA-0020');
UPDATE wo_work_order SET order_no='WO-PCBA-0021' WHERE order_no IN ('WO-BAT-0021','WO-PCBA-0021');
UPDATE wo_work_order SET order_no='WO-PCBA-0022' WHERE order_no IN ('WO-BAT-0022','WO-PCBA-0022');
UPDATE wo_work_order SET order_no='WO-PCBA-0023' WHERE order_no IN ('WO-BAT-0023','WO-PCBA-0023');
UPDATE wo_work_order SET order_no='WO-PCBA-0024' WHERE order_no IN ('WO-BAT-0024','WO-PCBA-0024');

-- 备注（写作红线：不使用「演示」字样）
UPDATE wo_work_order SET remark='PCBA 场景初始化数据工单' WHERE remark IN ('V21 演示工单','PCBA 场景初始化数据工单');

-- 工单主工位重绑到所属工艺模板的首道工序工位（模板 1 的 WS-001/WS-002 本来就是
-- SMT 段工位，保持不动；模板 2~5 原挂在电池段工位上，必须重绑）
UPDATE wo_work_order o
  JOIN mes_workstation w
    ON w.workstation_code = CASE o.process_template_id
           WHEN 2 THEN 'WS-009'   -- 插件（插件波峰焊线首道）
           WHEN 3 THEN 'WS-012'   -- ICT在线测试（测试线首道）
           WHEN 4 THEN 'WS-015'   -- 三防涂覆（涂覆线首道）
           WHEN 5 THEN 'WS-016'   -- 组装（组装包装线首道）
        END
   SET o.workstation_id = w.id
 WHERE o.process_template_id IN (2,3,4,5)
   AND o.workstation_id <> w.id;

-- =====================================================
-- 8. 排产（wo_schedule）：按新工艺模板整表重建
--    id 公式与 V21 一致（工单id*100+step_no），wo_schedule_log 引用的
--    step_no=1 排产行 id（2201/2301/2401）保持不变，日志无需改动；
--    时间锚点取工单 planned_start_time（与 V21 生成时相同），数值口径不变
-- =====================================================
DELETE FROM wo_schedule WHERE work_order_id BETWEEN 1 AND 24;

INSERT INTO wo_schedule
    (id, work_order_id, step_id, step_no, step_name, workstation_id, duration_min,
     planned_start, planned_end, sort_order, status, bottleneck, operator_id, deleted)
SELECT o.id * 100 + ps.step_no,
       o.id,
       ps.id,
       ps.step_no,
       ps.step_name,
       w.id,
       -- 串行排产：按本模板各工序标准工时比例压缩进 08:00~16:00 一个班次
       ROUND((pm.prior_min + ps.duration_min) * 480 / pm.total_min)
           - ROUND(pm.prior_min * 480 / pm.total_min),
       o.planned_start_time + INTERVAL ROUND(pm.prior_min * 480 / pm.total_min) MINUTE,
       o.planned_start_time + INTERVAL ROUND((pm.prior_min + ps.duration_min) * 480 / pm.total_min) MINUTE,
       ps.sequence,
       CASE WHEN o.status = 'CREATED'   THEN 'PLANNED'
            WHEN o.status = 'IN_PRODUCTION' AND ps.sequence = 1 THEN 'RELEASED'
            WHEN o.status = 'IN_PRODUCTION' THEN 'FROZEN'
            ELSE 'RELEASED' END,
       w.is_bottleneck,
       CASE WHEN o.status = 'CREATED' THEN NULL ELSE 3 + MOD(o.id + ps.step_no, 2) END,
       0
FROM wo_work_order o
JOIN proc_step ps ON ps.template_id = o.process_template_id AND ps.deleted = 0
JOIN (
    SELECT a.id AS step_id,
           SUM(b.duration_min) - a.duration_min AS prior_min,
           (SELECT SUM(c.duration_min) FROM proc_step c
             WHERE c.template_id = a.template_id AND c.deleted = 0) AS total_min
    FROM proc_step a
    JOIN proc_step b ON b.template_id = a.template_id AND b.deleted = 0
                    AND b.sequence <= a.sequence
    WHERE a.deleted = 0 AND a.template_id BETWEEN 1 AND 5
    GROUP BY a.id
) pm ON pm.step_id = ps.id
-- 每道工序排到它自己的工位
JOIN mes_workstation w ON w.workstation_code = CASE ps.step_name
        WHEN '锡膏印刷'    THEN 'WS-001' WHEN 'SPI检测'     THEN 'WS-002'
        WHEN '贴片'        THEN 'WS-003' WHEN '回流焊接'    THEN 'WS-005'
        WHEN 'AOI检测'     THEN 'WS-006'
        WHEN '插件'        THEN 'WS-009' WHEN '波峰焊接'    THEN 'WS-010'
        WHEN '切脚后检'    THEN 'WS-011' WHEN '波峰后AOI'   THEN 'WS-006'
        WHEN 'ICT在线测试' THEN 'WS-012' WHEN 'FCT功能测试' THEN 'WS-013'
        WHEN '老化测试'    THEN 'WS-014'
        WHEN '涂覆'        THEN 'WS-015' WHEN '固化'        THEN 'WS-016'
        WHEN '组装'        THEN 'WS-016' WHEN '包装检验'    THEN 'WS-017'
        ELSE NULL END;

-- =====================================================
-- 9. 生产统计工位维度同步（数值列一律不动）
--    ProductionStatsAggregationServiceImpl.findStats 按
--    日期 + 工位(取工单当前工位) + 工单 定位行，
--    工单工位重绑后统计行必须同步，否则复算会产生重复行
-- =====================================================
UPDATE dash_production_stats s
  JOIN wo_work_order o ON o.id = s.work_order_id
   SET s.workstation_id = o.workstation_id
 WHERE s.workstation_id <> o.workstation_id;

-- =====================================================
-- 10. 质检记录（工单号 / 缺陷类型 / 缺陷描述 / 工位与设备归属）
-- =====================================================
UPDATE qms_quality_record
   SET work_order_no = REPLACE(work_order_no, 'WO-BAT-', 'WO-PCBA-')
 WHERE work_order_no LIKE 'WO-BAT-%';

-- 缺陷类型按模板语义映射（双条件可重复执行；含 V20 时代旧值的兜底映射）
UPDATE qms_quality_record SET defect_type='ICT短路',      defect_desc='ICT 在线测试检出 GND 与 3V3 网络短路，定位 C47 连锡'          WHERE defect_type IN ('容量分档异常','ICT短路');
UPDATE qms_quality_record SET defect_type='FCT功能失效',  defect_desc='FCT 功能测试 CAN 通信项失效，返修后复测合格'                  WHERE defect_type IN ('自放电偏大','FCT功能失效');
UPDATE qms_quality_record SET defect_type='涂覆气泡',     defect_desc='三防涂覆连接器区域气泡聚集，覆盖率低于 95%'                    WHERE defect_type IN ('模组电压不一致','涂覆气泡');
UPDATE qms_quality_record SET defect_type='板面划伤',     defect_desc='波峰焊后板面划伤长 15mm，未伤及阻焊，返修后复检合格'          WHERE defect_type IN ('入壳划伤','板面划伤');
UPDATE qms_quality_record SET defect_type='缺件',         defect_desc='包装检验发现 J3 板对板连接器缺件，补装返工后复检合格'          WHERE defect_type IN ('BMS 通讯异常','缺件');
UPDATE qms_quality_record SET defect_type='立碑',         defect_desc='回流焊后 0402 片式电阻立碑，单板 3 处'                        WHERE defect_type IN ('面密度超差','立碑');
UPDATE qms_quality_record SET defect_type='虚焊',         defect_desc='通孔焊点虚焊，润湿角大于 90° 且填锡不足'                       WHERE defect_type IN ('焊接虚焊','虚焊');
UPDATE qms_quality_record SET defect_type='偏移',         defect_desc='片式元件贴装偏移超元件宽度 1/4，返修后复检合格'                WHERE defect_type IN ('极片毛刺超标','偏移');
UPDATE qms_quality_record SET defect_type='极性反',       defect_desc='电解电容极性反装，返修更换后复检合格'                          WHERE defect_type IN ('绝缘耐压不合格','极性反');
UPDATE qms_quality_record SET defect_type='锡珠',         defect_desc='波峰焊接后板面残留锡珠，返修清洁后复检合格'                    WHERE defect_type IN ('气密性不合格','锡珠');

-- 质检记录的工位跟随工单重绑；设备改为该工位下的首台设备（与 V21 播种逻辑一致）
UPDATE qms_quality_record q
  JOIN wo_work_order o ON o.id = q.work_order_id
   SET q.workstation_id = o.workstation_id
 WHERE q.workstation_id <> o.workstation_id;

UPDATE qms_quality_record q
  JOIN (SELECT workstation_id, MIN(id) AS id
        FROM dash_device_status
        WHERE deleted = 0 AND workstation_id IS NOT NULL
        GROUP BY workstation_id) d ON d.workstation_id = q.workstation_id
   SET q.device_id = d.id;

-- =====================================================
-- 11. 追溯链路：工序名按「工单所属工艺模板」精确映射（V20 §9 方法）
-- =====================================================
-- 模板 1（SMT贴片工艺）：涂布/辊压/分切/极片检验 → 锡膏印刷/贴片/回流焊接/AOI检测
UPDATE qms_traceability t
  JOIN wo_work_order o ON o.id = t.work_order_id
   SET t.process_step = CASE t.process_step
       WHEN '涂布'     THEN '锡膏印刷'
       WHEN '辊压'     THEN '贴片'
       WHEN '分切'     THEN '回流焊接'
       WHEN '极片检验' THEN 'AOI检测'
       ELSE t.process_step END
 WHERE o.process_template_id = 1;
-- 模板 2（插件波峰焊工艺）：卷绕/入壳焊接/电芯烘烤 → 插件/波峰焊接/切脚后检
UPDATE qms_traceability t
  JOIN wo_work_order o ON o.id = t.work_order_id
   SET t.process_step = CASE t.process_step
       WHEN '卷绕'     THEN '插件'
       WHEN '入壳焊接' THEN '波峰焊接'
       WHEN '电芯烘烤' THEN '切脚后检'
       ELSE t.process_step END
 WHERE o.process_template_id = 2;
-- 模板 3（测试工艺）：注液/化成/分容/分选包装 → ICT在线测试/FCT功能测试/老化测试/包装检验
UPDATE qms_traceability t
  JOIN wo_work_order o ON o.id = t.work_order_id
   SET t.process_step = CASE t.process_step
       WHEN '注液'     THEN 'ICT在线测试'
       WHEN '化成'     THEN 'FCT功能测试'
       WHEN '分容'     THEN '老化测试'
       WHEN '分选包装' THEN '包装检验'
       ELSE t.process_step END
 WHERE o.process_template_id = 3;
-- 模板 4（三防涂覆工艺）：电芯配组/叠装焊接/模组测试 → 涂覆/固化/包装检验
UPDATE qms_traceability t
  JOIN wo_work_order o ON o.id = t.work_order_id
   SET t.process_step = CASE t.process_step
       WHEN '电芯配组' THEN '涂覆'
       WHEN '叠装焊接' THEN '固化'
       WHEN '模组测试' THEN '包装检验'
       ELSE t.process_step END
 WHERE o.process_template_id = 4;
-- 模板 5（组装包装工艺）：模组入箱/BMS 装配/气密老化 → 组装/老化测试/包装检验
UPDATE qms_traceability t
  JOIN wo_work_order o ON o.id = t.work_order_id
   SET t.process_step = CASE t.process_step
       WHEN '模组入箱'  THEN '组装'
       WHEN 'BMS 装配'  THEN '老化测试'
       WHEN '气密老化'  THEN '包装检验'
       ELSE t.process_step END
 WHERE o.process_template_id = 5;

-- 11.5 批次号重写（V20 §8 方法：旧串 → 新串的纯函数）
--   LOT-YYYYMMDD-A → PCB-YYMM-0DD-A （PCB 光板批）
--   LOT-YYYYMMDD-B → SP-YYMM-0DD-B  （锡膏批）
UPDATE qms_traceability
   SET material_batch_no = CONCAT(
           CASE RIGHT(material_batch_no, 2) WHEN '-A' THEN 'PCB-' WHEN '-B' THEN 'SP-' ELSE 'LOT-' END,
           SUBSTRING(material_batch_no, 7, 4), '-',
           LPAD(SUBSTRING(material_batch_no, 11, 2), 3, '0'),
           SUBSTRING(material_batch_no, 13))
 WHERE material_batch_no LIKE 'LOT-________-A'
    OR material_batch_no LIKE 'LOT-________-B';

-- 11.6 追溯节点的设备归属校正（V20 §9.5 方法：每道工序落在真正执行它的设备上）
UPDATE qms_traceability t
   SET t.equipment_id = (
       SELECT d.id FROM dash_device_status d
        WHERE d.device_code = CASE t.process_step
                  WHEN '锡膏印刷'    THEN 'DEV-001'   -- 锡膏印刷机01
                  WHEN 'SPI检测'     THEN 'DEV-002'   -- SPI锡膏检测仪01
                  WHEN '贴片'        THEN 'DEV-003'   -- 贴片机01高速
                  WHEN '回流焊接'    THEN 'DEV-004'   -- 回流焊炉01
                  WHEN 'AOI检测'     THEN 'DEV-005'   -- AOI光学检测仪01
                  WHEN 'X-Ray检测'   THEN 'DEV-006'   -- X-Ray检测仪01
                  WHEN '分板路由'    THEN 'DEV-007'   -- 分板机01
                  WHEN '插件'        THEN 'DEV-008'   -- 自动插件机01
                  WHEN '波峰焊接'    THEN 'DEV-009'   -- 波峰焊机01
                  WHEN '切脚后检'    THEN 'DEV-012'   -- 切脚机01
                  WHEN '波峰后AOI'   THEN 'DEV-005'   -- AOI光学检测仪01
                  WHEN 'ICT在线测试' THEN 'DEV-014'   -- ICT测试仪01
                  WHEN 'FCT功能测试' THEN 'DEV-016'   -- FCT测试台01
                  WHEN '老化测试'    THEN 'DEV-018'   -- 老化架01
                  WHEN '涂覆'        THEN 'DEV-021'   -- 三防涂覆机01
                  WHEN '固化'        THEN 'DEV-022'   -- 固化炉01
                  WHEN '组装'        THEN 'DEV-022'   -- 固化组装工位设备
                  WHEN '包装检验'    THEN 'DEV-B001'  -- 包装检验线01
                  ELSE 'DEV-001' END
        LIMIT 1)
 WHERE t.process_step IN ('锡膏印刷','SPI检测','贴片','回流焊接','AOI检测','X-Ray检测','分板路由',
                          '插件','波峰焊接','切脚后检','波峰后AOI',
                          'ICT在线测试','FCT功能测试','老化测试',
                          '涂覆','固化','组装','包装检验');

-- 11.7 参数快照：整行重建（V20 方法：按「工序 → 该工序真正采集的参数」重建，
--      数值取自 §6 工艺规格限内，抖动按 SN 尾号确定性生成，重复执行结果一致）
UPDATE qms_traceability t
   SET t.param_snapshot = JSON_OBJECT(
           'step',            t.process_step,
           'params', CASE t.process_step
               WHEN '锡膏印刷'    THEN JSON_OBJECT('pasteThickness',   ROUND(0.130 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 13, 7) * 0.005, 3),
                                                   'printSpeedMmS',    45 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 11, 20),
                                                   'squeegeePressure', ROUND(4.2 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 3, 5) * 0.15, 2))
               WHEN 'SPI检测'     THEN JSON_OBJECT('pasteVolumePct',   ROUND(98.0 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 7, 9) * 0.5, 1),
                                                   'offsetUm',         8 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 5, 13))
               WHEN '贴片'        THEN JSON_OBJECT('placementAccuracyUm', 15 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 4, 15),
                                                   'nozzleVacuumKPa',     ROUND(-62 - MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 3, 7), 1))
               WHEN '回流焊接'    THEN JSON_OBJECT('peakTempC',        ROUND(238 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 5, 7) * 0.8, 1),
                                                   'talSeconds',       70 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 9, 11))
               WHEN 'AOI检测'     THEN JSON_OBJECT('checkItems', JSON_ARRAY('连锡','立碑','虚焊','锡珠','缺件'),
                                                   'falseCallPct', ROUND(0.8 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 3, 7) * 0.2, 1))
               WHEN '插件'        THEN JSON_OBJECT('insertedPoints',   86 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 17, 25),
                                                   'misInsertRatePct', ROUND(0.10 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED), 4) * 0.05, 2))
               WHEN '波峰焊接'    THEN JSON_OBJECT('waveTempC',        ROUND(258 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 4, 5) * 0.8, 1),
                                                   'preheatTempC',     98 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 3, 7),
                                                   'conveyorSpeedMpm', ROUND(1.2 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 5, 9) * 0.05, 2))
               WHEN '切脚后检'    THEN JSON_OBJECT('leadLengthMm',     ROUND(1.0 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 2, 8) * 0.1, 1),
                                                   'jointCheck',       'PASS')
               WHEN '波峰后AOI'   THEN JSON_OBJECT('defectPPM',        120 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 40, 300),
                                                   'falseCallPct',     ROUND(0.9 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 2, 6) * 0.2, 1))
               WHEN 'ICT在线测试' THEN JSON_OBJECT('testVoltageV',     ROUND(4.90 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 2, 5) * 0.05, 2),
                                                   'testPoints',       480 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 60, 240),
                                                   'shortOpen',        'PASS')
               WHEN 'FCT功能测试' THEN JSON_OBJECT('firstPassPct',     ROUND(98.2 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 3, 12) * 0.1, 1),
                                                   'functionItems', JSON_ARRAY('电源时序','CAN通信','模拟采样','IO检查'))
               WHEN '老化测试'    THEN JSON_OBJECT('burnInHours',      4,
                                                   'burnInTempC',      40 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 2, 7))
               WHEN '涂覆'        THEN JSON_OBJECT('coatingThicknessUm', 45 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 7, 16),
                                                   'coveragePct',        ROUND(96.0 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 3, 8) * 0.4, 1))
               WHEN '固化'        THEN JSON_OBJECT('cureTempC',        63 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 2, 5),
                                                   'cureMinutes',      28 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 3, 7))
               WHEN '组装'        THEN JSON_OBJECT('torqueNm',         ROUND(0.90 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 2, 5) * 0.05, 2),
                                                   'screwCount',       6 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED), 5) * 2)
               WHEN '包装检验'    THEN JSON_OBJECT('appearanceCheck',  'PASS',
                                                   'weightG',          1180 + MOD(CAST(RIGHT(t.sn,4) AS SIGNED) * 37, 120),
                                                   'esdBagSeal',       'PASS')
               ELSE JSON_OBJECT()
           END,
           'quantity',        1,
           'materialBatchNo', COALESCE(t.material_batch_no, ''),
           'equipmentCode',   COALESCE((SELECT d.device_code FROM dash_device_status d WHERE d.id = t.equipment_id), ''),
           'reportTime',      DATE_FORMAT(t.create_time, '%Y-%m-%d %H:%i:%s'))
 WHERE JSON_VALID(t.param_snapshot);

-- =====================================================
-- 12. 库存（数量/锁定量数值不动，仅批次号与仓库名文本）
-- =====================================================
-- 仓库名历史乱码修复（V16 时代 latin1 误写，按 cp1252→utf8mb4 逆向还原）
UPDATE inventory
   SET warehouse = CONVERT(BINARY(CONVERT(warehouse USING latin1)) USING utf8mb4)
 WHERE warehouse REGEXP '[âãäåæçèéêëìíîïðñòóôõö]';
-- PCB 光板批（物料 1）：LOT-YYYYMMDD → PCB-YYMM-0DD
UPDATE inventory
   SET batch_no = CONCAT('PCB-', SUBSTRING(batch_no, 7, 4), '-', LPAD(SUBSTRING(batch_no, 11, 2), 3, '0'))
 WHERE material_id = 1 AND batch_no LIKE 'LOT-________';
-- 锡膏批（物料 3）：LOT-YYYYMMDD → SP-YYMM-0DD
UPDATE inventory
   SET batch_no = CONCAT('SP-', SUBSTRING(batch_no, 7, 4), '-', LPAD(SUBSTRING(batch_no, 11, 2), 3, '0'))
 WHERE material_id = 3 AND batch_no LIKE 'LOT-________';
-- 成品批（旧消费电子场景遗留 PACK- 前缀）：PACK-XXX-MMDD → FG-MMDD
UPDATE inventory
   SET batch_no = CONCAT('FG-', RIGHT(batch_no, 4))
 WHERE batch_no LIKE 'PACK-%';

-- =====================================================
-- 13. 出入库流水（数量/余额数值不动，仅单号、批次号、备注文本）
-- =====================================================
UPDATE inventory_transaction
   SET transaction_no = REPLACE(transaction_no, 'TX-BAT-', 'TX-PCBA-')
 WHERE transaction_no LIKE 'TX-BAT-%';

UPDATE inventory_transaction
   SET batch_no = CONCAT('PCB-', SUBSTRING(batch_no, 7, 4), '-', LPAD(SUBSTRING(batch_no, 11, 2), 3, '0'))
 WHERE material_id = 1 AND batch_no LIKE 'LOT-________';
UPDATE inventory_transaction
   SET batch_no = CONCAT('SP-', SUBSTRING(batch_no, 7, 4), '-', LPAD(SUBSTRING(batch_no, 11, 2), 3, '0'))
 WHERE material_id = 3 AND batch_no LIKE 'LOT-________';
UPDATE inventory_transaction
   SET batch_no = CONCAT('FG-', RIGHT(batch_no, 4))
 WHERE batch_no LIKE 'PACK-%';

-- 备注历史乱码修复（先还原为可读中文，再做 PCBA 语义替换）
UPDATE inventory_transaction
   SET remark = CONVERT(BINARY(CONVERT(remark USING latin1)) USING utf8mb4)
 WHERE remark REGEXP '[âãäåæçèéêëìíîïðñòóôõö]';

-- 旧场景工序名 → PCBA 工序名（含 V20 电池口径与更早 CNC 口径的双重兜底）
UPDATE inventory_transaction SET remark = REPLACE(remark, 'CNC 工序产出入库',   'SMT 工序产出入库')       WHERE remark LIKE '%CNC 工序产出入库%';
UPDATE inventory_transaction SET remark = REPLACE(remark, '喷涂工序产出入库',   '插件波峰焊工序产出入库') WHERE remark LIKE '%喷涂工序产出入库%';
UPDATE inventory_transaction SET remark = REPLACE(remark, '涂布工序产出入库',   'SMT 工序产出入库')       WHERE remark LIKE '%涂布工序产出入库%';
UPDATE inventory_transaction SET remark = REPLACE(remark, '卷绕工序产出入库',   '插件波峰焊工序产出入库') WHERE remark LIKE '%卷绕工序产出入库%';
UPDATE inventory_transaction SET remark = REPLACE(remark, '注液工序产出入库',   'ICT 测试工序产出入库')  WHERE remark LIKE '%注液工序产出入库%';
UPDATE inventory_transaction SET remark = REPLACE(remark, '化成工序产出入库',   '组装包装工序产出入库')  WHERE remark LIKE '%化成工序产出入库%';
UPDATE inventory_transaction SET remark = 'PCBA 场景初始化数据流水'
 WHERE remark IN ('V21 演示出入库流水','PCBA 场景初始化数据流水');

-- =====================================================
-- 14. 报工（产量/合格/不良/时间/device_id 数值一律不动，仅 SN 前缀与标记文本）
--     SN 前缀保持原结构，只替换含电池语义的 BAT 段 → PCBA
-- =====================================================
UPDATE wo_work_report
   SET sn_start = CONCAT('PCBA', SUBSTRING(sn_start, 4))
 WHERE sn_start LIKE 'BAT%';
UPDATE wo_work_report
   SET remark = 'SEED-PCBA-REPORT'
 WHERE remark IN ('DEMO-BAT-REPORT','SEED-PCBA-REPORT');

-- =====================================================
-- 15. 告警（20 条 PCBA 文案，与设备名一一对应；PRD 口径：
--     「回流焊炉02 温区5温度上偏差」「FCT测试台02 通信中断」）
-- =====================================================
-- 旧场景遗留告警（V16/V18/V20 时代的 ALM-DEMO-*，含乱码行，与 ALM-BAT 20 条重复）清理
DELETE FROM dash_alarm_event WHERE alarm_code LIKE 'ALM-DEMO-%';

UPDATE dash_alarm_event SET device_name='SPI锡膏检测仪02', alarm_type='SPI_VOLUME_DEVIATION',
       message='SPI锡膏检测仪02 锡膏体积偏移 -32%，连续 5 板超出 ±25% 控制限'
 WHERE alarm_code IN ('ALM-BAT-0001','ALM-PCBA-0001');
UPDATE dash_alarm_event SET device_name='回流焊炉01', alarm_type='COMMUNICATION_LOSS',
       message='回流焊炉01 与网关心跳中断超过 5 分钟'
 WHERE alarm_code IN ('ALM-BAT-0002','ALM-PCBA-0002');
UPDATE dash_alarm_event SET device_name='自动插件机01', alarm_type='MAINTENANCE_MODE',
       message='自动插件机01 进入维护模式，插件程序已锁定'
 WHERE alarm_code IN ('ALM-BAT-0003','ALM-PCBA-0003');
UPDATE dash_alarm_event SET device_name='锡膏印刷机01', alarm_type='SQUEEGEE_PRESSURE_ABNORMAL',
       message='锡膏印刷机01 刮刀压力异常，印刷压力波动 ±15% 超出设定',
       remarks='更换刮刀并重新标定压力，印刷偏移恢复至 0.02mm 内；关联工单 WO-PCBA-0001'
 WHERE alarm_code IN ('ALM-BAT-0004','ALM-PCBA-0004');
UPDATE dash_alarm_event SET device_name='SPI锡膏检测仪01', alarm_type='SENSOR_ABNORMAL',
       message='SPI锡膏检测仪01 激光头污染，锡膏体积测量漂移超过 15%',
       remarks='清洁激光头并重新标定，体积测量恢复；关联工单 WO-PCBA-0002'
 WHERE alarm_code IN ('ALM-BAT-0005','ALM-PCBA-0005');
UPDATE dash_alarm_event SET device_name='贴片机01高速', alarm_type='VACUUM_LOW',
       message='贴片机01高速 3 号吸嘴真空不足，抛料率升至 3.2%',
       remarks='更换吸嘴并清理真空发生器，抛料率回落至 0.3%；关联工单 WO-PCBA-0003'
 WHERE alarm_code IN ('ALM-BAT-0006','ALM-PCBA-0006');
UPDATE dash_alarm_event SET device_name='波峰焊机01', alarm_type='DROSS_EXCEED',
       message='波峰焊机01 锡渣超标，锡炉锡渣含量 1.8% 超出 1.0% 上限',
       remarks='捞渣并补充锡条 Sn99.3Cu0.7，锡渣含量恢复；关联工单 WO-PCBA-0006'
 WHERE alarm_code IN ('ALM-BAT-0007','ALM-PCBA-0007');
UPDATE dash_alarm_event SET device_code='DEV-020', device_name='波峰焊机02', alarm_type='PREHEAT_TEMP_LOW',
       message='波峰焊机02 预热温度异常，预热区实测 78℃ 低于 90℃ 工艺下限',
       remarks='更换预热加热板，预热温度恢复 100℃；关联工单 WO-PCBA-0007'
 WHERE alarm_code IN ('ALM-BAT-0008','ALM-PCBA-0008');
UPDATE dash_alarm_event SET device_code='DEV-021', device_name='三防涂覆机01', alarm_type='AIRFLOW_ABNORMAL',
       message='三防涂覆机01 气流异常，涂覆腔风速 0.8m/s 低于 1.2m/s 下限',
       remarks='清理风道过滤器，风速恢复 1.5m/s；关联工单 WO-PCBA-0015'
 WHERE alarm_code IN ('ALM-BAT-0009','ALM-PCBA-0009');
UPDATE dash_alarm_event SET device_code='DEV-005', device_name='AOI光学检测仪01', alarm_type='FALSE_CALL_HIGH',
       message='AOI光学检测仪01 误报率 8.5%，超出 3% 控制限',
       remarks='重新训练检测模型并清洁镜头，误报率回落至 1.2%；关联工单 WO-PCBA-0004'
 WHERE alarm_code IN ('ALM-BAT-0010','ALM-PCBA-0010');
UPDATE dash_alarm_event SET device_name='自动插件机01', alarm_type='FEEDER_JAM',
       message='自动插件机01 飞达卡料，元件供料中断，误插率上升',
       remarks='清理飞达并更换料带，供料恢复；关联工单 WO-PCBA-0008'
 WHERE alarm_code IN ('ALM-BAT-0011','ALM-PCBA-0011');
UPDATE dash_alarm_event SET device_name='锡膏印刷机02', alarm_type='STENCIL_TENSION_LOW',
       message='锡膏印刷机02 钢网张力衰减至 28N/cm，低于 35N/cm 下限',
       remarks='更换钢网，张力恢复 42N/cm；关联工单 WO-PCBA-0005'
 WHERE alarm_code IN ('ALM-BAT-0012','ALM-PCBA-0012');
UPDATE dash_alarm_event SET device_name='切脚机01', alarm_type='TRIM_LENGTH_EXCEED',
       message='切脚机01 切脚长度超差，留脚 2.8mm 超出 2.5mm 上限',
       remarks='调整切脚刀具间距，留脚恢复 1.8mm；关联工单 WO-PCBA-0009'
 WHERE alarm_code IN ('ALM-BAT-0013','ALM-PCBA-0013');
UPDATE dash_alarm_event SET device_name='回流焊炉02', alarm_type='TEMP_ZONE_DEVIATION',
       message='回流焊炉02 温区5温度上偏差 248℃，超出 245℃ 上限',
       remarks='重新整定温区5 PID 参数并更换热电偶，炉温回落至 240℃；关联工单 WO-PCBA-0010'
 WHERE alarm_code IN ('ALM-BAT-0014','ALM-PCBA-0014');
UPDATE dash_alarm_event SET device_name='FCT测试台02', alarm_type='COMMUNICATION_LOSS',
       message='FCT测试台02 通信中断，测试数据上传失败 12 分钟',
       remarks='重启测试工控机并检查交换机端口，通信恢复；关联工单 WO-PCBA-0011'
 WHERE alarm_code IN ('ALM-BAT-0015','ALM-PCBA-0015');
UPDATE dash_alarm_event SET device_name='包装检验线01', alarm_type='AUTO_STOP',
       message='包装检验线01 视觉检测连续 3 件 NG，自动停线',
       remarks='光源老化，更换后恢复；关联工单 WO-PCBA-0019'
 WHERE alarm_code IN ('ALM-BAT-0016','ALM-PCBA-0016');
UPDATE dash_alarm_event SET device_name='称重打包台01', alarm_type='WEIGHT_DEVIATION',
       message='称重打包台01 称重偏差 35g，超出 ±10g 允差',
       remarks='重新标定称重传感器，偏差恢复 ±3g 内；关联工单 WO-PCBA-0020'
 WHERE alarm_code IN ('ALM-BAT-0017','ALM-PCBA-0017');
UPDATE dash_alarm_event SET device_name='固化炉01', alarm_type='OVEN_OVER_TEMP',
       message='固化炉01 超温报警，炉温 82℃ 超出 75℃ 上限',
       remarks='更换固态继电器，炉温恢复 65℃；关联工单 WO-PCBA-0016'
 WHERE alarm_code IN ('ALM-BAT-0018','ALM-PCBA-0018');
UPDATE dash_alarm_event SET device_name='FCT测试台01', alarm_type='PROGRAM_MISMATCH',
       message='FCT测试台01 测试程序版本不一致，误判 2 块板',
       remarks='统一发布 V2.3 测试程序，误判消除；关联工单 WO-PCBA-0012'
 WHERE alarm_code IN ('ALM-BAT-0019','ALM-PCBA-0019');
UPDATE dash_alarm_event SET device_name='ICT测试仪01', alarm_type='FIXTURE_CONTACT_FAIL',
       message='ICT测试仪01 治具接触不良，开短路误测率升高',
       remarks='更换磨损探针 32 支并清洁治具，误测率回落；关联工单 WO-PCBA-0013'
 WHERE alarm_code IN ('ALM-BAT-0020','ALM-PCBA-0020');

-- 告警编码段 ALM-BAT- → ALM-PCBA-（纯函数重写，幂等）
UPDATE dash_alarm_event
   SET alarm_code = REPLACE(alarm_code, 'ALM-BAT-', 'ALM-PCBA-')
 WHERE alarm_code LIKE 'ALM-BAT-%';

-- =====================================================
-- 16. 周边语义表（点检单 / 维修单 / 首件检验：按设备编码与工单号关联刷新）
-- =====================================================
UPDATE mes_inspection i
  JOIN dash_device_status d ON d.device_code = i.device_code
   SET i.device_name = d.device_name
 WHERE i.device_name <> d.device_name;

UPDATE eq_repair_order r
  JOIN dash_device_status d ON d.device_code = r.device_code
   SET r.device_name = d.device_name
 WHERE r.device_name <> d.device_name;

UPDATE qms_first_article
   SET work_order_no = REPLACE(work_order_no, 'WO-BAT-', 'WO-PCBA-')
 WHERE work_order_no LIKE 'WO-BAT-%';

-- =====================================================
-- 17. 系统表历史乱码修复（V11/V22 时代 latin1 误写，非电池语义，一并还原）
-- =====================================================
UPDATE sys_menu
   SET menu_name = CONVERT(BINARY(CONVERT(menu_name USING latin1)) USING utf8mb4)
 WHERE menu_name REGEXP '[âãäåæçèéêëìíîïðñòóôõö]';
UPDATE sys_permission
   SET permission_name = CONVERT(BINARY(CONVERT(permission_name USING latin1)) USING utf8mb4)
 WHERE permission_name REGEXP '[âãäåæçèéêëìíîïðñòóôõö]';
UPDATE sys_user
   SET real_name   = CONVERT(BINARY(CONVERT(real_name USING latin1)) USING utf8mb4)
 WHERE real_name REGEXP '[âãäåæçèéêëìíîïðñòóôõö]';
UPDATE sys_user
   SET nickname    = CONVERT(BINARY(CONVERT(nickname USING latin1)) USING utf8mb4)
 WHERE nickname REGEXP '[âãäåæçèéêëìíîïðñòóôõö]';
UPDATE sys_user
   SET department  = CONVERT(BINARY(CONVERT(department USING latin1)) USING utf8mb4)
 WHERE department REGEXP '[âãäåæçèéêëìíîïðñòóôõö]';
UPDATE sys_user
   SET position    = CONVERT(BINARY(CONVERT(position USING latin1)) USING utf8mb4)
 WHERE position REGEXP '[âãäåæçèéêëìíîïðñòóôõö]';
-- 告警历史乱码行已随 ALM-DEMO-* 清理，其余告警文案为本次重写，无乱码残留

-- =====================================================
-- 18. 结果核对
-- =====================================================
-- 18.1 规模总览
SELECT '产线'     AS 指标, COUNT(*) AS 数量 FROM mes_production_line  WHERE deleted = 0
UNION ALL SELECT '工位',      COUNT(*) FROM mes_workstation       WHERE deleted = 0
UNION ALL SELECT '设备',      COUNT(*) FROM dash_device_status     WHERE deleted = 0
UNION ALL SELECT '物料',      COUNT(*) FROM material               WHERE deleted = 0
UNION ALL SELECT 'BOM',       COUNT(*) FROM bom                    WHERE deleted = 0
UNION ALL SELECT 'BOM明细',   COUNT(*) FROM bom_item               WHERE deleted = 0
UNION ALL SELECT '工艺模板',  COUNT(*) FROM proc_template          WHERE deleted = 0
UNION ALL SELECT '工序',      COUNT(*) FROM proc_step              WHERE deleted = 0
UNION ALL SELECT '工艺参数',  COUNT(*) FROM proc_parameter
UNION ALL SELECT '工单',      COUNT(*) FROM wo_work_order          WHERE deleted = 0
UNION ALL SELECT '排产工序',  COUNT(*) FROM wo_schedule            WHERE deleted = 0
UNION ALL SELECT '报工',      COUNT(*) FROM wo_work_report         WHERE deleted = 0
UNION ALL SELECT '生产统计',  COUNT(*) FROM dash_production_stats   WHERE deleted = 0
UNION ALL SELECT 'OEE',       COUNT(*) FROM dash_oee_data          WHERE deleted = 0
UNION ALL SELECT '质检记录',  COUNT(*) FROM qms_quality_record     WHERE deleted = 0
UNION ALL SELECT '追溯节点',  COUNT(*) FROM qms_traceability       WHERE deleted = 0
UNION ALL SELECT '库存批次',  COUNT(*) FROM inventory              WHERE deleted = 0
UNION ALL SELECT '出入库流水',COUNT(*) FROM inventory_transaction   WHERE deleted = 0
UNION ALL SELECT '告警',      COUNT(*) FROM dash_alarm_event       WHERE deleted = 0;

-- 18.2 工单产品 ↔ 成品物料 逐字一致性（必须 = 24）
SELECT COUNT(*) AS 工单产品物料逐字匹配数
  FROM wo_work_order o
  JOIN material m ON m.material_name = o.product_name AND m.spec = o.product_model AND m.deleted = 0
 WHERE o.deleted = 0;

-- 18.3 工单 → BOM 匹配自检（齐套校验口径，matched_bom_id 应全部非空）
SELECT o.id, o.order_no, o.product_name, o.product_model,
       (SELECT b.id FROM bom b LEFT JOIN material m ON m.id = b.product_id AND m.deleted = 0
         WHERE b.deleted = 0 AND (b.status IS NULL OR b.status <> 'DRAFT')
           AND ((m.material_name = o.product_name AND (m.spec = o.product_model OR m.spec IS NULL OR m.spec = ''))
                OR b.bom_name = o.product_name
                OR b.bom_name = CONCAT(o.product_name, ' ', o.product_model))
         ORDER BY b.id DESC LIMIT 1) AS matched_bom_id
  FROM wo_work_order o WHERE o.deleted = 0 ORDER BY o.id;

-- 18.4 电池语义残留扫描（应全部为 0；\bPACK\b 用词边界避免误伤枚举值 PACKING）
SET @bat = '电芯|涂布|极片|卷绕|化成|浆料|电池|分容|注液|叠片|铝壳|模组|\\bPACK\\b|WO-BAT|ALM-BAT|TX-BAT|DEMO-BAT|BAT0|LFP|石墨|负极|正极|隔膜|电解液|集流体|铝箔|铜箔|极耳|汇流排|蓝膜|铝塑膜|气密|辊压|分切|极卷|1P52S|417kWh|314Ah|280Ah|100Ah|60Ah|JR-314';
SELECT '产线.line_name' AS 位置, COUNT(*) AS 残留 FROM mes_production_line WHERE line_name REGEXP @bat
UNION ALL SELECT '工位.workstation_name', COUNT(*) FROM mes_workstation WHERE workstation_name REGEXP @bat
UNION ALL SELECT '设备.device_name', COUNT(*) FROM dash_device_status WHERE device_name REGEXP @bat
UNION ALL SELECT '设备.device_type', COUNT(*) FROM dash_device_status WHERE device_type REGEXP @bat
UNION ALL SELECT '设备.device_code', COUNT(*) FROM dash_device_status WHERE device_code REGEXP @bat
UNION ALL SELECT '物料.code/name/spec/desc', COUNT(*) FROM material WHERE material_code REGEXP @bat OR material_name REGEXP @bat OR spec REGEXP @bat OR description REGEXP @bat
UNION ALL SELECT 'BOM.code/name/desc', COUNT(*) FROM bom WHERE bom_code REGEXP @bat OR bom_name REGEXP @bat OR description REGEXP @bat
UNION ALL SELECT 'BOM明细.remark', COUNT(*) FROM bom_item WHERE remark REGEXP @bat
UNION ALL SELECT '模板.name/code/model/desc', COUNT(*) FROM proc_template WHERE template_name REGEXP @bat OR template_code REGEXP @bat OR product_model REGEXP @bat OR description REGEXP @bat
UNION ALL SELECT '工序.name/desc', COUNT(*) FROM proc_step WHERE step_name REGEXP @bat OR step_desc REGEXP @bat
UNION ALL SELECT '参数.name/code', COUNT(*) FROM proc_parameter WHERE param_name REGEXP @bat OR param_code REGEXP @bat
UNION ALL SELECT '工单.no/name/model/remark', COUNT(*) FROM wo_work_order WHERE order_no REGEXP @bat OR product_name REGEXP @bat OR product_model REGEXP @bat OR remark REGEXP @bat
UNION ALL SELECT '排产.step_name', COUNT(*) FROM wo_schedule WHERE step_name REGEXP @bat
UNION ALL SELECT '排产日志.desc/json', COUNT(*) FROM wo_schedule_log WHERE action_desc REGEXP @bat OR before_json REGEXP @bat OR after_json REGEXP @bat
UNION ALL SELECT '报工.sn_start/remark', COUNT(*) FROM wo_work_report WHERE sn_start REGEXP @bat OR remark REGEXP @bat
UNION ALL SELECT '质检.no/defect/desc/remark', COUNT(*) FROM qms_quality_record WHERE work_order_no REGEXP @bat OR defect_type REGEXP @bat OR defect_desc REGEXP @bat OR remark REGEXP @bat
UNION ALL SELECT '追溯.step/batch/snapshot', COUNT(*) FROM qms_traceability WHERE process_step REGEXP @bat OR material_batch_no REGEXP @bat OR param_snapshot REGEXP @bat
UNION ALL SELECT '首件.work_order_no/remark', COUNT(*) FROM qms_first_article WHERE work_order_no REGEXP @bat OR remark REGEXP @bat
UNION ALL SELECT '告警.code/msg/device/remarks', COUNT(*) FROM dash_alarm_event WHERE alarm_code REGEXP @bat OR message REGEXP @bat OR device_name REGEXP @bat OR remarks REGEXP @bat
UNION ALL SELECT '库存.batch/warehouse', COUNT(*) FROM inventory WHERE batch_no REGEXP @bat OR warehouse REGEXP @bat
UNION ALL SELECT '流水.no/batch/remark', COUNT(*) FROM inventory_transaction WHERE transaction_no REGEXP @bat OR batch_no REGEXP @bat OR remark REGEXP @bat
UNION ALL SELECT '点检.device_name/items', COUNT(*) FROM mes_inspection WHERE device_name REGEXP @bat OR items_json REGEXP @bat OR abnormal_desc REGEXP @bat
UNION ALL SELECT '维修单.device_name/desc', COUNT(*) FROM eq_repair_order WHERE device_name REGEXP @bat OR fault_desc REGEXP @bat OR suggestion REGEXP @bat
UNION ALL SELECT 'AI会话.title', COUNT(*) FROM ai_chat_conversations WHERE title REGEXP @bat
UNION ALL SELECT 'AI消息.content', COUNT(*) FROM ai_chat_messages WHERE content REGEXP @bat
UNION ALL SELECT 'AI分析.result', COUNT(*) FROM ai_analysis_history WHERE result_data REGEXP @bat OR device_name REGEXP @bat
UNION ALL SELECT '菜单.menu_name', COUNT(*) FROM sys_menu WHERE menu_name REGEXP @bat
UNION ALL SELECT '权限.permission_name', COUNT(*) FROM sys_permission WHERE permission_name REGEXP @bat;

-- 18.5 写作红线扫描（「演示/示例/DEMO」应全部为 0）
SET @red = '演示|示例|DEMO';
SELECT '工单.remark' AS 位置, COUNT(*) AS 红线残留 FROM wo_work_order WHERE remark REGEXP @red
UNION ALL SELECT '报工.remark', COUNT(*) FROM wo_work_report WHERE remark REGEXP @red
UNION ALL SELECT '流水.remark', COUNT(*) FROM inventory_transaction WHERE remark REGEXP @red
UNION ALL SELECT '告警.message/remarks', COUNT(*) FROM dash_alarm_event WHERE message REGEXP @red OR remarks REGEXP @red
UNION ALL SELECT '排产日志.action_desc', COUNT(*) FROM wo_schedule_log WHERE action_desc REGEXP @red
UNION ALL SELECT '首件.remark', COUNT(*) FROM qms_first_article WHERE remark REGEXP @red;

-- 18.6 历史乱码残留扫描（应全部为 0）
SET @moji = '[âãäåæçèéêëìíîïðñòóôõö]';
SELECT '库存.warehouse' AS 位置, COUNT(*) AS 乱码残留 FROM inventory WHERE warehouse REGEXP @moji
UNION ALL SELECT '流水.remark', COUNT(*) FROM inventory_transaction WHERE remark REGEXP @moji
UNION ALL SELECT '菜单.menu_name', COUNT(*) FROM sys_menu WHERE menu_name REGEXP @moji
UNION ALL SELECT '权限.permission_name', COUNT(*) FROM sys_permission WHERE permission_name REGEXP @moji
UNION ALL SELECT '用户.real_name/nickname', COUNT(*) FROM sys_user WHERE real_name REGEXP @moji OR nickname REGEXP @moji OR department REGEXP @moji OR position REGEXP @moji
UNION ALL SELECT '告警.message/remarks', COUNT(*) FROM dash_alarm_event WHERE message REGEXP @moji OR remarks REGEXP @moji;

-- 18.7 数量不变性自检（与 V24 执行前快照逐项对比，应完全一致）
SELECT '报工' AS 表, COUNT(*) AS 行数, SUM(report_quantity) AS 报工量,
       SUM(qualified_quantity) AS 合格量, SUM(defective_quantity) AS 不良量
  FROM wo_work_report
UNION ALL SELECT 'OEE', COUNT(*), SUM(run_time), SUM(total_products), SUM(good_products) FROM dash_oee_data
UNION ALL SELECT '生产统计', COUNT(*), SUM(completed_quantity), SUM(qualified_quantity), SUM(defective_quantity) FROM dash_production_stats;
