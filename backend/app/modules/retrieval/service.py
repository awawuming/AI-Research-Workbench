"""检索服务（ARCHITECTURE 模块 6）：索引 + 混合检索 + 带证据问答。

规则（PRODUCT-SPEC 铁律）：无证据不回答——检索不到相关块时直接回答"未找到"，
绝不自由发挥；答案只允许引用所给片段。
"""
from __future__ import annotations

import re
from hashlib import sha256

import rjieba
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

from app.adapters import model_adapter
from app.core.app_settings import KEY_CHAT_MODEL, KEY_EMBEDDING_MODEL, get_setting
from app.domain.models import PaperChunk, ParsedDocument
from app.modules.parsing.service import get_active_document
from .validation import check_citations, validate_vectors

def embedding_config(session):
    profile = model_adapter.get_profile("embedding")
    model = get_setting(session, KEY_EMBEDDING_MODEL) or profile.model
    identity = f"{profile.name}|{profile.base_url.rstrip('/')}|{model}"
    # Include endpoint identity; old model@ollama rows require a one-time reindex.
    return model, f"{model[:80]}@{sha256(identity.encode()).hexdigest()[:24]}"

_DENSE_K = 40
_SPARSE_K = 40


# ---------------------------------------------------------------- 索引
def run_index_job(session: Session, job, progress) -> None:
    parsed = session.get(ParsedDocument, job.entity_id)
    if parsed is None:
        raise RuntimeError(f"parsed_document {job.entity_id} 不存在")
    chunks = (
        session.query(PaperChunk)
        .filter(PaperChunk.parsed_document_id == parsed.id)
        .order_by(PaperChunk.chunk_index)
        .all()
    )
    model, tag = embedding_config(session)
    force = bool((job.payload or {}).get("force"))
    pending = [c for c in chunks if force or c.embedding is None or c.embedding_model != tag]
    progress(15, f"embedding {len(pending)} 块")
    vectors = model_adapter.embed([c.text for c in pending], model=model) if pending else []
    validate_vectors(vectors, len(pending))
    for c, v in zip(pending, vectors):
        c.embedding = v
        c.embedding_model = tag

    progress(70, "构建全文索引")
    # rjieba 分词 → simple 配置 tsvector（中文检索落地路径，TECH-RESEARCH §3.3）
    for c in chunks:
        tokens = " ".join(w.strip() for w in rjieba.cut(c.text) if w.strip())
        session.execute(sql_text(
            "UPDATE paper_chunk SET tsv = to_tsvector('simple', :tok) WHERE id = :cid"
        ), {"tok": tokens, "cid": c.id})
    session.commit()
    progress(100, "完成")


# ---------------------------------------------------------------- 检索
def hybrid_search(session: Session, query: str, *, paper_id: int | None = None,
                  paper_ids: list[int] | None = None, top_k: int = 8,
                  parsed_document_id: int | None = None) -> list[dict]:
    """混合检索：dense(HNSW) + sparse(tsvector) → RRF 融合。

    paper_id / paper_ids 提供其一做过滤；都不给时只在各论文 active 解析版本内检索。
    """
    filter_clause = """AND p.is_active = true
        AND EXISTS (SELECT 1 FROM paper pa
                    WHERE pa.id = c.paper_id AND pa.deleted_at IS NULL)
        AND EXISTS (SELECT 1 FROM document_version dv
                    WHERE dv.paper_id = c.paper_id AND dv.paper_file_id = p.paper_file_id
                      AND dv.is_current = true)"""
    filter_params = {}
    if paper_id is not None:
        filter_clause += " AND c.paper_id = :paper_id"
        filter_params["paper_id"] = paper_id
    if paper_ids is not None:
        if not paper_ids:
            return []
        filter_clause += " AND c.paper_id = ANY(:paper_ids)"
        filter_params["paper_ids"] = paper_ids
    if parsed_document_id is not None:
        filter_clause += " AND p.id = :parsed_document_id"
        filter_params["parsed_document_id"] = parsed_document_id
    model, tag = embedding_config(session)
    # Never silently compare embeddings from different models, even at equal dimension.
    mismatch = session.execute(sql_text(f"""
        SELECT count(*) FROM paper_chunk c
        JOIN parsed_document p ON p.id = c.parsed_document_id
        WHERE c.embedding IS NOT NULL {filter_clause}
          AND c.embedding_model IS DISTINCT FROM :tag
    """), {**filter_params, "tag": tag}).scalar_one()
    if mismatch:
        raise RuntimeError("embedding 模型与索引不一致，请对所选论文重新索引")
    qvectors = model_adapter.embed([query], model=model)
    validate_vectors(qvectors, 1)
    qvec = qvectors[0]

    dense_sql = sql_text(f"""
        SELECT c.id, c.paper_id, c.page_start, c.page_end, c.breadcrumb, c.text,
               c.embedding <=> (:qvec)::vector AS dist
        FROM paper_chunk c
        JOIN parsed_document p ON p.id = c.parsed_document_id
        WHERE c.embedding IS NOT NULL {filter_clause} AND c.embedding_model = :tag
        ORDER BY c.embedding <=> (:qvec)::vector
        LIMIT :k
    """)
    params = {"qvec": str(qvec), "k": _DENSE_K, "tag": tag, **filter_params}
    dense = session.execute(dense_sql, params).mappings().all()

    tokens = re.findall(r"[\w]+", " ".join(rjieba.cut(query)), flags=re.UNICODE)[:8]
    tsquery = " | ".join(tokens)
    sparse_sql = sql_text(f"""
        SELECT c.id, c.paper_id, c.page_start, c.page_end, c.breadcrumb, c.text,
               ts_rank(c.tsv, to_tsquery('simple', :tq)) AS rank
        FROM paper_chunk c
        JOIN parsed_document p ON p.id = c.parsed_document_id
        WHERE c.tsv IS NOT NULL AND c.tsv @@ to_tsquery('simple', :tq) {filter_clause}
        ORDER BY rank DESC
        LIMIT :k
    """)
    sparse = session.execute(sparse_sql, {"tq": tsquery, "k": _SPARSE_K,
                                          **filter_params}).mappings().all() if tokens else []

    # RRF 融合（k=60，Supabase 官方同款模式）
    scores: dict[int, float] = {}
    rows: dict[int, dict] = {}
    for i, r in enumerate(dense):
        scores[r["id"]] = scores.get(r["id"], 0.0) + 1.0 / (60 + i + 1)
        rows[r["id"]] = dict(r)
    for i, r in enumerate(sparse):
        scores[r["id"]] = scores.get(r["id"], 0.0) + 1.0 / (60 + i + 1)
        rows.setdefault(r["id"], dict(r))

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)[:top_k]
    out = []
    sparse_ids = {row["id"] for row in sparse}
    for cid, score in ranked:
        r = rows[cid]
        out.append({
            "chunk_id": cid, "paper_id": r["paper_id"],
            "page_start": r["page_start"], "page_end": r["page_end"],
            "breadcrumb": r["breadcrumb"], "text": r["text"], "score": round(score, 5),
            "sparse_match": cid in sparse_ids,
            "dist": r.get("dist"),  # dense 余弦距离（sparse-only 命中为 None）
        })
    return out


# ---------------------------------------------------------------- 问答
_SYSTEM = (
    "你是学术论文阅读助手。只允许依据提供的论文片段回答；"
    "每个关键陈述后标注 [编号] 引用对应片段；"
    "如果片段不足以回答问题，必须只回答：未找到。禁止编造、禁止使用片段之外的知识。"
)


def prepare_ask(session: Session, paper_id: int, question: str, *, top_k: int = 6) -> dict:
    """问答前置：检索 + 相关性闸门 + 组装上下文。返回流式生成所需的全部数据（可安全离线 DB）。"""
    parsed = get_active_document(session, paper_id)
    if parsed is None:
        return {"ok": False, "reason": "该论文尚未解析，请先运行解析。",
                "evidence": [], "parsed_document_id": None}

    hits = hybrid_search(session, question, paper_id=paper_id, top_k=top_k,
                         parsed_document_id=parsed.id)
    # 相关性闸门：dense 最近邻距离超过阈值且无 sparse 命中 → 视为库中无证据（防瞎答）
    from app.core.config import get_settings

    max_dist = get_settings().ask_relevance_max_dist
    sparse_hit = any(h["sparse_match"] for h in hits)
    dense_dists = [h["dist"] for h in hits if h["dist"] is not None]
    if dense_dists and min(dense_dists) > max_dist and not sparse_hit:
        return {"ok": False, "reason": "未找到", "evidence": [], "parsed_document_id": parsed.id}
    if not hits:
        return {"ok": False, "reason": "未找到", "evidence": [], "parsed_document_id": parsed.id}

    context = "\n\n".join(
        f"[{i + 1}] (页码 {h['page_start']}{ '-' + str(h['page_end']) if h['page_end'] != h['page_start'] else ''} "
        f"· {h['breadcrumb']})\n{h['text'][:1200]}"
        for i, h in enumerate(hits)
    )
    evidence = [
        {
            "index": i + 1, "chunk_id": h["chunk_id"], "page_start": h["page_start"],
            "page_end": h["page_end"], "breadcrumb": h["breadcrumb"],
            "quote": h["text"][:200],
        }
        for i, h in enumerate(hits)
    ]
    return {"ok": True, "context": context, "evidence": evidence,
            "parsed_document_id": parsed.id, "n_hits": len(hits)}



def ask(session: Session, paper_id: int, question: str, *, top_k: int = 6) -> dict:
    prepared = prepare_ask(session, paper_id, question, top_k=top_k)
    if not prepared["ok"]:
        return {"answer": prepared["reason"], "evidence": [],
                "parsed_document_id": prepared["parsed_document_id"]}
    chat_model = get_setting(session, KEY_CHAT_MODEL)
    answer = model_adapter.chat(
        [{"role": "system", "content": _SYSTEM},
         {"role": "user", "content": f"论文片段：\n{prepared['context']}\n\n问题：{question}"}],
        model=chat_model,
    )
    checked = check_citations(answer, prepared["evidence"])
    return {**checked, "candidate_evidence": prepared["evidence"],
            "parsed_document_id": prepared["parsed_document_id"]}


def ask_stream(session: Session, paper_id: int, question: str, *, top_k: int = 6):
    """SSE 事件序列生成器：evidence → token* → done。检索先做完再流式生成。"""
    import json as _json

    try:
        prepared = prepare_ask(session, paper_id, question, top_k=top_k)
    except RuntimeError as exc:
        yield f"event: error\ndata: {_json.dumps({'message': str(exc)}, ensure_ascii=False)}\n\n"
        yield "event: done\ndata: {}\n\n"
        return
    chat_model = get_setting(session, KEY_CHAT_MODEL)
    if not prepared["ok"]:
        yield f"event: evidence\ndata: {_json.dumps({'answer_override': prepared['reason'], 'evidence': [], 'parsed_document_id': prepared['parsed_document_id']}, ensure_ascii=False)}\n\n"
        yield "event: done\ndata: {}\n\n"
        return
    yield ("event: evidence\ndata: " + _json.dumps(
        {"evidence": [], "candidate_evidence": prepared["evidence"],
         "parsed_document_id": prepared["parsed_document_id"]}, ensure_ascii=False) + "\n\n")
    collected = []
    messages = [{"role": "system", "content": _SYSTEM},
                {"role": "user",
                 "content": f"论文片段：\n{prepared['context']}\n\n问题：{question}"}]
    try:
        for token in model_adapter.chat_stream(messages, model=chat_model):
            collected.append(token)
            yield f"data: {_json.dumps({'token': token}, ensure_ascii=False)}\n\n"
    except Exception as exc:  # noqa: BLE001 - 模型端点故障透明推送
        yield f"event: error\ndata: {_json.dumps({'message': str(exc)[:300]}, ensure_ascii=False)}\n\n"
        yield "event: done\ndata: {}\n\n"
        return
    checked = check_citations("".join(collected), prepared["evidence"])
    yield ("event: evidence\ndata: " + _json.dumps(
        {**checked, "answer_override": checked["answer"],
         "parsed_document_id": prepared["parsed_document_id"]}, ensure_ascii=False) + "\n\n")
    yield "event: done\ndata: {}\n\n"


def locate_quote(session: Session, chunk_id: int) -> dict:
    """Prefer distinctive body text in anchored pages; do not jump to a repeated heading."""
    import pymupdf

    from app.adapters.storage import BlobStore
    from app.adapters.citations import normalized_rect
    from app.core.config import get_settings
    from app.domain.models import DocumentVersion

    chunk = session.get(PaperChunk, chunk_id)
    if chunk is None:
        raise LookupError("chunk 不存在")
    parsed = session.get(ParsedDocument, chunk.parsed_document_id)
    pf_id = parsed.paper_file_id
    ver = session.query(DocumentVersion).filter(DocumentVersion.paper_file_id == pf_id).first()
    if ver is None or ver.file is None:
        raise LookupError("没有原始文件")
    path = BlobStore(get_settings().data_dir).resolve(ver.file.storage_path)

    lines = [re.sub(r"\s+", " ", line).strip() for line in chunk.text.splitlines() if line.strip()]
    probes = [line[:140] for line in lines if len(line) >= 30][:4]
    if not probes:
        probes = [re.sub(r"\s+", " ", chunk.text).strip()[:140]]
    doc = pymupdf.open(str(path))
    try:
        rects_by_page: list[dict] = []
        preferred = list(range(max(0, chunk.page_start - 1), min(doc.page_count, chunk.page_end)))
        neighbors = [p for p in [chunk.page_start - 2, chunk.page_end] if 0 <= p < doc.page_count and p not in preferred]
        for page_group in [preferred, neighbors]:
            for pno in page_group:
                page = doc[pno]
                for probe in probes:
                    hits = page.search_for(probe) if probe else []
                    if hits:
                        rects_by_page.append({"page": pno + 1, "rects": [normalized_rect(page, r) for r in hits[:6]]})
                        break
            if rects_by_page:
                break
        return {"chunk_id": chunk_id, "page_start": chunk.page_start,
                "paper_file_id": pf_id,
                "breadcrumb": chunk.breadcrumb, "quote": chunk.text[:200],
                "locations": rects_by_page}
    finally:
        doc.close()
