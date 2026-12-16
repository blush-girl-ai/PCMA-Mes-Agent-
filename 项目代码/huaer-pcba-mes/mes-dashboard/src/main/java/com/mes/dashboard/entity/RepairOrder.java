package com.mes.dashboard.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.mes.common.entity.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/**
 * 维修工单实体类
 * @author MES
 * @description 设备维修工单，支持 AI 草稿人工确认后落库与状态流转
 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("eq_repair_order")
public class RepairOrder extends BaseEntity {

    /** 维修单号: RP-yyMMdd-序号 */
    private String repairNo;

    /** 设备编码 */
    private String deviceCode;

    /** 设备名称 */
    private String deviceName;

    /** 关联告警ID（可空） */
    private Long alarmId;

    /** 故障描述 */
    private String faultDesc;

    /** 维修建议 */
    private String suggestion;

    /** 来源: AI_DRAFT-AI草稿/MANUAL-人工创建 */
    private String source;

    /** 状态: DRAFT/CONFIRMED/IN_PROGRESS/COMPLETED/CANCELLED */
    private String status;

    /** 创建人 */
    private String createdBy;

    /** 确认人 */
    private String confirmedBy;
}
