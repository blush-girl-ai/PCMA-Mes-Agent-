package com.mes.dashboard.controller;

import com.mes.common.result.PageResult;
import com.mes.common.result.Result;
import com.mes.common.security.RequirePermission;
import com.mes.dashboard.dto.RepairOrderCreateDTO;
import com.mes.dashboard.entity.RepairOrder;
import com.mes.dashboard.service.RepairOrderService;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.*;

/**
 * 维修工单控制器
 * @author MES
 * @description 维修工单REST API接口（含 AI 草稿确认后落库与状态流转）
 */
@RestController
@RequestMapping("/dashboard/repair-orders")
@RequiredArgsConstructor
@Tag(name = "维修工单", description = "维修工单查询、创建与状态流转接口")
@RequirePermission("repair:list")
public class RepairOrderController {

    private final RepairOrderService repairOrderService;

    /**
     * 分页查询维修工单
     * @param current 当前页
     * @param size 每页大小
     * @param status 状态
     * @param deviceCode 设备编码
     * @param source 来源 AI_DRAFT/MANUAL
     * @return 分页结果
     */
    @GetMapping
    @Operation(summary = "分页查询维修工单")
    public Result<PageResult<RepairOrder>> queryPage(
            @RequestParam(defaultValue = "1") int current,
            @RequestParam(defaultValue = "10") int size,
            @RequestParam(required = false) String status,
            @RequestParam(required = false) String deviceCode,
            @RequestParam(required = false) String source) {
        // 防止 size 过大拖垮数据库
        size = Math.min(Math.max(size, 1), 100);
        return Result.ok(repairOrderService.queryPage(current, size, status, deviceCode, source));
    }

    /**
     * 创建维修工单（AI 草稿经人工确认后调用，body 携带 source=AI_DRAFT 与草稿内容）
     * @param dto 维修工单DTO
     * @return 工单ID
     */
    @PostMapping
    @Operation(summary = "创建维修工单")
    @RequirePermission("repair:create")
    public Result<Long> create(@Valid @RequestBody RepairOrderCreateDTO dto) {
        return Result.ok(repairOrderService.create(dto));
    }

    /**
     * 状态流转：DRAFT→CONFIRMED→IN_PROGRESS→COMPLETED，非法流转拒绝
     * @param id 工单ID
     * @param status 目标状态
     * @return 结果
     */
    @PutMapping("/{id}/status")
    @Operation(summary = "维修工单状态流转")
    @RequirePermission("repair:create")
    public Result<Void> updateStatus(@PathVariable Long id, @RequestParam String status) {
        repairOrderService.updateStatus(id, status);
        return Result.ok();
    }
}
