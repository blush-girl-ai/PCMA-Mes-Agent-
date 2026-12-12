package com.mes.dashboard.dto;

import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import lombok.Data;

/**
 * 创建维修工单DTO
 * @author MES
 * @description 创建维修工单请求参数（AI 草稿经人工确认后调用，body 携带 source=AI_DRAFT 与草稿内容）
 */
@Data
@Schema(description = "创建维修工单请求体")
public class RepairOrderCreateDTO {

    @Schema(description = "设备编码")
    @NotBlank(message = "设备编码不能为空")
    @Size(max = 50, message = "设备编码过长")
    private String deviceCode;

    @Schema(description = "关联告警ID（可空）")
    private Long alarmId;

    @Schema(description = "故障描述")
    @NotBlank(message = "故障描述不能为空")
    @Size(max = 500, message = "故障描述过长")
    private String faultDesc;

    @Schema(description = "维修建议")
    @Size(max = 500, message = "维修建议过长")
    private String suggestion;

    @Schema(description = "来源: AI_DRAFT-AI草稿/MANUAL-人工创建，缺省 AI_DRAFT")
    @Pattern(regexp = "^(AI_DRAFT|MANUAL)$", message = "来源只能是 AI_DRAFT/MANUAL")
    private String source;
}
