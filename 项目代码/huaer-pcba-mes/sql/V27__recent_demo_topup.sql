-- =====================================================
-- V27__recent_demo_topup.sql
-- 近两日演示数据补齐：报工 / 生产统计 / OEE / 质检 / SN 追溯 / 告警
--
-- 背景：V21 的 30 天全链路数据止于 2026-12-05，演示前需要把
--       报工-质检-追溯-告警链路补到「今天」，保证驾驶舱/报表/
--       AI 诊断（近 2h 告警）都有新鲜数据。
--
-- 约定：
--   1) 幂等：报工 remark='SEED-PCBA-TOPUP' 标记，先删后插；
--      告警固定 alarm_code 段 ALM-PCBA-27xx，先删后插；
--      OEE/统计按日期窗口（>= 昨日）先删后插（该窗口只有本脚本产物）。
--   2) 不硬编码名称：设备/工单/工序/参数全部 SELECT 带出；
--      产量按工单剩余量（plan-completed）的 90% 分摊，绝不超过计划量。
--   3) OEE 公式与 ProductionStatsAggregationServiceImpl / V21 完全一致：
--      run_time=桶数×600000ms，performance=min(1,30000×产量/run_time)，
--      oee=A×P×Q。
--   4) 追溯 param_snapshot 用 proc_parameter 真实工艺参数聚合
--      （JSON_OBJECTAGG），不写死数值。
--
-- 用法: docker exec -i mes-mysql mysql -uroot -p"$PW" --default-character-set=utf8mb4 mes_db < sql/V27__recent_demo_topup.sql
-- =====================================================

USE mes_db;

-- =====================================================
-- 0. 基线复位：completed_quantity 先回退到 V21 口径（仅 SEED-PCBA-REPORT），
--    使本脚本可反复重跑刷新日期（每次重跑都基于同样的余量重新分摊）
-- =====================================================
UPDATE wo_work_order wo
  JOIN (SELECT work_order_id, SUM(report_quantity) AS qty
        FROM wo_work_report
        WHERE remark = 'SEED-PCBA-REPORT'
        GROUP BY work_order_id) r ON r.work_order_id = wo.id
   SET wo.completed_quantity = LEAST(wo.plan_quantity, r.qty)
 WHERE wo.status = 'IN_PRODUCTION';

-- =====================================================
-- 0b. 目标工单（在制、剩余量 >= 100 的前 4 张种子工单）
-- =====================================================
DROP TEMPORARY TABLE IF EXISTS tmp_top_order;
CREATE TEMPORARY TABLE tmp_top_order (
    id BIGINT PRIMARY KEY,
    order_no VARCHAR(50),
    workstation_id BIGINT,
    process_template_id BIGINT,
    headroom INT,
    buckets INT,           -- 报工桶总数（10 分钟一桶）
    rate INT               -- 每桶产量
);

INSERT INTO tmp_top_order (id, order_no, workstation_id, process_template_id, headroom, buckets, rate)
SELECT o.id, o.order_no, o.workstation_id, o.process_template_id,
       (o.plan_quantity - IFNULL(o.completed_quantity, 0)) AS headroom,
       CASE WHEN (o.plan_quantity - IFNULL(o.completed_quantity, 0)) >= 200 THEN 24 ELSE 12 END,
       GREATEST(5, FLOOR((o.plan_quantity - IFNULL(o.completed_quantity, 0)) * 0.9 /
                  (CASE WHEN (o.plan_quantity - IFNULL(o.completed_quantity, 0)) >= 200 THEN 24 ELSE 12 END)))
FROM wo_work_order o
WHERE o.status = 'IN_PRODUCTION' AND o.deleted = 0
  AND o.order_no LIKE 'WO-PCBA-%'
  AND (o.plan_quantity - IFNULL(o.completed_quantity, 0)) >= 100
ORDER BY o.id
LIMIT 4;

-- 桶位：昨日与今日，白班 08:00-09:50 与 14:00-15:50（每小时 6 个 10 分钟桶）
DROP TEMPORARY TABLE IF EXISTS tmp_top_slot;
CREATE TEMPORARY TABLE tmp_top_slot (
    day_offset INT, h INT, b INT, slot_no INT
);
INSERT INTO tmp_top_slot (day_offset, h, b, slot_no)
SELECT d.day_offset, h.h, b.b,
       ROW_NUMBER() OVER (ORDER BY d.day_offset DESC, h.h, b.b)
FROM (SELECT 1 AS day_offset UNION ALL SELECT 0) d
CROSS JOIN (SELECT 8 AS h UNION ALL SELECT 14) h
CROSS JOIN (SELECT 0 AS b UNION ALL SELECT 1 UNION ALL SELECT 2 UNION ALL SELECT 3
            UNION ALL SELECT 4 UNION ALL SELECT 5) b;

-- =====================================================
-- 1. 报工（remark='SEED-PCBA-TOPUP'，桶数按工单裁剪，未来桶不生成）
-- =====================================================
DELETE FROM wo_work_report WHERE remark = 'SEED-PCBA-TOPUP';

INSERT INTO wo_work_report
    (work_order_id, device_id, operator_id, report_quantity, qualified_quantity, defective_quantity,
     report_time, sn_start, sn_end, remark, deleted, version)
SELECT o.id,
       dev.device_id,
       3 + MOD(o.id + s.slot_no, 2),
       o.rate,
       o.rate - IF(MOD(o.id * 7 + s.slot_no * 13, 23) = 0, 1, 0),
       IF(MOD(o.id * 7 + s.slot_no * 13, 23) = 0, 1, 0),
       TIMESTAMP(CURDATE() - INTERVAL s.day_offset DAY, MAKETIME(s.h, s.b * 10, 0)),
       CONCAT('PCBA', LPAD(o.id, 4, '0'),
              DATE_FORMAT(CURDATE() - INTERVAL s.day_offset DAY, '%y%m%d'),
              LPAD(s.slot_no, 4, '0'), '0001'),
       NULL,
       'SEED-PCBA-TOPUP',
       0, 0
FROM tmp_top_order o
JOIN tmp_top_slot s ON s.slot_no <= o.buckets
JOIN (
    SELECT dd.workstation_id, MIN(dd.id) AS device_id
    FROM dash_device_status dd
    WHERE dd.deleted = 0 AND dd.workstation_id IS NOT NULL
    GROUP BY dd.workstation_id
) dev ON dev.workstation_id = o.workstation_id
WHERE TIMESTAMP(CURDATE() - INTERVAL s.day_offset DAY, MAKETIME(s.h, s.b * 10, 0)) <= NOW();

-- 工单完成量 = 全部报工累计（V21 + V27），不超计划量
UPDATE wo_work_order wo
  JOIN (SELECT work_order_id, SUM(report_quantity) AS qty
        FROM wo_work_report
        WHERE remark IN ('SEED-PCBA-REPORT', 'SEED-PCBA-TOPUP')
        GROUP BY work_order_id) r ON r.work_order_id = wo.id
   SET wo.completed_quantity = LEAST(wo.plan_quantity, r.qty)
 WHERE wo.status = 'IN_PRODUCTION';

-- =====================================================
-- 2. OEE（设备×小时，公式与 Java 聚合一致；仅覆盖 V27 报工窗口）
-- =====================================================
DELETE FROM dash_oee_data
 WHERE date_hour >= DATE_FORMAT(CURDATE() - INTERVAL 1 DAY, '%Y-%m-%d');

INSERT INTO dash_oee_data
    (device_id, date_hour, available_time, run_time, downtime,
     total_products, good_products, defective_products, ideal_cycle_time,
     availability, performance, quality, oee, deleted, version)
SELECT a.device_id, a.date_hour, 3600000, a.run_ms, 3600000 - a.run_ms,
       a.total, a.good, a.bad, 30000,
       ROUND(a.run_ms / 3600000, 4),
       ROUND(LEAST(1, 30000 * a.total / a.run_ms), 4),
       ROUND(a.good / a.total, 4),
       ROUND((a.run_ms / 3600000) * LEAST(1, 30000 * a.total / a.run_ms) * (a.good / a.total), 4),
       0, 0
FROM (
    SELECT r.device_id,
           DATE_FORMAT(r.report_time, '%Y-%m-%d-%H') AS date_hour,
           LEAST(3600000, COUNT(DISTINCT FLOOR(MINUTE(r.report_time) / 10)) * 600000) AS run_ms,
           SUM(r.report_quantity)    AS total,
           SUM(r.qualified_quantity) AS good,
           SUM(r.defective_quantity) AS bad
    FROM wo_work_report r
    WHERE r.remark = 'SEED-PCBA-TOPUP' AND r.device_id IS NOT NULL
    GROUP BY r.device_id, DATE_FORMAT(r.report_time, '%Y-%m-%d-%H')
    HAVING SUM(r.report_quantity) > 0
) a;

-- =====================================================
-- 3. 生产统计（日期+工单，口径同 V21）
-- =====================================================
DELETE FROM dash_production_stats
 WHERE stat_date >= DATE_FORMAT(CURDATE() - INTERVAL 1 DAY, '%Y-%m-%d');

INSERT INTO dash_production_stats
    (stat_date, workstation_id, work_order_id, plan_quantity,
     completed_quantity, qualified_quantity, defective_quantity,
     oee_rate, availability_rate, performance_rate, quality_rate, deleted, version)
SELECT p.stat_date, wo.workstation_id, p.work_order_id, wo.plan_quantity,
       p.completed, p.qualified, p.defective,
       ROUND(IFNULL(o.av, 0) * IFNULL(o.pf, 0) * IFNULL(o.qu, 0), 4),
       IFNULL(o.av, 0), IFNULL(o.pf, 0), IFNULL(o.qu, 0), 0, 0
FROM (
    SELECT work_order_id,
           DATE_FORMAT(report_time, '%Y-%m-%d') AS stat_date,
           SUM(report_quantity)    AS completed,
           SUM(qualified_quantity) AS qualified,
           SUM(defective_quantity) AS defective
    FROM wo_work_report
    WHERE remark = 'SEED-PCBA-TOPUP'
    GROUP BY work_order_id, DATE_FORMAT(report_time, '%Y-%m-%d')
) p
JOIN wo_work_order wo ON wo.id = p.work_order_id
LEFT JOIN (
    SELECT r.work_order_id,
           DATE_FORMAT(r.report_time, '%Y-%m-%d') AS stat_date,
           ROUND(SUM(dd.run_time) / SUM(dd.available_time), 4) AS av,
           ROUND(LEAST(1, 30000 * SUM(dd.total_products) / SUM(dd.run_time)), 4) AS pf,
           ROUND(SUM(dd.good_products) / SUM(dd.total_products), 4) AS qu
    FROM wo_work_report r
    JOIN dash_oee_data dd
      ON dd.device_id = r.device_id
     AND dd.date_hour = DATE_FORMAT(r.report_time, '%Y-%m-%d-%H')
    WHERE r.remark = 'SEED-PCBA-TOPUP' AND r.device_id IS NOT NULL
    GROUP BY r.work_order_id, DATE_FORMAT(r.report_time, '%Y-%m-%d')
) o ON o.work_order_id = p.work_order_id AND o.stat_date = p.stat_date;

-- =====================================================
-- 4. 质检记录（每工单每天 3 条 SN 抽检；缺陷词表与 V24 后一致）
-- =====================================================
DROP TEMPORARY TABLE IF EXISTS tmp_top_sn;
CREATE TEMPORARY TABLE tmp_top_sn (
    work_order_id BIGINT,
    sn VARCHAR(100) PRIMARY KEY,
    sn_idx INT,
    day_offset INT,
    check_type VARCHAR(20),
    check_result VARCHAR(20),
    defect_type VARCHAR(50),
    defect_desc VARCHAR(500)
);

INSERT INTO tmp_top_sn
SELECT o.id,
       CONCAT('SN', LPAD(o.id, 4, '0'), LPAD(2700 + d.day_offset * 10 + n.n, 4, '0')),
       n.n,
       d.day_offset,
       ELT(1 + MOD(o.id, 3), 'IPQC', 'FQC', 'OQC'),
       CASE WHEN n.n = 5 AND d.day_offset = 1 THEN 'FAILED'
            WHEN n.n = 7 AND d.day_offset = 0 THEN 'REWORK'
            ELSE 'PASSED' END,
       CASE WHEN n.n = 5 AND d.day_offset = 1 THEN '立碑'
            WHEN n.n = 7 AND d.day_offset = 0 THEN '偏移'
            ELSE NULL END,
       CASE WHEN n.n = 5 AND d.day_offset = 1 THEN '回流焊后 0402 片式电阻立碑，单板 2 处，已调整钢网开口与炉温曲线'
            WHEN n.n = 7 AND d.day_offset = 0 THEN '片式元件贴装偏移超元件宽度 1/4，返修后复检合格'
            ELSE NULL END
FROM tmp_top_order o
JOIN (SELECT 1 AS day_offset UNION ALL SELECT 0) d
JOIN (SELECT 1 AS n UNION ALL SELECT 2 UNION ALL SELECT 3 UNION ALL SELECT 4
      UNION ALL SELECT 5 UNION ALL SELECT 6 UNION ALL SELECT 7 UNION ALL SELECT 8
      UNION ALL SELECT 9) n;

DELETE q FROM qms_quality_record q
  JOIN tmp_top_sn s ON s.sn = q.sn;

INSERT INTO qms_quality_record
    (work_order_id, work_order_no, sn, device_id, workstation_id, operator_id,
     check_type, check_result, defect_type, defect_desc, check_time, remark, deleted, version)
SELECT s.work_order_id, wo.order_no, s.sn, dev.id, wo.workstation_id, 4,
       s.check_type, s.check_result, s.defect_type, s.defect_desc,
       TIMESTAMP(CURDATE() - INTERVAL s.day_offset DAY, MAKETIME(16, 5 * s.sn_idx, 0)),
       'SEED-PCBA-TOPUP', 0, 0
FROM tmp_top_sn s
JOIN wo_work_order wo ON wo.id = s.work_order_id
LEFT JOIN (
    SELECT workstation_id, MIN(id) AS id
    FROM dash_device_status
    WHERE deleted = 0 AND workstation_id IS NOT NULL
    GROUP BY workstation_id
) dev ON dev.workstation_id = wo.workstation_id
WHERE TIMESTAMP(CURDATE() - INTERVAL s.day_offset DAY, MAKETIME(16, 5 * s.sn_idx, 0)) <= NOW();

-- =====================================================
-- 5. SN 追溯（每 SN 按其工单工艺模板的真实工序链，
--    参数快照 = proc_parameter 真实参数 JSON_OBJECTAGG）
-- =====================================================
DELETE t FROM qms_traceability t
  JOIN tmp_top_sn s ON s.sn = t.sn;

INSERT INTO qms_traceability
    (sn, work_order_id, process_step, material_batch_no, equipment_id, operator_id,
     param_snapshot, quality_result, create_time, deleted, version)
SELECT s.sn,
       s.work_order_id,
       ps.step_name,
       CASE ps.step_no
            WHEN 1 THEN CONCAT('LOT-', DATE_FORMAT(CURDATE() - INTERVAL s.day_offset DAY, '%Y%m%d'), '-A')
            WHEN 2 THEN CONCAT('LOT-', DATE_FORMAT(CURDATE() - INTERVAL s.day_offset DAY, '%Y%m%d'), '-B')
            ELSE NULL END,
       dev.id,
       4,
       JSON_OBJECT(
           'step', ps.step_name,
           'params', IFNULL((SELECT JSON_OBJECTAGG(pp.param_code, pp.param_value)
                             FROM proc_parameter pp
                             WHERE pp.template_id = ps.template_id
                               AND pp.deleted = 0), JSON_OBJECT()),
           'result', CASE WHEN s.check_result = 'FAILED' AND ps.step_no >= 3 THEN 'FAILED'
                          ELSE 'PASSED' END
       ),
       CASE WHEN s.check_result = 'FAILED' AND ps.step_no >= 3 THEN 'FAILED'
            WHEN s.check_result = 'FAILED' THEN 'PASSED'
            WHEN s.check_result = 'REWORK' AND ps.step_no = 2 THEN 'REWORK'
            ELSE 'PASSED' END,
       TIMESTAMP(CURDATE() - INTERVAL s.day_offset DAY, MAKETIME(10 + ps.step_no, 5 * s.sn_idx, 0)),
       0, 0
FROM tmp_top_sn s
JOIN wo_work_order wo ON wo.id = s.work_order_id
JOIN proc_step ps ON ps.template_id = wo.process_template_id AND ps.deleted = 0
LEFT JOIN (
    SELECT workstation_id, MIN(id) AS id
    FROM dash_device_status
    WHERE deleted = 0 AND workstation_id IS NOT NULL
    GROUP BY workstation_id
) dev ON dev.workstation_id = wo.workstation_id
WHERE TIMESTAMP(CURDATE() - INTERVAL s.day_offset DAY, MAKETIME(10 + ps.step_no, 5 * s.sn_idx, 0)) <= NOW();

-- =====================================================
-- 6. 告警（5 条：1 条回流焊 ACTIVE 温度告警【演示故事入口】+ 4 条近 7 天已处置）
--    设备名一律从 dash_device_status 带出
-- =====================================================
DELETE FROM dash_alarm_event WHERE alarm_code LIKE 'ALM-PCBA-27%';

INSERT INTO dash_alarm_event
    (alarm_code, message, level, alarm_type, device_code, device_name, status,
     occurrence_time, ack_time, ack_user, resolve_time, resolve_user, remarks, deleted)
SELECT 'ALM-PCBA-2701',
       CONCAT(d.device_name, ' 温区5实测温度偏差 +8℃，超出 ±5℃ 工艺窗口'),
       'CRITICAL', 'TEMPERATURE_HIGH', d.device_code, d.device_name, 'ACTIVE',
       NOW() - INTERVAL 95 MINUTE, NULL, NULL, NULL, NULL, '当前设备状态 ALARM，待诊断处置', 0
FROM dash_device_status d
WHERE d.device_name LIKE '%回流焊%' AND d.deleted = 0
ORDER BY d.id LIMIT 1;

INSERT INTO dash_alarm_event
    (alarm_code, message, level, alarm_type, device_code, device_name, status,
     occurrence_time, ack_time, ack_user, resolve_time, resolve_user, remarks, deleted)
SELECT t.alarm_code, CONCAT(d.device_name, t.msg_tail), t.level, t.alarm_type,
       d.device_code, d.device_name, 'RESOLVED',
       NOW() - INTERVAL t.days_ago DAY,
       NOW() - INTERVAL t.days_ago DAY + INTERVAL 5 MINUTE, 'zhangsan',
       NOW() - INTERVAL t.days_ago DAY + INTERVAL 55 MINUTE, 'zhangsan',
       t.remark, 0
FROM (
    SELECT 'ALM-PCBA-2702' AS alarm_code, ' 抛料率升至 1.1%，超出 0.5% 标准，更换吸嘴后恢复' AS msg_tail,
           'WARNING' AS level, 'PROCESS_DEVIATION' AS alarm_type, 2 AS days_ago,
           '更换磨损吸嘴并清洁飞达后复测正常' AS remark, '%贴片%' AS dev_like
    UNION ALL
    SELECT 'ALM-PCBA-2703', ' 锡炉温度波动 +6℃，超出 255±5℃ 标准，清理锡渣后恢复',
           'WARNING', 'TEMPERATURE_HIGH', 3, '清理锡渣、复核温控器 PID 参数后正常', '%波峰焊%'
    UNION ALL
    SELECT 'ALM-PCBA-2704', ' AOI 误报率连续 2 小时超过 5%，重新标定光源后恢复',
           'INFO', 'PROCESS_DEVIATION', 5, '标定光源亮度与检测程序阈值后误报率回落至 1.8%', '%AOI%'
    UNION ALL
    SELECT 'ALM-PCBA-2705', ' ICT 测试通过率降至 96.5%，低于 98% 标准，更换探针后恢复',
           'WARNING', 'TEST_YIELD_LOW', 6, '更换磨损探针并清洁治具后通过率恢复 99.2%', '%ICT%'
) t
JOIN dash_device_status d ON d.device_name LIKE t.dev_like AND d.deleted = 0
     AND d.id = (SELECT MIN(d2.id) FROM dash_device_status d2
                 WHERE d2.device_name LIKE t.dev_like AND d2.deleted = 0);

-- =====================================================
-- 7. 校验输出
-- =====================================================
SELECT '报工新增' AS item, COUNT(*) AS cnt, MAX(report_time) AS latest
  FROM wo_work_report WHERE remark = 'SEED-PCBA-TOPUP'
UNION ALL
SELECT 'OEE新增', COUNT(*), MAX(STR_TO_DATE(CONCAT(date_hour, ':00'), '%Y-%m-%d-%H:%i'))
  FROM dash_oee_data WHERE date_hour >= DATE_FORMAT(CURDATE() - INTERVAL 1 DAY, '%Y-%m-%d')
UNION ALL
SELECT '统计新增', COUNT(*), MAX(stat_date)
  FROM dash_production_stats WHERE stat_date >= DATE_FORMAT(CURDATE() - INTERVAL 1 DAY, '%Y-%m-%d')
UNION ALL
SELECT '质检新增', COUNT(*), MAX(check_time)
  FROM qms_quality_record WHERE remark = 'SEED-PCBA-TOPUP'
UNION ALL
SELECT '追溯新增', COUNT(*), MAX(create_time)
  FROM qms_traceability WHERE sn LIKE CONCAT('SN', '%27%')
UNION ALL
SELECT '告警新增', COUNT(*), MAX(occurrence_time)
  FROM dash_alarm_event WHERE alarm_code LIKE 'ALM-PCBA-27%';

DROP TEMPORARY TABLE IF EXISTS tmp_top_order;
DROP TEMPORARY TABLE IF EXISTS tmp_top_slot;
DROP TEMPORARY TABLE IF EXISTS tmp_top_sn;
