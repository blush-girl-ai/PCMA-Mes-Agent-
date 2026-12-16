"""MES 工具定义层 — 将后端 API 封装为 LLM 可调用的 Tool（PRD 22 工具口径）

工具清单与 PRD/简历逐字对齐（22 个）：
  生产: get_work_order / list_line_production / get_production_progress /
        get_report_records / get_material_readiness
  设备: get_equipment_status / get_equipment_metrics / query_iot_timeseries /
        list_active_alarms / get_alarm_context / list_inspection_records
  质量: get_quality_summary / trace_serial_number / list_defects / get_first_article
  知识: search_manual_text / get_manual_parent_chunk / search_manual_page_images /
        get_session_focus
  图纸: search_drawings / get_drawing_page
  维修: create_repair_draft

其中 search_manual_text / get_manual_parent_chunk 不进 TOOL_DISPATCH，
由编排层（tool_runtime / agent_graph）注入 KnowledgeBase 实例直调。
create_work_order 保留在 TOOL_DISPATCH 但不在 TOOL_DEFINITIONS：
它是生产子图 confirm_write 节点专用的门控写操作，不暴露给 LLM 自由调用。
"""

import asyncio
import logging
import os
import re
import uuid
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

import httpx

logger = logging.getLogger(__name__)


# 服务地址支持环境变量覆盖：容器内 localhost 指向自身，必须用 compose 注入服务名
MES_BASE_URL = os.getenv("MES_BASE_URL", "http://localhost:8085")
AUTH_BASE_URL = os.getenv("AUTH_BASE_URL", "http://localhost:8081")
WORKORDER_BASE_URL = os.getenv("WORKORDER_BASE_URL", "http://localhost:8082")
PROCESS_BASE_URL = os.getenv("PROCESS_BASE_URL", "http://localhost:8083")
QUALITY_BASE_URL = os.getenv("QUALITY_BASE_URL", "http://localhost:8084")

# InfluxDB 2.x（设备遥测时序，与 mes-dashboard TelemetryServiceImpl 写入口径一致：
# measurement=device_telemetry，tag device_code，fields temperature/speed/pressure/power/status）
INFLUXDB_URL = os.getenv("INFLUXDB_URL", "http://localhost:8086")
INFLUXDB_TOKEN = os.getenv("INFLUXDB_TOKEN", "")
INFLUXDB_ORG = os.getenv("INFLUXDB_ORG", "mes")
INFLUXDB_BUCKET = os.getenv("INFLUXDB_BUCKET", "mes_metrics")
INFLUX_MEASUREMENT = "device_telemetry"
IOT_FIELDS = ("temperature", "speed", "pressure", "power", "status")

_HTTP_TIMEOUT = float(os.getenv("TOOL_HTTP_TIMEOUT", "8.0"))

# 编排层直调 KnowledgeBase 的工具（不进 TOOL_DISPATCH）
KB_DIRECT_TOOLS = ("search_manual_text", "get_manual_parent_chunk")

# 工具元数据：分类 / 失败时是否建议知识库兜底
TOOL_META: Dict[str, Dict[str, Any]] = {
    "get_work_order": {"category": "生产", "kb_fallback": False},
    "list_line_production": {"category": "生产", "kb_fallback": False},
    "get_production_progress": {"category": "生产", "kb_fallback": False},
    "get_report_records": {"category": "生产", "kb_fallback": False},
    "get_material_readiness": {"category": "生产", "kb_fallback": False},
    "get_equipment_status": {"category": "设备", "kb_fallback": False},
    "get_equipment_metrics": {"category": "设备", "kb_fallback": False},
    "query_iot_timeseries": {"category": "设备", "kb_fallback": True},
    "list_active_alarms": {"category": "设备", "kb_fallback": True},
    "get_alarm_context": {"category": "设备", "kb_fallback": True},
    "list_inspection_records": {"category": "设备", "kb_fallback": False},
    "get_quality_summary": {"category": "质量", "kb_fallback": False},
    "trace_serial_number": {"category": "质量", "kb_fallback": False},
    "list_defects": {"category": "质量", "kb_fallback": False},
    "get_first_article": {"category": "质量", "kb_fallback": False},
    "search_manual_text": {"category": "知识库", "kb_fallback": False},
    "get_manual_parent_chunk": {"category": "知识库", "kb_fallback": False},
    "search_manual_page_images": {"category": "知识库", "kb_fallback": False},
    "search_drawings": {"category": "图纸", "kb_fallback": False},
    "get_drawing_page": {"category": "图纸", "kb_fallback": False},
    "create_repair_draft": {"category": "维修", "kb_fallback": False},
    "get_session_focus": {"category": "会话", "kb_fallback": False},
}


def _safe_request(method: str, url: str, **kwargs) -> Dict[str, Any]:
    """统一 HTTP 调用 — 超时与错误规范化，绝不抛异常到编排层。
    透传当前用户 JWT，保证调用后端接口时通过鉴权。"""
    kwargs.setdefault("timeout", _HTTP_TIMEOUT)
    _attach_auth(kwargs)
    try:
        with httpx.Client(trust_env=False) as client:
            resp = client.request(method, url, **kwargs)
            resp.raise_for_status()
            return {"success": True, "data": resp.json()}
    except Exception as e:
        logger.warning(f"工具请求失败 {method} {url}: {e}")
        return {"success": False, "error": f"后端服务不可用或响应异常: {e}", "data": None}


async def _safe_request_async(method: str, url: str, **kwargs) -> Dict[str, Any]:
    kwargs.setdefault("timeout", _HTTP_TIMEOUT)
    _attach_auth(kwargs)
    try:
        async with httpx.AsyncClient(trust_env=False) as client:
            resp = await client.request(method, url, **kwargs)
            resp.raise_for_status()
            return {"success": True, "data": resp.json()}
    except Exception as e:
        logger.warning(f"工具请求失败 {method} {url}: {e}")
        return {"success": False, "error": f"后端服务不可用或响应异常: {e}", "data": None}


def _attach_auth(kwargs: Dict[str, Any]) -> None:
    """如当前请求上下文中存在用户 JWT，则附加 Authorization 头（contextvar 透传）"""
    try:
        from src.security import get_token
        token = get_token()
        if token:
            headers = dict(kwargs.get("headers") or {})
            headers.setdefault("Authorization", f"Bearer {token}")
            kwargs["headers"] = headers
    except Exception as e:
        logger.debug(f"附加 JWT 头失败（非致命）: {e}")


def _unwrap(resp: Dict[str, Any]) -> Any:
    """Result<T> 包装解出 data（{code,message,data} → data）"""
    data = resp.get("data")
    if isinstance(data, dict) and "data" in data:
        return data.get("data")
    return data


def _parse_date_range(date_range: Any) -> tuple:
    """解析 date_range → (start_date, end_date)，支持 'a~b' / 'a,b' / 'a b' / dict / list"""
    if not date_range:
        return None, None
    if isinstance(date_range, dict):
        return date_range.get("start") or date_range.get("startDate"), \
            date_range.get("end") or date_range.get("endDate")
    if isinstance(date_range, (list, tuple)) and len(date_range) >= 2:
        return str(date_range[0]), str(date_range[1])
    parts = re.split(r"[~,，至\s]+", str(date_range).strip())
    parts = [p for p in parts if p]
    if len(parts) >= 2:
        return parts[0], parts[1]
    if len(parts) == 1:
        return parts[0], parts[0]
    return None, None


# ================================================================ 工具定义（22 个，PRD 逐字口径）

TOOL_DEFINITIONS = [
    # ======== 01-05 生产 ========
    {
        "type": "function",
        "function": {
            "name": "get_work_order",
            "description": "查询工单详情（产品、计划/完成数量、进度、状态流转、计划起止时间）。工单编号 order_no 与工单 ID work_order_id 至少提供一个",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_no": {
                        "type": "string",
                        "description": "工单编号，如 WO20261201001",
                    },
                    "work_order_id": {
                        "type": "integer",
                        "description": "工单 ID（数字主键），与 order_no 二选一",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_line_production",
            "description": "获取产线列表与今日生产统计概览（各产线/工位的计划、完成、合格、不良数量）。指定 line_id 时只返回该产线",
            "parameters": {
                "type": "object",
                "properties": {
                    "line_id": {
                        "type": "string",
                        "description": "产线 ID 或产线编码（可选，缺省返回全部产线）",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_production_progress",
            "description": "查询生产进度报表（产量、合格数、不良数、OEE），默认按日聚合；给 work_order_id 时按工单聚合。date_range 格式如 2026-12-01~2026-12-07",
            "parameters": {
                "type": "object",
                "properties": {
                    "work_order_id": {
                        "type": "integer",
                        "description": "工单 ID（可选，按工单聚合进度）",
                    },
                    "line_id": {
                        "type": "string",
                        "description": "产线 ID（可选，附带该产线基础信息）",
                    },
                    "date_range": {
                        "type": "string",
                        "description": "日期区间，如 2026-12-01~2026-12-07（可选，默认近 7 天）",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_report_records",
            "description": "查询报工记录聚合（按工单维度的报工产量/合格/不良/OEE，源自报工数据重算的生产统计表）。可按 work_order_id、start_date、end_date 过滤",
            "parameters": {
                "type": "object",
                "properties": {
                    "work_order_id": {
                        "type": "integer",
                        "description": "工单 ID（可选）",
                    },
                    "start_date": {
                        "type": "string",
                        "description": "开始日期 YYYY-MM-DD（可选）",
                    },
                    "end_date": {
                        "type": "string",
                        "description": "结束日期 YYYY-MM-DD（可选）",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_material_readiness",
            "description": "物料齐套检查：按工单或产品型号匹配 BOM 并核对库存，返回是否齐套与欠料明细（物料、需求量、库存量、缺口）。work_order_id 或 product_model 至少提供一个",
            "parameters": {
                "type": "object",
                "properties": {
                    "work_order_id": {
                        "type": "integer",
                        "description": "工单 ID（可选，自动取工单的产品与计划数量）",
                    },
                    "product_model": {
                        "type": "string",
                        "description": "产品型号（可选，与 work_order_id 二选一）",
                    },
                    "product_name": {
                        "type": "string",
                        "description": "产品名称（可选，辅助 BOM 匹配）",
                    },
                    "plan_quantity": {
                        "type": "integer",
                        "description": "计划数量（可选，默认 1）",
                    },
                },
            },
        },
    },
    # ======== 06-11 设备 ========
    {
        "type": "function",
        "function": {
            "name": "get_equipment_status",
            "description": "设备状态查询：不传 device_code 返回全厂设备健康总览（健康评分、异常项、汇总统计）；传 device_code 返回该设备实时状态、心跳与数字孪生数据（温度/速度/健康评分/3D 模型引用）",
            "parameters": {
                "type": "object",
                "properties": {
                    "device_code": {
                        "type": "string",
                        "description": "设备编码，如 DEV-001（可选）",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_equipment_metrics",
            "description": "查询设备运行指标（OEE/开动率/性能率/合格率）：传 device_code 按单台设备计算，不传返回全厂生产总览。metric 可指定 oee/availability/performance/quality 只取其一",
            "parameters": {
                "type": "object",
                "properties": {
                    "device_code": {
                        "type": "string",
                        "description": "设备编码，如 DEV-001（可选）",
                    },
                    "metric": {
                        "type": "string",
                        "enum": ["oee", "availability", "performance", "quality"],
                        "description": "指标名（可选，缺省返回全部指标）",
                    },
                    "start_date": {
                        "type": "string",
                        "description": "开始日期 YYYY-MM-DD（可选）",
                    },
                    "end_date": {
                        "type": "string",
                        "description": "结束日期 YYYY-MM-DD（可选）",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_iot_timeseries",
            "description": "查询设备 IoT 时序遥测（InfluxDB 2.x）：最近 N 分钟的温度/速度/压力/功率/状态采样序列，用于趋势分析与故障预测。InfluxDB 不可用时自动降级为实时快照推断（source=snapshot）",
            "parameters": {
                "type": "object",
                "properties": {
                    "device_code": {
                        "type": "string",
                        "description": "设备编码，如 DEV-001",
                    },
                    "minutes": {
                        "type": "integer",
                        "description": "回溯分钟数，默认 30",
                    },
                    "fields": {
                        "type": "string",
                        "description": "字段列表（逗号分隔），如 temperature,speed；缺省返回全部字段",
                    },
                },
                "required": ["device_code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_active_alarms",
            "description": "查询活动告警列表（默认只返回 ACTIVE/ACKNOWLEDGED 状态）。可按 device_code 与 level（critical/error/warning/info）过滤",
            "parameters": {
                "type": "object",
                "properties": {
                    "device_code": {
                        "type": "string",
                        "description": "设备编码（可选，缺省返回全厂活动告警）",
                    },
                    "level": {
                        "type": "string",
                        "description": "告警级别过滤（可选，大小写不敏感）",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_alarm_context",
            "description": "聚合告警诊断上下文：并行获取告警详情、涉事设备实时状态（含心跳）、经工位关联的在产工单，拼装为一份可直接分析的上下文。alarm_id 或 device_code 至少提供一个",
            "parameters": {
                "type": "object",
                "properties": {
                    "alarm_id": {
                        "type": "integer",
                        "description": "告警 ID（可选）",
                    },
                    "device_code": {
                        "type": "string",
                        "description": "设备编码（可选，取该设备最近一条活动告警）",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_inspection_records",
            "description": "查询设备点检记录（最近 N 天，默认 7 天）：点检单号、设备、班次、点检人、结果状态、异常描述。可按 device_code 过滤",
            "parameters": {
                "type": "object",
                "properties": {
                    "device_code": {
                        "type": "string",
                        "description": "设备编码（可选）",
                    },
                    "days": {
                        "type": "integer",
                        "description": "回溯天数，默认 7",
                    },
                },
            },
        },
    },
    # ======== 12-15 质量 ========
    {
        "type": "function",
        "function": {
            "name": "get_quality_summary",
            "description": "质量汇总：FPY 直通率、合格/不合格/返修数量、缺陷类型分布、按检验类型（IPQC/FQC/OQC）统计。可按 work_order_id 或 date_range 过滤",
            "parameters": {
                "type": "object",
                "properties": {
                    "work_order_id": {
                        "type": "integer",
                        "description": "工单 ID（可选）",
                    },
                    "line_id": {
                        "type": "string",
                        "description": "产线 ID（可选，当前后端记录不含产线维度时忽略并说明）",
                    },
                    "date_range": {
                        "type": "string",
                        "description": "日期区间，如 2026-12-01~2026-12-07（可选）",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "trace_serial_number",
            "description": "序列号追溯：forward 按 SN 查工序步骤/物料批次/设备/参数快照；reverse 由 SN 关联工单反查同工单批次记录。direction=forward/reverse/both（默认 both）",
            "parameters": {
                "type": "object",
                "properties": {
                    "serial_number": {
                        "type": "string",
                        "description": "产品序列号 SN",
                    },
                    "direction": {
                        "type": "string",
                        "enum": ["forward", "reverse", "both"],
                        "description": "追溯方向，默认 both",
                    },
                },
                "required": ["serial_number"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_defects",
            "description": "缺陷分布统计：按缺陷类型（锡桥短路/开路/元件偏移/少锡/虚焊等）聚合 Top N，含数量与占比。可按 date_range 过滤",
            "parameters": {
                "type": "object",
                "properties": {
                    "line_id": {
                        "type": "string",
                        "description": "产线 ID（可选，当前后端记录不含产线维度时忽略并说明）",
                    },
                    "date_range": {
                        "type": "string",
                        "description": "日期区间，如 2026-12-01~2026-12-07（可选）",
                    },
                    "top_n": {
                        "type": "integer",
                        "description": "返回前 N 类缺陷，默认 10",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_first_article",
            "description": "查询首件检验记录（最新一条）：工单、SN、检验人、检验时间、判定结果、检验项明细。可按 work_order_id 过滤",
            "parameters": {
                "type": "object",
                "properties": {
                    "work_order_id": {
                        "type": "integer",
                        "description": "工单 ID（可选，缺省返回全局最新首件）",
                    },
                },
            },
        },
    },
    # ======== 16-18 知识 ========
    {
        "type": "function",
        "function": {
            "name": "search_manual_text",
            "description": "全文检索设备手册/工艺规范/质量标准（bge-m3 稠密+稀疏双路召回、BGE-Reranker 精排、父子分块）。返回项含 parent_id 与 page 页码，可用 get_manual_parent_chunk 展开完整上下文",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "搜索关键词，如'回流焊维护'、'炉温偏差处理'、'锡炉温度异常'",
                    },
                    "top_k": {
                        "type": "integer",
                        "description": "返回条数，默认 6",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_manual_parent_chunk",
            "description": "按 parent_id 展开手册父块，返回父块完整内容、页码范围（page_start/page_end）与文档标题。parent_id 来自 search_manual_text 的返回项",
            "parameters": {
                "type": "object",
                "properties": {
                    "parent_id": {
                        "type": "string",
                        "description": "父块 ID，由 search_manual_text 返回",
                    },
                },
                "required": ["parent_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_manual_page_images",
            "description": "页图检索通道（ColPali 兼容接口，当前 CPU 混合检索）：检索手册/质检文档中的页面图片（结构示意图、丝印标注、参数表），返回图片描述与来源页",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "搜索关键词，如'回流焊炉温曲线图'、'焊点剖面示意'",
                    },
                    "top_k": {
                        "type": "integer",
                        "description": "返回图片数量，默认 5",
                    },
                },
                "required": ["query"],
            },
        },
    },
    # ======== 19-20 图纸 ========
    {
        "type": "function",
        "function": {
            "name": "search_drawings",
            "description": "检索图纸库，按图号、名称或产品型号匹配，返回图纸版本列表",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "图号、图纸名称或产品型号，如'DW-SMT-001'、'PCB贴装图'、'FR4双面板'",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_drawing_page",
            "description": "只读查询指定版本的图纸内容：按 drawing_id 或 drawing_no(+rev 版本号) 定位图纸，可指定 page 页码返回该页文本；同时返回结构化字段（图号/版本/材质/公差/关键尺寸）",
            "parameters": {
                "type": "object",
                "properties": {
                    "drawing_id": {
                        "type": "string",
                        "description": "图纸记录 ID，由 search_drawings 返回（与 drawing_no 二选一）",
                    },
                    "drawing_no": {
                        "type": "string",
                        "description": "图号，如 DW-SMT-001（与 drawing_id 二选一）",
                    },
                    "page": {
                        "type": "integer",
                        "description": "页码（可选，从 1 开始；缺省返回第一页与总页数）",
                    },
                    "rev": {
                        "type": "string",
                        "description": "版本号，如 A / B / V1.2（可选，缺省取最新版本）",
                    },
                },
            },
        },
    },
    # ======== 21 维修草稿 ========
    {
        "type": "function",
        "function": {
            "name": "create_repair_draft",
            "description": "生成维修草稿（仅存 Redis，TTL 24 小时，绝不直写业务表）：记录设备编码、故障描述、处置建议与关联告警。返回 draft_id 与草稿预览；需人工确认后通过维修工单流程提交（POST /api/dashboard/repair-orders）",
            "parameters": {
                "type": "object",
                "properties": {
                    "device_code": {
                        "type": "string",
                        "description": "设备编码，如 DEV-001",
                    },
                    "fault_desc": {
                        "type": "string",
                        "description": "故障描述（现象、告警内容、证据摘要）",
                    },
                    "suggestion": {
                        "type": "string",
                        "description": "处置建议（可选，来自诊断说明或手册）",
                    },
                    "alarm_id": {
                        "type": "integer",
                        "description": "关联告警 ID（可选）",
                    },
                },
                "required": ["device_code", "fault_desc"],
            },
        },
    },
    # ======== 22 会话焦点 ========
    {
        "type": "function",
        "function": {
            "name": "get_session_focus",
            "description": "读取当前会话焦点（TaskPlanner 保存的最近一轮设备/工单/产品实体，Redis agent:focus:{session_id}），用于多轮对话的上下文继承与指代消解",
            "parameters": {
                "type": "object",
                "properties": {
                    "session_id": {
                        "type": "string",
                        "description": "会话 ID（可选，缺省读取不到焦点时返回空）",
                    },
                },
            },
        },
    },
]


# ================================================================ 内部数据获取助手

async def _get_all_devices(headers: Optional[Dict] = None) -> list:
    result = await _safe_request_async("GET", f"{MES_BASE_URL}/dashboard/devices", headers=headers or {})
    if not result["success"]:
        return []
    data = result["data"].get("data")
    return data if isinstance(data, list) else []


def _compute_health_score(device: dict) -> dict:
    """根据设备数据计算数字孪生健康评分"""
    status = device.get("deviceStatus", device.get("status", "UNKNOWN"))
    temp = float(device.get("temperature", device.get("deviceTemperature", 0)) or 0)
    rpm = float(device.get("rpm", device.get("speed", device.get("deviceSpeed", 0))) or 0)
    alarms = int(device.get("alarmCount", device.get("alarm_count", 0)) or 0)

    score = 100
    issues = []

    if status == "OFFLINE": score -= 50; issues.append("设备离线")
    elif status == "ALARM": score -= 35; issues.append("设备告警")
    elif status == "MAINTENANCE": score -= 25; issues.append("维护中")

    if temp > 70: score -= 30; issues.append(f"温度过高({temp}°C)")
    elif temp > 55: score -= 15; issues.append(f"温度偏高({temp}°C)")
    elif temp > 45: score -= 5

    if rpm <= 0 and status not in ("STOPPED", "IDLE"): score -= 10; issues.append("转速异常")

    score -= alarms * 5
    score = max(0, min(100, score))

    level = "healthy" if score >= 85 else ("warning" if score >= 60 else "critical")
    return {"score": score, "level": level, "issues": issues}


async def _fetch_work_order_by_id(work_order_id: Any, headers: Optional[Dict] = None) -> Optional[dict]:
    resp = await _safe_request_async("GET", f"{WORKORDER_BASE_URL}/workorder/{work_order_id}",
                                     headers=headers or {})
    if not resp["success"]:
        return None
    wo = _unwrap(resp)
    return wo if isinstance(wo, dict) else None


async def _fetch_work_order_by_no(order_no: str, headers: Optional[Dict] = None) -> Optional[dict]:
    resp = await _safe_request_async("GET", f"{WORKORDER_BASE_URL}/workorder/page",
                                     params={"keyword": order_no, "current": 1, "size": 20},
                                     headers=headers or {})
    if not resp["success"]:
        return None
    page = _unwrap(resp) or {}
    records = page.get("records", []) if isinstance(page, dict) else []
    for wo in records or []:
        if wo.get("orderNo") == order_no:
            return wo
    return None


def _wo_view(wo: dict) -> dict:
    """工单视图（附进度百分比）"""
    plan = wo.get("planQuantity") or 0
    done = wo.get("completedQuantity") or 0
    return {**wo, "progress_pct": round(done / plan * 100) if plan else 0}


async def _fetch_quality_records(size: int = 200, check_type: Optional[str] = None,
                                 result_filter: Optional[str] = None,
                                 headers: Optional[Dict] = None) -> List[dict]:
    params: Dict[str, Any] = {"current": 1, "size": size}
    if check_type:
        params["checkType"] = check_type
    if result_filter:
        params["result"] = result_filter
    resp = await _safe_request_async("GET", f"{QUALITY_BASE_URL}/quality/record/page",
                                     params=params, headers=headers or {})
    if not resp["success"]:
        return []
    page = _unwrap(resp) or {}
    records = page.get("records", []) if isinstance(page, dict) else []
    return records if isinstance(records, list) else []


def _in_date_range(time_str: Any, start: Optional[str], end: Optional[str]) -> bool:
    """按日期部分粗过滤（记录时间为 ISO 字符串）"""
    if not start and not end:
        return True
    text = str(time_str or "")
    day = text[:10]
    if not day:
        return True  # 无时间信息的记录不因过滤而丢弃
    if start and day < start:
        return False
    if end and day > end:
        return False
    return True


# ================================================================ 01-05 生产工具实现

async def call_get_work_order(order_no: Optional[str] = None,
                              work_order_id: Optional[int] = None,
                              headers: Optional[Dict] = None) -> Dict:
    if work_order_id is None and not order_no:
        return {"success": False, "error": "需提供 order_no 或 work_order_id"}
    if work_order_id is not None:
        wo = await _fetch_work_order_by_id(work_order_id, headers)
        if wo:
            return {"success": True, "work_order": _wo_view(wo)}
        return {"success": False, "error": f"工单 ID {work_order_id} 未找到"}
    wo = await _fetch_work_order_by_no(str(order_no), headers)
    if wo:
        return {"success": True, "work_order": _wo_view(wo)}
    return {"success": False, "error": f"工单 {order_no} 未找到"}


async def call_list_line_production(line_id: Optional[str] = None,
                                    headers: Optional[Dict] = None) -> Dict:
    lines_resp, today_resp = await asyncio.gather(
        _safe_request_async("GET", f"{MES_BASE_URL}/dashboard/production-line/list",
                            headers=headers or {}),
        _safe_request_async("GET", f"{MES_BASE_URL}/dashboard/production/today",
                            headers=headers or {}),
    )
    if not lines_resp["success"]:
        return lines_resp
    lines = _unwrap(lines_resp) or []
    today = (_unwrap(today_resp) or []) if today_resp["success"] else []
    if line_id is not None and isinstance(lines, list):
        key = str(line_id)
        lines = [l for l in lines
                 if str(l.get("id")) == key or str(l.get("lineCode", "")) == key
                 or str(l.get("lineName", "")) == key]
    return {"success": True, "production_lines": lines,
            "line_count": len(lines) if isinstance(lines, list) else 0,
            "today_stats": today}


async def call_get_production_progress(work_order_id: Optional[int] = None,
                                       line_id: Optional[str] = None,
                                       date_range: Optional[str] = None,
                                       headers: Optional[Dict] = None) -> Dict:
    start, end = _parse_date_range(date_range)
    dimension = "workOrder" if work_order_id is not None else "day"
    params: Dict[str, Any] = {"dimension": dimension}
    if start:
        params["startDate"] = start
    if end:
        params["endDate"] = end
    resp = await _safe_request_async("GET", f"{MES_BASE_URL}/dashboard/report/production",
                                     params=params, headers=headers or {})
    if not resp["success"]:
        return resp
    report = _unwrap(resp) or {}
    rows = report.get("dailyData") or []
    if work_order_id is not None:
        rows = [r for r in rows if str(r.get("key")) == str(work_order_id)]
    out: Dict[str, Any] = {
        "success": True, "dimension": dimension, "date_range": date_range,
        "progress": rows,
        "totals": {
            "totalOutput": report.get("totalOutput"),
            "totalQualified": report.get("totalQualified"),
            "totalDefective": report.get("totalDefective"),
            "qualifyRate": report.get("qualifyRate"),
        },
    }
    if line_id is not None:
        line_resp = await _safe_request_async(
            "GET", f"{MES_BASE_URL}/dashboard/production-line/{line_id}", headers=headers or {})
        if line_resp["success"]:
            out["line"] = _unwrap(line_resp)
    if work_order_id is not None:
        wo = await _fetch_work_order_by_id(work_order_id, headers)
        if wo:
            out["work_order"] = _wo_view(wo)
    return out


async def call_get_report_records(work_order_id: Optional[int] = None,
                                  start_date: Optional[str] = None,
                                  end_date: Optional[str] = None,
                                  headers: Optional[Dict] = None) -> Dict:
    # 报工记录无现成 GET 端点（POST /workorder/report 仅写入），
    # 使用 dashboard /report/production?dimension=workOrder —— 该表由报工数据按日重算聚合
    params: Dict[str, Any] = {"dimension": "workOrder"}
    if start_date:
        params["startDate"] = start_date
    if end_date:
        params["endDate"] = end_date
    resp = await _safe_request_async("GET", f"{MES_BASE_URL}/dashboard/report/production",
                                     params=params, headers=headers or {})
    if not resp["success"]:
        return resp
    report = _unwrap(resp) or {}
    rows = report.get("dailyData") or []
    if work_order_id is not None:
        rows = [r for r in rows if str(r.get("key")) == str(work_order_id)]
    return {
        "success": True,
        "source": "dashboard:/dashboard/report/production?dimension=workOrder（报工数据聚合重算）",
        "note": "后端未提供原始报工记录 GET 端点，此处为按工单聚合的报工统计",
        "records": rows,
        "record_count": len(rows),
        "totals": {
            "totalOutput": report.get("totalOutput"),
            "totalQualified": report.get("totalQualified"),
            "totalDefective": report.get("totalDefective"),
            "qualifyRate": report.get("qualifyRate"),
        },
    }


async def call_get_material_readiness(work_order_id: Optional[int] = None,
                                      product_model: Optional[str] = None,
                                      product_name: Optional[str] = None,
                                      plan_quantity: Optional[int] = None,
                                      headers: Optional[Dict] = None) -> Dict:
    if work_order_id is not None:
        wo = await _fetch_work_order_by_id(work_order_id, headers)
        if not wo:
            return {"success": False, "error": f"工单 ID {work_order_id} 未找到"}
        product_name = product_name or wo.get("productName")
        product_model = product_model or wo.get("productModel")
        if plan_quantity is None:
            plan_quantity = wo.get("planQuantity")
    if not product_name and not product_model:
        return {"success": False, "error": "需提供 work_order_id 或 product_model/product_name"}
    params: Dict[str, Any] = {}
    if product_name:
        params["productName"] = product_name
    if product_model:
        params["productModel"] = product_model
    if plan_quantity:
        params["planQuantity"] = plan_quantity
    resp = await _safe_request_async("GET", f"{MES_BASE_URL}/dashboard/inventory/check",
                                     params=params, headers=headers or {})
    if not resp["success"]:
        return resp
    data = _unwrap(resp) or {}
    matched_bom_id = data.get("matchedBomId")
    shortages = data.get("shortages") or []
    out: Dict[str, Any] = {
        "success": True,
        "matched_bom_id": matched_bom_id,
        "shortage_count": len(shortages),
        "shortages": shortages,
        "checked_product": {"productName": product_name, "productModel": product_model,
                            "planQuantity": plan_quantity},
        "work_order_id": work_order_id,
    }
    if matched_bom_id is None:
        out["ready"] = False
        out["note"] = "未找到匹配的 BOM，无法判定齐套"
    else:
        out["ready"] = not shortages
    return out


# ================================================================ 06-11 设备工具实现

def _twin_view(d: dict) -> dict:
    """单台设备的数字孪生视图（含心跳与健康评分）"""
    health = _compute_health_score(d)
    return {
        "device_code": d.get("deviceCode", ""),
        "device_name": d.get("deviceName", ""),
        "device_type": d.get("deviceType", "设备"),
        "status": d.get("deviceStatus", d.get("status", "UNKNOWN")),
        "temperature": d.get("temperature", d.get("deviceTemperature", 0)),
        "speed": d.get("speed", d.get("rpm", d.get("deviceSpeed", 0))),
        "vibration": d.get("vibration", d.get("deviceVibration", 0)),
        "power": d.get("power", d.get("devicePower", 0)),
        "last_heartbeat": d.get("lastHeartbeat") or d.get("updateTime") or "",
        "uptime_hours": d.get("uptime", d.get("runningHours", d.get("runTime", 0))),
        "workstation_id": d.get("workstationId"),
        "production_line_id": d.get("productionLineId"),
        "model_3d_type": d.get("modelType", d.get("deviceModel", "generic")),
        "health_score": health["score"],
        "health_level": health["level"],
        "health_issues": health["issues"],
        "location": d.get("location", d.get("workstation", "")),
    }


async def call_get_equipment_status(device_code: Optional[str] = None,
                                    headers: Optional[Dict] = None) -> Dict:
    """无 device_code = 全厂健康总览；有 device_code = 单台状态 + 心跳 + 数字孪生"""
    devices = await _get_all_devices(headers)
    if not device_code:
        results = []
        stats = {"total": len(devices), "healthy": 0, "warning": 0, "critical": 0, "offline": 0}
        for d in devices:
            health = _compute_health_score(d)
            entry = {
                "device_code": d.get("deviceCode", ""),
                "device_name": d.get("deviceName", ""),
                "status": d.get("deviceStatus", d.get("status", "UNKNOWN")),
                "temperature": d.get("temperature", d.get("deviceTemperature", 0)),
                "health_score": health["score"],
                "health_level": health["level"],
                "issues": health["issues"],
            }
            results.append(entry)
            if entry["status"] == "OFFLINE":
                stats["offline"] += 1
            elif health["level"] == "critical":
                stats["critical"] += 1
            elif health["level"] == "warning":
                stats["warning"] += 1
            else:
                stats["healthy"] += 1
        return {"success": True, "scope": "plant", "devices": results, "summary": stats}

    for d in devices:
        if d.get("deviceCode") == device_code or d.get("deviceName") == device_code:
            twin = _twin_view(d)
            return {"success": True, "scope": "device",
                    "device_code": twin["device_code"], "digital_twin": twin,
                    "device": twin}
    return {"success": False, "error": f"设备 {device_code} 未找到"}


async def call_get_equipment_metrics(device_code: Optional[str] = None,
                                     metric: Optional[str] = None,
                                     start_date: Optional[str] = None,
                                     end_date: Optional[str] = None,
                                     headers: Optional[Dict] = None) -> Dict:
    """OEE/开动率 — dashboard /oee/calculate（单台）与 /overview（全厂）组合"""
    if device_code:
        devices = await _get_all_devices(headers)
        device_id = None
        for d in devices:
            if d.get("deviceCode") == device_code or d.get("deviceName") == device_code:
                device_id = d.get("id")
                break
        if device_id is None:
            return {"success": False, "error": f"设备 {device_code} 未找到"}
        params: Dict[str, Any] = {"deviceId": device_id}
        if start_date:
            params["startDate"] = start_date
        if end_date:
            params["endDate"] = end_date
        resp = await _safe_request_async("GET", f"{MES_BASE_URL}/dashboard/oee/calculate",
                                         params=params, headers=headers or {})
        if not resp["success"]:
            return resp
        data = _unwrap(resp) or {}
        if metric and isinstance(data, dict):
            picked = {k: v for k, v in data.items() if metric.lower() in k.lower()}
            data = picked or data
        return {"success": True, "scope": "device", "device_code": device_code,
                "metric": metric, "metrics": data}

    resp = await _safe_request_async("GET", f"{MES_BASE_URL}/dashboard/overview",
                                     headers=headers or {})
    if not resp["success"]:
        return resp
    data = _unwrap(resp) or {}
    if metric and isinstance(data, dict):
        picked = {k: v for k, v in data.items() if metric.lower() in k.lower()}
        if picked:
            data = picked
    return {"success": True, "scope": "plant", "metric": metric, "metrics": data}


def _influx_query_sync(device_code: str, minutes: int, fields: List[str]) -> Dict[str, List]:
    """同步 InfluxDB Flux 查询 — measurement=device_telemetry，tag device_code
    （与 mes-dashboard TelemetryServiceImpl 写入口径一致），在线程池中执行"""
    from influxdb_client import InfluxDBClient

    safe_code = re.sub(r"[^A-Za-z0-9_\-]", "", device_code)
    field_filter = " or ".join(f'r._field == "{f}"' for f in fields)
    flux = (
        f'from(bucket: "{INFLUXDB_BUCKET}") '
        f"|> range(start: -{int(minutes)}m) "
        f'|> filter(fn: (r) => r._measurement == "{INFLUX_MEASUREMENT}" '
        f'and r.device_code == "{safe_code}") '
        f"|> filter(fn: (r) => {field_filter}) "
        f'|> sort(columns: ["_time"]) '
        f"|> limit(n: 5000)"
    )
    client = InfluxDBClient(url=INFLUXDB_URL, token=INFLUXDB_TOKEN,
                            org=INFLUXDB_ORG, timeout=int(_HTTP_TIMEOUT * 1000))
    try:
        tables = client.query_api().query(flux, org=INFLUXDB_ORG)
    finally:
        try:
            client.close()
        except Exception:
            pass
    series: Dict[str, List] = {f: [] for f in fields}
    for table in tables:
        for rec in table.records:
            field = rec.get_field()
            if field in series:
                t = rec.get_time()
                series[field].append([t.isoformat() if t else None, rec.get_value()])
    return series


async def _device_snapshot_trend(device_code: str, headers: Optional[Dict] = None) -> Dict:
    """原 get_device_trend 快照推断逻辑 — InfluxDB 不可用时的降级路径（保留）"""
    devices = await _get_all_devices(headers)
    for d in devices:
        if d.get("deviceCode") == device_code or d.get("deviceName") == device_code:
            temp = float(d.get("temperature", d.get("deviceTemperature", 0)) or 0)
            speed = float(d.get("speed", d.get("rpm", 0)) or 0)
            return {
                "success": True,
                "device_code": device_code,
                "device_name": d.get("deviceName", ""),
                "current": {
                    "temperature": temp,
                    "speed": speed,
                    "vibration": d.get("vibration", d.get("deviceVibration", 0)),
                },
                "trend_analysis": {
                    "temperature_status": "normal" if temp < 55 else "warning",
                    "speed_status": "normal" if speed > 0 else "stopped",
                    "recommendation": ("正常运行，无需干预" if temp < 55
                                       else "建议降低负载或检查冷却系统"),
                },
            }
    return {"success": False, "error": f"设备 {device_code} 未找到"}


def _trend_analysis_from_series(series: Dict[str, List]) -> Dict[str, Any]:
    """从时序序列计算趋势结论（末点温度/速度 + 首末温差）"""
    analysis: Dict[str, Any] = {}
    temps = [v for _, v in series.get("temperature", []) if isinstance(v, (int, float))]
    speeds = [v for _, v in series.get("speed", []) if isinstance(v, (int, float))]
    if temps:
        last_t = temps[-1]
        analysis["temperature_status"] = "normal" if last_t < 55 else "warning"
        analysis["temperature_last"] = last_t
        analysis["temperature_delta"] = round(temps[-1] - temps[0], 2) if len(temps) > 1 else 0
    if speeds:
        analysis["speed_status"] = "normal" if speeds[-1] > 0 else "stopped"
        analysis["speed_last"] = speeds[-1]
    if analysis:
        rising = analysis.get("temperature_delta", 0) > 5
        analysis["recommendation"] = (
            "窗口内温度上升明显，建议检查炉温/冷却系统" if rising
            else ("正常运行，无需干预" if analysis.get("temperature_status") == "normal"
                  else "建议降低负载或检查冷却系统"))
    return analysis


async def call_query_iot_timeseries(device_code: str, minutes: int = 30,
                                    fields: Optional[Any] = None,
                                    headers: Optional[Dict] = None) -> Dict:
    """IoT 时序遥测 — 直连 InfluxDB 2.x；不可用时降级为快照推断（source=snapshot）"""
    if not device_code:
        return {"success": False, "error": "需提供 device_code"}
    minutes = max(1, min(int(minutes or 30), 24 * 60))
    if isinstance(fields, str):
        field_list = [f.strip() for f in fields.split(",") if f.strip()]
    elif isinstance(fields, (list, tuple)):
        field_list = [str(f) for f in fields if str(f)]
    else:
        field_list = []
    field_list = [f for f in field_list if f in IOT_FIELDS] or list(IOT_FIELDS)

    if INFLUXDB_TOKEN:
        try:
            series = await asyncio.wait_for(
                asyncio.to_thread(_influx_query_sync, device_code, minutes, field_list),
                timeout=_HTTP_TIMEOUT + 5,
            )
            points = sum(len(v) for v in series.values())
            return {
                "success": True,
                "device_code": device_code,
                "source": "influxdb",
                "minutes": minutes,
                "fields": field_list,
                "series": series,
                "points_count": points,
                "trend_analysis": _trend_analysis_from_series(series),
                "note": None if points else f"时间窗口内 bucket {INFLUXDB_BUCKET} 无数据",
            }
        except Exception as exc:
            logger.warning("InfluxDB 查询失败，降级为快照推断: %s", exc)
    else:
        logger.info("未配置 INFLUXDB_TOKEN，query_iot_timeseries 走快照降级")

    snapshot = await _device_snapshot_trend(device_code, headers)
    if not snapshot.get("success"):
        return snapshot
    return {**snapshot, "source": "snapshot", "minutes": minutes, "fields": field_list,
            "note": "InfluxDB 不可用，已降级为实时快照推断（非历史序列）"}


async def call_list_active_alarms(device_code: Optional[str] = None,
                                  level: Optional[str] = None,
                                  headers: Optional[Dict] = None) -> Dict:
    """活动告警 — 默认只返回 ACTIVE/ACKNOWLEDGED（原 get_device_alarms 改）"""
    result = await _safe_request_async("GET", f"{MES_BASE_URL}/alarm", headers=headers or {})
    if not result["success"]:
        return result
    all_alarms = _unwrap(result) or []
    if isinstance(all_alarms, dict):
        all_alarms = all_alarms.get("records", [])
    active_statuses = ("ACTIVE", "ACKNOWLEDGED")
    alarms = [a for a in all_alarms
              if str(a.get("status", "")).upper() in active_statuses]
    if device_code:
        alarms = [a for a in alarms
                  if a.get("deviceCode") == device_code or a.get("deviceName") == device_code]
    if level:
        alarms = [a for a in alarms if str(a.get("level", "")).lower() == str(level).lower()]
    alarms = sorted(alarms, key=lambda a: str(a.get("occurrenceTime") or ""), reverse=True)
    return {"success": True, "device_code": device_code, "alarms_count": len(alarms),
            "alarms": alarms[:20], "status_filter": list(active_statuses)}


async def call_get_alarm_context(alarm_id: Optional[int] = None,
                                 device_code: Optional[str] = None,
                                 headers: Optional[Dict] = None) -> Dict:
    """告警上下文聚合 — asyncio.gather 并行取告警详情 + 设备状态 + 关联工单"""
    if alarm_id is None and not device_code:
        return {"success": False, "error": "需提供 alarm_id 或 device_code"}

    alarms_resp, devices_resp, today_resp = await asyncio.gather(
        _safe_request_async("GET", f"{MES_BASE_URL}/alarm", headers=headers or {}),
        _safe_request_async("GET", f"{MES_BASE_URL}/dashboard/devices", headers=headers or {}),
        _safe_request_async("GET", f"{MES_BASE_URL}/dashboard/production/today",
                            headers=headers or {}),
        return_exceptions=True,
    )

    def _ok(resp):
        return resp if isinstance(resp, dict) and resp.get("success") else \
            {"success": False, "error": str(resp), "data": None}

    alarms_resp, devices_resp, today_resp = _ok(alarms_resp), _ok(devices_resp), _ok(today_resp)

    all_alarms = _unwrap(alarms_resp) or []
    if isinstance(all_alarms, dict):
        all_alarms = all_alarms.get("records", [])
    devices = _unwrap(devices_resp) or []
    today_stats = _unwrap(today_resp) or []

    # 选定目标告警：alarm_id 精确匹配；否则该设备最近一条（活动状态优先）
    alarm = None
    if alarm_id is not None:
        for a in all_alarms:
            if str(a.get("id")) == str(alarm_id):
                alarm = a
                break
    else:
        matched = [a for a in all_alarms
                   if a.get("deviceCode") == device_code or a.get("deviceName") == device_code]
        matched.sort(key=lambda a: str(a.get("occurrenceTime") or ""), reverse=True)
        active_first = [a for a in matched
                        if str(a.get("status", "")).upper() in ("ACTIVE", "ACKNOWLEDGED")]
        alarm = (active_first or matched or [None])[0]
    if alarm is None:
        return {"success": False,
                "error": f"未找到告警（alarm_id={alarm_id}, device_code={device_code}）"}

    target_code = device_code or alarm.get("deviceCode") or ""
    device = next((d for d in devices
                   if d.get("deviceCode") == target_code or d.get("deviceName") == target_code),
                  None)

    # 关联工单：设备所在工位的今日生产统计 → workOrderId → 工单详情
    related: List[dict] = []
    ws_id = (device or {}).get("workstationId")
    wo_ids: List[Any] = []
    if ws_id is not None and isinstance(today_stats, list):
        wo_ids = sorted({s.get("workOrderId") for s in today_stats
                         if s.get("workstationId") == ws_id and s.get("workOrderId")})
    for wo_id in wo_ids[:3]:
        wo = await _fetch_work_order_by_id(wo_id, headers)
        if wo:
            related.append(_wo_view(wo))

    summary_parts = [
        f"告警 {alarm.get('alarmCode', '')}：{alarm.get('message', '')}"
        f"（级别 {alarm.get('level', '-')}，状态 {alarm.get('status', '-')}，"
        f"时间 {alarm.get('occurrenceTime', '-')}）",
    ]
    if device:
        summary_parts.append(
            f"设备 {device.get('deviceCode')} 当前状态 {device.get('status')}，"
            f"温度 {device.get('temperature')}°C，最近心跳 {device.get('lastHeartbeat', '-')}")
    if related:
        summary_parts.append("同工位在产工单：" + "、".join(
            str(w.get("orderNo") or w.get("id")) for w in related))
    else:
        summary_parts.append("该工位当前无在产工单关联")

    return {
        "success": True,
        "alarm": alarm,
        "device": _twin_view(device) if device else None,
        "related_work_orders": related,
        "today_stats": [s for s in today_stats
                        if ws_id is not None and s.get("workstationId") == ws_id][:10],
        "context_summary": "；".join(summary_parts),
    }


async def call_list_inspection_records(device_code: Optional[str] = None, days: int = 7,
                                       headers: Optional[Dict] = None) -> Dict:
    """设备点检记录 — GET /dashboard/inspections（Result<PageResult<Inspection>>）"""
    days = max(1, min(int(days or 7), 365))
    end = date.today()
    start = end - timedelta(days=days)
    params: Dict[str, Any] = {
        "current": 1, "size": 50,
        "startDate": start.isoformat(), "endDate": end.isoformat(),
    }
    if device_code:
        params["deviceCode"] = device_code
    resp = await _safe_request_async("GET", f"{MES_BASE_URL}/dashboard/inspections",
                                     params=params, headers=headers or {})
    if not resp["success"]:
        return resp
    page = _unwrap(resp) or {}
    if isinstance(page, dict):
        records = page.get("records") or []
        total = page.get("total", len(records))
    elif isinstance(page, list):
        records, total = page, len(page)
    else:
        records, total = [], 0
    return {"success": True, "device_code": device_code, "days": days,
            "date_range": [start.isoformat(), end.isoformat()],
            "total": total, "inspections": records}


# ================================================================ 12-15 质量工具实现

async def call_get_quality_summary(work_order_id: Optional[int] = None,
                                   line_id: Optional[str] = None,
                                   date_range: Optional[str] = None,
                                   headers: Optional[Dict] = None) -> Dict:
    """FPY/缺陷/返修汇总 — 由质检记录（/quality/record/page）聚合"""
    records = await _fetch_quality_records(size=200, headers=headers)
    start, end = _parse_date_range(date_range)
    if work_order_id is not None:
        records = [r for r in records if str(r.get("workOrderId")) == str(work_order_id)]
    if start or end:
        records = [r for r in records
                   if _in_date_range(r.get("checkTime") or r.get("createTime"), start, end)]

    total = len(records)
    passed = [r for r in records if str(r.get("checkResult", "")).upper() == "PASSED"]
    failed = [r for r in records
              if str(r.get("checkResult", "")).upper() in ("FAILED", "FAIL", "NG")]
    rework = [r for r in records if str(r.get("checkResult", "")).upper() == "REWORK"]
    by_type: Dict[str, int] = {}
    for r in records:
        key = str(r.get("checkType") or "未分类")
        by_type[key] = by_type.get(key, 0) + 1
    by_defect: Dict[str, int] = {}
    for r in failed + rework:
        key = str(r.get("defectType") or "未标注")
        by_defect[key] = by_defect.get(key, 0) + 1

    fpy = round(len(passed) / total, 4) if total else 0.0
    bad = len(failed) + len(rework)
    note = None
    if line_id is not None:
        note = f"质检记录暂不含产线维度，line_id={line_id} 过滤未生效（按全量聚合）"
    return {
        "success": True,
        "sample_size": total,
        "summary": {
            "total": total,
            "passed": len(passed),
            "failed_count": len(failed),
            "rework_count": len(rework),
            "fpy": fpy,
            "defect_rate": round(bad / total, 4) if total else 0.0,
            "by_check_type": by_type,
            "by_defect_type": by_defect,
            "failed_samples": failed[:5],
            "verdict": "process_insufficient" if total and bad > max(1, total * 0.05) else "process_ok",
        },
        "filter": {"work_order_id": work_order_id, "date_range": date_range},
        "note": note,
    }


async def call_trace_serial_number(serial_number: str, direction: str = "both",
                                   headers: Optional[Dict] = None) -> Dict:
    """SN 追溯 — mes-quality /quality/trace/forward?sn= 与 /trace/reverse?workOrderId="""
    if not serial_number:
        return {"success": False, "error": "需提供 serial_number"}
    direction = (direction or "both").lower()
    if direction not in ("forward", "reverse", "both"):
        direction = "both"

    forward_data = None
    forward_error = None
    if direction in ("forward", "both"):
        resp = await _safe_request_async("GET", f"{QUALITY_BASE_URL}/quality/trace/forward",
                                         params={"sn": serial_number}, headers=headers or {})
        if resp["success"]:
            forward_data = _unwrap(resp)
        else:
            forward_error = resp.get("error")

    work_order_id = (forward_data or {}).get("workOrderId") if isinstance(forward_data, dict) else None
    reverse_data = None
    if direction in ("reverse", "both"):
        if work_order_id is None and forward_data is None:
            # 反查需要工单 ID：若还没做过正向追溯，先做一次拿 workOrderId
            resp = await _safe_request_async(
                "GET", f"{QUALITY_BASE_URL}/quality/trace/forward",
                params={"sn": serial_number}, headers=headers or {})
            if resp["success"]:
                fwd = _unwrap(resp)
                if isinstance(fwd, dict):
                    forward_data = fwd
                    work_order_id = fwd.get("workOrderId")
        if work_order_id is not None:
            resp = await _safe_request_async("GET", f"{QUALITY_BASE_URL}/quality/trace/reverse",
                                             params={"workOrderId": work_order_id},
                                             headers=headers or {})
            if resp["success"]:
                reverse_data = _unwrap(resp)

    if forward_data is None and reverse_data is None:
        return {"success": False,
                "error": forward_error or f"SN {serial_number} 未找到追溯记录"}
    return {
        "success": True,
        "serial_number": serial_number,
        "direction": direction,
        "work_order_id": work_order_id,
        "forward": forward_data,
        "reverse": reverse_data,
        "note": None if (reverse_data is not None or direction == "forward")
        else "反查需要 SN 关联的工单 ID，正向追溯未返回工单",
    }


async def call_list_defects(line_id: Optional[str] = None, date_range: Optional[str] = None,
                            top_n: int = 10, headers: Optional[Dict] = None) -> Dict:
    """缺陷分布 — 复用质检记录端点按 defectType 聚合"""
    records = await _fetch_quality_records(size=200, headers=headers)
    start, end = _parse_date_range(date_range)
    if start or end:
        records = [r for r in records
                   if _in_date_range(r.get("checkTime") or r.get("createTime"), start, end)]
    defective = [r for r in records
                 if str(r.get("checkResult", "")).upper() in ("FAILED", "FAIL", "NG", "REWORK")
                 or r.get("defectType")]
    counts: Dict[str, Dict[str, Any]] = {}
    for r in defective:
        key = str(r.get("defectType") or "未标注")
        entry = counts.setdefault(key, {"defect_type": key, "count": 0, "samples": []})
        entry["count"] += 1
        if len(entry["samples"]) < 2:
            entry["samples"].append({"sn": r.get("sn"), "workOrderNo": r.get("workOrderNo"),
                                     "checkType": r.get("checkType"),
                                     "defectDesc": r.get("defectDesc")})
    total_defective = len(defective)
    ranked = sorted(counts.values(), key=lambda x: -x["count"])
    top_n = max(1, int(top_n or 10))
    for item in ranked[:top_n]:
        item["ratio"] = round(item["count"] / total_defective, 4) if total_defective else 0.0
    note = None
    if line_id is not None:
        note = f"质检记录暂不含产线维度，line_id={line_id} 过滤未生效"
    return {"success": True, "total_defective": total_defective, "top_n": top_n,
            "defect_types": ranked[:top_n], "date_range": date_range, "note": note}


async def call_get_first_article(work_order_id: Optional[int] = None,
                                 headers: Optional[Dict] = None) -> Dict:
    """首件检验 — GET /quality/first-article/latest（Result<FirstArticle>）"""
    params: Dict[str, Any] = {}
    if work_order_id is not None:
        params["workOrderId"] = work_order_id
    resp = await _safe_request_async("GET", f"{QUALITY_BASE_URL}/quality/first-article/latest",
                                     params=params, headers=headers or {})
    if not resp["success"]:
        return resp
    data = _unwrap(resp)
    return {"success": True, "found": bool(data), "work_order_id": work_order_id,
            "first_article": data}


# ================================================================ 18-20 知识 / 图纸工具实现

async def call_search_manual_page_images(query: str, top_k: int = 5,
                                         headers: Optional[Dict] = None) -> Dict:
    """手册页图检索 — 按图注（所在页正文）与文档标题关键词打分（原 search_manual_images）"""
    from src.services.documents import search_images

    return search_images(query, top_k=int(top_k or 5))


async def call_search_drawings(query: str, headers: Optional[Dict] = None) -> Dict:
    """图纸检索 — 委托图纸仓储（模块内导入避免循环依赖）"""
    from src.services.drawings import drawing_store

    return await drawing_store.search(query)


_PAGE_LINES = 30  # 无显式页标记时的默认分页粒度（行/页）


def _paginate_drawing_text(text: str) -> List[str]:
    """图纸文本分页：优先按显式「第 N 页」标记切分，否则按固定行数切"""
    if not text:
        return []
    marker = re.compile(r"^第\s*\d+\s*页\s*$", re.MULTILINE)
    if marker.search(text):
        pages = [p.strip() for p in marker.split(text)]
        return [p for p in pages if p] or [text]
    lines = text.splitlines()
    pages = ["\n".join(lines[i:i + _PAGE_LINES]) for i in range(0, len(lines), _PAGE_LINES)]
    return pages or [text]


async def call_get_drawing_page(drawing_id: Optional[str] = None,
                                drawing_no: Optional[str] = None,
                                page: Optional[int] = None,
                                rev: Optional[str] = None,
                                headers: Optional[Dict] = None) -> Dict:
    """指定版本图纸页只读查询 — 复用 DrawingStore（不改仓储实现）"""
    from src.services.drawings import drawing_store

    if not drawing_id and not drawing_no:
        return {"success": False, "error": "需提供 drawing_id 或 drawing_no"}
    rows = drawing_store.list_all()
    candidates = []
    for r in rows:
        if drawing_id and str(r.get("id")) == str(drawing_id):
            candidates.append(r)
        elif drawing_no and str(r.get("drawing_no")) == str(drawing_no):
            if rev is None or str(r.get("version")) == str(rev):
                candidates.append(r)
    if not candidates:
        return {"success": False,
                "error": f"图纸未找到（drawing_id={drawing_id}, drawing_no={drawing_no}, rev={rev}）"}
    # 未指定版本时取最新（create_time 降序兜底再排一次）
    row = sorted(candidates, key=lambda r: str(r.get("create_time") or ""), reverse=True)[0]
    text = drawing_store._read_text(row.get("storage_path") or "")
    pages = _paginate_drawing_text(text)
    page_count = len(pages)
    if page is not None:
        if page < 1 or page > page_count:
            return {"success": False,
                    "error": f"页码 {page} 超出范围（共 {page_count} 页）",
                    "drawing_no": row.get("drawing_no"), "version": row.get("version")}
        content = pages[page - 1]
    else:
        content = pages[0] if pages else ""
    return {
        "success": True,
        "drawing_id": row.get("id"),
        "drawing_no": row.get("drawing_no"),
        "version": row.get("version"),
        "title": row.get("title"),
        "product_model": row.get("product_model"),
        "part_no": row.get("part_no"),
        "fields": row.get("fields") or {},
        "page": page or 1,
        "page_count": page_count,
        "content": content[:4000],
        "versions_available": sorted({str(r.get("version")) for r in rows
                                      if r.get("drawing_no") == row.get("drawing_no")}),
    }


# ================================================================ 21-22 维修草稿 / 会话焦点

async def call_create_repair_draft(device_code: str, fault_desc: str,
                                   suggestion: Optional[str] = None,
                                   alarm_id: Optional[int] = None,
                                   headers: Optional[Dict] = None) -> Dict:
    """维修草稿 — 只写 Redis（agent:repair_draft:{draft_id}，TTL 24h），绝不直写业务表"""
    if not device_code or not fault_desc:
        return {"success": False, "error": "需提供 device_code 与 fault_desc"}
    draft_id = uuid.uuid4().hex[:16]
    draft = {
        "draft_id": draft_id,
        "device_code": device_code,
        "fault_desc": fault_desc,
        "suggestion": suggestion or "",
        "alarm_id": alarm_id,
        "source": "AI_DRAFT",
        "status": "DRAFT",
        "create_time": datetime.now().isoformat(timespec="seconds"),
    }
    persisted = False
    try:
        from src.services.redis_store import redis_store
        persisted = bool(redis_store.set_json(f"agent:repair_draft:{draft_id}", 24 * 3600, draft))
    except Exception as exc:
        logger.warning("维修草稿写入 Redis 失败（降级返回草稿内容）: %s", exc)
    preview = (f"【维修草稿 {draft_id}】设备 {device_code}｜故障：{fault_desc[:120]}"
               + (f"｜建议：{suggestion[:120]}" if suggestion else "")
               + (f"｜关联告警：{alarm_id}" if alarm_id else ""))
    return {
        "success": True,
        "draft_id": draft_id,
        "persisted": persisted,
        "draft": draft,
        "preview": preview,
        "ttl_hours": 24,
        "next_step": "需人工确认后通过维修工单流程提交（POST /api/dashboard/repair-orders），AI 不直写业务表",
    }


async def call_get_session_focus(session_id: Optional[str] = None,
                                 headers: Optional[Dict] = None) -> Dict:
    """会话焦点 — 读 TaskPlanner 写入的 Redis key agent:focus:{session_id}"""
    if not session_id:
        return {"success": False, "error": "需提供 session_id（由编排层传入当前会话 ID）"}
    focus: Any = None
    try:
        from src.services.redis_store import redis_store
        focus = redis_store.get_json(f"agent:focus:{session_id}")
    except Exception as exc:
        return {"success": False, "error": f"Redis 不可用: {exc}"}
    if not isinstance(focus, dict):
        focus = {}
    return {"success": True, "session_id": session_id, "focus": focus,
            "has_focus": bool(focus and any(v for v in focus.values()))}


# ================================================================ 门控写操作（不在 TOOL_DEFINITIONS）

async def call_create_work_order(productName: Optional[str] = None,
                                 planQuantity: Optional[int] = None,
                                 product_name: Optional[str] = None,
                                 quantity: Optional[int] = None,
                                 priority: str = "MEDIUM",
                                 productModel: Optional[str] = None,
                                 headers: Optional[Dict] = None) -> Dict:
    """创建工单 — 仅由生产子图 confirm_write 节点（人工确认后）调用，不暴露给 LLM"""
    # 兼容 LLM 可能传 snake_case 旧参数名
    name = productName or product_name or "未命名工单"
    qty = planQuantity if planQuantity is not None else (quantity if quantity is not None else 1)
    payload: Dict[str, Any] = {"productName": name, "planQuantity": qty, "priority": priority}
    if productModel:
        payload["productModel"] = productModel
    result = await _safe_request_async("POST", f"{WORKORDER_BASE_URL}/workorder", json=payload,
                                       headers=headers or {})
    if not result["success"]:
        return result
    data = result["data"]
    return {"success": True, "work_order": data.get("data", {}), "message": "工单创建成功"}


# ================================================================ 分发

# search_manual_text / get_manual_parent_chunk 不在此表 —— 编排层直调 KnowledgeBase：
#   tool_runtime.execute_calls / agent_graph._tools_node 注入 kb 实例执行
#   （search_manual_text → kb.search；get_manual_parent_chunk → kb.get_parent_chunk）
TOOL_DISPATCH = {
    "get_work_order": call_get_work_order,
    "list_line_production": call_list_line_production,
    "get_production_progress": call_get_production_progress,
    "get_report_records": call_get_report_records,
    "get_material_readiness": call_get_material_readiness,
    "get_equipment_status": call_get_equipment_status,
    "get_equipment_metrics": call_get_equipment_metrics,
    "query_iot_timeseries": call_query_iot_timeseries,
    "list_active_alarms": call_list_active_alarms,
    "get_alarm_context": call_get_alarm_context,
    "list_inspection_records": call_list_inspection_records,
    "get_quality_summary": call_get_quality_summary,
    "trace_serial_number": call_trace_serial_number,
    "list_defects": call_list_defects,
    "get_first_article": call_get_first_article,
    "search_manual_page_images": call_search_manual_page_images,
    "search_drawings": call_search_drawings,
    "get_drawing_page": call_get_drawing_page,
    "create_repair_draft": call_create_repair_draft,
    "get_session_focus": call_get_session_focus,
    # 门控写操作：不在 TOOL_DEFINITIONS，仅生产子图 confirm_write 节点调用
    "create_work_order": call_create_work_order,
}


async def execute_tool(func_name: str, args: Dict[str, Any], headers: Optional[Dict] = None) -> Dict[str, Any]:
    """统一工具执行器 — 超时保护 + 参数校验 + 错误规范化

    返回结构统一为 {success, data..., error?}，异常绝不会向上抛出。
    """
    if func_name in KB_DIRECT_TOOLS:
        # 知识库工具由编排层（tool_runtime / agent_graph / AgentService）注入
        # KnowledgeBase 实例直调（kb.search / kb.get_parent_chunk），不走 HTTP 分发
        raise ValueError(f"{func_name} 需由编排层通过 KnowledgeBase 执行")

    handler = TOOL_DISPATCH.get(func_name)
    if handler is None:
        return {"success": False, "error": f"未知工具: {func_name}"}

    try:
        if headers:
            args = {**args, "headers": headers}
        result = await asyncio.wait_for(handler(**args), timeout=_HTTP_TIMEOUT + 5)
        if not isinstance(result, dict):
            return {"success": False, "error": f"工具 {func_name} 返回类型异常"}
        result.setdefault("success", True)
        return result
    except asyncio.TimeoutError:
        return {"success": False, "error": f"工具 {func_name} 执行超时"}
    except Exception as e:
        logger.error(f"工具 {func_name} 执行失败: {e}")
        return {"success": False, "error": f"工具 {func_name} 执行失败: {e}"}
