"""设备子智能体 — LangGraph 固定四步证据门控（简历/PRD 口径）

流程：收集证据 → 写原因 → 核对引用 → 出报告

设计原则（证据门控）：
1. 只对已成立的告警/异常写诊断说明；没有证据就明确说「无法判定，转人工」
2. 收集证据一步内并行完成：确认对象与告警上下文、查告警前 30 分钟运行趋势、
   检索相似维护知识（手册片段保留标题与页码）
3. 每条原因假设必须回指证据编号（[证据N]：触发点 / 实时点 / 历史点 / 知识片段），
   核对引用节点会丢弃无证据支撑的假设
4. 输出契约：closes_alert 恒为 False —— 诊断建议不关闭告警、不下发设备参数；
   含「关闭 / 下发 / 远程复位」类动作的表述会被替换为人工执行提示
5. 规则与接口出确定结论，LLM 只做理解与表达；模型不可用时走规则兜底
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Any, Dict, List, Optional

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph

from src.services.agents.events import emit
from src.services.agents.specialist_common import call_model
from src.services.agents.state import SpecialistState
from src.services.agents.tool_runtime import (
    definitions_for,
    execute_calls,
    extract_tool_calls,
)

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """你是 MES 设备运维诊断专家。你只会收到编号后的证据清单（告警上下文、设备实时状态、
告警前 30 分钟运行趋势、维护手册片段），你的任务是写出可核查的诊断说明。

## 输出要求
1. 每条可能原因必须用 [证据N] 标注它依据的证据编号；一条原因可以引用多条证据
2. 只写证据能支撑的推断；证据不足时明确说「现有证据不足以判定根因，建议人工检查 XX」
3. 结构：现象（引用触发证据）→ 可能原因（按可能性排序，各带证据引用）→ 排查顺序 → 影响边界
4. 不得建议系统自动执行任何动作；处置动作一律写「由维修人员现场确认后执行」

## 禁止
- 编造证据里没有的数值、编码或手册内容
- 建议关闭告警、远程下发参数、跳过安全确认
"""

_DEVICE_RE = re.compile(r"(?:DEV|MES|REFLOW|FCT|ICT|AOI|SPI)[-_]?[A-Za-z0-9]{2,12}", re.IGNORECASE)

# 输出契约的动作白名单校验：诊断说明不得包含自动处置类表述
_FORBIDDEN_ACTION_RE = re.compile(
    r"(自动|已|建议|可以|立即)?(关闭|消除|清除)(该|此)?告警|远程(下发|复位|重启)|自动(下发|调整)(参数|温度|速度)"
)


def _resolve_device_code(state: SpecialistState) -> Optional[str]:
    if state.get("device_code"):
        return state["device_code"]
    text = state.get("instruction") or ""
    match = _DEVICE_RE.findall(text)
    return match[0].upper() if match else None


async def _run_tools(specs: List[tuple], state: SpecialistState) -> Dict[str, Any]:
    """并行执行一批工具调用，产出 ToolMessage / steps / executed（共享墙钟）

    results 以 call_id 为键：同一工具（如 get_equipment_status 总览/单台）
    在证据收集一步内可能带不同参数调用多次。"""
    from src.services.tools import execute_tool

    for name, args, call_id in specs:
        emit("tool_call", agent="device", tool=name, args=args, call_id=call_id, step=0)

    started = time.monotonic()
    raw = await asyncio.gather(
        *[execute_tool(name, args) for name, args, _ in specs], return_exceptions=True
    )
    elapsed_ms = int((time.monotonic() - started) * 1000)

    executed = list(state.get("executed") or [])
    steps = list(state.get("steps") or [])
    messages: List[ToolMessage] = []
    results: Dict[str, Any] = {}
    for (name, args, call_id), res in zip(specs, raw):
        if isinstance(res, BaseException):
            res = {"success": False, "error": f"工具执行异常: {res}"}
        if res.get("success") and name not in executed:
            executed.append(name)
        results[call_id] = res
        messages.append(
            ToolMessage(content=json.dumps(res, ensure_ascii=False, default=str), tool_call_id=call_id)
        )
        steps.append({"tool": name, "args": args, "result": res, "agent": "device",
                      "elapsed_ms": elapsed_ms})
        emit("tool_result", agent="device", tool=name, call_id=call_id, step=0,
             success=bool(res.get("success")), elapsed_ms=elapsed_ms)
    return {"messages": messages, "steps": steps, "executed": executed, "results": results,
            "elapsed_ms": elapsed_ms}


# ---------------------------------------------------------------- 第 1 步：收集证据


async def _node_collect_evidence(state: SpecialistState, kb: Any = None) -> Dict[str, Any]:
    """确认对象与告警 → 并行取实时状态/告警上下文/近 30 分钟趋势 → 检索相似知识。

    证据统一编号（证据1..N），后续步骤只允许引用编号，保证可核查。
    """
    code = _resolve_device_code(state) or ""
    specs: List[tuple] = [("get_equipment_status", {}, "dev-health")]
    if code:
        specs.insert(0, ("get_equipment_status", {"device_code": code}, "dev-twin"))
        specs.append(("list_active_alarms", {"device_code": code}, "dev-alarms"))
        # 告警前 30 分钟 IoT 时序遥测（InfluxDB，不可用时自动降级快照）
        specs.append(("query_iot_timeseries", {"device_code": code, "minutes": 30}, "dev-trend"))

    ran = await _run_tools(specs, state)
    results = ran["results"]

    evidence: List[Dict[str, Any]] = []

    def _add(kind: str, summary: str, detail: Any) -> None:
        evidence.append({
            "id": f"证据{len(evidence) + 1}",
            "kind": kind,  # trigger / realtime / history / knowledge
            "summary": summary[:600],
            "detail": detail,
        })

    # 触发点：已成立的告警（只对已成立告警写说明）
    alarms_res = results.get("dev-alarms") or {}
    alarms = alarms_res.get("alarms") or alarms_res.get("data") or []
    if isinstance(alarms, dict):
        alarms = alarms.get("alarms") or []
    active = [a for a in alarms
              if str(a.get("status", "")).upper() in ("ACTIVE", "ALARM", "ACKNOWLEDGED", "")]
    for a in (active or alarms)[:3]:
        _add("trigger",
             f"告警 {a.get('alarmCode') or a.get('alarm_code') or a.get('code') or ''}："
             f"{a.get('message') or a.get('content') or ''}"
             f"（级别 {a.get('level', '-')}，状态 {a.get('status', '-')}，"
             f"时间 {a.get('occurrenceTime') or a.get('time') or a.get('create_time') or '-'}）",
             a)

    # 实时状态：单台设备孪生视图 + 健康总览中的目标设备
    twin = (results.get("dev-twin") or {}).get("digital_twin") or {}
    if twin:
        _add("realtime",
             f"实时状态：{twin.get('device_name') or code} 状态 {twin.get('status', '-')}/"
             f"温度 {twin.get('temperature', '-')}°C/健康评分 {twin.get('health_score', '-')}/"
             f"心跳 {twin.get('last_heartbeat', '-')}/异常项 {twin.get('health_issues') or []}",
             twin)
    health = results.get("dev-health") or {}
    for d in (health.get("devices") or []):
        if code and d.get("device_code") != code:
            continue
        if d.get("health_level") in ("critical", "warning") or d.get("status") in ("ALARM", "OFFLINE"):
            _add("realtime",
                 f"健康总览异常：{d.get('device_code')} 状态 {d.get('status')}，"
                 f"评分 {d.get('health_score')}，问题 {d.get('issues') or []}",
                 d)
        if code:
            break

    # 历史点：告警前 30 分钟 IoT 时序遥测（或降级快照）
    trend = results.get("dev-trend") or {}
    if trend.get("success"):
        ta = trend.get("trend_analysis") or {}
        source = trend.get("source", "influxdb")
        _add("history",
             f"近 30 分钟运行趋势（{source}）："
             f"{json.dumps(ta, ensure_ascii=False, default=str)[:400]}",
             trend)

    # 知识片段：按告警/异常检索维护手册（保留标题与页码）
    query_text = state.get("instruction") or ""
    if active:
        first = active[0]
        query_text = f"{first.get('message') or first.get('content') or ''} {query_text}".strip()
    if kb is not None and query_text:
        try:
            res = kb.search(query_text, top_k=3) or {}
        except Exception as exc:  # 知识库不可用不阻断诊断
            logger.debug("设备诊断知识检索失败：%s", exc)
            res = {}
        hits = (res.get("results") or []) if isinstance(res, dict) else (res or [])
        for h in hits[:3]:
            _add("knowledge",
                 f"手册《{h.get('title', '')}》({h.get('category', '')}"
                 f"{('，第 ' + str(h.get('page')) + ' 页') if h.get('page') else ''})："
                 f"{str(h.get('content') or '')[:200]}",
                 {"title": h.get("title"), "page": h.get("page"), "category": h.get("category")})

    emit("agent_step", agent="device", node="collect_evidence", phase="done",
         ok=bool(evidence), iterations=len(evidence), elapsed_ms=ran["elapsed_ms"])
    return {
        "device_code": code,
        "candidates": evidence,
        "messages": ran["messages"],
        "steps": ran["steps"] + [{
            "tool": "collect_evidence", "args": {"device_code": code},
            "result": {"evidence_count": len(evidence),
                       "kinds": sorted({e["kind"] for e in evidence})},
            "agent": "device",
        }],
        "executed": ran["executed"],
    }


# ---------------------------------------------------------------- 第 2 步：写原因


def _evidence_digest(evidence: List[Dict[str, Any]]) -> str:
    return "\n".join(f"[{e['id']}|{e['kind']}] {e['summary']}" for e in evidence)


def _rule_causes(evidence: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """模型不可用时的规则兜底：直接从触发/异常证据生成保守结论"""
    causes: List[Dict[str, Any]] = []
    for e in evidence:
        if e["kind"] == "trigger":
            causes.append({
                "text": f"存在已成立告警：{e['summary']}，需按手册排查对应机构/参数",
                "cites": [e["id"]],
            })
        elif e["kind"] == "realtime" and ("critical" in e["summary"] or "ALARM" in e["summary"]
                                          or "OFFLINE" in e["summary"]):
            causes.append({"text": f"设备实时状态异常：{e['summary']}", "cites": [e["id"]]})
    return causes[:3]


async def _node_write_causes(state: SpecialistState, model: Any = None,
                             max_iterations: int = 2) -> Dict[str, Any]:
    evidence: List[Dict[str, Any]] = state.get("candidates") or []
    steps = list(state.get("steps") or [])
    fields = dict(state.get("fields") or {})

    if not evidence:
        fields["causes"] = []
        fields["handoff"] = True
        fields["handoff_reason"] = "未取得任何证据（设备无告警、无实时异常、知识检索无命中）"
        emit("agent_step", agent="device", node="write_causes", phase="done", ok=False, elapsed_ms=0)
        return {"fields": fields, "steps": steps, "messages": []}

    causes: List[Dict[str, Any]] = []
    digest = _evidence_digest(evidence)

    if model is not None:
        msgs = [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=(
                f"用户问题：{state.get('instruction', '')}\n\n"
                f"## 证据清单\n{digest}\n\n"
                "请输出诊断说明。每条可能原因单独一行，行首用「原因1/原因2/…」编号，"
                "并在句末用 [证据N] 标注依据。最后一行输出「排查顺序：…」与「影响边界：…」。"
            )),
        ]
        iteration = 0
        content = ""
        while iteration < max_iterations:
            iteration += 1
            response = await call_model(model, msgs, timeout=25.0, label="device.write_causes")
            if response is None:
                break
            msgs.append(response)
            calls = getattr(response, "tool_calls", None) or []
            if not calls:
                text = response.content if isinstance(response.content, str) else str(response.content)
                content = text.strip()
                break
            # 允许少量补查（告警细节/趋势/手册），补查结果并入下一轮上下文
            result = await execute_calls(
                extract_tool_calls(response), agent="device", kb=None,
                executed=list(state.get("executed") or []),
                user_message=state.get("instruction", ""),
            )
            msgs.extend(result["messages"])
            steps.extend(result["steps"])
        if content:
            fields["llm_report"] = content
            # 从 LLM 报告里解析原因行与引用（核对引用节点的输入）
            for line in content.splitlines():
                m = re.match(r"\s*原因\d*[:：]?\s*(.+)", line)
                if m:
                    cites = re.findall(r"\[(证据\d+)\]", line)
                    causes.append({"text": m.group(1).strip(), "cites": cites})
            for key, pattern in (("triage", r"排查顺序[:：]\s*(.+)"),
                                 ("impact", r"影响边界[:：]\s*(.+)")):
                m = re.search(pattern, content)
                if m:
                    fields[key] = m.group(1).strip()

    if not causes:
        causes = _rule_causes(evidence)
        fields.setdefault("rule_fallback", True)

    fields["causes"] = causes
    emit("agent_step", agent="device", node="write_causes", phase="done",
         ok=bool(causes), iterations=len(causes), elapsed_ms=0)
    return {"fields": fields, "steps": steps, "messages": []}


# ---------------------------------------------------------------- 第 3 步：核对引用


def _node_verify_citations(state: SpecialistState) -> Dict[str, Any]:
    """每条假设必须回指真实存在的证据编号；无引用/引用不存在的原因降级为「待人工核对」。

    同时执行动作白名单校验：出现「关闭告警 / 远程下发 / 自动调参」类表述即替换为人工执行提示。
    """
    fields = dict(state.get("fields") or {})
    evidence: List[Dict[str, Any]] = state.get("candidates") or []
    valid_ids = {e["id"] for e in evidence}

    verified: List[Dict[str, Any]] = []
    unverified: List[Dict[str, Any]] = []
    for c in fields.get("causes") or []:
        cites = [cid for cid in (c.get("cites") or []) if cid in valid_ids]
        text = _FORBIDDEN_ACTION_RE.sub("由维修人员现场确认后人工执行", c.get("text", ""))
        if cites:
            verified.append({**c, "text": text, "cites": cites})
        else:
            unverified.append({**c, "text": text, "cites": []})

    fields["verified_causes"] = verified
    fields["unverified_causes"] = unverified[:2]  # 最多保留 2 条待人工核对
    # 判不了就停转人工：没有任何通过引用校验的原因
    fields["handoff"] = not verified
    if not verified and not fields.get("handoff_reason"):
        fields["handoff_reason"] = "所有原因假设均无法回指已收集的证据，按证据门控转人工判定"

    # LLM 报告正文同样过一遍动作白名单
    if fields.get("llm_report"):
        fields["llm_report"] = _FORBIDDEN_ACTION_RE.sub(
            "由维修人员现场确认后人工执行", fields["llm_report"])

    emit("agent_step", agent="device", node="verify_citations", phase="done",
         ok=bool(verified), iterations=len(verified), elapsed_ms=0)
    return {"fields": fields, "steps": list(state.get("steps") or []) + [{
        "tool": "verify_citations", "args": {},
        "result": {"verified": len(verified), "unverified": len(unverified),
                   "handoff": fields["handoff"]},
        "agent": "device",
    }], "messages": []}


# ---------------------------------------------------------------- 第 4 步：出报告


def _node_build_report(state: SpecialistState) -> Dict[str, Any]:
    """输出契约：closes_alert 恒为 False；含关闭/下发类建议已被替换为人工执行提示"""
    fields = dict(state.get("fields") or {})
    evidence: List[Dict[str, Any]] = state.get("candidates") or []
    verified = fields.get("verified_causes") or []
    unverified = fields.get("unverified_causes") or []
    handoff = bool(fields.get("handoff"))

    parts: List[str] = []
    triggers = [e["summary"] for e in evidence if e["kind"] == "trigger"]
    parts.append("【现象】" + ("；".join(triggers) if triggers
                              else "未发现已成立的告警，以下为健康度/趋势核查结果。"))

    if handoff:
        parts.append(f"【结论】{fields.get('handoff_reason') or '现有证据不足以判定根因'}，"
                     "已按证据门控转人工处理。")
    else:
        if fields.get("llm_report") and verified:
            parts.append("【诊断说明】\n" + fields["llm_report"])
        else:
            cause_lines = [f"- {c['text']}（依据：{'、'.join(c['cites'])}）" for c in verified]
            parts.append("【可能原因】\n" + "\n".join(cause_lines))
        if unverified:
            parts.append("【待人工核对】\n" + "\n".join(f"- {c['text']}" for c in unverified))
        if fields.get("triage"):
            parts.append("【排查顺序】" + fields["triage"])
        if fields.get("impact"):
            parts.append("【影响边界】" + fields["impact"])

    parts.append("【处置边界】本说明不关闭告警、不下发设备参数（closes_alert=false）；"
                 "维修动作需人工确认后通过维修工单流程执行。")

    content = "\n\n".join(parts)
    steps = list(state.get("steps") or []) + [{
        "tool": "build_report", "args": {},
        "result": {"closes_alert": False, "handoff": handoff,
                   "verified_causes": len(verified), "evidence_count": len(evidence)},
        "agent": "device",
    }]
    emit("agent_step", agent="device", node="build_report", phase="done",
         ok=True, elapsed_ms=0)
    return {
        "messages": [],
        "steps": steps,
        "content": content,
        "finished": True,
    }


# ---------------------------------------------------------------- 组图


def build(model: Any, kb: Any = None, max_iterations: int = 3):
    """编译设备子图 — 固定四步：收集证据 → 写原因 → 核对引用 → 出报告"""
    definitions = definitions_for("device")

    async def node_collect_evidence(state):
        return await _node_collect_evidence(state, kb=kb)

    async def node_write_causes(state):
        return await _node_write_causes(state, model=model,
                                        max_iterations=max(1, min(max_iterations, 3)))

    def node_verify_citations(state):
        return _node_verify_citations(state)

    def node_build_report(state):
        return _node_build_report(state)

    graph = StateGraph(SpecialistState)
    graph.add_node("collect_evidence", node_collect_evidence)
    graph.add_node("write_causes", node_write_causes)
    graph.add_node("verify_citations", node_verify_citations)
    graph.add_node("build_report", node_build_report)
    graph.add_edge(START, "collect_evidence")
    graph.add_edge("collect_evidence", "write_causes")
    graph.add_edge("write_causes", "verify_citations")
    graph.add_edge("verify_citations", "build_report")
    graph.add_edge("build_report", END)
    return graph.compile(), definitions
