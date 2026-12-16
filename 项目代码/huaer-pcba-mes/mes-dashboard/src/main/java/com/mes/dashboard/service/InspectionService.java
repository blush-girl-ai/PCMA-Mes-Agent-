package com.mes.dashboard.service;

import com.mes.common.result.PageResult;
import com.mes.dashboard.dto.InspectionCreateDTO;
import com.mes.dashboard.entity.Inspection;

import java.util.List;

/**
 * 设备点检服务接口
 * @author MES
 * @description 设备点检记录查询与提交业务
 */
public interface InspectionService {

    /**
     * 分页查询点检记录
     * @param current 当前页
     * @param size 每页大小
     * @param deviceCode 设备编码（可空）
     * @param startDate 起始日期 yyyy-MM-dd（可空）
     * @param endDate 截止日期 yyyy-MM-dd（可空）
     * @param resultStatus 点检结果 NORMAL/ABNORMAL（可空）
     * @return 分页结果
     */
    PageResult<Inspection> queryPage(int current, int size, String deviceCode,
                                     String startDate, String endDate, String resultStatus);

    /**
     * 查询当日点检记录
     * @return 当日点检记录列表
     */
    List<Inspection> todayList();

    /**
     * 提交点检记录（同设备+同日期+同班次重复提交拒绝）
     * @param dto 点检记录DTO
     * @return 记录ID
     */
    Long create(InspectionCreateDTO dto);
}
