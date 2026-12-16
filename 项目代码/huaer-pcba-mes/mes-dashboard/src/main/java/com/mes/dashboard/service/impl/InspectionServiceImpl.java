package com.mes.dashboard.service.impl;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.mes.common.exception.BizException;
import com.mes.common.result.PageResult;
import com.mes.common.security.UserContext;
import com.mes.dashboard.dto.InspectionCreateDTO;
import com.mes.dashboard.entity.DeviceStatus;
import com.mes.dashboard.entity.Inspection;
import com.mes.dashboard.mapper.DeviceStatusMapper;
import com.mes.dashboard.mapper.InspectionMapper;
import com.mes.dashboard.service.InspectionService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.util.StringUtils;

import java.time.LocalDate;
import java.util.List;

/**
 * 设备点检服务实现类
 * @author MES
 * @description 设备点检记录查询与提交业务逻辑实现
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class InspectionServiceImpl implements InspectionService {

    /** 缺省点检计划号 */
    private static final String DEFAULT_PLAN_CODE = "INSP-PLAN-01";

    private final InspectionMapper inspectionMapper;
    private final DeviceStatusMapper deviceStatusMapper;

    @Override
    public PageResult<Inspection> queryPage(int current, int size, String deviceCode,
                                            String startDate, String endDate, String resultStatus) {
        LambdaQueryWrapper<Inspection> wrapper = new LambdaQueryWrapper<Inspection>()
                .eq(StringUtils.hasText(deviceCode), Inspection::getDeviceCode, deviceCode)
                .eq(StringUtils.hasText(resultStatus), Inspection::getResultStatus, resultStatus)
                .ge(StringUtils.hasText(startDate), Inspection::getInspectionDate,
                        StringUtils.hasText(startDate) ? LocalDate.parse(startDate) : null)
                .le(StringUtils.hasText(endDate), Inspection::getInspectionDate,
                        StringUtils.hasText(endDate) ? LocalDate.parse(endDate) : null)
                .orderByDesc(Inspection::getInspectionDate)
                .orderByDesc(Inspection::getId);
        Page<Inspection> page = inspectionMapper.selectPage(new Page<>(current, size), wrapper);
        return PageResult.of(page);
    }

    @Override
    public List<Inspection> todayList() {
        return inspectionMapper.selectList(new LambdaQueryWrapper<Inspection>()
                .eq(Inspection::getInspectionDate, LocalDate.now())
                .orderByDesc(Inspection::getId));
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public Long create(InspectionCreateDTO dto) {
        LocalDate inspectionDate = dto.getInspectionDate() != null ? dto.getInspectionDate() : LocalDate.now();

        // 幂等控制：同设备 + 同日期 + 同班次只允许一条点检记录
        Long exists = inspectionMapper.selectCount(new LambdaQueryWrapper<Inspection>()
                .eq(Inspection::getDeviceCode, dto.getDeviceCode())
                .eq(Inspection::getInspectionDate, inspectionDate)
                .eq(Inspection::getShift, dto.getShift()));
        if (exists != null && exists > 0) {
            throw new BizException("该设备当日该班次已存在点检记录，请勿重复提交");
        }

        DeviceStatus device = deviceStatusMapper.selectOne(new LambdaQueryWrapper<DeviceStatus>()
                .eq(DeviceStatus::getDeviceCode, dto.getDeviceCode())
                .last("LIMIT 1"));
        if (device == null) {
            throw new BizException("设备不存在: " + dto.getDeviceCode());
        }

        String resultStatus = StringUtils.hasText(dto.getResultStatus()) ? dto.getResultStatus() : "NORMAL";
        if ("ABNORMAL".equals(resultStatus) && !StringUtils.hasText(dto.getAbnormalDesc())) {
            throw new BizException("点检结果为异常时必须填写异常描述");
        }

        Inspection inspection = new Inspection();
        inspection.setPlanCode(StringUtils.hasText(dto.getPlanCode()) ? dto.getPlanCode() : DEFAULT_PLAN_CODE);
        inspection.setDeviceCode(device.getDeviceCode());
        inspection.setDeviceName(device.getDeviceName());
        inspection.setInspectionDate(inspectionDate);
        inspection.setShift(dto.getShift());
        inspection.setInspector(StringUtils.hasText(dto.getInspector()) ? dto.getInspector() : currentUsername());
        inspection.setResultStatus(resultStatus);
        inspection.setItemsJson(dto.getItemsJson());
        inspection.setAbnormalDesc(dto.getAbnormalDesc());
        inspection.setDeleted(0);
        inspectionMapper.insert(inspection);

        log.info("点检记录创建成功, id={}, deviceCode={}, date={}, shift={}, result={}",
                inspection.getId(), inspection.getDeviceCode(), inspectionDate, dto.getShift(), resultStatus);
        return inspection.getId();
    }

    private String currentUsername() {
        String username = UserContext.getUsername();
        return StringUtils.hasText(username) ? username : "system";
    }
}
