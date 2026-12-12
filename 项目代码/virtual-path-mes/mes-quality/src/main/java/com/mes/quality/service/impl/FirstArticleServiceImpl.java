package com.mes.quality.service.impl;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.mes.common.exception.BizException;
import com.mes.common.result.PageResult;
import com.mes.common.security.UserContext;
import com.mes.quality.dto.FirstArticleCreateDTO;
import com.mes.quality.entity.FirstArticle;
import com.mes.quality.mapper.FirstArticleMapper;
import com.mes.quality.service.FirstArticleService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.util.StringUtils;

import java.time.LocalDateTime;

/**
 * 首件检验服务实现类
 * @author MES
 * @description 首件检验记录查询与录入业务逻辑实现
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class FirstArticleServiceImpl implements FirstArticleService {

    private final FirstArticleMapper firstArticleMapper;

    @Override
    public PageResult<FirstArticle> queryPage(int current, int size, Long workOrderId, String result) {
        LambdaQueryWrapper<FirstArticle> wrapper = new LambdaQueryWrapper<FirstArticle>()
                .eq(workOrderId != null, FirstArticle::getWorkOrderId, workOrderId)
                .eq(StringUtils.hasText(result), FirstArticle::getResult, result)
                .orderByDesc(FirstArticle::getInspectTime)
                .orderByDesc(FirstArticle::getId);
        Page<FirstArticle> page = firstArticleMapper.selectPage(new Page<>(current, size), wrapper);
        return PageResult.of(page);
    }

    @Override
    public FirstArticle latest(Long workOrderId) {
        FirstArticle record = firstArticleMapper.selectOne(new LambdaQueryWrapper<FirstArticle>()
                .eq(workOrderId != null, FirstArticle::getWorkOrderId, workOrderId)
                .orderByDesc(FirstArticle::getInspectTime)
                .orderByDesc(FirstArticle::getId)
                .last("LIMIT 1"));
        if (record == null) {
            throw new BizException(workOrderId != null
                    ? "未找到该工单的首件检验记录: " + workOrderId
                    : "暂无首件检验记录");
        }
        return record;
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public Long create(FirstArticleCreateDTO dto) {
        FirstArticle record = new FirstArticle();
        record.setWorkOrderId(dto.getWorkOrderId());
        record.setWorkOrderNo(dto.getWorkOrderNo());
        record.setSn(dto.getSn());
        record.setInspector(StringUtils.hasText(dto.getInspector()) ? dto.getInspector() : currentUsername());
        record.setInspectTime(LocalDateTime.now());
        record.setResult(dto.getResult());
        record.setItemsJson(dto.getItemsJson());
        record.setRemark(dto.getRemark());
        record.setDeleted(0);
        firstArticleMapper.insert(record);

        log.info("首件检验记录创建成功, id={}, workOrderId={}, sn={}, result={}",
                record.getId(), record.getWorkOrderId(), record.getSn(), record.getResult());
        return record.getId();
    }

    private String currentUsername() {
        String username = UserContext.getUsername();
        return StringUtils.hasText(username) ? username : "system";
    }
}
