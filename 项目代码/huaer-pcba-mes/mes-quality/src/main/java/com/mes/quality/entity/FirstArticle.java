package com.mes.quality.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.mes.common.entity.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

import java.time.LocalDateTime;

/**
 * 首件检验记录实体类
 * @author MES
 * @description 工单开工首件检验记录，含检验项明细
 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("qms_first_article")
public class FirstArticle extends BaseEntity {

    /** 工单ID */
    private Long workOrderId;

    /** 工单号 */
    private String workOrderNo;

    /** 首件产品序列号 */
    private String sn;

    /** 检验员 */
    private String inspector;

    /** 检验时间 */
    private LocalDateTime inspectTime;

    /** 检验结果: PASS/FAIL/CONCESSION */
    private String result;

    /** 检验项JSON: 锡膏厚度/贴装偏移/焊点外观/ICT测试/FCT功能 */
    private String itemsJson;

    /** 备注 */
    private String remark;
}
