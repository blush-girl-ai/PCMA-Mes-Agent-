package com.mes.dashboard.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.mes.dashboard.entity.Inspection;
import org.apache.ibatis.annotations.Mapper;

/**
 * 设备点检记录Mapper接口
 * @author MES
 * @description 设备点检记录数据库操作
 */
@Mapper
public interface InspectionMapper extends BaseMapper<Inspection> {
}
