-- =====================================================
-- V25__inspection_first_article_repair.sql
-- 设备点检 / 首件检验 / 维修工单：建表 + 种子数据 + 权限码
--
-- 背景：AI Agent 工具 list_inspection_records（设备点检）、
--       get_first_article（首件检验）、create_repair_draft（维修单草稿）
--       需要 Java 侧对应的数据表与 REST API 支撑。
--
-- 三张表：
--   mes_inspection     设备点检记录（设备域，mes-dashboard）
--   qms_first_article  首件检验记录（质量域，mes-quality）
--   eq_repair_order    维修工单（设备域，mes-dashboard，支持 AI 草稿人工确认后落库）
--
-- 种子数据约定（与并行的语义迁移脚本执行顺序无关）：
--   1) 设备名称一律 INSERT...SELECT 从 dash_device_status 按 device_code 带出，不硬编码；
--   2) 工单号一律 INSERT...SELECT 从 wo_work_order 按数字 id 带出，不硬编码；
--   3) 点检项清单按设备类型（device_type）动态匹配，类型变更前后均可生成合理条目；
--   4) 幂等：建表用 CREATE TABLE IF NOT EXISTS；种子数据固定 id 段，
--      先 DELETE 固定 id 段再 INSERT（mes_inspection 25001-25999、
--      qms_first_article 25101-25299、eq_repair_order 25301-25399）。
--
-- 用法: mysql -u root -p --default-character-set=utf8mb4 mes_db < V25__inspection_first_article_repair.sql
-- =====================================================

USE mes_db;

-- =====================================================
-- 1. 建表
-- =====================================================

CREATE TABLE IF NOT EXISTS `mes_inspection` (
  `id` BIGINT NOT NULL COMMENT '主键ID',
  `plan_code` VARCHAR(50) NOT NULL COMMENT '点检计划号',
  `device_code` VARCHAR(50) NOT NULL COMMENT '设备编码',
  `device_name` VARCHAR(100) DEFAULT NULL COMMENT '设备名称',
  `inspection_date` DATE NOT NULL COMMENT '点检日期',
  `shift` VARCHAR(10) NOT NULL COMMENT '班次: 白班/夜班',
  `inspector` VARCHAR(50) DEFAULT NULL COMMENT '点检人',
  `result_status` VARCHAR(20) NOT NULL DEFAULT 'NORMAL' COMMENT '点检结果: NORMAL/ABNORMAL',
  `items_json` TEXT COMMENT '点检项清单JSON: [{item,standard,actual,result}]',
  `abnormal_desc` VARCHAR(500) DEFAULT NULL COMMENT '异常描述',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `deleted` TINYINT DEFAULT 0 COMMENT '逻辑删除: 0-未删除 1-已删除',
  PRIMARY KEY (`id`),
  KEY `idx_inspection_device` (`device_code`),
  KEY `idx_inspection_date` (`inspection_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='设备点检记录';

CREATE TABLE IF NOT EXISTS `qms_first_article` (
  `id` BIGINT NOT NULL COMMENT '主键ID',
  `work_order_id` BIGINT NOT NULL COMMENT '工单ID',
  `work_order_no` VARCHAR(50) DEFAULT NULL COMMENT '工单号',
  `sn` VARCHAR(100) NOT NULL COMMENT '首件产品序列号',
  `inspector` VARCHAR(50) DEFAULT NULL COMMENT '检验员',
  `inspect_time` DATETIME DEFAULT NULL COMMENT '检验时间',
  `result` VARCHAR(20) NOT NULL COMMENT '检验结果: PASS/FAIL/CONCESSION',
  `items_json` TEXT COMMENT '检验项JSON: 锡膏厚度/贴装偏移/焊点外观/ICT测试/FCT功能',
  `remark` VARCHAR(500) DEFAULT NULL COMMENT '备注',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `deleted` TINYINT DEFAULT 0 COMMENT '逻辑删除: 0-未删除 1-已删除',
  PRIMARY KEY (`id`),
  KEY `idx_first_article_wo` (`work_order_id`),
  KEY `idx_first_article_sn` (`sn`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='首件检验记录';

CREATE TABLE IF NOT EXISTS `eq_repair_order` (
  `id` BIGINT NOT NULL COMMENT '主键ID',
  `repair_no` VARCHAR(50) NOT NULL COMMENT '维修单号: RP-yyMMdd-序号',
  `device_code` VARCHAR(50) NOT NULL COMMENT '设备编码',
  `device_name` VARCHAR(100) DEFAULT NULL COMMENT '设备名称',
  `alarm_id` BIGINT DEFAULT NULL COMMENT '关联告警ID（可空）',
  `fault_desc` VARCHAR(500) DEFAULT NULL COMMENT '故障描述',
  `suggestion` VARCHAR(500) DEFAULT NULL COMMENT '维修建议',
  `source` VARCHAR(20) NOT NULL DEFAULT 'MANUAL' COMMENT '来源: AI_DRAFT-AI草稿/MANUAL-人工创建',
  `status` VARCHAR(20) NOT NULL DEFAULT 'DRAFT' COMMENT '状态: DRAFT/CONFIRMED/IN_PROGRESS/COMPLETED/CANCELLED',
  `created_by` VARCHAR(50) DEFAULT NULL COMMENT '创建人',
  `confirmed_by` VARCHAR(50) DEFAULT NULL COMMENT '确认人',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `deleted` TINYINT DEFAULT 0 COMMENT '逻辑删除: 0-未删除 1-已删除',
  PRIMARY KEY (`id`),
  KEY `idx_repair_device` (`device_code`),
  KEY `idx_repair_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='维修工单';

-- =====================================================
-- 2. 设备点检种子数据：近 30 天 × 每天 2-3 台关键设备
--    设备池: DEV-001 / DEV-004 / DEV-009 / DEV-014 / DEV-016 / DEV-B001
--    点检项按 device_type 动态匹配（回流焊/波峰焊/贴片机/ICT-FCT，其余走通用项）
--    大多数 NORMAL，固定掺入 4 条 ABNORMAL
-- =====================================================

DELETE FROM `mes_inspection` WHERE id BETWEEN 25000 AND 25999;

INSERT INTO `mes_inspection`
    (id, plan_code, device_code, device_name, inspection_date, shift, inspector,
     result_status, items_json, abnormal_desc, create_time, deleted)
WITH RECURSIVE `days` AS (
    SELECT 0 AS d
    UNION ALL
    SELECT d + 1 FROM days WHERE d < 29
),
`slots` AS (
    -- 每天 2 台设备，每第 3 天加检 1 台（共 30*2+10=70 条）
    SELECT d AS day_idx, 0 AS k FROM days
    UNION ALL
    SELECT d AS day_idx, 1 AS k FROM days
    UNION ALL
    SELECT d AS day_idx, 2 AS k FROM days WHERE d % 3 = 0
),
`devs` AS (
    SELECT device_code, device_name, UPPER(device_type) AS device_type,
           ROW_NUMBER() OVER (ORDER BY device_code) - 1 AS rn
    FROM dash_device_status
    WHERE device_code IN ('DEV-001','DEV-004','DEV-009','DEV-014','DEV-016','DEV-B001')
),
`numbered` AS (
    SELECT
        ROW_NUMBER() OVER (ORDER BY s.day_idx, s.k) AS seq_no,
        25001 + ROW_NUMBER() OVER (ORDER BY s.day_idx, s.k) AS row_no,
        dv.device_code,
        dv.device_name,
        dv.device_type,
        DATE_SUB(CURDATE(), INTERVAL s.day_idx DAY) AS insp_date,
        CASE WHEN s.day_idx % 2 = 0 THEN '白班' ELSE '夜班' END AS shift_name,
        ELT(1 + (s.day_idx + s.k) % 4, 'zhangsan', 'lisi', 'wangwu', 'zhaoliu') AS inspector_name
    FROM slots s
    JOIN devs dv ON dv.rn = (s.day_idx * 2 + s.k) % 6
)
SELECT
    n.row_no,
    'INSP-PLAN-01',
    n.device_code,
    n.device_name,
    n.insp_date,
    n.shift_name,
    n.inspector_name,
    CASE WHEN n.seq_no IN (8, 27, 46, 63) THEN 'ABNORMAL' ELSE 'NORMAL' END,
    CASE
        WHEN n.device_type LIKE '%REFLOW%' OR n.device_type LIKE '%回流%' THEN
            '[{"item":"温区温度校准","standard":"各温区偏差≤±2℃","actual":"最大偏差+1℃","result":"OK"},{"item":"链速","standard":"设定值±5%","actual":"偏差+2%","result":"OK"},{"item":"链条润滑","standard":"润滑充分无卡滞","actual":"正常","result":"OK"},{"item":"排风扇","standard":"运转平稳无异响","actual":"正常","result":"OK"}]'
        WHEN n.device_type LIKE '%WAVE%' OR n.device_type LIKE '%波峰%' THEN
            '[{"item":"锡炉温度","standard":"255±5℃","actual":"256℃","result":"OK"},{"item":"锡渣高度","standard":"≤20mm","actual":"12mm","result":"OK"},{"item":"助焊剂比重","standard":"0.80-0.85","actual":"0.82","result":"OK"},{"item":"预热温度","standard":"90-110℃","actual":"102℃","result":"OK"}]'
        WHEN n.device_type LIKE '%SMT%' OR n.device_type LIKE '%MOUNT%' OR n.device_type LIKE '%PICK%' OR n.device_type LIKE '%贴片%' OR n.device_type LIKE '%贴装%' THEN
            '[{"item":"吸嘴真空","standard":"真空度≥-60kPa","actual":"-68kPa","result":"OK"},{"item":"飞达状态","standard":"送料顺畅无卡料","actual":"正常","result":"OK"},{"item":"抛料率","standard":"≤0.5%","actual":"0.21%","result":"OK"}]'
        WHEN n.device_type LIKE '%ICT%' OR n.device_type LIKE '%FCT%' OR n.device_type LIKE '%TEST%' OR n.device_type LIKE '%测试%' THEN
            '[{"item":"治具清洁","standard":"无残留无助焊剂污染","actual":"清洁合格","result":"OK"},{"item":"探针磨损","standard":"磨损量≤0.1mm","actual":"0.04mm","result":"OK"},{"item":"测试通过率","standard":"≥98%","actual":"99.4%","result":"OK"}]'
        ELSE
            '[{"item":"外观点检","standard":"无破损/无异物/无泄漏","actual":"正常","result":"OK"},{"item":"运行状态","standard":"运转平稳无异响无卡滞","actual":"正常","result":"OK"},{"item":"安全装置","standard":"急停/防护/联锁有效","actual":"正常","result":"OK"},{"item":"参数核对","standard":"关键运行参数在工艺窗口内","actual":"正常","result":"OK"}]'
    END,
    CASE WHEN n.seq_no IN (8, 27, 46, 63) THEN
        CASE
            WHEN n.device_type LIKE '%REFLOW%' OR n.device_type LIKE '%回流%' THEN
                '温区5实测温度偏差+3℃，超出±2℃工艺窗口，已通知工艺工程师复核炉温曲线并跟踪复测'
            WHEN n.device_type LIKE '%WAVE%' OR n.device_type LIKE '%波峰%' THEN
                '锡炉温度实测268℃，超出255±5℃标准，疑似温控异常，已通知设备工程师检查温控器并复测'
            WHEN n.device_type LIKE '%SMT%' OR n.device_type LIKE '%MOUNT%' OR n.device_type LIKE '%PICK%' OR n.device_type LIKE '%贴片%' OR n.device_type LIKE '%贴装%' THEN
                '抛料率升至1.2%，超出≤0.5%标准，疑似吸嘴磨损，已通知设备员更换吸嘴并复测'
            WHEN n.device_type LIKE '%ICT%' OR n.device_type LIKE '%FCT%' OR n.device_type LIKE '%TEST%' OR n.device_type LIKE '%测试%' THEN
                '测试通过率降至96.2%，低于≥98%标准，疑似探针磨损，已通知维护人员更换探针后复测'
            ELSE
                '点检发现关键运行参数超出工艺窗口，已通知设备工程师现场检查并跟踪复测'
        END
    ELSE NULL END,
    TIMESTAMP(n.insp_date, CASE WHEN n.shift_name = '白班' THEN '08:30:00' ELSE '20:30:00' END),
    0
FROM numbered n;

-- =====================================================
-- 3. 首件检验种子数据：每张已开工工单（状态非 CREATED）1 条
--    工单号 SELECT 自 wo_work_order，不硬编码
--    绝大多数 PASS，固定掺入 2 条 FAIL（触发停线整改）与 1 条 CONCESSION
-- =====================================================

DELETE FROM `qms_first_article` WHERE id BETWEEN 25101 AND 25299;

INSERT INTO `qms_first_article`
    (id, work_order_id, work_order_no, sn, inspector, inspect_time, result, items_json, remark, create_time, deleted)
SELECT
    25100 + w.id,
    w.id,
    w.order_no,
    CONCAT('FA-SN-', LPAD(w.id, 6, '0')),
    ELT(1 + w.id % 3, 'lisi', 'wangwu', 'zhaoliu'),
    DATE_SUB(NOW(), INTERVAL w.id DAY),
    CASE WHEN w.id IN (5, 14) THEN 'FAIL'
         WHEN w.id = 9 THEN 'CONCESSION'
         ELSE 'PASS' END,
    CASE WHEN w.id IN (5, 14) THEN
        '[{"item":"锡膏厚度","standard":"0.12±0.02mm","actual":"0.13mm","result":"OK"},{"item":"贴装偏移","standard":"≤50μm","actual":"78μm","result":"NG"},{"item":"焊点外观","standard":"光亮圆润/无虚焊连锡","actual":"局部偏移焊点","result":"NG"},{"item":"ICT测试","standard":"开短路/阻容值全通过","actual":"2点开路","result":"NG"},{"item":"FCT功能","standard":"功能项全部通过","actual":"未执行","result":"NG"}]'
    WHEN w.id = 9 THEN
        '[{"item":"锡膏厚度","standard":"0.12±0.02mm","actual":"0.141mm(临界)","result":"NG"},{"item":"贴装偏移","standard":"≤50μm","actual":"38μm","result":"OK"},{"item":"焊点外观","standard":"光亮圆润/无虚焊连锡","actual":"合格","result":"OK"},{"item":"ICT测试","standard":"开短路/阻容值全通过","actual":"通过","result":"OK"},{"item":"FCT功能","standard":"功能项全部通过","actual":"通过","result":"OK"}]'
    ELSE
        '[{"item":"锡膏厚度","standard":"0.12±0.02mm","actual":"0.13mm","result":"OK"},{"item":"贴装偏移","standard":"≤50μm","actual":"32μm","result":"OK"},{"item":"焊点外观","standard":"光亮圆润/无虚焊连锡","actual":"合格","result":"OK"},{"item":"ICT测试","standard":"开短路/阻容值全通过","actual":"通过","result":"OK"},{"item":"FCT功能","standard":"功能项全部通过","actual":"通过","result":"OK"}]'
    END,
    CASE WHEN w.id IN (5, 14) THEN
        '首件检验不合格：贴装偏移超差，已触发停线整改，工艺参数调整并复检合格后方可恢复生产'
    WHEN w.id = 9 THEN
        '锡膏厚度处于临界值，经工艺评审后让步放行，已加严过程巡检频次'
    ELSE
        '首件检验合格，准许批量生产'
    END,
    DATE_SUB(NOW(), INTERVAL w.id DAY),
    0
FROM wo_work_order w
WHERE w.status <> 'CREATED' AND w.id <= 99;

-- =====================================================
-- 4. 维修工单种子数据：7 条覆盖 DRAFT/CONFIRMED/IN_PROGRESS/COMPLETED/CANCELLED
--    设备名称 SELECT 自 dash_device_status；其中 1 条关联现存活跃告警
-- =====================================================

DELETE FROM `eq_repair_order` WHERE id BETWEEN 25301 AND 25399;

INSERT INTO `eq_repair_order`
    (id, repair_no, device_code, device_name, alarm_id, fault_desc, suggestion,
     source, status, created_by, confirmed_by, create_time, deleted)
SELECT
    r.id,
    CONCAT('RP-', DATE_FORMAT(DATE_SUB(CURDATE(), INTERVAL r.days_ago DAY), '%y%m%d'), '-', LPAD(r.seq, 3, '0')),
    r.device_code,
    d.device_name,
    CASE WHEN r.with_alarm = 1 THEN
        (SELECT a.id FROM dash_alarm_event a WHERE a.device_code = r.device_code AND a.status IN ('ACTIVE','ACKNOWLEDGED') ORDER BY a.id DESC LIMIT 1)
    ELSE NULL END,
    CASE
        WHEN UPPER(d.device_type) LIKE '%REFLOW%' OR UPPER(d.device_type) LIKE '%回流%' THEN
            CASE WHEN r.id % 2 = 0 THEN '回流焊炉温区温度漂移，炉温曲线偏离设定值，伴随链条异响'
                 ELSE '回流焊排风量不足，炉内助焊剂挥发物积聚，链速出现波动' END
        WHEN UPPER(d.device_type) LIKE '%WAVE%' OR UPPER(d.device_type) LIKE '%波峰%' THEN
            CASE WHEN r.id % 2 = 0 THEN '波峰焊锡炉温度异常波动，锡渣生成量增多'
                 ELSE '波峰焊助焊剂喷涂不均匀，预热区温度不稳' END
        WHEN UPPER(d.device_type) LIKE '%SMT%' OR UPPER(d.device_type) LIKE '%MOUNT%' OR UPPER(d.device_type) LIKE '%PICK%' OR UPPER(d.device_type) LIKE '%贴片%' OR UPPER(d.device_type) LIKE '%贴装%' THEN
            CASE WHEN r.id % 2 = 0 THEN '贴片机抛料率持续升高，吸嘴真空度不足'
                 ELSE '贴片机飞达频繁卡料，送料定位偏差报警' END
        WHEN UPPER(d.device_type) LIKE '%ICT%' OR UPPER(d.device_type) LIKE '%FCT%' OR UPPER(d.device_type) LIKE '%TEST%' OR UPPER(d.device_type) LIKE '%测试%' THEN
            CASE WHEN r.id % 2 = 0 THEN '测试治具误测率升高，探针接触电阻偏大'
                 ELSE '测试程序加载缓慢，治具气动压合不到位' END
        ELSE
            CASE WHEN r.id % 2 = 0 THEN '设备运行参数异常，触发告警阈值，需现场检查'
                 ELSE '设备周期性异响，运行精度下降，需停机检修' END
    END,
    CASE
        WHEN UPPER(d.device_type) LIKE '%REFLOW%' OR UPPER(d.device_type) LIKE '%回流%' THEN
            '校准温区传感器，检查加热模组与链条润滑，复测炉温曲线'
        WHEN UPPER(d.device_type) LIKE '%WAVE%' OR UPPER(d.device_type) LIKE '%波峰%' THEN
            '检查温控器与加热管，清理锡渣，复核锡炉温度与助焊剂比重'
        WHEN UPPER(d.device_type) LIKE '%SMT%' OR UPPER(d.device_type) LIKE '%MOUNT%' OR UPPER(d.device_type) LIKE '%PICK%' OR UPPER(d.device_type) LIKE '%贴片%' OR UPPER(d.device_type) LIKE '%贴装%' THEN
            '更换磨损吸嘴，检查真空管路与飞达状态，复测抛料率'
        WHEN UPPER(d.device_type) LIKE '%ICT%' OR UPPER(d.device_type) LIKE '%FCT%' OR UPPER(d.device_type) LIKE '%TEST%' OR UPPER(d.device_type) LIKE '%测试%' THEN
            '更换磨损探针，清洁治具并校准压合机构，复核测试通过率'
        ELSE
            '安排设备工程师现场检查，排除故障后复核关键运行参数'
    END,
    r.source,
    r.status,
    r.created_by,
    r.confirmed_by,
    DATE_SUB(NOW(), INTERVAL r.days_ago DAY),
    0
FROM (
    SELECT 25301 AS id, 'DEV-001'  AS device_code, 0 AS days_ago, 1 AS seq, 1 AS with_alarm, 'AI_DRAFT' AS source, 'DRAFT'       AS status, 'ai-agent' AS created_by, NULL       AS confirmed_by
    UNION ALL SELECT 25302, 'DEV-004', 1, 1, 1, 'AI_DRAFT', 'CONFIRMED',   'ai-agent', 'zhangsan'
    UNION ALL SELECT 25303, 'DEV-009', 2, 1, 0, 'MANUAL',   'IN_PROGRESS', 'lisi',     'zhangsan'
    UNION ALL SELECT 25304, 'DEV-014', 4, 1, 0, 'MANUAL',   'COMPLETED',   'wangwu',   'zhangsan'
    UNION ALL SELECT 25305, 'DEV-016', 6, 1, 0, 'AI_DRAFT', 'COMPLETED',   'ai-agent', 'zhangsan'
    UNION ALL SELECT 25306, 'DEV-B001', 8, 1, 0, 'MANUAL',  'CANCELLED',   'zhaoliu',  NULL
    UNION ALL SELECT 25307, 'DEV-001', 9, 2, 0, 'MANUAL',   'CONFIRMED',   'admin',    'zhangsan'
) r
JOIN dash_device_status d ON d.device_code = r.device_code;

-- =====================================================
-- 5. 权限码与角色授权（照 V13 惯例：INSERT IGNORE 防重 + NOT EXISTS 防重授权）
--    inspection:* / repair:* 挂在「设备监控(device)」菜单下，
--    first_article:* 挂在「质量管理(quality)」菜单下
-- =====================================================

INSERT IGNORE INTO `sys_permission` (`permission_name`, `permission_code`, `permission_type`, `parent_id`, `path`, `sort`)
SELECT '设备点检查看', 'inspection:list', 'BUTTON', p.id, '', 3
FROM `sys_permission` p WHERE p.permission_code = 'device';

INSERT IGNORE INTO `sys_permission` (`permission_name`, `permission_code`, `permission_type`, `parent_id`, `path`, `sort`)
SELECT '设备点检提交', 'inspection:create', 'BUTTON', p.id, '', 4
FROM `sys_permission` p WHERE p.permission_code = 'device';

INSERT IGNORE INTO `sys_permission` (`permission_name`, `permission_code`, `permission_type`, `parent_id`, `path`, `sort`)
SELECT '维修工单查看', 'repair:list', 'BUTTON', p.id, '', 5
FROM `sys_permission` p WHERE p.permission_code = 'device';

INSERT IGNORE INTO `sys_permission` (`permission_name`, `permission_code`, `permission_type`, `parent_id`, `path`, `sort`)
SELECT '维修工单创建', 'repair:create', 'BUTTON', p.id, '', 6
FROM `sys_permission` p WHERE p.permission_code = 'device';

INSERT IGNORE INTO `sys_permission` (`permission_name`, `permission_code`, `permission_type`, `parent_id`, `path`, `sort`)
SELECT '首件检验查看', 'first_article:list', 'BUTTON', p.id, '', 4
FROM `sys_permission` p WHERE p.permission_code = 'quality';

INSERT IGNORE INTO `sys_permission` (`permission_name`, `permission_code`, `permission_type`, `parent_id`, `path`, `sort`)
SELECT '首件检验录入', 'first_article:create', 'BUTTON', p.id, '', 5
FROM `sys_permission` p WHERE p.permission_code = 'quality';

-- 角色授权：
--   ADMIN(1)       全部 6 项
--   MANAGER(2)     生产主管：三个域的查看权限
--   USER(3)        生产员工：点检查看
--   QC(4)          质量工程师：首件检验查看/录入 + 点检查看
--   ENGINEER(5)    设备工程师：点检查看/提交 + 维修工单查看/创建
INSERT INTO `sys_role_permission` (`role_id`, `permission_id`)
SELECT m.role_id, p.id
FROM (
    SELECT 1 AS role_id, 'inspection:list'    AS code
    UNION ALL SELECT 1, 'inspection:create'
    UNION ALL SELECT 1, 'first_article:list'
    UNION ALL SELECT 1, 'first_article:create'
    UNION ALL SELECT 1, 'repair:list'
    UNION ALL SELECT 1, 'repair:create'
    UNION ALL SELECT 2, 'inspection:list'
    UNION ALL SELECT 2, 'first_article:list'
    UNION ALL SELECT 2, 'repair:list'
    UNION ALL SELECT 3, 'inspection:list'
    UNION ALL SELECT 4, 'inspection:list'
    UNION ALL SELECT 4, 'first_article:list'
    UNION ALL SELECT 4, 'first_article:create'
    UNION ALL SELECT 5, 'inspection:list'
    UNION ALL SELECT 5, 'inspection:create'
    UNION ALL SELECT 5, 'repair:list'
    UNION ALL SELECT 5, 'repair:create'
) m
JOIN `sys_permission` p ON p.permission_code = m.code
WHERE NOT EXISTS (
    SELECT 1 FROM `sys_role_permission` rp
    WHERE rp.role_id = m.role_id AND rp.permission_id = p.id
);
