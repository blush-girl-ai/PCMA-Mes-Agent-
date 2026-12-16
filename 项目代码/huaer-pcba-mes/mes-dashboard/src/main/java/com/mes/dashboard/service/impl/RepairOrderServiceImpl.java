package com.mes.dashboard.service.impl;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.mes.common.exception.BizException;
import com.mes.common.result.PageResult;
import com.mes.common.security.UserContext;
import com.mes.dashboard.dto.RepairOrderCreateDTO;
import com.mes.dashboard.entity.DeviceStatus;
import com.mes.dashboard.entity.RepairOrder;
import com.mes.dashboard.mapper.DeviceStatusMapper;
import com.mes.dashboard.mapper.RepairOrderMapper;
import com.mes.dashboard.service.RepairOrderService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.util.StringUtils;

import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.util.Map;
import java.util.Set;

/**
 * 维修工单服务实现类
 * @author MES
 * @description 维修工单查询、创建与状态流转业务逻辑实现
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class RepairOrderServiceImpl implements RepairOrderService {

    /** 维修单号日期格式 */
    private static final DateTimeFormatter NO_DATE_FORMAT = DateTimeFormatter.ofPattern("yyMMdd");

    /** 合法状态流转表：DRAFT→CONFIRMED→IN_PROGRESS→COMPLETED，非终态可取消 */
    private static final Map<String, Set<String>> TRANSITIONS = Map.of(
            "DRAFT", Set.of("CONFIRMED", "CANCELLED"),
            "CONFIRMED", Set.of("IN_PROGRESS", "CANCELLED"),
            "IN_PROGRESS", Set.of("COMPLETED"),
            "COMPLETED", Set.of(),
            "CANCELLED", Set.of());

    private final RepairOrderMapper repairOrderMapper;
    private final DeviceStatusMapper deviceStatusMapper;

    @Override
    public PageResult<RepairOrder> queryPage(int current, int size, String status, String deviceCode, String source) {
        LambdaQueryWrapper<RepairOrder> wrapper = new LambdaQueryWrapper<RepairOrder>()
                .eq(StringUtils.hasText(status), RepairOrder::getStatus, status)
                .eq(StringUtils.hasText(deviceCode), RepairOrder::getDeviceCode, deviceCode)
                .eq(StringUtils.hasText(source), RepairOrder::getSource, source)
                .orderByDesc(RepairOrder::getId);
        Page<RepairOrder> page = repairOrderMapper.selectPage(new Page<>(current, size), wrapper);
        return PageResult.of(page);
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public Long create(RepairOrderCreateDTO dto) {
        DeviceStatus device = deviceStatusMapper.selectOne(new LambdaQueryWrapper<DeviceStatus>()
                .eq(DeviceStatus::getDeviceCode, dto.getDeviceCode())
                .last("LIMIT 1"));
        if (device == null) {
            throw new BizException("设备不存在: " + dto.getDeviceCode());
        }

        String source = StringUtils.hasText(dto.getSource()) ? dto.getSource() : "AI_DRAFT";

        RepairOrder order = new RepairOrder();
        order.setRepairNo(generateRepairNo());
        order.setDeviceCode(device.getDeviceCode());
        order.setDeviceName(device.getDeviceName());
        order.setAlarmId(dto.getAlarmId());
        order.setFaultDesc(dto.getFaultDesc());
        order.setSuggestion(dto.getSuggestion());
        order.setSource(source);
        // AI 草稿落库后待人工确认（DRAFT），人工创建的工单视为已确认（CONFIRMED）
        order.setStatus("AI_DRAFT".equals(source) ? "DRAFT" : "CONFIRMED");
        order.setCreatedBy(currentUsername());
        order.setConfirmedBy("AI_DRAFT".equals(source) ? null : currentUsername());
        order.setDeleted(0);
        repairOrderMapper.insert(order);

        log.info("维修工单创建成功, id={}, repairNo={}, deviceCode={}, source={}, status={}",
                order.getId(), order.getRepairNo(), order.getDeviceCode(), source, order.getStatus());
        return order.getId();
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public void updateStatus(Long id, String status) {
        if (!StringUtils.hasText(status)) {
            throw new BizException("目标状态不能为空");
        }
        RepairOrder order = repairOrderMapper.selectById(id);
        if (order == null) {
            throw new BizException("维修工单不存在: " + id);
        }
        String target = status.trim().toUpperCase();
        Set<String> allowed = TRANSITIONS.get(order.getStatus());
        if (allowed == null || !allowed.contains(target)) {
            throw new BizException("非法状态流转: " + order.getStatus() + " → " + target);
        }
        order.setStatus(target);
        if ("CONFIRMED".equals(target)) {
            order.setConfirmedBy(currentUsername());
        }
        repairOrderMapper.updateById(order);

        log.info("维修工单状态流转, id={}, repairNo={}, status={}", id, order.getRepairNo(), target);
    }

    /**
     * 生成维修单号：RP-yyMMdd-序号（当日递增，三位序号）
     */
    private String generateRepairNo() {
        String prefix = "RP-" + LocalDate.now().format(NO_DATE_FORMAT) + "-";
        RepairOrder last = repairOrderMapper.selectOne(new LambdaQueryWrapper<RepairOrder>()
                .likeRight(RepairOrder::getRepairNo, prefix)
                .orderByDesc(RepairOrder::getRepairNo)
                .last("LIMIT 1"));
        int seq = 1;
        if (last != null && last.getRepairNo() != null && last.getRepairNo().length() > prefix.length()) {
            try {
                seq = Integer.parseInt(last.getRepairNo().substring(prefix.length())) + 1;
            } catch (NumberFormatException ignored) {
                // 序号段异常时从 1 重新计数，单号仍带日期前缀不会与历史冲突
            }
        }
        return prefix + String.format("%03d", seq);
    }

    private String currentUsername() {
        String username = UserContext.getUsername();
        return StringUtils.hasText(username) ? username : "ai-agent";
    }
}
