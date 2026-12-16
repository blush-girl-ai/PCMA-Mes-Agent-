package com.mes.quality.dto;

import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import lombok.Data;

/**
 * 录入首件检验记录DTO
 * @author MES
 * @description 录入首件检验记录请求参数
 */
@Data
@Schema(description = "录入首件检验记录请求体")
public class FirstArticleCreateDTO {

    @Schema(description = "工单ID")
    @NotNull(message = "工单ID不能为空")
    private Long workOrderId;

    @Schema(description = "工单号")
    @Size(max = 50, message = "工单号过长")
    private String workOrderNo;

    @Schema(description = "首件产品序列号")
    @NotBlank(message = "序列号不能为空")
    @Size(max = 100, message = "序列号过长")
    private String sn;

    @Schema(description = "检验员，缺省为当前登录用户")
    @Size(max = 50, message = "检验员过长")
    private String inspector;

    @Schema(description = "检验结果: PASS/FAIL/CONCESSION")
    @NotBlank(message = "检验结果不能为空")
    @Pattern(regexp = "^(PASS|FAIL|CONCESSION)$", message = "检验结果只能是 PASS/FAIL/CONCESSION")
    private String result;

    @Schema(description = "检验项JSON: 锡膏厚度/贴装偏移/焊点外观/ICT测试/FCT功能")
    private String itemsJson;

    @Schema(description = "备注")
    @Size(max = 500, message = "备注过长")
    private String remark;
}
