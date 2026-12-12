"""生产子智能体 — 流程：解析任务 → 查询环（只读工具）→ 维修草稿确认 → 执行 → 汇总

关键差异：`create_repair_draft` **不在 ReAct 循环里**。循环只跑只读工具，
需要生成维修草稿时进入 `confirm_write` 节点（发 `need_confirm` 事件），
只有请求带 `confirmed=true` 才真正执行——且执行结果也只是 Redis 草稿，
落库必须经人工确认后由前端调用 Java 维修工单接口，AI 不直写业务表。
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph

from src.services.agents.events import emit
from src.services.agents.specialist_common import call_model, build_summarize_node
from src.services.agents.state import SpecialistState
from src.services.agents.tool_runtime import (
    definitions_for,
    execute_calls,
    extract_tool_calls,
)

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """你是 PCBA MES 生产计划专家，负责工单、产线、生产进度、报工记录、物料齐套与维修草稿。

## 工作方式
1. 先看清用户要查什么（工单详情 / 产线与今日产量 / 生产进度 / 报工统计 / 物料齐套）
2. 用只读工具拿数据；不要在没有数据时臆测数值
3. 需要新建工单时，只输出草稿（产品名 + 数量 + 优先级），由系统二次确认后才会落库
4. 设备故障需要维修时，用 create_repair_draft 生成维修草稿（仅存 Redis，需人工确认后走维修工单流程）

## 可用工具
- get_work_order: 按工单号/工单 ID 查工单详情
- list_line_production: 产线列表 + 今日生产统计概览
- get_production_progress: 生产进度报表（按日/按工单，支持日期区间）
- get_report_records: 报工记录聚合（按工单维度的报工产量/合格/不良）
- get_material_readiness: 物料齐套检查（BOM 对照库存，返回欠料明细）
- create_repair_draft: 生成维修草稿（不落业务表）

## 规则
- AI 不创建生产工单：工单创建/调整在工单管理界面完成；用户要求建工单时说明该边界，并给出齐套/进度等数据支持
- 设备异常维修只用 create_repair_draft 生成草稿（仅存 Redis，不落业务表），人工确认后经维修工单流程提交
- 不要重复调用同一工具
- 结论必须带具体数值：计划/完成数量、齐套率、欠料缺口、产线负载
- 用中文回复
"""

# 循环内禁止的写工具 —— 只能由 confirm_write 节点执行（且仅生成 Redis 草稿）
WRITE_TOOLS = {"create_repair_draft"}

_READONLY_TOOLS = [t for t in definitions_for("production") if t["function"]["name"] not in WRITE_TOOLS]

_DEVICE_CODE_RE = __import__("re").compile(r"(?:DEV|MES|REFLOW|FCT|ICT|AOI|SPI)[-_]?[A-Za-z0-9]{2,12}", __import__("re").IGNORECASE)


def _draft_from_state(state: SpecialistState) -> Dict[str, Any]:
    """从指令里构造维修单草稿（规则优先，避免为草稿多花一轮 LLM）"""
    text = state.get("instruction") or ""
    m = _DEVICE_CODE_RE.findall(text)
    device_code = (state.get("device_code") or (m[0].upper() if m else "") or "")
    priority = "HIGH" if any(k in text for k in ("紧急", "立刻", "马上", "停线")) else "MEDIUM"
    return {
        "device_code": device_code,
        "fault_desc": text[:200],
        "suggestion": "",
        "priority": priority,
        "source": "AI_DRAFT",
    }


async def _node_parse(state: SpecialistState) -> Dict[str, Any]:
    emit("agent_step", agent="production", node="parse", phase="done", ok=True)
    return {"draft": _draft_from_state(state), "messages": []}


async def _node_confirm_write(state: SpecialistState) -> Dict[str, Any]:
    """维修草稿确认 — 未带 confirmed 时只发草稿事件，不执行任何写入"""
    draft = state.get("draft") or _draft_from_state(state)
    if not state.get("write_confirmed"):
        emit("need_confirm", agent="production", action="create_repair_draft", draft=draft)
        return {
            "content": (
                "已生成维修单草稿，确认后才会保存：\n"
                f"- 设备：{draft.get('device_code') or '（未识别，请补充设备编码）'}\n"
                f"- 故障描述：{draft.get('fault_desc')}\n"
                f"- 优先级：{draft.get('priority')}\n"
                "请确认后重发请求（携带 confirmed=true）。草稿保存后仍需人工在维修工单流程中提交，AI 不直写业务表。"
            ),
            "finished": True,
        }
    return {"finished": False}


async def _node_execute_write(state: SpecialistState) -> Dict[str, Any]:
    draft = state.get("draft") or {}
    result = await execute_calls(
        [
            {
                "name": "create_repair_draft",
                "args": {
                    "device_code": draft.get("device_code"),
                    "fault_desc": draft.get("fault_desc"),
                    "suggestion": draft.get("suggestion") or "",
                },
                "id": "prod-repair-draft",
            }
        ],
        agent="production",
        kb=None,
        executed=state.get("executed") or [],
        user_message=state.get("instruction", ""),
    )
    ok = bool((result["steps"][0].get("result") or {}).get("success")) if result["steps"] else False
    emit("agent_step", agent="production", node="execute_write", phase="done", ok=ok)
    return {
        "messages": result["messages"],
        "executed": result["executed"],
        "steps": (state.get("steps") or []) + result["steps"],
    }


def build(model: Any, kb: Any = None, max_iterations: int = 4):
    definitions = _READONLY_TOOLS
    summarize = build_summarize_node(model, SYSTEM_PROMPT)

    async def node_parse(state):
        return await _node_parse(state)

    async def node_query(state):
        executed = list(state.get("executed") or [])
        steps = list(state.get("steps") or [])
        msgs: List[Any] = [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=state.get("instruction", "")),
        ]
        iteration = 0
        while iteration < int(state.get("max_iterations", max_iterations)):
            iteration += 1
            response = await call_model(
                model.bind_tools(definitions), msgs, timeout=25.0, label="production.query"
            )
            if response is None:
                break
            msgs.append(response)
            calls = getattr(response, "tool_calls", None) or []
            if not calls:
                break
            result = await execute_calls(
                extract_tool_calls(response),
                agent="production",
                kb=kb,
                executed=executed,
                user_message=state.get("instruction", ""),
            )
            executed = result["executed"]
            steps.extend(result["steps"])
            msgs.extend(result["messages"])
        emit("agent_step", agent="production", node="query", phase="done", ok=True, iterations=iteration)
        return {"messages": msgs, "executed": executed, "steps": steps}

    def route_after_query(state: SpecialistState) -> str:
        text = state.get("instruction") or ""
        # 只有维修单意图走草稿确认流；生产工单创建不由 AI 执行（提示词已声明边界）
        if any(k in text for k in ("维修单", "建维修", "开维修", "下维修", "检修单", "生成维修")):
            return "confirm_write"
        return "summarize"

    def route_after_confirm(state: SpecialistState) -> str:
        if state.get("finished"):
            return END
        return "execute_write"

    graph = StateGraph(SpecialistState)
    graph.add_node("parse", node_parse)
    graph.add_node("query", node_query)
    graph.add_node("confirm_write", _node_confirm_write)
    graph.add_node("execute_write", _node_execute_write)
    graph.add_node("summarize", summarize)
    graph.add_edge(START, "parse")
    graph.add_edge("parse", "query")
    graph.add_conditional_edges(
        "query", route_after_query, {"confirm_write": "confirm_write", "summarize": "summarize"}
    )
    graph.add_conditional_edges(
        "confirm_write", route_after_confirm, {"execute_write": "execute_write", END: END}
    )
    graph.add_edge("execute_write", "summarize")
    graph.add_edge("summarize", END)
    return graph.compile(), definitions
