package com.mes.quality.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.mes.quality.entity.FirstArticle;
import org.apache.ibatis.annotations.Mapper;

/**
 * 首件检验记录Mapper接口
 * @author MES
 * @description 首件检验记录数据库操作
 */
@Mapper
public interface FirstArticleMapper extends BaseMapper<FirstArticle> {
}
