package com.mes.dashboard.service;

import com.mes.common.result.PageResult;
import com.mes.dashboard.dto.RepairOrderCreateDTO;
import com.mes.dashboard.entity.RepairOrder;

/**
 * 维修工单服务接口
 * @author MES
 * @description 维修工单查询、创建（AI 草稿确认后落库）与状态流转业务
 */
public interface RepairOrderService {

    /**
     * 分页查询维修工单
     * @param current 当前页
     * @param size 每页大小
     * @param status 状态（可空）
     * @param deviceCode 设备编码（可空）
     * @param source 来源 AI_DRAFT/MANUAL（可空）
     * @return 分页结果
     */
    PageResult<RepairOrder> queryPage(int current, int size, String status, String deviceCode, String source);

    /**
     * 创建维修工单（AI 草稿确认后调用，source=AI_DRAFT 时初始状态为 DRAFT）
     * @param dto 维修工单DTO
     * @return 工单ID
     */
    Long create(RepairOrderCreateDTO dto);

    /**
     * 状态流转：DRAFT→CONFIRMED→IN_PROGRESS→COMPLETED，非法流转拒绝
     * @param id 工单ID
     * @param status 目标状态
     */
    void updateStatus(Long id, String status);
}
