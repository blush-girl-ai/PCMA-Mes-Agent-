"""文本向量化 — 供知识库写入 Milvus / 语义检索使用。

后端选择（环境变量 RAG_EMBEDDING_BACKEND=bgem3|api|hash，默认 bgem3）：
1. **bgem3** — 本地 BAAI/bge-m3（FlagEmbedding，CPU）：稠密 1024 维语义向量
   + 稀疏 lexical_weights（token_id → weight），支撑「稠密+稀疏双路召回」。
2. **api** — OpenAI 兼容 embedding 接口（EMBEDDING_API_BASE / EMBEDDING_API_KEY /
   EMBEDDING_MODEL），仅稠密向量。
3. **hash** — 本地特征哈希向量（character n-gram hashing + L2 归一化，纯 numpy）。

降级链：bgem3 权重或 FlagEmbedding 缺失 → 自动退 api → 再退 hash（记 warning）。
权重目录由 BGE_M3_MODEL_DIR 指定，未设置时依次探测
mes-ai-service/data/models/bge-m3 与仓库根 data/models/bge-m3。

对外接口保持兼容：embed(texts) / embed_one(text) / provider；
新增：encode(texts, return_sparse=True)、dim、backend_name、supports_sparse。
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import threading
from pathlib import Path
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

try:
    import numpy as np

    NUMPY_AVAILABLE = True
except ImportError:  # pragma: no cover
    np = None  # type: ignore
    NUMPY_AVAILABLE = False

DEFAULT_DIM = 512
BGE_M3_DIM = 1024

_TOKEN_RE = re.compile(r"[a-z0-9]+|[一-鿿]")

_BASE_DIR = Path(__file__).resolve().parent.parent.parent  # mes-ai-service/
_PROJECT_ROOT = _BASE_DIR.parent                           # virtual-path-mes/
_REPO_ROOT = _PROJECT_ROOT.parent.parent                   # huaer-pcba-mes/

_WEIGHT_FILES = ("model.safetensors", "pytorch_model.bin", "model.onnx")


def _tokens(text: str) -> List[str]:
    """英文/数字按词、中文单字切分；中文额外补双字组合以保留局部语义"""
    lowered = (text or "").lower()
    raw = _TOKEN_RE.findall(lowered)
    cjk = [t for t in raw if len(t) == 1 and "一" <= t <= "鿿"]
    bigrams = [cjk[i] + cjk[i + 1] for i in range(len(cjk) - 1)]
    return raw + bigrams


def hash_embedding(text: str, dim: int = DEFAULT_DIM) -> List[float]:
    """特征哈希向量：每个 token 映射到 [0, dim) 的桶，带符号以降低碰撞偏差"""
    vec = np.zeros(dim, dtype=np.float32)
    for token in _tokens(text):
        digest = hashlib.md5(token.encode("utf-8")).digest()
        bucket = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vec[bucket] += sign
    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec /= norm
    return vec.tolist()


def resolve_model_dir(env_var: str, subdir: str) -> Optional[str]:
    """定位模型权重目录：env 优先，其次服务内 data/models，最后仓库根 data/models。

    仅当目录存在且含权重文件（model.safetensors 等）时返回，避免把
    「正在下载、只落了 tokenizer」的半成品目录当作可用权重。
    """
    candidates: List[Path] = []
    env_dir = os.environ.get(env_var, "").strip()
    if env_dir:
        candidates.append(Path(env_dir))
    candidates.append(_BASE_DIR / "data" / "models" / subdir)
    candidates.append(_PROJECT_ROOT / "data" / "models" / subdir)
    candidates.append(_REPO_ROOT / "data" / "models" / subdir)
    for path in candidates:
        try:
            if path.is_dir() and any((path / name).is_file() for name in _WEIGHT_FILES):
                return str(path)
        except OSError:
            continue
    return None


def flag_embedding_importable() -> bool:
    try:
        import FlagEmbedding  # noqa: F401
        return True
    except Exception:
        return False


class EmbeddingService:
    """向量化服务：bgem3（稠密+稀疏）→ api（远程稠密）→ hash（本地兜底）"""

    def __init__(self, dimension: int = DEFAULT_DIM, backend: Optional[str] = None):
        self.dimension = dimension
        self.api_base = os.environ.get("EMBEDDING_API_BASE", "").rstrip("/")
        self.api_key = os.environ.get("EMBEDDING_API_KEY", "")
        self.model = os.environ.get("EMBEDDING_MODEL", "")
        self._remote_ok: Optional[bool] = None
        self._model = None
        self._model_lock = threading.Lock()
        self._model_dir: Optional[str] = None

        requested = (backend or os.environ.get("RAG_EMBEDDING_BACKEND", "bgem3")
                     ).strip().lower()
        if requested not in ("bgem3", "api", "hash"):
            logger.warning("未知 RAG_EMBEDDING_BACKEND=%s，按默认 bgem3 处理", requested)
            requested = "bgem3"
        self._backend = self._select_backend(requested)
        if self._backend == "bgem3":
            self.dimension = BGE_M3_DIM

    # ------------------------------------------------------------ 后端选择

    def _select_backend(self, requested: str) -> str:
        if requested == "bgem3":
            if not flag_embedding_importable():
                logger.warning("FlagEmbedding 未安装，bge-m3 后端不可用，尝试降级 api/hash")
            else:
                model_dir = resolve_model_dir("BGE_M3_MODEL_DIR", "bge-m3")
                if model_dir:
                    self._model_dir = model_dir
                    logger.info("embedding 后端：bge-m3（%s）", model_dir)
                    return "bgem3"
                logger.warning("bge-m3 权重未就绪（BGE_M3_MODEL_DIR 或 data/models/bge-m3），尝试降级 api/hash")
            requested = "api"  # 继续降级链
        if requested == "api":
            if self.api_base and self.api_key and self.model:
                logger.info("embedding 后端：OpenAI 兼容 API（%s）", self.api_base)
                return "api"
            logger.warning("EMBEDDING_API_* 未配置，embedding 降级为本地哈希向量")
        return "hash"

    @property
    def backend_name(self) -> str:
        """当前生效后端：bgem3 | api | hash"""
        return self._backend

    @property
    def dim(self) -> int:
        """当前后端的稠密向量维度"""
        return self.dimension

    @property
    def supports_sparse(self) -> bool:
        """是否能产出稀疏 lexical 向量（仅 bge-m3）"""
        return self._backend == "bgem3"

    @property
    def provider(self) -> str:
        """兼容旧字段：bgem3/api 成功 → remote 语义；hash → hash"""
        if self._backend == "bgem3":
            return "bgem3"
        if self._backend == "api":
            return "remote" if self._remote_ok else "hash"
        return "hash"

    # ------------------------------------------------------------ 编码

    def embed(self, texts: List[str]) -> List[List[float]]:
        """稠密向量（签名与旧版一致）"""
        dense, _ = self.encode(texts, return_sparse=False)
        return dense

    def embed_one(self, text: str) -> List[float]:
        return self.embed([text])[0]

    def encode(self, texts: List[str], return_sparse: bool = False
               ) -> Tuple[List[List[float]], List[Optional[Dict[int, float]]]]:
        """编码入口：返回 (dense, sparse)。

        sparse 仅 bge-m3 后端产出（lexical_weights，{token_id: weight}）；
        api/hash 后端或 return_sparse=False 时为等长的 None 列表。
        任何后端异常都降级到本地哈希向量，保证检索链不断。
        """
        if not texts:
            return [], []
        if self._backend == "bgem3":
            try:
                return self._encode_bgem3(texts, return_sparse=return_sparse)
            except Exception as exc:
                logger.warning("bge-m3 编码失败，回退本地哈希向量：%s", exc)
        if self._backend == "api" and self._remote_ok is not False:
            try:
                vectors = self._embed_remote(texts)
                self._remote_ok = True
                return vectors, [None] * len(vectors)
            except Exception as exc:
                logger.warning("远程 embedding 不可用，回退本地哈希向量：%s", exc)
                self._remote_ok = False
        return [hash_embedding(t, self.dimension) for t in texts], [None] * len(texts)

    def encode_with_sparse(self, texts: List[str]
                           ) -> Tuple[List[List[float]], List[Optional[Dict[int, float]]]]:
        """encode(texts, return_sparse=True) 的语义化别名"""
        return self.encode(texts, return_sparse=True)

    # ------------------------------------------------------------ 后端实现

    def _load_model(self):
        if self._model is None:
            with self._model_lock:
                if self._model is None:
                    from FlagEmbedding import BGEM3FlagModel
                    logger.info("加载 bge-m3 模型（CPU, fp32）：%s", self._model_dir)
                    self._model = BGEM3FlagModel(
                        self._model_dir, use_fp16=False, devices=["cpu"]
                    )
        return self._model

    def _encode_bgem3(self, texts: List[str], return_sparse: bool
                      ) -> Tuple[List[List[float]], List[Optional[Dict[int, float]]]]:
        model = self._load_model()
        output = model.encode(
            texts,
            return_dense=True,
            return_sparse=return_sparse,
            return_colbert_vecs=False,
        )
        dense = [list(map(float, vec)) for vec in output["dense_vecs"]]
        sparse: List[Optional[Dict[int, float]]] = [None] * len(dense)
        if return_sparse:
            for i, lexical in enumerate(output.get("lexical_weights") or []):
                if lexical:
                    sparse[i] = {int(k): float(v) for k, v in dict(lexical).items()}
        return dense, sparse

    def _embed_remote(self, texts: List[str]) -> List[List[float]]:
        import httpx

        resp = httpx.post(
            f"{self.api_base}/embeddings",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={"model": self.model, "input": texts},
            timeout=30.0,
            trust_env=False,
        )
        resp.raise_for_status()
        data = resp.json().get("data", [])
        vectors = [item["embedding"] for item in data]
        if len(vectors) != len(texts):
            raise ValueError("embedding 返回数量与输入不一致")
        dim = len(vectors[0])
        if dim != self.dimension:
            # 维度与 Milvus 集合不一致时无法写入，视作失败
            raise ValueError(f"embedding 维度 {dim} 与配置 {self.dimension} 不一致")
        return vectors


embedding_service = EmbeddingService()
