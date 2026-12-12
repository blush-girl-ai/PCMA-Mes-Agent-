-- ========================================
-- V26: 移动端点检提交授权（MANAGER / USER）
-- 日期: 2026-12-12
--
-- 背景: V25 给点检提交(inspection:create)只授权了 ADMIN/QC/ENGINEER。
--       车间日常点检由生产员工(USER)与生产主管(MANAGER)在移动端 H5 执行，
--       按真实岗位职责补齐授权。
-- 幂等: INSERT ... SELECT ... WHERE NOT EXISTS，可安全重复执行
-- 依赖: V25（sys_permission 中已有 inspection:create）
-- ========================================

USE mes_db;
SET NAMES utf8mb4;

INSERT INTO `sys_role_permission` (`role_id`, `permission_id`)
SELECT r.id, p.id
FROM `sys_role` r
JOIN `sys_permission` p ON p.permission_code = 'inspection:create'
WHERE r.role_code IN ('MANAGER', 'USER')
  AND NOT EXISTS (
    SELECT 1 FROM `sys_role_permission` rp
    WHERE rp.role_id = r.id AND rp.permission_id = p.id
  );

-- 核对：MANAGER / USER 应具备 inspection:list + inspection:create
SELECT r.role_code, p.permission_code
FROM `sys_role_permission` rp
JOIN `sys_role` r ON r.id = rp.role_id
JOIN `sys_permission` p ON p.id = rp.permission_id
WHERE p.permission_code LIKE 'inspection:%'
ORDER BY r.role_code, p.permission_code;
