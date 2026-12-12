#!/usr/bin/env python
"""手册检索回归评测 runner — 40 条用例，Top-K 命中率对比（baseline vs bgem3）。

用法（mes-ai-service/ 目录下，用服务 venv 的 Python）：
    .venv/Scripts/python.exe evals/retrieval_eval.py --backend baseline
    .venv/Scripts/python.exe evals/retrieval_eval.py --backend bgem3 --topk 3

流程：
1. 按 --backend 设置 RAG_EMBEDDING_BACKEND / RAG_RERANK_BACKEND
   （baseline: hash + none；bgem3: bgem3 + bge），必须在 import src.* 之前生效
   —— embeddings / reranker / vector_store 都是 import 时实例化的单例。
2. 子进程调用 scripts/rebuild_kb_index.py 按当前后端全量重建 Milvus 集合
   （集合名带后端后缀，切后端必须重建），重建日志存入报告。
3. 实例化 KnowledgeBase，逐题 kb.search()（不走 LLM 查询改写，纯检索），
   判定 Top-K 命中：expected_doc_ids 任一出现在前 K 条结果的 doc id 中。
4. 写 JSON + Markdown 报告到 evals/reports/retrieval_eval_{backend}_{ts}.{json,md}。

依赖服务：Milvus（缺失时向量通道降级为空，纯 TF-IDF，报告如实标注）；
MySQL（上传文档版本 / 父块，缺失时按 documents.py 内置降级逻辑处理并标注）。
不依赖 LLM、不依赖 Redis。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent  # mes-ai-service/
sys.path.insert(0, str(BASE_DIR))

BACKEND_ENV = {
    "baseline": {"RAG_EMBEDDING_BACKEND": "hash", "RAG_RERANK_BACKEND": "none"},
    "bgem3": {"RAG_EMBEDDING_BACKEND": "bgem3", "RAG_RERANK_BACKEND": "bge"},
}
# baseline 期望生效的 embedding 后端；bgem3 权重缺失时 embeddings 会自动降级，
# 此时评测标签就名不副实，默认拒绝继续（--allow-degraded 强制）
EXPECTED_EMBEDDING = {"baseline": "hash", "bgem3": "bgem3"}


def percentile(sorted_vals, p):
    if not sorted_vals:
        return None
    k = max(0, min(len(sorted_vals) - 1, -(-p * len(sorted_vals) // 100) - 1))
    return sorted_vals[k]


def parse_args():
    ap = argparse.ArgumentParser(description="RAG 检索回归评测（40 条手册用例）")
    ap.add_argument("--backend", choices=["baseline", "bgem3"], default="baseline",
                    help="baseline=hash+TF-IDF+无精排；bgem3=bge-m3 双路+BGE 精排")
    ap.add_argument("--topk", type=int, default=3, help="命中判定窗口（默认 Top3）")
    ap.add_argument("--cases", default=str(BASE_DIR / "evals" / "retrieval_cases.yaml"))
    ap.add_argument("--out", default=str(BASE_DIR / "evals" / "reports"),
                    help="报告输出目录")
    ap.add_argument("--skip-rebuild", action="store_true",
                    help="跳过 Milvus 索引重建（仅当确认集合已是当前后端所建）")
    ap.add_argument("--allow-degraded", action="store_true",
                    help="embedding 后端实际生效值与请求不符时仍继续（报告如实标注）")
    return ap.parse_args()


def rebuild_index(env: dict) -> dict:
    """子进程重建当前后端的 Milvus 索引（env 已含后端变量）"""
    script = BASE_DIR / "scripts" / "rebuild_kb_index.py"
    started = time.monotonic()
    proc = subprocess.run(
        [sys.executable, str(script)], cwd=str(BASE_DIR), env=env,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=1800,
    )
    return {
        "returncode": proc.returncode,
        "elapsed_s": round(time.monotonic() - started, 1),
        "stdout": (proc.stdout or "")[-8000:],
        "stderr": (proc.stderr or "")[-4000:],
    }


def load_cases(path: str):
    import yaml
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    cases = data["cases"] if isinstance(data, dict) else data
    assert isinstance(cases, list) and cases, "用例文件为空"
    return cases


# search() 最终投影不含 doc_id 字段，向量命中的 id 是 chunk id（{doc_id}-pN-cM），
# 父块 id 形如 {doc_id}-pN；据此还原 doc id（TF-IDF 命中 id 本身就是 doc id）
_CHUNK_SUFFIX_RE = re.compile(r"-p\d+(?:-c\d+)?$")


def doc_id_of(result: dict) -> str:
    doc = str(result.get("doc_id") or "")
    if doc:
        return doc
    for field in ("id", "parent_id"):
        ident = str(result.get(field) or "")
        if not ident:
            continue
        m = _CHUNK_SUFFIX_RE.search(ident)
        return ident[:m.start()] if m else ident
    return ""


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    args = parse_args()
    ts = datetime.now().strftime("%Y%m%d_%H%M")

    # ---- 1. 后端环境变量必须在 import src.* 之前设置 ----
    os.environ.update(BACKEND_ENV[args.backend])
    try:  # 项目根 .env（不覆盖已显式设置的后端变量）
        from src.env_loader import load_project_env
        load_project_env()
    except Exception:
        pass
    os.environ.update(BACKEND_ENV[args.backend])  # .env 加载后再压一次，确保后端不被改写

    # ---- 2. 重建索引 ----
    rebuild_log = None
    if not args.skip_rebuild:
        print(f"[1/3] 重建 Milvus 索引（backend={args.backend}）...")
        rebuild_log = rebuild_index(dict(os.environ))
        tail = (rebuild_log["stdout"] or "").strip().splitlines()
        for line in tail[-3:]:
            print("      " + line)
        if rebuild_log["returncode"] != 0:
            print(f"[!] 索引重建失败 rc={rebuild_log['returncode']}，stderr 尾部：")
            print((rebuild_log["stderr"] or "")[-1500:])
            if not args.allow_degraded:
                print("    终止评测（--allow-degraded 可强制以 TF-IDF-only 继续，报告将标注）")
                return 2
    else:
        print("[1/3] 跳过索引重建（--skip-rebuild）")

    # ---- 3. 加载被测组件（此时单例按 env 实例化）----
    print("[2/3] 初始化 KnowledgeBase ...")
    from src.services.knowledge_base import KnowledgeBase
    from src.services.embeddings import embedding_service
    from src.services.reranker import reranker as reranker_service
    from src.services.vector_store import vector_store

    degraded_note = ""
    if embedding_service.backend_name != EXPECTED_EMBEDDING[args.backend]:
        degraded_note = (f"请求后端 {EXPECTED_EMBEDDING[args.backend]}，实际生效 "
                         f"{embedding_service.backend_name}（权重/依赖缺失自动降级）")
        print(f"[!] {degraded_note}")
        if not args.allow_degraded:
            print("    终止评测（--allow-degraded 可强制继续，报告将标注）")
            return 3

    kb = KnowledgeBase()
    mysql_ok, mysql_err = True, ""
    try:
        from src.services import documents as doc_module
        conn = doc_module._get_conn()
        conn.close()
    except Exception as exc:
        mysql_ok, mysql_err = False, str(exc)
    vs_status = vector_store.status()

    snapshot = {
        "backend_requested": args.backend,
        "env": BACKEND_ENV[args.backend],
        "embedding_backend": embedding_service.backend_name,
        "embedding_dim": embedding_service.dim,
        "supports_sparse": embedding_service.supports_sparse,
        "reranker_available": reranker_service.available,
        "reranker_backend": reranker_service.backend_name,
        "reranker_model_dir": reranker_service._model_dir,
        "reranker_load_error": reranker_service._load_error,
        "vector_store": vs_status,
        "mysql_ok": mysql_ok,
        "mysql_error": mysql_err,
        "kb_doc_count": len(kb.documents),
        "kb_doc_ids": [d.get("id") for d in kb.documents],
        "kb_uploaded_count": sum(1 for d in kb.documents if d.get("source") == "upload"),
        "topk": args.topk,
        "degraded_note": degraded_note,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "python": sys.version.split()[0],
    }
    print(f"      文档 {snapshot['kb_doc_count']} 篇 | embedding={snapshot['embedding_backend']}"
          f"(dim={snapshot['embedding_dim']}, sparse={snapshot['supports_sparse']})"
          f" | reranker={snapshot['reranker_backend']}(available={snapshot['reranker_available']})"
          f" | milvus mode={vs_status.get('mode')} rows={vs_status.get('rows')}"
          f" | mysql={'ok' if mysql_ok else 'DOWN(降级)'}")

    # ---- 4. 逐题评测 ----
    cases = load_cases(args.cases)
    print(f"[3/3] 评测 {len(cases)} 条用例（Top{args.topk} 命中判定）...")
    case_reports = []
    hits = 0
    latencies = []
    for i, case in enumerate(cases, 1):
        q = case["question"]
        expected = list(case.get("expected_doc_ids") or [])
        keywords = list(case.get("expected_keywords") or [])
        t0 = time.perf_counter()
        error = ""
        try:
            res = kb.search(q, top_k=args.topk)
        except Exception as exc:
            res = {"results": [], "retriever": "", "channels": {}, "reranked": False}
            error = f"{type(exc).__name__}: {exc}"
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
        latencies.append(elapsed_ms)

        top = res.get("results") or []
        top_docs = [doc_id_of(r) for r in top]
        hit_rank = next((idx + 1 for idx, d in enumerate(top_docs) if d in expected), None)
        hit = hit_rank is not None
        hits += 1 if hit else 0

        # 关键词内容级诊断（不参与判定）：在前 K 条的 title+content+parent_content 中查找
        corpus = " ".join(
            f"{r.get('title','')} {r.get('content','')} {r.get('parent_content','')}"
            for r in top
        )
        kw_found = [k for k in keywords if k and k in corpus]

        case_reports.append({
            "id": case.get("id"),
            "type": case.get("type", ""),
            "question": q,
            "expected_doc_ids": expected,
            "expected_keywords": keywords,
            "note": case.get("note", ""),
            "hit": hit,
            "hit_rank": hit_rank,
            "hit_doc_id": top_docs[hit_rank - 1] if hit else None,
            "top_results": [
                {
                    "rank": idx + 1,
                    "doc_id": doc_id_of(r),
                    "chunk_id": r.get("id"),
                    "title": r.get("title", ""),
                    "score": r.get("score"),
                    "raw_score": r.get("raw_score"),
                    "rrf": r.get("rrf"),
                    "matched_by": r.get("matched_by"),
                    "chunk_level": r.get("chunk_level"),
                    "rerank_score": r.get("rerank_score"),
                }
                for idx, r in enumerate(top)
            ],
            "keywords_found_in_topk": kw_found,
            "retriever": res.get("retriever"),
            "channels": res.get("channels"),
            "reranked": res.get("reranked"),
            "elapsed_ms": elapsed_ms,
            "error": error,
        })
        mark = "HIT " if hit else "MISS"
        print(f"  [{i:02d}/{len(cases)}] {mark} {case.get('id'):<10} "
              f"rank={hit_rank if hit else '-'} top={top_docs} {q}")

    # ---- 5. 汇总 ----
    total = len(cases)
    by_type = {}
    for c in case_reports:
        t = c["type"] or "unknown"
        by_type.setdefault(t, {"total": 0, "hits": 0})
        by_type[t]["total"] += 1
        by_type[t]["hits"] += 1 if c["hit"] else 0
    summary = {
        "total": total,
        "hits": hits,
        "hit_rate": round(hits / total, 4) if total else 0.0,
        "by_type": {t: {**v, "hit_rate": round(v["hits"] / v["total"], 4)}
                    for t, v in sorted(by_type.items())},
        "missed_case_ids": [c["id"] for c in case_reports if not c["hit"]],
        "latency_ms_avg": round(sum(latencies) / len(latencies), 1) if latencies else None,
        "latency_ms_p95": round(percentile(sorted(latencies), 95) or 0, 1) if latencies else None,
    }

    report = {
        "schema": "retrieval-eval/v1",
        "backend": args.backend,
        "config_snapshot": snapshot,
        "rebuild": rebuild_log,
        "summary": summary,
        "cases": case_reports,
    }

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"retrieval_eval_{args.backend}_{ts}.json"
    md_path = out_dir / f"retrieval_eval_{args.backend}_{ts}.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str),
                         encoding="utf-8")
    md_path.write_text(render_markdown(report), encoding="utf-8")

    print()
    print(f"===== {args.backend} 评测结果 =====")
    print(f"Top{args.topk} 命中: {hits}/{total}  命中率: {summary['hit_rate']*100:.1f}%")
    for t, v in summary["by_type"].items():
        print(f"  {t:<10} {v['hits']}/{v['total']} ({v['hit_rate']*100:.1f}%)")
    if summary["missed_case_ids"]:
        print(f"未命中: {', '.join(summary['missed_case_ids'])}")
    print(f"平均检索延迟: {summary['latency_ms_avg']} ms (P95 {summary['latency_ms_p95']} ms)")
    print(f"报告: {json_path}")
    print(f"      {md_path}")
    return 0


def render_markdown(report: dict) -> str:
    snap = report["config_snapshot"]
    s = report["summary"]
    backend = report["backend"]
    lines = []
    lines.append(f"# 手册检索回归评测报告 — {backend}")
    lines.append("")
    lines.append(f"- 时间：{snap['timestamp']}　后端：`{backend}`　判定窗口：Top{snap['topk']}")
    lines.append(f"- **Top{snap['topk']} 命中：{s['hits']}/{s['total']}　命中率：{s['hit_rate']*100:.1f}%**")
    for t, v in s["by_type"].items():
        lines.append(f"  - {t}: {v['hits']}/{v['total']}（{v['hit_rate']*100:.1f}%）")
    lines.append(f"- 检索延迟：平均 {s['latency_ms_avg']} ms / P95 {s['latency_ms_p95']} ms")
    lines.append("")
    lines.append("## 配置快照")
    lines.append("")
    lines.append("| 项 | 值 |")
    lines.append("|---|---|")
    lines.append(f"| embedding 后端 | {snap['embedding_backend']}（dim={snap['embedding_dim']}, sparse={snap['supports_sparse']}）|")
    lines.append(f"| reranker | available={snap['reranker_available']}, backend={snap['reranker_backend']}, dir={snap['reranker_model_dir'] or '-'} |")
    if snap.get("reranker_load_error"):
        lines.append(f"| reranker 降级原因 | {snap['reranker_load_error']} |")
    vs = snap["vector_store"] or {}
    lines.append(f"| Milvus | mode={vs.get('mode')}, collection={vs.get('collection')}, rows={vs.get('rows')}, dim={vs.get('dimension')} |")
    lines.append(f"| MySQL | {'可用' if snap['mysql_ok'] else '不可用（父块/上传文档按内置逻辑降级）' + (': ' + snap['mysql_error'] if snap['mysql_error'] else '')} |")
    lines.append(f"| 知识库文档 | {snap['kb_doc_count']} 篇（上传 {snap['kb_uploaded_count']}）：{', '.join(str(d) for d in snap['kb_doc_ids'])} |")
    if snap.get("degraded_note"):
        lines.append(f"| ⚠ 降级标注 | {snap['degraded_note']} |")
    rb = report.get("rebuild")
    if rb:
        lines.append(f"| 索引重建 | rc={rb['returncode']}, 耗时 {rb['elapsed_s']}s |")
    lines.append("")
    if s["missed_case_ids"]:
        lines.append(f"## 未命中用例（{len(s['missed_case_ids'])}）")
        lines.append("")
        lines.append("、".join(f"`{m}`" for m in s["missed_case_ids"]))
        lines.append("")
    lines.append("## 逐题明细")
    lines.append("")
    lines.append(f"| # | 用例 | 类型 | 问题 | 期望文档 | Top{snap['topk']} 命中（doc@rank:score, 通道）| 结果 |")
    lines.append("|---|---|---|---|---|---|---|")
    for i, c in enumerate(report["cases"], 1):
        top_desc = "<br>".join(
            f"{r['doc_id']}@{r['rank']}:{r['score']}({r['matched_by']})"
            for r in c["top_results"]
        ) or "（无结果）"
        mark = f"✅ 命中@{c['hit_rank']}" if c["hit"] else "❌ 未命中"
        q = c["question"].replace("|", "\\|")
        exp = "<br>".join(c["expected_doc_ids"])
        lines.append(f"| {i} | {c['id']} | {c['type']} | {q} | {exp} | {top_desc} | {mark} |")
    lines.append("")
    lines.append("> 判定规则：expected_doc_ids 任一出现在前 K 条结果 doc id 即命中；"
                 "expected_keywords 为内容级诊断（在 Top-K 文本中查找，不参与判定）。")
    lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
