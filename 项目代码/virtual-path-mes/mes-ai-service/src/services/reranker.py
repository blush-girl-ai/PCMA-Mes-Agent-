"""BGE-Reranker 精排服务 — 对「查询-分块」对打相关性分，供知识库精排取 Top-K。

后端选择（环境变量 RAG_RERANK_BACKEND=bge|none，默认 bge）：
- **bge**：本地 BAAI/bge-reranker-v2-m3（FlagEmbedding.FlagReranker，CPU 推理），
  compute_score(normalize=True) 输出 sigmoid 归一化分数（0~1，越大越相关）。
- **none**：显式关闭精排。

权重目录由 BGE_RERANKER_MODEL_DIR 指定，未设置时依次探测
mes-ai-service/data/models、virtual-path-mes/data/models、仓库根 data/models
下的 bge-reranker-v2-m3。FlagEmbedding 或权重缺失时 available=False，
**不抛异常**——调用方（knowledge_base）据此保持融合分排序，实现优雅降级。
"""
from __future__ import annotations

import logging
import os
import threading
from typing import List, Optional, Tuple

from src.services.embeddings import flag_embedding_importable, resolve_model_dir

logger = logging.getLogger(__name__)


class BgeReranker:
    """BGE-Reranker-v2-m3 精排器（懒加载 + 线程锁；不可用时静默降级）"""

    def __init__(self, backend: Optional[str] = None):
        requested = (backend if backend is not None
                     else os.environ.get("RAG_RERANK_BACKEND", "bge")).strip().lower()
        self._backend = requested if requested in ("bge", "none") else "bge"
        self._model = None
        self._model_lock = threading.Lock()
        self._model_dir: Optional[str] = None
        self._load_error: Optional[str] = None

        if self._backend == "bge":
            if not flag_embedding_importable():
                self._load_error = "FlagEmbedding 未安装"
            else:
                self._model_dir = resolve_model_dir(
                    "BGE_RERANKER_MODEL_DIR", "bge-reranker-v2-m3")
                if not self._model_dir:
                    self._load_error = "bge-reranker-v2-m3 权重未就绪"
        else:
            self._load_error = "RAG_RERANK_BACKEND=none（显式关闭精排）"

        if self.available:
            logger.info("reranker 后端：bge-reranker-v2-m3（%s）", self._model_dir)
        else:
            logger.warning("reranker 不可用（%s），检索链保持融合分排序", self._load_error)

    @property
    def available(self) -> bool:
        """权重与依赖是否就绪（就绪 ≠ 已加载，模型仍是懒加载）"""
        return self._backend == "bge" and bool(self._model_dir)

    @property
    def backend_name(self) -> str:
        return "bge" if self.available else "none"

    def _load_model(self):
        if self._model is None:
            with self._model_lock:
                if self._model is None:
                    from FlagEmbedding import FlagReranker
                    logger.info("加载 bge-reranker-v2-m3（CPU, fp32）：%s", self._model_dir)
                    self._model = FlagReranker(self._model_dir, use_fp16=False)
        return self._model

    def compute_score(self, pairs: List[Tuple[str, str]]) -> List[float]:
        """对 (query, passage) 对打分，返回归一化相关性分数列表。

        不可用或推理失败时抛 RuntimeError，由调用方降级（保持原排序）。
        """
        if not pairs:
            return []
        if not self.available:
            raise RuntimeError(self._load_error or "reranker 不可用")
        model = self._load_model()
        scores = model.compute_score([list(p) for p in pairs], normalize=True)
        if not isinstance(scores, (list, tuple)):
            scores = [scores]
        return [float(s) for s in scores]


reranker = BgeReranker()
