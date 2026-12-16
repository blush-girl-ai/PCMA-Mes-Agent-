#!/usr/bin/env python
"""MES AI Agent SSE 流式接口压测 — asyncio + httpx。

用法（mes-ai-service/ 目录下，用服务 venv 的 Python）：
    # dry-run（验证脚本可用，指标不作数）
    .venv/Scripts/python.exe loadtest/agent_load.py --concurrency 2 --total 4
    # 正式压测（简历口径：20 并发 × 200 请求）
    .venv/Scripts/python.exe loadtest/agent_load.py --concurrency 20 --total 200

流程：
1. POST {--login-base}/api/auth/login（默认 http://localhost:9090，admin/admin123）拿 JWT；
   账户被锁定时先 `docker exec mes-redis redis-cli DEL auth:fail:admin`。
2. 并发向 {--base-url}{--endpoint}（默认 http://localhost:8087/api/v1/agent/stream）
   POST SSE 流式请求，10 条典型生产/设备/知识问题循环。
3. 计时口径：
   - 首包时间 = 第一条 `event:` 行到达（无 event 行时退化为首个非空行，报告标注）；
   - 完整时间 = 收到 `done`/`error` 终止事件（或流结束）为止。
4. 分类：success（done 且 success=true）/ degraded（done 但 success=false，
   或 error 且 code=llm_unavailable，或 HTTP 503）/ failed（其余：连接失败、超时、
   非 200、流中断无终止事件等）。
5. 统计成功/降级/失败数、首包 P50/P95、完整 P50/P95/P99、RPS，
   写 loadtest/reports/load_{YYYYmmdd_HHMM}.{json,md}。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

import httpx

BASE_DIR = Path(__file__).resolve().parent.parent  # mes-ai-service/

# 10 条典型问题（生产数据 / 设备状态 / 手册知识混合），循环使用
DEFAULT_QUESTIONS = [
    "回流焊峰值温度范围是多少？",
    "波峰焊助焊剂比重点检频次和标准值是什么？",
    "贴片线抛料率偏高应该怎么排查处理？",
    "锡珠缺陷的验收判定标准是什么？",
    "波峰焊锡炉温度设定范围是多少？",
    "工单开工前齐套检查包含哪些内容？",
    "关键工序过程能力指数 CpK 要求是多少？",
    "立碑缺陷的产生原因和处理方法是什么？",
    "今天SMT产线的生产情况和良率怎么样？",
    "回流焊炉超温报警应该怎么处理？",
]


def percentile(sorted_vals, p):
    """最近秩法百分位；空列表返回 None"""
    if not sorted_vals:
        return None
    k = max(0, min(len(sorted_vals) - 1, math.ceil(p / 100 * len(sorted_vals)) - 1))
    return sorted_vals[k]


def parse_args():
    ap = argparse.ArgumentParser(description="AI Agent SSE 流式压测")
    ap.add_argument("--base-url", default="http://localhost:8087")
    ap.add_argument("--endpoint", default="/api/v1/agent/stream")
    ap.add_argument("--login-base", default="http://localhost:9090")
    ap.add_argument("--username", default="admin")
    ap.add_argument("--password", default="admin123")
    ap.add_argument("--concurrency", type=int, default=20)
    ap.add_argument("--total", type=int, default=200)
    ap.add_argument("--read-timeout", type=float, default=180.0,
                    help="SSE 读超时（服务端每 15s 发 ping，正常不会触发）")
    ap.add_argument("--request-timeout", type=float, default=600.0,
                    help="单请求整体超时上限")
    ap.add_argument("--questions-file", default="",
                    help="自定义问题集（txt 每行一条 / yaml cases 列表），默认内置 10 条")
    ap.add_argument("--out", default=str(BASE_DIR / "loadtest" / "reports"))
    ap.add_argument("--no-login", action="store_true",
                    help="跳过登录（目标端点不鉴权时用）")
    ap.add_argument("--token", default="", help="直接指定 JWT（跳过登录）")
    return ap.parse_args()


def load_questions(path: str):
    if not path:
        return list(DEFAULT_QUESTIONS)
    p = Path(path)
    if p.suffix in (".yaml", ".yml"):
        import yaml
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
        cases = data["cases"] if isinstance(data, dict) else data
        return [c["question"] for c in cases]
    return [ln.strip() for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]


def login(login_base: str, username: str, password: str) -> str:
    url = login_base.rstrip("/") + "/api/auth/login"
    resp = httpx.post(url, json={"username": username, "password": password}, timeout=15)
    try:
        data = resp.json()
    except Exception:
        raise SystemExit(f"登录响应非 JSON（HTTP {resp.status_code}）：{resp.text[:300]}")
    if resp.status_code != 200 or data.get("code") not in (200, 0):
        hint = ""
        if "锁" in str(data.get("message", "")):
            hint = "（如被锁定：docker exec mes-redis redis-cli DEL auth:fail:%s）" % username
        raise SystemExit(f"登录失败 HTTP {resp.status_code}: {data.get('message')} {hint}")
    token = (data.get("data") or {}).get("token")
    if not token:
        raise SystemExit(f"登录响应无 token 字段：{json.dumps(data, ensure_ascii=False)[:300]}")
    return token


async def one_request(client: httpx.AsyncClient, sem: asyncio.Semaphore, idx: int,
                      url: str, headers: dict, question: str,
                      request_timeout: float) -> dict:
    rec = {
        "idx": idx, "question": question, "outcome": "failed", "detail": "",
        "status_code": None, "first_byte_s": None, "first_event_s": None,
        "total_s": None, "events": [], "n_events": 0,
    }
    t0 = time.perf_counter()

    async def _run():
        nonlocal rec
        try:
            async with client.stream(
                "POST", url,
                json={"message": question, "session_id": f"loadtest-{idx}"},
                headers=headers,
            ) as resp:
                rec["status_code"] = resp.status_code
                if resp.status_code != 200:
                    body = (await resp.aread())[:300].decode("utf-8", "replace")
                    rec["outcome"] = "degraded" if resp.status_code == 503 else "failed"
                    rec["detail"] = f"http_{resp.status_code}: {body[:200]}"
                    rec["total_s"] = round(time.perf_counter() - t0, 3)
                    return
                event_name = None
                terminal = None
                async for line in resp.aiter_lines():
                    now = time.perf_counter() - t0
                    if rec["first_byte_s"] is None and line.strip():
                        rec["first_byte_s"] = round(now, 3)
                    if line.startswith("event:"):
                        event_name = line[6:].strip()
                        if rec["first_event_s"] is None:
                            rec["first_event_s"] = round(now, 3)
                        if event_name not in rec["events"]:
                            rec["events"].append(event_name)
                        rec["n_events"] += 1
                    elif line.startswith("data:") and event_name in ("done", "error"):
                        payload = {}
                        try:
                            payload = json.loads(line[5:].strip())
                        except Exception:
                            pass
                        if event_name == "done":
                            ok = bool(payload.get("success"))
                            terminal = "success" if ok else "degraded"
                            rec["detail"] = "" if ok else f"done_success_false: {str(payload.get('content'))[:150]}"
                        else:
                            code = str(payload.get("code") or "")
                            terminal = "degraded" if code == "llm_unavailable" else "failed"
                            rec["detail"] = f"error_event[{code}]: {str(payload.get('message'))[:150]}"
                        break
                total = time.perf_counter() - t0
                rec["total_s"] = round(total, 3)
                if terminal:
                    rec["outcome"] = terminal
                else:
                    rec["outcome"] = "failed"
                    rec["detail"] = (f"stream_ended_without_terminal_event "
                                     f"(events={','.join(rec['events']) or 'none'})")
        except httpx.TimeoutException as exc:
            rec["total_s"] = round(time.perf_counter() - t0, 3)
            rec["detail"] = f"timeout: {type(exc).__name__}"
        except Exception as exc:
            rec["total_s"] = round(time.perf_counter() - t0, 3)
            rec["detail"] = f"{type(exc).__name__}: {str(exc)[:200]}"

    async with sem:
        try:
            await asyncio.wait_for(_run(), timeout=request_timeout)
        except asyncio.TimeoutError:
            rec["total_s"] = round(time.perf_counter() - t0, 3)
            rec["outcome"] = "failed"
            rec["detail"] = f"overall_timeout>{request_timeout}s"
    return rec


async def run_load(args, questions) -> dict:
    url = args.base_url.rstrip("/") + args.endpoint
    if args.token:
        token = args.token
    elif args.no_login:
        token = ""
    else:
        print(f"[1/2] 登录 {args.login_base} ({args.username}) ...")
        token = login(args.login_base, args.username, args.password)
        print(f"      token 获取成功（{token[:24]}...）")
    headers = {"Accept": "text/event-stream", "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    sem = asyncio.Semaphore(args.concurrency)
    limits = httpx.Limits(max_connections=args.concurrency + 10,
                          max_keepalive_connections=args.concurrency + 10)
    timeout = httpx.Timeout(connect=15.0, read=args.read_timeout,
                            write=30.0, pool=args.read_timeout)

    print(f"[2/2] 压测开始：{args.total} 请求 × 并发 {args.concurrency} → POST {url}")
    started = time.perf_counter()
    async with httpx.AsyncClient(timeout=timeout, limits=limits) as client:
        tasks = [
            asyncio.create_task(one_request(
                client, sem, i, url, headers,
                questions[i % len(questions)], args.request_timeout))
            for i in range(args.total)
        ]
        done_count = 0
        for fut in asyncio.as_completed(tasks):
            rec = await fut
            done_count += 1
            if done_count % max(1, args.total // 20) == 0 or done_count == args.total:
                print(f"      进度 {done_count}/{args.total}  "
                      f"最近: {rec['outcome']} total={rec['total_s']}s")
            if rec["outcome"] != "success" and done_count <= args.total:
                pass  # 明细进报告，不刷屏
        records = [t.result() for t in tasks]
    wall_s = time.perf_counter() - started

    outcomes = Counter(r["outcome"] for r in records)
    first_pkts = sorted(r["first_event_s"] for r in records
                        if r["first_event_s"] is not None)
    first_bytes = sorted(r["first_byte_s"] for r in records
                         if r["first_byte_s"] is not None)
    completed = sorted(r["total_s"] for r in records
                       if r["outcome"] in ("success", "degraded") and r["total_s"] is not None)
    status_codes = Counter(str(r["status_code"]) for r in records if r["status_code"] is not None)
    fail_reasons = Counter(
        (r["detail"].split(":")[0] or "unknown") for r in records if r["outcome"] == "failed")
    events_seen = sorted({e for r in records for e in r["events"]})
    n_no_event_but_byte = sum(1 for r in records
                              if r["first_event_s"] is None and r["first_byte_s"] is not None)

    result = {
        "schema": "agent-load/v1",
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "mode": "dry-run" if args.total <= 10 else "load",
        "config": {
            "base_url": args.base_url, "endpoint": args.endpoint,
            "login_base": args.login_base, "user": args.username,
            "concurrency": args.concurrency, "total": args.total,
            "read_timeout": args.read_timeout, "request_timeout": args.request_timeout,
            "questions": questions,
        },
        "wall_duration_s": round(wall_s, 2),
        "rps": round(args.total / wall_s, 3) if wall_s > 0 else None,
        "counts": {
            "total": args.total,
            "success": outcomes.get("success", 0),
            "degraded": outcomes.get("degraded", 0),
            "failed": outcomes.get("failed", 0),
        },
        "latency_s": {
            "first_packet_p50": percentile(first_pkts, 50),
            "first_packet_p95": percentile(first_pkts, 95),
            "first_packet_samples": len(first_pkts),
            "first_byte_p50": percentile(first_bytes, 50),
            "first_byte_p95": percentile(first_bytes, 95),
            "full_p50": percentile(completed, 50),
            "full_p95": percentile(completed, 95),
            "full_p99": percentile(completed, 99),
            "full_samples": len(completed),
            "note": ("首包=event: 行到达；"
                     f"{n_no_event_but_byte} 个请求无 event 行（仅首字节，未计入首包统计）"
                     if n_no_event_but_byte else "首包=event: 行到达"),
        },
        "http_status_codes": dict(status_codes),
        "fail_reasons": dict(fail_reasons),
        "sse_events_seen": events_seen,
        "records": records,
    }
    return result


def render_markdown(res: dict) -> str:
    c = res["config"]
    cnt = res["counts"]
    lat = res["latency_s"]
    L = []
    L.append(f"# AI Agent SSE 压测报告（{res['mode']}）")
    L.append("")
    L.append(f"- 时间：{res['timestamp']}")
    L.append(f"- 目标：POST {c['base_url']}{c['endpoint']}（登录 {c['login_base']}，用户 {c['user']}）")
    L.append(f"- 负载：**{c['concurrency']} 并发 × {c['total']} 请求**，问题集 {len(c['questions'])} 条循环")
    L.append(f"- 总时长：{res['wall_duration_s']} s　**RPS：{res['rps']}**")
    L.append("")
    L.append("## 结果分类")
    L.append("")
    L.append("| 类别 | 数量 | 占比 |")
    L.append("|---|---|---|")
    for k in ("success", "degraded", "failed"):
        v = cnt[k]
        L.append(f"| {k} | {v} | {v/cnt['total']*100:.1f}% |")
    L.append("")
    L.append("## 延迟（秒）")
    L.append("")
    L.append("| 指标 | P50 | P95 | P99 | 样本数 |")
    L.append("|---|---|---|---|---|")
    L.append(f"| 首包（首个 event）| {lat['first_packet_p50']} | {lat['first_packet_p95']} | - | {lat['first_packet_samples']} |")
    L.append(f"| 完整答复（done/error）| {lat['full_p50']} | {lat['full_p95']} | {lat['full_p99']} | {lat['full_samples']} |")
    L.append("")
    L.append(f"> {lat['note']}；完整延迟仅统计到达终止事件的请求（success+degraded）。")
    L.append("")
    if res["http_status_codes"]:
        L.append(f"- HTTP 状态码分布：{json.dumps(res['http_status_codes'], ensure_ascii=False)}")
    if res["fail_reasons"]:
        L.append(f"- 失败原因分布：{json.dumps(res['fail_reasons'], ensure_ascii=False)}")
    if res["sse_events_seen"]:
        L.append(f"- 观察到的 SSE 事件类型：{', '.join(res['sse_events_seen'])}")
    L.append("")
    L.append("## 逐请求明细")
    L.append("")
    L.append("| # | 结果 | HTTP | 首包s | 完整s | 事件数 | 问题 | 备注 |")
    L.append("|---|---|---|---|---|---|---|---|")
    for r in res["records"]:
        L.append(f"| {r['idx']} | {r['outcome']} | {r['status_code']} | "
                 f"{r['first_event_s'] if r['first_event_s'] is not None else '-'} | "
                 f"{r['total_s'] if r['total_s'] is not None else '-'} | {r['n_events']} | "
                 f"{r['question'][:22]} | {(r['detail'] or '')[:80]} |")
    L.append("")
    if res["mode"] == "dry-run":
        L.append("> ⚠ dry-run 仅验证脚本链路与接口可用性，样本量小，延迟指标不具统计意义。")
        L.append("")
    return "\n".join(L)


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    args = parse_args()
    questions = load_questions(args.questions_file)
    if not questions:
        raise SystemExit("问题集为空")

    res = asyncio.run(run_load(args, questions))

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M")
    json_path = out_dir / f"load_{ts}.json"
    md_path = out_dir / f"load_{ts}.md"
    json_path.write_text(json.dumps(res, ensure_ascii=False, indent=2, default=str),
                         encoding="utf-8")
    md_path.write_text(render_markdown(res), encoding="utf-8")

    cnt, lat = res["counts"], res["latency_s"]
    print()
    print(f"===== 压测完成（{res['mode']}）=====")
    print(f"success={cnt['success']} degraded={cnt['degraded']} failed={cnt['failed']} / total={cnt['total']}")
    print(f"首包 P50={lat['first_packet_p50']}s P95={lat['first_packet_p95']}s "
          f"(样本 {lat['first_packet_samples']})")
    print(f"完整 P50={lat['full_p50']}s P95={lat['full_p95']}s P99={lat['full_p99']}s "
          f"(样本 {lat['full_samples']})")
    print(f"RPS={res['rps']} 总时长={res['wall_duration_s']}s")
    if res["fail_reasons"]:
        print(f"失败原因: {json.dumps(res['fail_reasons'], ensure_ascii=False)}")
    print(f"报告: {json_path}")
    print(f"      {md_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
