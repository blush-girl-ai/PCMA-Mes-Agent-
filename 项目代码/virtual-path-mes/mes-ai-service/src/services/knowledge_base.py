"""RAG 知识库 — PCBA 设备手册 / 质检标准 / 工艺文档检索

检索链路（简历口径：bge-m3 稠密+稀疏双路召回 + BGE-Reranker 精排 + 父子块）：
1. 三路召回：Milvus 稠密 Top-10（COSINE）+ 稀疏 Top-10（bge-m3 lexical, IP）
   + TF-IDF 关键词 Top-10（内置种子文档 + knowledge/ 目录 + 已上传文档全文）
2. 加权 RRF 融合（k=60，权重 dense 1.2 / sparse 1.0 / tfidf 0.8）取前 12
3. BGE-Reranker 精排取 top_k（默认 6），不可用时按融合分排序
4. 按 parent_id 去重，命中子块（≈320 字，求准）附上父块（≈1200 字，求全）
   内容与引用元数据（title/category/page/version/parent_id/matched_by）

降级链：bge-m3 权重缺失 → 哈希向量 + TF-IDF 双路；Milvus 不可用 → 纯 TF-IDF；
reranker 缺失 → 融合分排序。每一级都不阻断检索。

上传文档写入 Milvus 由 `documents.py` 负责；本模块只做「读」。
"""

import json
import logging
import math
import os
import re
import threading
from typing import List, Dict, Optional
from pathlib import Path

logger = logging.getLogger(__name__)

try:
    import numpy as np
    NUMPY_AVAILABLE = True
except ImportError:
    NUMPY_AVAILABLE = False

KNOWLEDGE_DIR = Path(__file__).resolve().parent.parent.parent / "knowledge"

# 三路召回与融合参数（简历口径：各 Top-10 → RRF → 前 12 → 精排取 6）
RECALL_K = 10          # 每路召回条数
FUSE_K = 12            # 融合去重后进入精排的候选数
RRF_K = 60             # RRF 平滑常数
RRF_WEIGHTS = {"dense": 1.2, "sparse": 1.0, "tfidf": 0.8}


def _simple_tokenize(text: str) -> List[str]:
    """中文按词切分（二元词袋 + 单字），英文按单词"""
    text = (text or "").lower()
    tokens = re.findall(r'[a-z0-9]+|[\u4e00-\u9fff]', text)
    if not tokens:
        return []
    # 中文相邻双字组合，增强语义
    cjk = [t for t in tokens if re.fullmatch(r'[\u4e00-\u9fff]', t)]
    bigrams = [cjk[i] + cjk[i + 1] for i in range(len(cjk) - 1)] if len(cjk) >= 2 else []
    words = [t for t in tokens if not re.fullmatch(r'[\u4e00-\u9fff]', t)]
    return words + cjk + bigrams

def _compute_tfidf_scores(query_tokens: List[str], doc_tokens_list: List[List[str]]) -> List[List[float]]:
    """TF-IDF 加权相似度：query 词频 × idf，双字词权重加倍"""
    df: Dict[str, int] = {}
    for tokens in doc_tokens_list:
        for t in set(tokens):
            df[t] = df.get(t, 0) + 1
    n = max(len(doc_tokens_list), 1)

    q_counts: Dict[str, int] = {}
    for t in query_tokens:
        q_counts[t] = q_counts.get(t, 0) + 1

    doc_scores: List[List[float]] = []
    for tokens in doc_tokens_list:
        counts: Dict[str, int] = {}
        for t in tokens:
            counts[t] = counts.get(t, 0) + 1
        total = max(len(tokens), 1)
        scores = []
        for t, qf in q_counts.items():
            if t in counts:
                idf = math.log((n + 1) / (df.get(t, 0) + 0.5))
                tf = counts[t] / total
                weight = 2.0 if (len(t) == 2 and any('\u4e00' <= c <= '\u9fff' for c in t)) else 1.0
                scores.append(qf * tf * idf * weight)
        doc_scores.append(scores)
    return doc_scores

def _compute_similarity(query_tokens: List[str], doc_tokens_list: List[List[str]], title_tokens: List[List[str]]) -> List[float]:
    """带标题重排的相关性评分"""
    body_scores = _compute_tfidf_scores(query_tokens, doc_tokens_list)
    title_scores = _compute_tfidf_scores(query_tokens, title_tokens)
    results = []
    for bs, ts in zip(body_scores, title_scores):
        score = sum(bs)
        if ts:
            score += sum(ts) * 2.0  # 标题命中权重加倍
        results.append(score)
    return results


# 内置种子文档：knowledge/*.json 缺失时的兜底（PCBA 工艺口径）
DEFAULT_DOCUMENTS = [
    {
        "id": "doc-pcba-reflow-001",
        "title": "回流焊炉温度曲线管理手册",
        "category": "设备手册",
        "page": 1,
        "pages": [1, 16],
        "content": """回流焊炉温度曲线管理手册（适用：十温区无铅回流焊，SAC305 锡膏）。
一、标准温度曲线四区设定
  1. 预热区：室温升至 150°C，升温速率控制在 1-3°C/s，超过 4°C/s 易引起锡珠飞溅与元件热应力开裂
  2. 浸润区（保温区）：150-180°C 保持 60-120 秒，使助焊剂充分活化、去除焊盘氧化层；保温不足是立碑缺陷的主要成因
  3. 回流区：峰值温度 235-245°C（严禁超过 260°C），液相线 217°C 以上时间（TAL）60-90 秒；TAL 过长会导致焊点发暗、金属间化合物（IMC）过厚而变脆
  4. 冷却区：冷却速率 2-4°C/s，出炉板面温度降至 45°C 以下方可流转；冷却过慢同样造成焊点灰暗粗糙
二、测曲线作业规范
  1. 每日开线前用炉温测试仪测一次曲线，测点不少于 5 点：板的四角 + 中心，另加最大热容量元件（如大电解电容）本体测点
  2. 各温区实测温度与设定值偏差应在 ±3°C 内，超差先清洁炉膛与风扇过滤网，再校准热电偶
  3. 换线（不同板厚 / 不同拼板布局）或炉体保养后必须重测曲线，合格后方可恢复生产
  4. 曲线记录保留 12 个月，随批次可追溯
三、常见异常判定
  1. 焊点发暗无光泽：峰值温度过高或 TAL 过长，下调回流区设定 5°C 复测
  2. 立碑：浸润区时间不足或两端受热不均，延长保温 15-30 秒并检查轨道水平
  3. 锡珠连锡：预热升温过快，助焊剂挥发飞溅，降低升温速率至 2°C/s 以内
  4. 虚焊冷焊：峰值温度不足或焊盘氧化，确认 217°C 以上时间 ≥ 60 秒""",
    },
    {
        "id": "doc-pcba-ipc610-001",
        "title": "PCBA 焊点质量检验标准（IPC-A-610 Class 2）",
        "category": "质检标准",
        "page": 19,
        "pages": [19, 36],
        "content": """PCBA 焊点质量检验标准，依据 IPC-A-610 Class 2（专用服务级电子产品）执行。
一、检验条件
  1. 目检照度不低于 1000 lux，观察距离 30 cm 左右，必要时用 3-5 倍放大镜辅助
  2. 抽检按 GB/T 2828.1：正常检验 AQL 1.0，出现批次性不良转加严检验 AQL 0.65
二、片式元件端头焊点（Class 2 合格判据）
  1. 焊料对端头电极与焊盘两侧均润湿，最小焊料填充覆盖电极宽度的 25% 以上
  2. 润湿角不大于 90°，焊料呈凹月面连续过渡，无球状堆积
  3. 立碑（端头电极翘起脱离焊盘）、未润湿、冷焊（表面灰暗颗粒状、呈豆腐渣状断面）一律判不合格
三、焊料量与缺陷限值
  1. 锡量不足：焊料覆盖小于焊盘有效面积 25% 判不合格；锡量过多延伸至元件本体或跨越电气间隙判不合格
  2. 锡珠：直径不大于 0.2 mm、每 600 mm² 板面不超过 5 颗、且不侵入最小电气间隙时可接受，否则判不合格
  3. 桥连：任何相邻导体间非设计连接一律判不合格，返修后须复检
  4. 气泡/空洞：单个焊点表面空洞投影面积不超过焊盘面积 25% 可接受
四、通孔插装焊点
  1. 焊料填充率不低于孔壁面积的 75%，焊料须润湿引脚与孔壁并可见连续弯月面
  2. 引脚伸出板面 1.5-2.5 mm，过长判可接受但须记录，歪斜触及相邻导体判不合格
五、返修与处置
  1. 同一焊点返修不超过 2 次，超过后按报废处理并分析原因
  2. 判不合格的板贴红色标签隔离，24 小时内完成 MRB 评审
  3. 检验记录保存焊点位置、缺陷类型、照片编号，纳入批次追溯""",
    },
]


class KnowledgeBase:
    """轻量级 RAG 知识库 — 三路召回 + 加权 RRF + 精排 + 父子块展开"""

    def __init__(self, kb_dir: Optional[str] = None):
        self.documents: List[Dict] = []
        self.index: List[List[str]] = []
        self.title_index: List[List[str]] = []
        # 文档级页码元数据（id → {page, pages}）：knowledge/*.json 与内置种子文档
        # 携带的 page/pages，向量命中无页码时按 doc_id 回退到这里
        self._meta_by_id: Dict[str, Dict] = {}
        # 检索与刷新可能来自不同请求线程，用读锁保护 document/index 的原子替换
        self._lock = threading.RLock()
        self._kb_dir = kb_dir
        # 已上传文档（知识库管理页）的版本号，变化时重建 TF-IDF 索引
        self._uploaded_version = -1

        # 内置种子文档（系统默认手册/标准）
        self.documents = list(DEFAULT_DOCUMENTS)

        # 外部知识目录扩展（按 id 去重，用户自定义文档优先）
        kb_path = Path(kb_dir) if kb_dir else KNOWLEDGE_DIR
        if kb_path.exists():
            self._load_from_dir(kb_path)

        self._build_index()
        logger.info(f"知识库初始化完成，共 {len(self.documents)} 篇文档（内置 + 自定义）")

    def _load_from_dir(self, kb_dir: Path):
        existing_ids = {d.get("id") for d in self.documents}

        def _add(doc: Dict):
            doc_id = doc.get("id")
            if doc_id and doc_id in existing_ids:
                # 自定义文档覆盖内置同名文档
                self.documents = [d for d in self.documents if d.get("id") != doc_id]
            self.documents.append(doc)
            if doc_id:
                existing_ids.add(doc_id)

        for fpath in kb_dir.glob("*.json"):
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        for doc in data:
                            if isinstance(doc, dict):
                                _add(doc)
                    elif isinstance(data, dict):
                        _add(data)
            except Exception as e:
                logger.warning(f"加载知识库文件失败 {fpath}: {e}")
        for fpath in kb_dir.glob("*.txt"):
            try:
                title = fpath.stem
                _add({
                    "id": f"doc-{title}",
                    "title": title,
                    "category": "通用文档",
                    "content": fpath.read_text(encoding="utf-8"),
                })
            except Exception as e:
                logger.warning(f"加载知识库文件失败 {fpath}: {e}")

    def _build_index(self):
        self.index = []
        self.title_index = []
        self._meta_by_id = {}
        for doc in self.documents:
            self.index.append(_simple_tokenize(doc.get("content", "")))
            self.title_index.append(_simple_tokenize(doc.get("title", "")))
            doc_id = doc.get("id")
            if doc_id and (doc.get("page") is not None or doc.get("pages")):
                self._meta_by_id[str(doc_id)] = {
                    "page": doc.get("page"),
                    "pages": doc.get("pages"),
                }

    def add_document(self, doc: Dict):
        """追加一篇文档（上传完成后即时生效，无需重启服务）"""
        with self._lock:
            self.documents.append(doc)
            self.index.append(_simple_tokenize(doc.get("content", "")))
            self.title_index.append(_simple_tokenize(doc.get("title", "")))
            doc_id = doc.get("id")
            if doc_id and (doc.get("page") is not None or doc.get("pages")):
                self._meta_by_id[str(doc_id)] = {
                    "page": doc.get("page"),
                    "pages": doc.get("pages"),
                }

    # ------------------------------------------------------------ 上传文档同步

    def refresh_uploaded_documents(self) -> int:
        """把「知识库管理」中上传的文档并入 TF-IDF 索引。

        仅在版本号变化时重建，避免每次检索都读盘。返回当前已纳入的上传文档数。
        """
        try:
            from src.services import documents as doc_module

            version = doc_module.uploaded_version()
        except Exception as exc:  # 模块不可用时不阻塞检索
            logger.debug("读取上传文档版本失败：%s", exc)
            return 0
        if version == self._uploaded_version:
            return sum(1 for d in self.documents if d.get("source") == "upload")

        try:
            uploaded = doc_module.uploaded_documents_for_rag()
        except Exception as exc:
            logger.warning("加载上传文档失败：%s", exc)
            return 0

        with self._lock:
            if version == self._uploaded_version:
                return sum(1 for d in self.documents if d.get("source") == "upload")
            customs = [d for d in self.documents if d.get("source") != "upload"]
            merged = []
            for doc in uploaded:
                merged.append({
                    "id": doc.get("id"),
                    "title": doc.get("title") or doc.get("id"),
                    "category": doc.get("category") or "通用文档",
                    "content": doc.get("content", ""),
                    "source": "upload",
                })
            self.documents = customs + merged
            self._build_index()
            self._uploaded_version = version
            logger.info("知识库已同步上传文档 %d 篇，当前共 %d 篇", len(merged), len(self.documents))
            return len(merged)

    # ------------------------------------------------------------ 三路召回

    def _rank(self, query: str) -> List[tuple]:
        with self._lock:
            index = list(self.index)
            title_index = list(self.title_index)
        query_tokens = _simple_tokenize(query)
        scores = _compute_similarity(query_tokens, index, title_index)
        ranked = sorted(enumerate(scores), key=lambda x: x[1], reverse=True)
        return [(idx, score) for idx, score in ranked if score > 0]

    @staticmethod
    def _pack_vector_hit(hit: Dict, source: str) -> Dict:
        return {
            "id": hit.get("id"),
            "doc_id": hit.get("doc_id", ""),
            "title": hit.get("title", ""),
            "category": hit.get("category", ""),
            "content": (hit.get("content") or "")[:500],
            "parent_id": hit.get("parent_id") or None,
            "page": hit.get("page"),
            "chunk_level": "child",
            "score": hit.get("score", 0.0),
            "source": source,
        }

    def _vector_search(self, query: str, top_k: int = 3) -> List[Dict]:
        """Milvus 稠密向量检索；不可用时返回空列表（由其余通道兜底）"""
        try:
            from src.services.embeddings import embedding_service
            from src.services.vector_store import vector_store

            if not vector_store.available and not vector_store.ensure_ready():
                return []
            vector = embedding_service.embed_one(query)
            search_dense = getattr(vector_store, "search_dense", None)
            if search_dense is not None:
                hits = search_dense(vector, limit=top_k)
            else:  # 兼容旧版/替身实现
                hits = vector_store.search(vector, top_k=top_k)
        except Exception as exc:
            logger.debug("稠密向量检索不可用：%s", exc)
            return []

        return [self._pack_vector_hit(h, "milvus")
                for h in hits if h.get("score", 0) > 0]

    def _sparse_search(self, query: str, top_k: int = 3) -> List[Dict]:
        """Milvus 稀疏向量检索（bge-m3 lexical）；后端不支持时返回空列表"""
        try:
            from src.services.embeddings import embedding_service
            from src.services.vector_store import vector_store

            if not getattr(embedding_service, "supports_sparse", False):
                return []
            search_sparse = getattr(vector_store, "search_sparse", None)
            if search_sparse is None:
                return []
            if not vector_store.available and not vector_store.ensure_ready():
                return []
            _, sparse = embedding_service.encode([query], return_sparse=True)
            if not sparse or not sparse[0]:
                return []
            hits = search_sparse(sparse[0], limit=top_k)
        except Exception as exc:
            logger.debug("稀疏向量检索不可用：%s", exc)
            return []

        return [self._pack_vector_hit(h, "milvus-sparse")
                for h in hits if h.get("score", 0) > 0]

    def _tfidf_search(self, query: str, top_k: int = 3) -> List[Dict]:
        ranked = self._rank(query)
        results = []
        for idx, score in ranked[:top_k]:
            doc = self.documents[idx]
            results.append({
                "id": doc["id"],
                "title": doc["title"],
                "category": doc.get("category", ""),
                "content": doc["content"][:500],
                "score": round(score, 3),
                "source": doc.get("source", "builtin"),
                # 文档级页码元数据（knowledge/*.json 与内置种子文档携带）
                "page": doc.get("page"),
                "pages": doc.get("pages"),
            })
        return results

    # ------------------------------------------------------------ 精排 / 父块

    @staticmethod
    def _get_reranker():
        try:
            from src.services import reranker as reranker_module
            return reranker_module.reranker
        except Exception as exc:
            logger.debug("reranker 模块不可用：%s", exc)
            return None

    def rerank_hits(self, query: str, hits: List[Dict], top_k: Optional[int] = None) -> List[Dict]:
        """BGE-Reranker 精排；不可用时保持现有（分数降序）排序。

        返回新的 dict 列表（不修改入参），命中项追加 rerank_score 字段。
        """
        if not hits:
            return []
        ordered = sorted(hits, key=lambda h: -(h.get("score") or 0))
        reranker = self._get_reranker()
        if reranker is not None and reranker.available:
            try:
                pairs = [(query, f"{h.get('title') or ''}\n{(h.get('content') or '')[:1000]}")
                         for h in ordered]
                scores = reranker.compute_score(pairs)
                out = []
                for h, s in zip(ordered, scores):
                    item = dict(h)
                    item["rerank_score"] = round(float(s), 4)
                    out.append(item)
                out.sort(key=lambda x: -x["rerank_score"])
                return out[:top_k] if top_k else out
            except Exception as exc:
                logger.warning("BGE-Reranker 精排失败，保持融合分排序：%s", exc)
        return ordered[:top_k] if top_k else ordered

    def get_parent_chunk(self, parent_id: str) -> Optional[Dict]:
        """按 parent_id 取父块（MySQL ai_kb_parents，降级 JSON）"""
        if not parent_id:
            return None
        try:
            from src.services import documents as doc_module
            return doc_module.get_parent_chunk(parent_id)
        except Exception as exc:
            logger.debug("读取父块 %s 失败：%s", parent_id, exc)
            return None

    # ------------------------------------------------------------ 检索

    def search(self, query: str, top_k: int = 6) -> Dict:
        """知识检索：稠密 + 稀疏 + TF-IDF 三路召回 → 加权 RRF → 精排 → 父块引用

        三路召回分数尺度不同（COSINE / IP / TF-IDF 累加），直接用原始分混排会让
        某一路天然占优，因此采用加权倒数排名融合（RRF）：
        score = Σ weight / (k + rank)，k=60，权重 dense 1.2 / sparse 1.0 / tfidf 0.8。
        """
        self.refresh_uploaded_documents()
        dense_hits = self._vector_search(query, top_k=RECALL_K)
        sparse_hits = self._sparse_search(query, top_k=RECALL_K)
        tfidf_hits = self._tfidf_search(query, top_k=RECALL_K)
        # 兼容旧口径：vector_hits 非空 → retriever 标 milvus+tfidf
        vector_hits = dense_hits + sparse_hits

        channels = {"dense": dense_hits, "sparse": sparse_hits, "tfidf": tfidf_hits}
        fused: Dict[str, Dict] = {}
        for channel, hits in channels.items():
            weight = RRF_WEIGHTS[channel]
            for rank, item in enumerate(hits):
                key = item.get("id")
                if not key:
                    continue
                entry = fused.setdefault(key, {**item, "_rrf": 0.0, "_eff_score": item.get("score", 0.0),
                                               "_sources": [], "_channels": []})
                entry["_rrf"] += weight / (RRF_K + rank + 1)
                entry["_sources"].append(item.get("source", ""))
                entry["_channels"].append(channel)
                # 展示分数取各路中较大者（便于用户感知相关性）
                entry["_eff_score"] = max(entry["_eff_score"], item.get("score", 0.0))

        ranked = sorted(fused.values(), key=lambda r: r["_rrf"], reverse=True)

        # 按 parent_id 去重（同一父块的多个子块只保留融合分最高者）
        deduped: Dict[str, Dict] = {}
        for entry in ranked:
            pkey = entry.get("parent_id") or entry.get("id")
            if pkey in deduped:
                continue
            deduped[pkey] = entry
        pool = list(deduped.values())[:FUSE_K]

        # 精排：reranker 可用 → BGE-Reranker 打分排序；否则保持融合分排序
        reranked = False
        reranker = self._get_reranker()
        if pool and reranker is not None and reranker.available:
            try:
                pairs = [(query, f"{c.get('title') or ''}\n{(c.get('content') or '')[:1000]}")
                         for c in pool]
                for c, s in zip(pool, reranker.compute_score(pairs)):
                    c["rerank_score"] = round(float(s), 4)
                pool.sort(key=lambda c: -c["rerank_score"])
                reranked = True
            except Exception as exc:
                logger.warning("BGE-Reranker 精排失败，保持融合分排序：%s", exc)

        chosen = pool[:max(top_k, 1)]
        denom = None
        if reranked:
            denom = max((c.get("rerank_score") or 0.0) for c in chosen) if chosen else 1.0
        else:
            denom = chosen[0]["_rrf"] if chosen else 1.0
        denom = denom or 1.0

        # 父块上下文与引用元数据（子块求准、父块求全）
        parent_cache: Dict[str, Optional[Dict]] = {}
        results = []
        for item in chosen:
            channels_hit = sorted(set(item.get("_channels") or []))
            matched_by = channels_hit[0] if len(channels_hit) == 1 else "hybrid"
            parent_id = item.get("parent_id")
            parent = None
            if parent_id:
                if parent_id not in parent_cache:
                    parent_cache[parent_id] = self.get_parent_chunk(parent_id)
                parent = parent_cache[parent_id]
            display = (item.get("rerank_score") or 0.0) if reranked else float(item["_rrf"])
            # 页码贯通：子块自带 page > 父块 page_start/page_end > 文档级 page/pages 元数据
            meta = self._meta_by_id.get(str(item.get("doc_id") or item.get("id") or "")) or {}
            page = item.get("page") or (parent or {}).get("page_start") \
                or meta.get("page") or ((meta.get("pages") or [None])[0])
            pages = item.get("pages") or meta.get("pages")
            if not pages and parent and ((parent.get("page_start") is not None)
                                         or (parent.get("page_end") is not None)):
                pages = [parent.get("page_start"), parent.get("page_end")]
            results.append({
                "id": item.get("id"),
                "title": item.get("title", ""),
                "category": item.get("category", ""),
                "content": (item.get("content") or "")[:500],
                # 展示分：归一化融合分/精排分（各路召回分数尺度不同，原始分不可横向比较）
                "score": round(float(display) / denom, 3),
                "raw_score": round(float(item["_eff_score"]), 3),
                "rrf": round(float(item["_rrf"]), 4),
                "source": "+".join(sorted({s for s in item["_sources"] if s})),
                # —— 新增字段（只加不减）——
                "parent_id": parent_id,
                "page": page,
                "pages": pages,
                "version": (parent or {}).get("version") or "",
                "matched_by": matched_by,
                "chunk_level": item.get("chunk_level") or ("child" if parent_id else "doc"),
                "parent_content": ((parent or {}).get("content") or "")[:800],
                "rerank_score": item.get("rerank_score"),
            })

        return {
            "success": True,
            "query": query,
            "results": results,
            "total": len(results),
            "retriever": "milvus+tfidf" if vector_hits else "tfidf",
            "channels": {name: len(hits) for name, hits in channels.items()},
            "reranked": reranked,
        }

    def retrieve_context(self, query: str, top_k: int = 2) -> str:
        """将最相关文档拼接为可直接注入 LLM 的上下文文本"""
        result = self.search(query, top_k=top_k)
        if not result.get("results"):
            return ""
        parts = ["【知识库参考】"]
        for doc in result["results"]:
            parts.append(f"- 《{doc['title']}》({doc.get('category', '')}): {doc['content'][:400]}")
        return "\n".join(parts)

    def get_all_categories(self) -> List[str]:
        cats = set()
        for doc in self.documents:
            cat = doc.get("category", "未分类")
            cats.add(cat)
        return sorted(cats)
