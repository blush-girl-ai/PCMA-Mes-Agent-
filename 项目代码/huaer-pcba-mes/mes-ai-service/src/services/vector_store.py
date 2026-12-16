"""Milvus 向量库封装 — 知识库文档分块向量的写入 / 检索 / 删除。

设计要点：
- **双路向量**：稠密 `vector`（FLOAT_VECTOR，COSINE）+ 可选稀疏 `sparse`
  （SPARSE_FLOAT_VECTOR，IP，仅 bge-m3 后端产出 lexical 稀疏向量时创建）。
- **集合名带后端后缀**：`{collection}_{suffix}`，suffix 由 embedding 后端与维度
  决定（bge-m3 → `bm3`，哈希 512 维 → `h512`，API → `api{dim}`），
  切换后端时各用各的集合，避免维度冲突。
- **三级降级**：
  * `server` —— 连接独立部署的 Milvus（配置 `milvus.uri`，如 http://localhost:19530）。
  * `lite`   —— 无法访问 Milvus 时，退化为 Milvus Lite 本地文件库。
  * `disabled` —— 两种方式均不可用时，知识库退化为 TF-IDF 检索，上传功能仍可用；
    此时 search_dense / search_sparse 均返回空列表。
- 集合结构：
    id(VARCHAR primary) | doc_id | chunk_index | title | category | file_name
    | content | parent_id | page | vector | sparse(可选)
- 父子块：入库存**子块**（≈320 字，求准），parent_id 指向 MySQL `ai_kb_parents`
  中的父块（≈1200 字，求全）；page 为子块所在页码（非 PDF 为 -1）。
"""
from __future__ import annotations

import logging
import os
import threading
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

COLLECTION_NAME = "mes_knowledge_chunks"

# 依赖检查：pymilvus 可选，缺失时整个向量库降级
try:
    from pymilvus import DataType, MilvusClient  # type: ignore

    PYMILVUS_AVAILABLE = True
except Exception:  # pragma: no cover - 环境缺包时降级
    MilvusClient = None  # type: ignore
    DataType = None  # type: ignore
    PYMILVUS_AVAILABLE = False


def _collection_suffix(backend: str, dim: int) -> str:
    """集合名后缀：embedding 后端 + 维度，避免不同后端共用集合导致维度冲突"""
    if backend == "bgem3":
        return "bm3"
    if backend == "api":
        return f"api{dim}"
    return f"h{dim}"


class VectorStore:
    """Milvus 向量库客户端（进程内单例使用）

    线程安全：MilvusClient 自身支持并发调用；本类只额外保护「首次建集合」。
    """

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        conf = (config or {}).get("milvus", {}) or {}
        self.uri: str = os.environ.get("MILVUS_URI", conf.get("uri", "http://localhost:19530"))
        self.token: Optional[str] = os.environ.get("MILVUS_TOKEN", conf.get("token") or None)
        self.db_name: str = os.environ.get("MILVUS_DB", conf.get("db", "default"))
        self.collection_base: str = conf.get("collection", COLLECTION_NAME)
        # Milvus 不可用时落到的本地目录（Milvus Lite）；相对路径按 mes-ai-service/ 解析
        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        lite_path = os.environ.get("MILVUS_LITE_PATH") or conf.get("lite_path") or "data/milvus_lite.db"
        self.lite_path: str = lite_path if os.path.isabs(lite_path) else os.path.join(base_dir, lite_path)
        self.timeout: float = float(conf.get("timeout", 5))

        # 维度/稀疏能力跟随当前 embedding 后端（bgem3=1024+稀疏；hash/api=稠密 only）
        self.dimension, self.sparse_enabled = self._probe_embedding_backend()
        env_dim = os.environ.get("MILVUS_DIM")
        if env_dim:  # 显式覆盖（调试用）
            self.dimension = int(env_dim)
        self.collection: str = f"{self.collection_base}_{_collection_suffix(self.backend, self.dimension)}"

        self._client: Any = None
        self._mode: str = "uninitialized"  # server | lite | disabled
        self._lock = threading.Lock()
        self._error: Optional[str] = None

    @staticmethod
    def _probe_embedding_backend() -> tuple:
        try:
            from src.services.embeddings import embedding_service
            return embedding_service.dim, embedding_service.supports_sparse
        except Exception as exc:  # pragma: no cover - embeddings 不应失败
            logger.warning("读取 embedding 后端信息失败，按 512 维稠密建集合：%s", exc)
            return 512, False

    @property
    def backend(self) -> str:
        try:
            from src.services.embeddings import embedding_service
            return embedding_service.backend_name
        except Exception:
            return "hash"

    # ------------------------------------------------------------------ 初始化

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def available(self) -> bool:
        return self._mode in ("server", "lite")

    def _connect(self) -> Any:
        if not PYMILVUS_AVAILABLE:
            raise RuntimeError("pymilvus 未安装")
        client = MilvusClient(uri=self.uri, token=self.token, db_name=self.db_name,
                              timeout=self.timeout)
        # 轻量探活（Milvus Lite 走本地文件，无服务端连接）
        client.list_collections()
        return client

    def _connect_lite(self) -> Any:
        if not PYMILVUS_AVAILABLE:
            raise RuntimeError("pymilvus 未安装")
        try:
            import milvus_lite  # noqa: F401  仅用于确认可用
        except ImportError as exc:
            raise RuntimeError("milvus-lite 未安装，且无法连接 Milvus 服务端") from exc
        os.makedirs(os.path.dirname(os.path.abspath(self.lite_path)), exist_ok=True)
        return MilvusClient(uri=self.lite_path)

    def ensure_ready(self) -> bool:
        """懒初始化：先连服务端，失败再退 Milvus Lite，最终都失败则禁用"""
        if self._mode != "uninitialized":
            return self.available
        with self._lock:
            if self._mode != "uninitialized":
                return self.available
            try:
                client = self._connect()
                self._client, self._mode = client, "server"
                logger.info("Milvus 向量库已连接（服务端 %s）", self.uri)
            except Exception as exc:
                self._error = str(exc)
                logger.warning("Milvus 服务端不可用（%s），尝试 Milvus Lite…", exc)
                try:
                    client = self._connect_lite()
                    self._client, self._mode = client, "lite"
                    logger.info("Milvus 向量库已启用（Lite 本地库 %s）", self.lite_path)
                except Exception as lite_exc:
                    self._client, self._mode = None, "disabled"
                    self._error = f"server: {exc}; lite: {lite_exc}"
                    logger.warning("向量库不可用，知识库检索降级为 TF-IDF：%s", self._error)
                    return False
            try:
                self._ensure_collection()
            except Exception as exc:  # 建集合失败也降级，不影响上传
                logger.warning("向量库集合初始化失败：%s", exc)
                self._client, self._mode = None, "disabled"
                self._error = str(exc)
            return self.available

    def _build_schema(self, with_sparse: bool):
        schema = self._client.create_schema(auto_id=False, enable_dynamic_field=False)
        schema.add_field("id", DataType.VARCHAR, is_primary=True, max_length=128)
        schema.add_field("doc_id", DataType.VARCHAR, max_length=64)
        schema.add_field("chunk_index", DataType.INT64)
        schema.add_field("title", DataType.VARCHAR, max_length=512)
        schema.add_field("category", DataType.VARCHAR, max_length=128)
        schema.add_field("file_name", DataType.VARCHAR, max_length=512)
        schema.add_field("content", DataType.VARCHAR, max_length=8192)
        schema.add_field("parent_id", DataType.VARCHAR, max_length=128)
        schema.add_field("page", DataType.INT64)  # -1 表示无页码（非 PDF）
        schema.add_field("vector", DataType.FLOAT_VECTOR, dim=self.dimension)
        if with_sparse:
            schema.add_field("sparse", DataType.SPARSE_FLOAT_VECTOR)

        index = self._client.prepare_index_params()
        index.add_index(field_name="vector", index_type="AUTOINDEX", metric_type="COSINE")
        if with_sparse:
            index.add_index(field_name="sparse", index_type="SPARSE_INVERTED_INDEX",
                            metric_type="IP")
        index.add_index(field_name="doc_id", index_type="INVERTED")
        return schema, index

    def _ensure_collection(self) -> None:
        if self._client.has_collection(self.collection):
            # 集合可能处于 released 状态（重建/重启后），load 是幂等的
            self._load_collection()
            return
        try:
            schema, index = self._build_schema(with_sparse=self.sparse_enabled)
            self._client.create_collection(collection_name=self.collection,
                                           schema=schema, index_params=index)
            logger.info("已创建 Milvus 集合 %s（dim=%d, sparse=%s）",
                        self.collection, self.dimension, self.sparse_enabled)
        except Exception:
            if not self.sparse_enabled:
                raise
            # 某些部署（如旧版 Lite）不支持稀疏向量：退化为纯稠密集合
            logger.warning("集合 %s 创建稀疏字段失败，退化为纯稠密集合", self.collection)
            self.sparse_enabled = False
            schema, index = self._build_schema(with_sparse=False)
            self._client.create_collection(collection_name=self.collection,
                                           schema=schema, index_params=index)
            logger.info("已创建 Milvus 集合 %s（dim=%d, 仅稠密）", self.collection, self.dimension)
        self._load_collection()

    def _load_collection(self) -> None:
        """显式 load —— MilvusClient 带 schema 建集合后不保证自动加载，
        released 状态下 search 返回空结果（静默失败），必须在检索前确保 loaded。"""
        try:
            self._client.load_collection(self.collection)
        except Exception as exc:
            logger.debug("load_collection %s 失败（可能已加载）：%s", self.collection, exc)

    # ------------------------------------------------------------------ 写入

    def upsert_chunks(self, chunks: List[Dict[str, Any]], vectors: List[List[float]],
                      sparse_vectors: Optional[List[Optional[Dict[int, float]]]] = None) -> int:
        """写入或覆盖一批分块向量。

        chunks 元素可携带 parent_id / page / sparse_vector；sparse_vectors 参数
        优先级更高（与 vectors 等长，元素可为 None）。集合无稀疏字段时自动忽略。
        """
        if not self.ensure_ready():
            return 0
        rows = []
        for i, (chunk, vec) in enumerate(zip(chunks, vectors)):
            row = {
                "id": chunk["id"],
                "doc_id": chunk["doc_id"],
                "chunk_index": int(chunk.get("chunk_index", i)),
                "title": (chunk.get("title") or "")[:500],
                "category": (chunk.get("category") or "")[:120],
                "file_name": (chunk.get("file_name") or "")[:500],
                "content": (chunk.get("content") or "")[:8000],
                "parent_id": (chunk.get("parent_id") or "")[:120],
                "page": int(chunk.get("page") if chunk.get("page") is not None else -1),
                "vector": vec,
            }
            sparse = None
            if sparse_vectors is not None and i < len(sparse_vectors):
                sparse = sparse_vectors[i]
            elif chunk.get("sparse_vector"):
                sparse = chunk["sparse_vector"]
            if self.sparse_enabled and sparse:
                row["sparse"] = {int(k): float(v) for k, v in sparse.items()}
            rows.append(row)
        if not rows:
            return 0
        self._client.upsert(collection_name=self.collection, data=rows)
        # 立即 flush，保证列表/检索能马上看到新数据（standalone 模式下开销可接受）
        try:
            self._client.flush(self.collection)
        except Exception:
            pass
        return len(rows)

    def delete_doc(self, doc_id: str) -> None:
        if not self.ensure_ready():
            return
        self._client.delete(collection_name=self.collection, filter=f'doc_id == "{_esc(doc_id)}"')

    def drop_collection(self) -> None:
        """删除当前后端的整个集合（重建索引用）"""
        if not self.ensure_ready():
            return
        try:
            self._client.drop_collection(self.collection)
            logger.info("已删除 Milvus 集合 %s", self.collection)
        except Exception as exc:
            logger.warning("删除集合 %s 失败：%s", self.collection, exc)

    def recreate_collection(self) -> None:
        """删除并按当前后端 schema 重建集合（scripts/rebuild_kb_index.py 全量重建用）"""
        if not self.ensure_ready():
            return
        self.drop_collection()
        self._ensure_collection()

    # ------------------------------------------------------------------ 检索

    _OUTPUT_FIELDS = ["doc_id", "title", "category", "file_name", "chunk_index",
                      "content", "parent_id", "page"]

    def _hits_to_results(self, hits: Any) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        for row in (hits[0] if hits else []):
            entity = row.get("entity", {}) if isinstance(row, dict) else {}
            try:
                page_no = int(entity.get("page", -1))
            except (TypeError, ValueError):
                page_no = -1
            results.append({
                "id": row.get("id") or entity.get("doc_id"),
                "doc_id": entity.get("doc_id", ""),
                "title": entity.get("title", ""),
                "category": entity.get("category", ""),
                "file_name": entity.get("file_name", ""),
                "chunk_index": entity.get("chunk_index", 0),
                "content": entity.get("content", ""),
                "parent_id": entity.get("parent_id") or None,
                "page": page_no if page_no >= 1 else None,
                "score": round(float(row.get("distance", 0.0)), 4),
            })
        return results

    def search_dense(self, vec: List[float], limit: int = 10,
                     expr: Optional[str] = None) -> List[Dict[str, Any]]:
        """稠密向量近邻检索（COSINE）；向量库不可用时返回空列表"""
        if not self.ensure_ready():
            return []
        try:
            hits = self._client.search(
                collection_name=self.collection,
                data=[vec],
                anns_field="vector",
                limit=limit,
                filter=expr or "",
                output_fields=self._OUTPUT_FIELDS,
            )
        except Exception as exc:
            logger.warning("Milvus 稠密检索失败：%s", exc)
            return []
        return self._hits_to_results(hits)

    def search_sparse(self, sparse_vec: Optional[Dict[int, float]], limit: int = 10,
                      expr: Optional[str] = None) -> List[Dict[str, Any]]:
        """稀疏向量检索（IP，bge-m3 lexical）；无稀疏字段/向量库不可用时返回空"""
        if not sparse_vec or not self.sparse_enabled:
            return []
        if not self.ensure_ready():
            return []
        try:
            hits = self._client.search(
                collection_name=self.collection,
                data=[{int(k): float(v) for k, v in sparse_vec.items()}],
                anns_field="sparse",
                limit=limit,
                filter=expr or "",
                output_fields=self._OUTPUT_FIELDS,
            )
        except Exception as exc:
            logger.warning("Milvus 稀疏检索失败：%s", exc)
            return []
        return self._hits_to_results(hits)

    def search(self, vector: List[float], top_k: int = 5) -> List[Dict[str, Any]]:
        """兼容旧接口：等价于 search_dense"""
        return self.search_dense(vector, limit=top_k)

    def count(self) -> int:
        """当前有效分块数。

        注意不能用 get_collection_stats().row_count：Milvus 的统计含已被标记删除、
        尚未压缩的实体，删除文档后仍会偏高。count(*) 查询走的是有效数据。
        """
        if not self.ensure_ready():
            return 0
        try:
            result = self._client.query(
                self.collection, filter="", output_fields=["count(*)"]
            )
            if result:
                return int(result[0].get("count(*)", 0))
            return 0
        except Exception:
            return 0

    def status(self) -> Dict[str, Any]:
        self.ensure_ready()
        return {
            "available": self.available,
            "mode": self._mode,
            "uri": self.uri if self._mode == "server" else self.lite_path,
            "collection": self.collection,
            "dimension": self.dimension,
            "sparse": self.sparse_enabled,
            "rows": self.count() if self.available else 0,
            "error": self._error,
        }


def _esc(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace('"', '\\"')


vector_store = VectorStore()
