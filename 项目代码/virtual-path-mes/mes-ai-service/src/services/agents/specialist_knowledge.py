"""知识子智能体 — 固定链：query 改写 → 文档/图片并行检索 → 重排 → 父块展开 → 回答

**不 bind_tools、不走 ReAct**：检索管线本身就是流程。
LLM 只出现两次——改写查询与最终作答。
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph

from src.services.agents.events import emit
from src.services.agents.specialist_common import call_model
from src.services.agents.state import SpecialistState

logger = logging.getLogger(__name__)

REWRITE_PROMPT = """把用户问题改写成适合知识库检索的中文查询。

只输出改写后的查询本身，不要解释、不要加引号。
保留专有名词（设备名、术语、标准号），去掉口语词。"""

ANSWER_PROMPT = """你是 MES 知识问答助手。下面是从设备手册 / 质量标准 / 工艺文档中检索到的资料，
以及可能相关的图纸与图片描述。

要求：
1. 只依据给定资料作答，资料没写的不要编造
2. 引用时标出《文档名》与页码
3. 资料不足时直接说明「资料中未提及」，并给出建议查阅方向
4. 用中文，先给结论再给依据"""


def _get_kb(kb: Any):
    if kb is not None:
        return kb
    try:
        from src.services.knowledge_base import KnowledgeBase

        return KnowledgeBase()
    except Exception as exc:
        logger.debug("知识库不可用：%s", exc)
        return None


async def _node_rewrite(state: SpecialistState, model: Any) -> Dict[str, Any]:
    original = state.get("instruction") or ""
    response = await call_model(
        model=model,
        messages=[SystemMessage(content=REWRITE_PROMPT), HumanMessage(content=original)],
        timeout=15.0,
        label="knowledge.rewrite",
    )
    text = ""
    if response is not None and isinstance(getattr(response, "content", ""), str):
        text = response.content.strip().strip('"“”')
    rewritten = text if text and len(text) <= 120 else original
    emit("agent_step", agent="knowledge", node="rewrite", phase="done",
         ok=bool(text), elapsed_ms=0)
    return {"rewritten_query": rewritten}


async def _node_retrieve(state: SpecialistState, kb: Any) -> Dict[str, Any]:
    """文档与图片并行检索（两个工具同一批发出去）"""
    import asyncio
    import json
    import time

    from langchain_core.messages import ToolMessage

    from src.services.tools import execute_tool

    query = state.get("rewritten_query") or state.get("instruction") or ""
    kb = _get_kb(kb)

    emit("tool_call", agent="knowledge", tool="search_manual_text",
         args={"query": query}, call_id="k-docs", step=1)
    emit("tool_call", agent="knowledge", tool="search_manual_page_images",
         args={"query": query}, call_id="k-images", step=2)

    started = time.monotonic()
    docs_task = _search_docs(kb, query)
    images_task = execute_tool("search_manual_page_images", {"query": query, "top_k": 3})
    results = await asyncio.gather(docs_task, images_task, return_exceptions=True)
    elapsed = int((time.monotonic() - started) * 1000)

    docs_result, image_result = results
    if isinstance(docs_result, BaseException):
        docs_result = {"success": False, "error": str(docs_result)}
    if isinstance(image_result, BaseException):
        image_result = {"success": False, "error": str(image_result)}

    candidates: List[Dict[str, Any]] = []
    for item in docs_result.get("results") or []:
        candidates.append({**item, "chunk_type": "document"})
    for item in image_result.get("results") or image_result.get("images") or []:
        candidates.append({**item, "chunk_type": "image"})

    msgs = [
        ToolMessage(content=json.dumps(docs_result, ensure_ascii=False, default=str)[:4000],
                    tool_call_id="k-docs"),
        ToolMessage(content=json.dumps(image_result, ensure_ascii=False, default=str)[:4000],
                    tool_call_id="k-images"),
    ]
    steps = [
        {"tool": "search_manual_text", "args": {"query": query}, "result": docs_result,
         "agent": "knowledge", "elapsed_ms": elapsed},
        {"tool": "search_manual_page_images", "args": {"query": query}, "result": image_result,
         "agent": "knowledge", "elapsed_ms": elapsed},
    ]
    emit("tool_result", agent="knowledge", tool="search_manual_page_images", call_id="k-images",
         step=2, success=bool(image_result.get("success")), elapsed_ms=elapsed)
    emit("agent_step", agent="knowledge", node="retrieve", phase="done",
         ok=bool(candidates), iterations=len(candidates))
    return {"messages": msgs, "steps": (state.get("steps") or []) + steps,
            "candidates": candidates}


async def _search_docs(kb: Any, query: str) -> Dict[str, Any]:
    if kb is None:
        return {"success": False, "error": "知识库不可用", "results": []}
    try:
        return kb.search(query, top_k=3)
    except Exception as exc:
        return {"success": False, "error": str(exc), "results": []}


def _node_rerank(state: SpecialistState, kb: Any = None) -> Dict[str, Any]:
    """跨通道去重 + BGE-Reranker 精排（不可用时按融合分排序，文档优先，同分保留首次出现）"""
    candidates = state.get("candidates") or []
    seen: Dict[str, Dict[str, Any]] = {}
    for item in candidates:
        key = str(item.get("id") or item.get("title") or item.get("path") or "")
        if not key:
            continue
        if key not in seen or (item.get("score") or 0) > (seen[key].get("score") or 0):
            seen[key] = item
    ranked = sorted(seen.values(), key=lambda x: -(x.get("score") or 0))
    # 精排：kb 暴露 rerank_hits（内部 BGE-Reranker）时重排文档通道，失败保持融合分顺序
    query = state.get("rewritten_query") or state.get("instruction") or ""
    if query and kb is not None and hasattr(kb, "rerank_hits"):
        try:
            docs = [c for c in ranked if c.get("chunk_type") != "image"]
            images = [c for c in ranked if c.get("chunk_type") == "image"]
            if docs:
                ranked = list(kb.rerank_hits(query, docs, top_k=len(docs))) + images
        except Exception as exc:
            logger.debug("rerank_hits 精排失败，保持融合分排序：%s", exc)
    emit("agent_step", agent="knowledge", node="rerank", phase="done",
         ok=True, iterations=len(ranked))
    return {"candidates": ranked}


def _node_expand(state: SpecialistState, kb: Any = None) -> Dict[str, Any]:
    """按 parent_id 展开父块，补全来源页（取不到则维持子块内容）

    父块来源两级：优先用候选中已召回的父块；否则经 kb.get_parent_chunk 回源
    （MySQL ai_kb_parents，降级 JSON）。子块 ≈320 字求准，父块 ≈1200 字求全。
    """
    expanded: List[Dict[str, Any]] = []
    candidates = state.get("candidates") or []
    by_id = {str(c.get("id")): c for c in candidates if c.get("id")}
    parent_cache: Dict[str, Any] = {}
    for c in candidates:
        parent_id = str(c.get("parent_id") or "")
        merged = dict(c)
        sibling = by_id.get(parent_id) if parent_id else None
        if sibling and len(str(sibling.get("content") or "")) > len(str(c.get("content") or "")):
            merged["content"] = sibling.get("content")
            merged["expanded_from"] = sibling.get("id")
        elif parent_id and kb is not None and hasattr(kb, "get_parent_chunk"):
            if parent_id not in parent_cache:
                try:
                    parent_cache[parent_id] = kb.get_parent_chunk(parent_id) or {}
                except Exception as exc:
                    logger.debug("父块 %s 回源失败，维持子块：%s", parent_id, exc)
                    parent_cache[parent_id] = {}
            parent = parent_cache[parent_id]
            parent_content = str(parent.get("content") or "")
            if parent_content and len(parent_content) > len(str(c.get("content") or "")):
                merged["content"] = parent_content
                merged["expanded_from"] = parent_id
                if not merged.get("page") and parent.get("page_start"):
                    merged["page"] = parent.get("page_start")
        expanded.append(merged)
    emit("agent_step", agent="knowledge", node="expand", phase="done", ok=True,
         iterations=len(expanded))
    return {"candidates": expanded}


async def _node_answer(state: SpecialistState, model: Any) -> Dict[str, Any]:
    candidates = state.get("candidates") or []
    if not candidates:
        return {
            "content": "知识库中未检索到相关资料。建议换个说法，或补充文档到知识库。",
            "finished": True,
            "messages": [],
        }

    lines = []
    for c in candidates[:6]:
        title = c.get("title") or c.get("id") or "未知文档"
        page = c.get("page")
        page_text = f" 第{page}页" if page else ""
        kind = "图片" if c.get("chunk_type") == "image" else "文档"
        content = str(c.get("content") or "")[:700]
        lines.append(f"- [《{title}》{page_text}｜{kind}] {content}")
    context = "\n".join(lines)

    response = await call_model(
        model=model,
        messages=[
            SystemMessage(content=ANSWER_PROMPT),
            HumanMessage(content=f"用户问题：{state.get('instruction', '')}\n\n检索资料：\n{context}"),
        ],
        timeout=25.0,
        label="knowledge.answer",
    )
    content = ""
    if response is not None and isinstance(getattr(response, "content", ""), str):
        content = response.content.strip()
    if not content:
        content = "根据知识库检索：\n" + context
    emit("agent_step", agent="knowledge", node="answer", phase="done", ok=True)
    return {"content": content, "finished": True, "messages": []}


def build(model: Any, kb: Any = None, max_iterations: int = 1):
    """编译知识子图 — 固定链，工具定义不绑定给模型"""
    async def node_rewrite(state):
        return await _node_rewrite(state, model)

    async def node_retrieve(state):
        return await _node_retrieve(state, kb)

    async def node_answer(state):
        return await _node_answer(state, model)

    def node_rerank(state):
        return _node_rerank(state, kb)

    def node_expand(state):
        return _node_expand(state, kb)

    graph = StateGraph(SpecialistState)
    graph.add_node("rewrite", node_rewrite)
    graph.add_node("retrieve", node_retrieve)
    graph.add_node("rerank", node_rerank)
    graph.add_node("expand", node_expand)
    graph.add_node("answer", node_answer)
    graph.add_edge(START, "rewrite")
    graph.add_edge("rewrite", "retrieve")
    graph.add_edge("retrieve", "rerank")
    graph.add_edge("rerank", "expand")
    graph.add_edge("expand", "answer")
    graph.add_edge("answer", END)
    # 固定链不使用工具定义
    return graph.compile(), []
