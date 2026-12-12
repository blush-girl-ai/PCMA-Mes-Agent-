package com.mes.dashboard.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.mes.dashboard.entity.RepairOrder;
import org.apache.ibatis.annotations.Mapper;

/**
 * 维修工单Mapper接口
 * @author MES
 * @description 维修工单数据库操作
 */
@Mapper
public interface RepairOrderMapper extends BaseMapper<RepairOrder> {
}
