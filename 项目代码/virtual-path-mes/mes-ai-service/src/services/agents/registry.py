"""五个业务子智能体的注册表 — 工具绑定 / 标签 / 兜底路由

设计原则（与单 Agent 的差异）：
- 工具**按业务绑定、允许跨子图复用**：同一工具可出现在多个子图（如 create_repair_draft
  既服务生产派单，也服务设备诊断），不做互斥切分。
- 每个子图有自己的执行流程（见 specialist_*.py），因此工具只是流程里的资源，
  不是子图的定义。

唯一工具 22 个（PRD 口径），绑定合计 23 个（create_repair_draft 跨生产/设备复用）。
"""
from __future__ import annotations

from typing import Dict, List

# 允许重复调用的工具（多设备/多工单/多关键词场景需要逐一查询）
REPEATABLE_TOOLS = {
    "get_work_order",
    "get_equipment_status",
    "get_equipment_metrics",
    "query_iot_timeseries",
    "list_active_alarms",
    "get_alarm_context",
    "list_inspection_records",
    "trace_serial_number",
    "get_first_article",
    "search_manual_text",
    "get_manual_parent_chunk",
    "search_manual_page_images",
    "search_drawings",
    "get_drawing_page",
}

AGENT_LABELS: Dict[str, str] = {
    "production": "生产",
    "device": "设备",
    "quality": "质量",
    "knowledge": "知识",
    "drawing": "图纸",
}

# 子图流程类型：react = agent⇄tools 循环；fixed = 固定检索链（不 bind_tools）
FLOW_KIND: Dict[str, str] = {
    "production": "react",
    "device": "react",
    "quality": "react",
    "knowledge": "fixed",
    "drawing": "fixed",
}

# 子图 → 工具绑定（PRD 编号：生产 01-05+21；设备 06-11+21；质量 12-15；
# 知识 16-18+22；图纸 19-20。允许跨子图复用，合计 23）
SPECIALISTS: Dict[str, List[str]] = {
    "production": [
        "get_work_order",              # 01
        "list_line_production",        # 02
        "get_production_progress",     # 03
        "get_report_records",          # 04
        "get_material_readiness",      # 05
        "create_repair_draft",         # 21（跨子图复用）
    ],
    "device": [
        "get_equipment_status",        # 06
        "get_equipment_metrics",       # 07
        "query_iot_timeseries",        # 08
        "list_active_alarms",          # 09
        "get_alarm_context",           # 10
        "list_inspection_records",     # 11
        "create_repair_draft",         # 21（跨子图复用）
    ],
    "quality": [
        "get_quality_summary",         # 12
        "trace_serial_number",         # 13
        "list_defects",                # 14
        "get_first_article",           # 15
    ],
    "knowledge": [
        "search_manual_text",          # 16（编排层直调 KnowledgeBase）
        "get_manual_parent_chunk",     # 17（编排层直调 KnowledgeBase）
        "search_manual_page_images",   # 18
        "get_session_focus",           # 22
    ],
    "drawing": [
        "search_drawings",             # 19
        "get_drawing_page",            # 20
    ],
}

# 各子图 ReAct 循环上限（fixed 链不使用）
MAX_ITERATIONS: Dict[str, int] = {
    "production": 4,
    "device": 3,
    "quality": 4,
    "knowledge": 1,
    "drawing": 1,
}

# 兜底路由 — TaskPlanner 的 8 类意图 → 子图（LLM 路由失败时使用）
INTENT_TO_AGENTS: Dict[str, List[str]] = {
    "health_overview": ["device"],
    "device_monitor": ["device"],
    "alarm_diagnosis": ["device"],
    "work_order": ["production"],
    "knowledge_query": ["knowledge"],
    "analysis": ["quality", "device"],
    "inventory": ["production"],
    "general_chat": [],
}


def tools_for(agent: str) -> List[str]:
    """子图可用工具名列表（未知子图返回空列表）"""
    return list(SPECIALISTS.get(agent, []))


def tool_definition_names(definitions: List[dict]) -> List[str]:
    """从 OpenAI 工具定义里取工具名，供断言/日志使用"""
    return [d.get("function", {}).get("name", "") for d in definitions]


def unique_tool_names() -> List[str]:
    """全部唯一工具名（按注册表顺序去重）"""
    seen: List[str] = []
    for names in SPECIALISTS.values():
        for n in names:
            if n not in seen:
                seen.append(n)
    return seen


def binding_count() -> int:
    """绑定总数（含跨子图复用）"""
    return sum(len(v) for v in SPECIALISTS.values())
