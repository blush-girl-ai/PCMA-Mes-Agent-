package com.mes.dashboard.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.mes.common.entity.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

import java.time.LocalDate;

/**
 * 设备点检记录实体类
 * @author MES
 * @description 设备日常点检记录，含点检项清单与异常描述
 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("mes_inspection")
public class Inspection extends BaseEntity {

    /** 点检计划号 */
    private String planCode;

    /** 设备编码 */
    private String deviceCode;

    /** 设备名称 */
    private String deviceName;

    /** 点检日期 */
    private LocalDate inspectionDate;

    /** 班次: 白班/夜班 */
    private String shift;

    /** 点检人 */
    private String inspector;

    /** 点检结果: NORMAL/ABNORMAL */
    private String resultStatus;

    /** 点检项清单JSON: [{item,standard,actual,result}] */
    private String itemsJson;

    /** 异常描述 */
    private String abnormalDesc;
}
