"""知识库管理测试 — 父子块切分 / 解析 / 向量化 / 上传删除链路 / 三路融合检索

不依赖 MySQL、Milvus 与模型权重：文档仓库走 JSON 兜底，向量库用假实现替换；
embedding 强制 hash 后端、reranker 强制 none（无权重环境下链路必须可降级跑通）。
"""

import json
import re
from pathlib import Path

import pytest

from src.services import documents as doc_module
from src.services.embeddings import EmbeddingService, hash_embedding
from src.services.knowledge_base import KnowledgeBase
from src.services.reranker import BgeReranker
from src.services.vector_store import VectorStore


@pytest.fixture(autouse=True)
def _force_basic_backends(monkeypatch):
    """全部测试运行在「无权重」降级链路：hash 嵌入 + reranker 关闭"""
    monkeypatch.setenv("RAG_EMBEDDING_BACKEND", "hash")
    monkeypatch.setenv("RAG_RERANK_BACKEND", "none")
    monkeypatch.setattr("src.services.embeddings.embedding_service",
                        EmbeddingService(backend="hash"))
    import src.services.reranker as reranker_module
    monkeypatch.setattr(reranker_module, "reranker", BgeReranker(backend="none"))


# ---------------------------------------------------------------- 分块（兼容旧接口）


def test_chunk_text_short_document_single_chunk():
    assert doc_module.chunk_text("短文档内容") == ["短文档内容"]


def test_chunk_text_splits_long_document_with_overlap():
    text = "\n\n".join(f"第{i}段：" + "回流焊温度曲线参数说明。" * 8 for i in range(12))
    chunks = doc_module.chunk_text(text, size=200, overlap=40)
    assert len(chunks) > 1
    assert all(len(c) <= 260 for c in chunks)


def test_chunk_text_empty():
    assert doc_module.chunk_text("   ") == []


# ---------------------------------------------------------------- 父子块切分


def test_chunk_parent_child_sizes_and_ids():
    text = "\n\n".join(f"第{i}段：" + "回流焊炉温度曲线参数说明。" * 12 for i in range(30))
    split = doc_module.chunk_parent_child(text, "doc1")
    parents, children = split["parents"], split["children"]

    assert len(parents) > 1
    assert len(children) > len(parents)
    # 父块 ≈1200 字求全、子块 ≈320 字求准
    assert all(len(p["content"]) <= 1200 for p in parents)
    assert all(len(c["content"]) <= 320 for c in children)
    # parent_id 格式：doc_id-p序号；子块 id：parent_id-c序号
    assert parents[0]["parent_id"] == "doc1-p0"
    assert all(re.fullmatch(r"doc1-p\d+", p["parent_id"]) for p in parents)
    for c in children:
        assert re.fullmatch(r"doc1-p\d+-c\d+", c["id"])
        assert c["parent_id"] in {p["parent_id"] for p in parents}
        assert c["chunk_level"] == "child"
    # 非 PDF 无页码
    assert all(c["page"] is None for c in children)
    assert all(p["page_start"] is None and p["page_end"] is None for p in parents)


def test_chunk_parent_child_page_mapping():
    page1 = "第一页内容。" * 100   # 700 字
    page2 = "第二页内容。" * 200   # 1400 字
    text = page1 + "\n" + page2
    spans = [(0, len(page1), 1), (len(page1) + 1, len(page1) + 1 + len(page2), 2)]

    split = doc_module.chunk_parent_child(text, "docp", spans,
                                          parent_size=600, child_size=200, child_overlap=0)
    parents, children = split["parents"], split["children"]
    assert parents[0]["page_start"] == 1
    assert any(p["page_start"] == 2 for p in parents)
    assert children[0]["page"] == 1
    assert any(c["page"] == 2 for c in children)


def test_parent_chunks_json_fallback(tmp_path, monkeypatch):
    """MySQL 不可用时父块降级 JSON，仍可按 parent_id 取回"""
    monkeypatch.setattr(doc_module, "PARENTS_FALLBACK_JSON", tmp_path / "kb_parents.json")
    monkeypatch.setattr(doc_module, "_get_conn",
                        lambda: (_ for _ in ()).throw(RuntimeError("no mysql")))
    parents = [{"parent_id": "d1-p0", "doc_id": "d1", "chunk_index": 0,
                "content": "父块完整内容", "page_start": 2, "page_end": 3}]
    assert doc_module.save_parent_chunks("d1", "标题", "分类", parents, version="v1") == 1

    got = doc_module.get_parent_chunk("d1-p0")
    assert got and got["content"] == "父块完整内容"
    assert got["page_start"] == 2 and got["version"] == "v1"
    assert doc_module.get_parent_chunk("不存在") is None

    doc_module.delete_parent_chunks("d1")
    assert doc_module.get_parent_chunk("d1-p0") is None


# ---------------------------------------------------------------- 解析


def test_extract_text_markdown(tmp_path):
    path = tmp_path / "a.md"
    path.write_text("# 标题\n\n正文内容", encoding="utf-8")
    assert "正文内容" in doc_module.extract_text(path, ".md")


def test_extract_text_unsupported_raises(tmp_path):
    path = tmp_path / "a.bin"
    path.write_bytes(b"\x00\x01")
    with pytest.raises(ValueError):
        doc_module.extract_text(path, ".bin")


def test_extract_text_with_pages_non_pdf(tmp_path):
    path = tmp_path / "a.md"
    path.write_text("正文", encoding="utf-8")
    text, spans = doc_module.extract_text_with_pages(path, ".md")
    assert text == "正文" and spans == []


# ---------------------------------------------------------------- 向量化


def test_hash_embedding_is_deterministic_and_normalized():
    a = hash_embedding("回流焊炉温区温度", dim=128)
    b = hash_embedding("回流焊炉温区温度", dim=128)
    assert a == b
    assert len(a) == 128
    norm = sum(v * v for v in a) ** 0.5
    assert norm == pytest.approx(1.0, abs=1e-4)


def test_hash_embedding_similar_texts_closer():
    def cosine(x, y):
        return sum(i * j for i, j in zip(x, y))

    base = hash_embedding("回流焊温度设定", dim=256)
    near = hash_embedding("回流焊温度控制", dim=256)
    far = hash_embedding("库存物料盘点流程", dim=256)
    assert cosine(base, near) > cosine(base, far)


def test_embedding_service_falls_back_to_hash(monkeypatch):
    service = EmbeddingService(dimension=64)
    service.api_base = "http://127.0.0.1:1"
    service.api_key = "k"
    service.model = "m"
    vectors = service.embed(["测试文本"])
    assert len(vectors) == 1 and len(vectors[0]) == 64
    assert service.provider == "hash"


def test_embedding_service_backend_and_encode_contract():
    """hash 后端：backend_name/dim/supports_sparse 与 encode 的稀疏占位约定"""
    service = EmbeddingService(dimension=64, backend="hash")
    assert service.backend_name == "hash"
    assert service.dim == 64
    assert service.supports_sparse is False
    dense, sparse = service.encode(["回流焊温度曲线", "焊点检验标准"], return_sparse=True)
    assert len(dense) == 2 and all(len(v) == 64 for v in dense)
    assert sparse == [None, None]


# ---------------------------------------------------------------- 上传 / 删除


class FakeVectorStore:
    """替身：记录写入内容，不做真实向量计算"""

    def __init__(self):
        self.rows = []
        self.vectors = []
        self.sparse_vectors = None
        self.available = True
        self.mode = "fake"

    def upsert_chunks(self, chunks, vectors, sparse_vectors=None):
        self.rows = list(chunks)
        self.vectors = list(vectors)
        self.sparse_vectors = sparse_vectors
        return len(chunks)

    def delete_doc(self, doc_id):
        self.rows = [r for r in self.rows if r["doc_id"] != doc_id]

    def status(self):
        return {"available": True, "mode": "fake", "rows": len(self.rows),
                "collection": "c", "dimension": 512, "uri": "fake", "error": None}


@pytest.fixture()
def isolated_store(tmp_path, monkeypatch):
    monkeypatch.setattr(doc_module, "DATA_DIR", tmp_path)
    monkeypatch.setattr(doc_module, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(doc_module, "FALLBACK_JSON", tmp_path / "kb.json")
    monkeypatch.setattr(doc_module, "PARENTS_FALLBACK_JSON", tmp_path / "kb_parents.json")
    fake = FakeVectorStore()
    monkeypatch.setattr(doc_module, "_get_conn", lambda: (_ for _ in ()).throw(RuntimeError("no mysql")))
    return fake, tmp_path


def test_save_upload_writes_metadata_and_vectors(isolated_store, monkeypatch):
    fake, tmp_path = isolated_store
    monkeypatch.setattr("src.services.vector_store.vector_store", fake)
    content = ("# 卷绕张力\n\n卷绕张力控制在 8 到 15 牛。\n\n" * 30).encode("utf-8")

    row = doc_module.save_upload("卷绕作业指导书.md", content, uploaded_by="tester", category="作业指导书")

    assert row["vector_state"] == "ready"
    assert row["chunk_count"] >= 1
    assert fake.rows and fake.rows[0]["file_name"] == "卷绕作业指导书.md"
    assert (tmp_path / "kb.json").exists()
    saved = json.loads((tmp_path / "kb.json").read_text(encoding="utf-8"))
    assert saved[0]["category"] == "作业指导书"


def test_save_upload_writes_parent_child_links(isolated_store, monkeypatch):
    """子块全部携带 parent_id / chunk_level / ≤320 字；父块可回源且更长"""
    fake, tmp_path = isolated_store
    monkeypatch.setattr("src.services.vector_store.vector_store", fake)
    content = ("回流焊炉温度曲线管理。\n\n"
               + "回流区峰值温度应保持在 235 至 245 摄氏度，液相线以上时间 60-90 秒。\n\n" * 60
               ).encode("utf-8")

    row = doc_module.save_upload("回流焊手册.md", content, category="设备手册")

    assert row["vector_state"] == "ready"
    assert row["parent_count"] >= 1
    assert fake.rows
    for r in fake.rows:
        assert r["chunk_level"] == "child"
        assert re.fullmatch(rf"{row['id']}-p\d+-c\d+", r["id"])
        assert r["parent_id"].startswith(f"{row['id']}-p")
        assert len(r["content"]) <= 320
        assert r["page"] is None  # 非 PDF

    parents = json.loads((tmp_path / "kb_parents.json").read_text(encoding="utf-8"))
    assert parents and parents[0]["parent_id"] == f"{row['id']}-p0"

    got = doc_module.get_parent_chunk(fake.rows[0]["parent_id"])
    assert got and len(got["content"]) > len(fake.rows[0]["content"])


def test_save_upload_rejects_unsupported_extension(isolated_store):
    with pytest.raises(ValueError):
        doc_module.save_upload("virus.exe", b"MZ")


def test_delete_document_removes_row_and_vectors(isolated_store, monkeypatch):
    fake, _ = isolated_store
    monkeypatch.setattr("src.services.vector_store.vector_store", fake)
    row = doc_module.save_upload("手册.md", "# 手册\n\n内容".encode("utf-8"))
    assert doc_module.delete_document(row["id"]) is True
    assert fake.rows == []
    assert all(d.get("id") != row["id"] for d in doc_module.KnowledgeDocumentStore().list())
    assert doc_module.delete_document(row["id"]) is False


# ---------------------------------------------------------------- 检索融合


class _FakeKB(KnowledgeBase):
    def __init__(self):
        super().__init__(kb_dir="./_no_such_kb_dir_for_test")

    def _vector_search(self, query, top_k=3):
        return [{"id": "up-1", "title": "上传文档", "category": "通用文档",
                 "content": "向量命中", "score": 0.9, "source": "milvus"}]

    def _tfidf_search(self, query, top_k=3):
        return [{"id": "doc-device-001", "title": "回流焊炉手册", "category": "设备手册",
                 "content": "关键词命中", "score": 5.0, "source": "builtin"}]

    def refresh_uploaded_documents(self):
        return 1


def test_search_fuses_vector_and_tfidf_hits():
    result = _FakeKB().search("烘箱温度", top_k=3)
    assert result["retriever"] == "milvus+tfidf"
    assert {r["id"] for r in result["results"]} == {"up-1", "doc-device-001"}
    # 展示分为归一化融合分，最高为 1.0
    assert result["results"][0]["score"] == 1.0
    assert all(0 <= r["score"] <= 1 for r in result["results"])


def test_search_result_keeps_legacy_fields():
    """返回结构兼容：旧字段一个不少，新字段只加不减"""
    result = _FakeKB().search("烘箱温度", top_k=3)
    legacy = {"success", "query", "results", "total", "retriever"}
    assert legacy <= set(result)
    for r in result["results"]:
        assert {"id", "title", "category", "content", "score", "raw_score",
                "rrf", "source"} <= set(r)
        # 新增引用元数据字段
        assert {"parent_id", "page", "version", "matched_by",
                "parent_content", "chunk_level"} <= set(r)


class _ThreeWayFakeKB(KnowledgeBase):
    """构造三路命中：d-p0-c1 同时被稠密+稀疏召回（应标 hybrid 并按 parent 去重）"""

    def __init__(self):
        super().__init__(kb_dir="./_no_such_kb_dir_for_test")

    def refresh_uploaded_documents(self):
        return 0

    def _vector_search(self, query, top_k=10):
        return [
            {"id": "d-p0-c0", "doc_id": "d", "title": "回流焊手册", "category": "设备手册",
             "content": "稠密命中一", "parent_id": "d-p0", "page": 3,
             "chunk_level": "child", "score": 0.9, "source": "milvus"},
            {"id": "d-p0-c1", "doc_id": "d", "title": "回流焊手册", "category": "设备手册",
             "content": "稠密命中二", "parent_id": "d-p0", "page": 3,
             "chunk_level": "child", "score": 0.8, "source": "milvus"},
        ]

    def _sparse_search(self, query, top_k=10):
        return [
            {"id": "d-p0-c1", "doc_id": "d", "title": "回流焊手册", "category": "设备手册",
             "content": "稠密命中二", "parent_id": "d-p0", "page": 3,
             "chunk_level": "child", "score": 0.7, "source": "milvus-sparse"},
            {"id": "x-p1-c0", "doc_id": "x", "title": "检验标准", "category": "质检标准",
             "content": "稀疏命中", "parent_id": "x-p1", "page": None,
             "chunk_level": "child", "score": 0.6, "source": "milvus-sparse"},
        ]

    def _tfidf_search(self, query, top_k=10):
        return [{"id": "doc-t", "title": "内置文档", "category": "质检标准",
                 "content": "关键词命中", "score": 4.2, "source": "builtin"}]


def test_three_way_rrf_fusion_dedup_and_matched_by(monkeypatch):
    monkeypatch.setattr(doc_module, "get_parent_chunk",
                        lambda pid: {"parent_id": pid, "content": "父块完整上下文",
                                     "page_start": 2, "version": "v2"} if pid == "d-p0" else None)
    result = _ThreeWayFakeKB().search("回流焊峰值温度", top_k=6)
    ids = [r["id"] for r in result["results"]]

    # RRF：d-p0-c1（dense rank1 + sparse rank0）> d-p0-c0（dense rank0）
    #      > x-p1-c0（sparse rank1）> doc-t（tfidf rank0，权重 0.8 最低）
    # parent 去重：d-p0-c0 与 d-p0-c1 同父块，仅保留融合分高的 d-p0-c1
    assert ids == ["d-p0-c1", "x-p1-c0", "doc-t"]
    assert result["reranked"] is False
    assert result["channels"] == {"dense": 2, "sparse": 2, "tfidf": 1}

    top = result["results"][0]
    assert top["score"] == 1.0
    assert top["matched_by"] == "hybrid"          # 稠密 + 稀疏双路命中
    assert result["results"][1]["matched_by"] == "sparse"
    assert result["results"][2]["matched_by"] == "tfidf"
    # 父块上下文与引用元数据
    assert top["parent_content"] == "父块完整上下文"
    assert top["page"] == 3                        # 子块自带页码优先
    assert top["version"] == "v2"
    assert top["parent_id"] == "d-p0"
    assert top["chunk_level"] == "child"
    # 稀疏通道命中的子块取不到父块 → parent_content 为空但不报错，页码回退父块
    assert result["results"][1]["parent_content"] == ""


def test_rerank_hits_degrades_without_reranker():
    """reranker 不可用：保持分数降序，不产生 rerank_score"""
    kb = _ThreeWayFakeKB()
    hits = [{"id": "a", "content": "甲", "score": 0.3},
            {"id": "b", "content": "乙", "score": 0.9},
            {"id": "c", "content": "丙", "score": 0.6}]
    out = kb.rerank_hits("查询", hits, top_k=2)
    assert [h["id"] for h in out] == ["b", "c"]
    assert all("rerank_score" not in h for h in out)
    # 入参不被修改
    assert [h["id"] for h in hits] == ["a", "b", "c"]


class _FakeReranker:
    """伪精排器：内容越短分越高 —— 与融合分顺序相反，用于证明精排真正生效"""
    available = True
    backend_name = "bge"

    def compute_score(self, pairs):
        return [1.0 / (len(p[1]) + 1) for p in pairs]


def test_rerank_hits_uses_reranker_when_available(monkeypatch):
    import src.services.reranker as reranker_module
    monkeypatch.setattr(reranker_module, "reranker", _FakeReranker())
    kb = _ThreeWayFakeKB()
    hits = [{"id": "long", "title": "", "content": "很长很长的分块内容" * 5, "score": 0.9},
            {"id": "short", "title": "", "content": "短", "score": 0.1}]
    out = kb.rerank_hits("查询", hits)
    assert [h["id"] for h in out] == ["short", "long"]
    assert out[0]["rerank_score"] > out[1]["rerank_score"]


def test_search_degrades_to_tfidf_when_vector_store_down():
    """Milvus 挂掉：稠密/稀疏通道为空，retriever 标 tfidf，仍可命中内置文档"""

    class _NoVectorKB(KnowledgeBase):
        def __init__(self):
            super().__init__(kb_dir="./_no_such_kb_dir_for_test")

        def refresh_uploaded_documents(self):
            return 0

        def _vector_search(self, query, top_k=10):
            return []

        def _sparse_search(self, query, top_k=10):
            return []

    result = _NoVectorKB().search("回流焊 峰值温度", top_k=3)
    assert result["success"] is True
    assert result["retriever"] == "tfidf"
    assert result["channels"]["dense"] == 0 and result["channels"]["sparse"] == 0
    assert result["results"]
    assert all(r["matched_by"] == "tfidf" for r in result["results"])
    assert any("doc-pcba-reflow-001" == r["id"] for r in result["results"])


# ---------------------------------------------------------------- 页码元数据贯通


def test_synthetic_page_spans_maps_range_evenly():
    """无物理分页文档：页码区间均分字符偏移，结构与 extract_text_with_pages 一致"""
    spans = doc_module.synthetic_page_spans("x" * 100, [5, 8])
    assert len(spans) == 4
    assert [p for _, _, p in spans] == [5, 6, 7, 8]
    assert spans[0][0] == 0 and spans[-1][1] == 100
    # 单个 int / 空输入 / 非法输入均安全
    assert [p for _, _, p in doc_module.synthetic_page_spans("abcd", 3)] == [3]
    assert doc_module.synthetic_page_spans("abcd", None) == []
    assert doc_module.synthetic_page_spans("", [1, 5]) == []


def test_chunk_parent_child_with_synthetic_spans():
    """父子块切分吃进合成页码：子块 page、父块 page_start/end 均落在区间内"""
    text = "\n\n".join(f"第{i}段：回流焊温度曲线参数说明。" * 10 for i in range(40))
    spans = doc_module.synthetic_page_spans(text, [21, 40])
    split = doc_module.chunk_parent_child(text, "docq", spans)
    pages = [c["page"] for c in split["children"]]
    assert all(p is not None and 21 <= p <= 40 for p in pages)
    assert all(21 <= p["page_start"] <= 40 for p in split["parents"])


def test_knowledge_json_docs_have_page_metadata():
    """knowledge/*.json（7 篇）+ 内置种子（2 篇）共 9 篇均携带 page/pages"""
    kb = KnowledgeBase()  # 真实 knowledge/ 目录
    assert len(kb.documents) >= 9
    for d in kb.documents:
        assert isinstance(d.get("page"), int), d.get("id")
        pages = d.get("pages")
        assert isinstance(pages, list) and len(pages) == 2, d.get("id")
        assert pages[0] <= pages[1] and pages[0] == d["page"]


def test_tfidf_and_search_carry_page_metadata():
    """TF-IDF 命中与最终 search 结果都带 page/pages；向量命中回退文档级元数据"""

    class _MetaKB(KnowledgeBase):
        def __init__(self):
            super().__init__(kb_dir="./_no_such_kb_dir_for_test")

        def refresh_uploaded_documents(self):
            return 0

        def _vector_search(self, query, top_k=10):
            # 内置文档的向量子块命中但自身无页码 → 应按 doc_id 回退文档级元数据
            return [{"id": "doc-pcba-reflow-001-p0-c0", "doc_id": "doc-pcba-reflow-001",
                     "title": "回流焊炉温度曲线管理手册", "category": "设备手册",
                     "content": "峰值温度", "parent_id": None, "page": None,
                     "chunk_level": "child", "score": 0.9, "source": "milvus"}]

        def _sparse_search(self, query, top_k=10):
            return []

    kb = _MetaKB()
    tfidf_hits = kb._tfidf_search("回流焊 峰值温度", top_k=3)
    reflow_hit = next(h for h in tfidf_hits if h["id"] == "doc-pcba-reflow-001")
    assert reflow_hit["page"] == 1 and reflow_hit["pages"] == [1, 16]

    result = kb.search("回流焊 峰值温度", top_k=5)
    by_id = {r["id"]: r for r in result["results"]}
    # 向量命中（子块无页码、无父块）→ 回退文档级 page/pages
    vec = by_id["doc-pcba-reflow-001-p0-c0"]
    assert vec["page"] == 1 and vec["pages"] == [1, 16]
    # TF-IDF 命中同样贯通
    tf = by_id["doc-pcba-reflow-001"]
    assert tf["page"] == 1 and tf["pages"] == [1, 16]


# ---------------------------------------------------------------- 向量库降级


def test_vector_store_disabled_without_pymilvus(monkeypatch):
    monkeypatch.setattr("src.services.vector_store.PYMILVUS_AVAILABLE", False)
    store = VectorStore({"milvus": {"uri": "http://127.0.0.1:1"}})
    assert store.ensure_ready() is False
    assert store.available is False
    assert store.search([0.0] * 8) == []
    assert store.search_dense([0.0] * 8, limit=5) == []
    assert store.search_sparse({1: 0.5}, limit=5) == []
    assert store.upsert_chunks([{"id": "x", "doc_id": "d", "chunk_index": 0,
                                 "content": "c"}], [[0.0] * 8]) == 0


def test_vector_store_collection_name_has_backend_suffix():
    """hash 后端（512 维）→ 集合名后缀 _h512，避免与 bge-m3 的 1024 维集合冲突"""
    store = VectorStore({"milvus": {"collection": "mes_knowledge_chunks"}})
    assert store.collection == "mes_knowledge_chunks_h512"
    assert store.dimension == 512
    assert store.sparse_enabled is False
