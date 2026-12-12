package com.mes.quality.controller;

import com.mes.common.result.PageResult;
import com.mes.common.result.Result;
import com.mes.common.security.RequirePermission;
import com.mes.quality.dto.FirstArticleCreateDTO;
import com.mes.quality.entity.FirstArticle;
import com.mes.quality.service.FirstArticleService;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.*;

/**
 * 首件检验控制器
 * @author MES
 * @description 首件检验记录REST API接口
 */
@RestController
@RequestMapping("/quality/first-article")
@RequiredArgsConstructor
@Tag(name = "首件检验", description = "首件检验记录查询与录入接口")
@RequirePermission("first_article:list")
public class FirstArticleController {

    private final FirstArticleService firstArticleService;

    /**
     * 分页查询首件检验记录
     * @param current 当前页
     * @param size 每页大小
     * @param workOrderId 工单ID
     * @param result 检验结果 PASS/FAIL/CONCESSION
     * @return 分页结果
     */
    @GetMapping
    @Operation(summary = "分页查询首件检验记录")
    public Result<PageResult<FirstArticle>> queryPage(
            @RequestParam(defaultValue = "1") int current,
            @RequestParam(defaultValue = "10") int size,
            @RequestParam(required = false) Long workOrderId,
            @RequestParam(required = false) String result) {
        // 防止 size 过大拖垮数据库
        size = Math.min(Math.max(size, 1), 100);
        return Result.ok(firstArticleService.queryPage(current, size, workOrderId, result));
    }

    /**
     * 查询最近一条首件检验记录
     * @param workOrderId 工单ID（可空，为空时返回全局最新一条）
     * @return 首件检验记录
     */
    @GetMapping("/latest")
    @Operation(summary = "查询最近首件检验记录")
    public Result<FirstArticle> latest(@RequestParam(required = false) Long workOrderId) {
        return Result.ok(firstArticleService.latest(workOrderId));
    }

    /**
     * 录入首件检验记录
     * @param dto 首件检验记录DTO
     * @return 记录ID
     */
    @PostMapping
    @Operation(summary = "录入首件检验记录")
    @RequirePermission("first_article:create")
    public Result<Long> create(@Valid @RequestBody FirstArticleCreateDTO dto) {
        return Result.ok(firstArticleService.create(dto));
    }
}
