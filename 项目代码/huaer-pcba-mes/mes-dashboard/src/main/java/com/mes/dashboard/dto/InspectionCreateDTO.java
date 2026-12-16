package com.mes.dashboard.dto;

import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import lombok.Data;

import java.time.LocalDate;

/**
 * 提交设备点检记录DTO
 * @author MES
 * @description 提交设备点检记录请求参数
 */
@Data
@Schema(description = "提交设备点检记录请求体")
public class InspectionCreateDTO {

    @Schema(description = "点检计划号，缺省为 INSP-PLAN-01")
    @Size(max = 50, message = "点检计划号过长")
    private String planCode;

    @Schema(description = "设备编码")
    @NotBlank(message = "设备编码不能为空")
    @Size(max = 50, message = "设备编码过长")
    private String deviceCode;

    @Schema(description = "点检日期，缺省为当天")
    private LocalDate inspectionDate;

    @Schema(description = "班次: 白班/夜班")
    @NotBlank(message = "班次不能为空")
    @Pattern(regexp = "^(白班|夜班)$", message = "班次只能是白班/夜班")
    private String shift;

    @Schema(description = "点检人，缺省为当前登录用户")
    @Size(max = 50, message = "点检人过长")
    private String inspector;

    @Schema(description = "点检结果: NORMAL/ABNORMAL，缺省 NORMAL")
    @Pattern(regexp = "^(NORMAL|ABNORMAL)$", message = "点检结果只能是 NORMAL/ABNORMAL")
    private String resultStatus;

    @Schema(description = "点检项清单JSON: [{item,standard,actual,result}]")
    private String itemsJson;

    @Schema(description = "异常描述，结果为 ABNORMAL 时必填")
    @Size(max = 500, message = "异常描述过长")
    private String abnormalDesc;
}
