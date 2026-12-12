package com.mes.quality.service;

import com.mes.common.result.PageResult;
import com.mes.quality.dto.FirstArticleCreateDTO;
import com.mes.quality.entity.FirstArticle;

/**
 * 首件检验服务接口
 * @author MES
 * @description 首件检验记录查询与录入业务
 */
public interface FirstArticleService {

    /**
     * 分页查询首件检验记录
     * @param current 当前页
     * @param size 每页大小
     * @param workOrderId 工单ID（可空）
     * @param result 检验结果 PASS/FAIL/CONCESSION（可空）
     * @return 分页结果
     */
    PageResult<FirstArticle> queryPage(int current, int size, Long workOrderId, String result);

    /**
     * 查询最近一条首件检验记录
     * @param workOrderId 工单ID（可空，为空时返回全局最新一条）
     * @return 首件检验记录
     */
    FirstArticle latest(Long workOrderId);

    /**
     * 录入首件检验记录
     * @param dto 首件检验记录DTO
     * @return 记录ID
     */
    Long create(FirstArticleCreateDTO dto);
}
