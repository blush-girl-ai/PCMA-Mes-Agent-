#!/usr/bin/env python
"""全量重建当前 embedding 后端的知识库向量索引（父子块 + 稠密/稀疏双向量）。

数据源（全部只读）：
1. MySQL `ai_kb_documents` 中已上传且原文在盘的文档（storage_path，PDF 带页码）
2. 内置种子文档（knowledge_base.DEFAULT_DOCUMENTS）
3. knowledge/*.json、knowledge/*.txt 外部知识文档

动作：删除并按当前后端重建 Milvus 集合（bge-m3 → 稠密 1024 + 稀疏；hash → 稠密 512），
父块同步写入 MySQL `ai_kb_parents`（不可用时降级 data/kb_parents.json）。

用法（mes-ai-service/ 目录下）：
    .venv/Scripts/python.exe scripts/rebuild_kb_index.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent  # mes-ai-service/
sys.path.insert(0, str(BASE_DIR))


def main() -> int:
    from src.services import documents as doc_module
    from src.services.embeddings import embedding_service
    from src.services.knowledge_base import KnowledgeBase
    from src.services.vector_store import vector_store

    print(f"[1/4] embedding 后端: {embedding_service.backend_name} "
          f"(dim={embedding_service.dim}, sparse={embedding_service.supports_sparse})")

    if not vector_store.ensure_ready():
        print(f"[!] 向量库不可用（server/lite 均连接失败）: {vector_store.status().get('error')}")
        return 1
    print(f"[2/4] 向量库: mode={vector_store.mode} collection={vector_store.collection} "
          f"uri={vector_store.status().get('uri')}")

    vector_store.recreate_collection()

    # ---------------- 收集文档 ----------------
    docs = []  # (doc_id, title, category, text, page_spans)
    seen_ids = set()

    store = doc_module.KnowledgeDocumentStore()
    for row in store.list(limit=100000):
        doc_id = row.get("id")
        path = Path(row.get("storage_path") or "")
        if not doc_id or not path.is_file():
            continue
        try:
            text, spans = doc_module.extract_text_with_pages(
                path, str(row.get("file_ext") or path.suffix).lower())
        except Exception as exc:
            print(f"    跳过 {row.get('file_name')}：解析失败 {exc}")
            continue
        docs.append((doc_id, row.get("title") or row.get("file_name") or doc_id,
                     row.get("category") or "通用文档", text, spans))
        seen_ids.add(doc_id)
    uploaded_count = len(docs)

    kb = KnowledgeBase()  # 内置 + knowledge/ 目录（不含上传文档）
    for d in kb.documents:
        doc_id = str(d.get("id") or "")
        if not doc_id or doc_id in seen_ids:
            continue
        text = d.get("content", "")
        # JSON/内置文档无物理分页：按文档级 page/pages 元数据把页码区间均分到字符偏移，
        # 使父子块同样携带 page / page_start / page_end（无元数据时保持 None）
        spans = doc_module.synthetic_page_spans(text, d.get("pages") or d.get("page"))
        docs.append((doc_id, d.get("title") or doc_id,
                     d.get("category") or "通用文档", text, spans))
    print(f"[3/4] 待索引文档: {len(docs)} 篇（上传 {uploaded_count} + 内置/知识目录 {len(docs) - uploaded_count}）")

    # ---------------- 切块 → 父块落库 → 子块向量化入 Milvus ----------------
    total_parents = total_children = 0
    started = time.monotonic()
    for i, (doc_id, title, category, text, spans) in enumerate(docs, start=1):
        if not (text or "").strip():
            continue
        split = doc_module.chunk_parent_child(text, doc_id, spans or None)
        parents, children = split["parents"], split["children"]
        if not children:
            continue
        try:
            doc_module.save_parent_chunks(doc_id, title, category, parents)
        except Exception as exc:
            print(f"    {title}: 父块写入失败 {exc}")
        child_texts = [c["content"] for c in children]
        vectors, sparse_vectors = embedding_service.encode(child_texts, return_sparse=True)
        rows = [{
            "id": c["id"],
            "doc_id": doc_id,
            "chunk_index": c["chunk_index"],
            "title": title,
            "category": category,
            "file_name": "",
            "content": c["content"],
            "parent_id": c["parent_id"],
            "page": c.get("page"),
            "chunk_level": "child",
        } for c in children]
        written = vector_store.upsert_chunks(rows, vectors, sparse_vectors=sparse_vectors)
        total_parents += len(parents)
        total_children += written
        print(f"    [{i}/{len(docs)}] {title}: 父块 {len(parents)} / 子块入库 {written}")

    elapsed = time.monotonic() - started
    print(f"[4/4] 重建完成: 集合 {vector_store.collection} rows={vector_store.count()} "
          f"(父块 {total_parents} / 子块 {total_children})，耗时 {elapsed:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
