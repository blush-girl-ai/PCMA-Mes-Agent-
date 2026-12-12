package com.mes.dashboard.controller;

import com.mes.common.result.PageResult;
import com.mes.common.result.Result;
import com.mes.common.security.RequirePermission;
import com.mes.dashboard.dto.InspectionCreateDTO;
import com.mes.dashboard.entity.Inspection;
import com.mes.dashboard.service.InspectionService;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.*;

import java.util.List;

/**
 * 设备点检控制器
 * @author MES
 * @description 设备点检记录REST API接口
 */
@RestController
@RequestMapping("/dashboard/inspections")
@RequiredArgsConstructor
@Tag(name = "设备点检", description = "设备点检记录查询与提交接口")
@RequirePermission("inspection:list")
public class InspectionController {

    private final InspectionService inspectionService;

    /**
     * 分页查询点检记录
     * @param current 当前页
     * @param size 每页大小
     * @param deviceCode 设备编码
     * @param startDate 起始日期 yyyy-MM-dd
     * @param endDate 截止日期 yyyy-MM-dd
     * @param resultStatus 点检结果 NORMAL/ABNORMAL
     * @return 分页结果
     */
    @GetMapping
    @Operation(summary = "分页查询点检记录")
    public Result<PageResult<Inspection>> queryPage(
            @RequestParam(defaultValue = "1") int current,
            @RequestParam(defaultValue = "10") int size,
            @RequestParam(required = false) String deviceCode,
            @RequestParam(required = false) String startDate,
            @RequestParam(required = false) String endDate,
            @RequestParam(required = false) String resultStatus) {
        // 防止 size 过大拖垮数据库
        size = Math.min(Math.max(size, 1), 100);
        return Result.ok(inspectionService.queryPage(current, size, deviceCode, startDate, endDate, resultStatus));
    }

    /**
     * 查询当日点检记录
     * @return 当日点检记录列表
     */
    @GetMapping("/today")
    @Operation(summary = "查询当日点检记录")
    public Result<List<Inspection>> today() {
        return Result.ok(inspectionService.todayList());
    }

    /**
     * 提交点检记录（同设备+同日期+同班次重复提交拒绝）
     * @param dto 点检记录DTO
     * @return 记录ID
     */
    @PostMapping
    @Operation(summary = "提交点检记录")
    @RequirePermission("inspection:create")
    public Result<Long> create(@Valid @RequestBody InspectionCreateDTO dto) {
        return Result.ok(inspectionService.create(dto));
    }
}
