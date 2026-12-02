"""元数据服务（ARCHITECTURE 模块 2）。

查询链路（TECH-RESEARCH §2.2）：
  已知 arXiv ID → arXiv API(high)；已知 DOI → Crossref(high)；引用数 → OpenAlex；
  均无 → PDF 启发式标题 → OpenAlex/Crossref 标题检索(medium，需相似度校验)。

合并优先级（DATA-MODEL §4.9）：manual/locked > api-high > api-medium > heuristic。
低置信外部命中只写 suggested_fields，永不直接覆盖。
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.adapters.metadata_providers.base import ProviderResult
from app.adapters.parsers import pymupdf_adapter
from app.adapters.storage import BlobStore
from app.core.config import get_settings
from app.domain import identifiers
from app.domain.models import (
    DocumentVersion,
    Paper,
    PaperMetadata,
    ProcessingJob,
    utcnow,
)

# 字段置信度排序（值大者可覆盖值小者）
_RANK = {
    ("manual", None): 5,
    ("crossref", "high"): 3,
    ("arxiv", "high"): 3,
    ("openalex", "high"): 3,
    ("crossref", "medium"): 2,
    ("openalex", "medium"): 2,
    ("heuristic", "low"): 1,
}

_TEXT_FIELDS = [
    "title",
    "authors",
    "year",
    "venue",
    "venue_type",
    "volume",
    "issue",
    "pages",
    "abstract",
    "keywords",
]


def ensure_metadata_row(session: Session, paper_id: int) -> PaperMetadata:
    """取（或惰性创建）论文的元数据行。"""
    meta = (
        session.query(PaperMetadata).filter(PaperMetadata.paper_id == paper_id).first()
    )
    if meta is None:
        meta = PaperMetadata(paper_id=paper_id)
        session.add(meta)
        session.flush()
    return meta


def _rank(source: str, confidence: str) -> int:
    return _RANK.get((source, confidence), 0)


def guess_language(text: str) -> str | None:
    if not text:
        return None
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    letters = len(re.findall(r"[A-Za-z]", text))
    total = cjk + letters
    if total < 20:
        return None
    return "zh" if cjk / total > 0.25 else "en"


def _title_similarity(a: str, b: str) -> float:
    """字符级 Jaccard（简化够用；P2 可换更严格算法）。"""
    sa = set(re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", a.lower()))
    sb = set(re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", b.lower()))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def _normalized_title(text: str) -> str:
    # \W 在 Unicode 模式下保留 CJK 等文字，去掉标点/空格/下划线
    return re.sub(r"[\W_]+", "", (text or "").lower())


def _title_matches(candidate: str, hint: str) -> bool:
    """标题降级链只接受归一化后完全一致的标题。

    相似但不同的论文（例如两篇主题不同的 self-supervised survey）在 0.75~0.95
    的模糊区间会互相误配；大小写/标点差异由归一化吸收即可。
    """
    a, b = _normalized_title(candidate), _normalized_title(hint)
    return bool(a) and a == b


def _current_file_path(session: Session, paper: Paper) -> str | None:
    ver = (
        session.query(DocumentVersion)
        .filter(
            DocumentVersion.paper_id == paper.id, DocumentVersion.is_current.is_(True)
        )
        .first()
    )
    if ver is None or ver.file is None:
        return None
    path = BlobStore(get_settings().data_dir).resolve(ver.file.storage_path)
    return str(path) if path.exists() else None


def _current_filename(session: Session, paper: Paper) -> str | None:
    ver = (
        session.query(DocumentVersion)
        .filter(
            DocumentVersion.paper_id == paper.id, DocumentVersion.is_current.is_(True)
        )
        .first()
    )
    return ver.file.original_filename if ver is not None and ver.file else None


def collect_candidates(session: Session, paper: Paper) -> tuple[list, dict]:
    """执行查询链路，返回 (结果列表, 上下文{identifiers, first_pages, heuristic_title})。"""
    from app.adapters.metadata_providers import arxiv, crossref, openalex

    settings = get_settings()
    ctx = {
        "doi": paper.doi,
        "arxiv_id": paper.arxiv_id,
        "first_pages": "",
        "heuristic_title": None,
    }
    results: list = []

    path = _current_file_path(session, paper)
    if path:
        text = pymupdf_adapter.extract_first_pages_text(path)
        ctx["first_pages"] = text
        ids = identifiers.extract_identifiers(text)
        ctx["doi"] = ctx["doi"] or ids["doi"]
        ctx["arxiv_id"] = ctx["arxiv_id"] or ids["arxiv_id"]
        if text:
            try:
                ctx["heuristic_title"] = pymupdf_adapter.extract_heuristic_title(path)
            except Exception:  # noqa: BLE001 - 启发式失败不致命
                pass

    if ctx["arxiv_id"]:
        try:
            r = arxiv.fetch_by_id(settings, ctx["arxiv_id"])
            if r:
                results.append(r)
        except Exception:  # noqa: BLE001 - 单个 provider 失败不影响链路
            pass

    if ctx["doi"]:
        try:
            r = crossref.fetch_by_doi(settings, ctx["doi"])
            if r:
                results.append(r)
        except Exception:  # noqa: BLE001
            pass

    # 标题降级链：无任何标识符命中时才走（避免错配）
    if not results and ctx["heuristic_title"] and len(ctx["heuristic_title"]) >= 15:
        hint = ctx["heuristic_title"]
        try:
            for r in openalex.search_by_title(settings, hint):
                if _title_matches(r.fields.get("title", ""), hint):
                    results.append(r)
                    break
        except Exception:  # noqa: BLE001
            pass
        if not results:
            try:
                for r in crossref.search_by_title(settings, hint):
                    if _title_matches(r.fields.get("title", ""), hint):
                        results.append(r)
                        break
            except Exception:  # noqa: BLE001
                pass

    # 引用数补全：有 DOI 就查 OpenAlex（即使前面已有命中）
    if ctx["doi"]:
        try:
            cc = openalex.fetch_citation_count(settings, ctx["doi"])
            if cc is not None:
                results.append(
                    ProviderResult(
                        source="openalex",
                        confidence="high",
                        fields={"citation_count": cc},
                    )
                )
        except Exception:  # noqa: BLE001
            pass

    return results, ctx


def merge_results(session: Session, paper: Paper, results: list, ctx: dict) -> None:
    """把提供方结果按优先级合并进 PaperMetadata（外部永不覆盖 manual/locked）。"""
    meta = ensure_metadata_row(session, paper.id)
    now = utcnow().isoformat()

    def apply(field: str, value, source: str, confidence: str) -> None:
        if value is None or (isinstance(value, str) and not value.strip()):
            return
        if field in (meta.locked_fields or []):
            return
        prov = meta.field_provenance or {}
        cur_prov = prov.get(field, {})
        if cur_prov.get("source") == "manual":
            return

        # 引用数：只增更新+历史，不参与置信度排序
        if field == "citation_count":
            if meta.citation_count != value:
                meta.citation_history = list(meta.citation_history or []) + [
                    {"value": value, "fetched_at": now, "source": source}
                ]
                meta.citation_count = value
            prov[field] = {
                "source": source,
                "confidence": confidence,
                "fetched_at": now,
            }
            meta.field_provenance = dict(prov)  # 新对象：确保 SQLAlchemy 检测到变更
            return

        current = getattr(meta, field, None)
        new_rank, cur_rank = (
            _rank(source, confidence),
            _rank(cur_prov.get("source", ""), cur_prov.get("confidence", "")),
        )
        if current is None or (current == [] and field == "keywords"):
            setattr(meta, field, value)
            prov[field] = {
                "source": source,
                "confidence": confidence,
                "fetched_at": now,
            }
        elif new_rank > cur_rank:
            # 旧值移入 suggested（保留最近一次被覆盖值，可人工找回）
            sugg = dict(meta.suggested_fields or {})
            sugg[field] = {"value": current, "from": cur_prov}
            meta.suggested_fields = sugg
            setattr(meta, field, value)
            prov[field] = {
                "source": source,
                "confidence": confidence,
                "fetched_at": now,
            }
        else:
            sugg = dict(meta.suggested_fields or {})
            sugg[field] = {
                "value": value,
                "from": {"source": source, "confidence": confidence},
            }
            meta.suggested_fields = sugg
        meta.field_provenance = dict(prov)

    # 启发式标题先落（rank 最低，可被 API 结果覆盖）
    if ctx.get("heuristic_title"):
        apply("title", ctx["heuristic_title"], "heuristic", "low")

    for r in sorted(results, key=lambda x: _rank(x.source, x.confidence), reverse=True):
        for field, value in r.fields.items():
            apply(field, value, r.source, r.confidence)
        # arXiv 特有：categories → keywords；venue_type=preprint
        if r.source == "arxiv":
            if r.extra.get("categories") and not meta.keywords:
                apply("keywords", r.extra["categories"], "arxiv", "high")
            apply("venue_type", "preprint", "arxiv", "high")

    # 语言探测
    if not meta.language and ctx.get("first_pages"):
        lang = guess_language(ctx["first_pages"])
        if lang:
            meta.language = lang
            paper.language = lang

    # 同步 display_title（仅当还是占位名：自动占位/等于导入文件名主干时）
    if meta.title:
        fname = _current_filename(session, paper)
        stem = fname.rsplit(".", 1)[0] if fname and "." in fname else None
        if paper.display_title.startswith("未命名") or (
            stem and paper.display_title == stem
        ):
            paper.display_title = meta.title

    # 回填标识符（从 PDF 里识别出的）——若与库内其他论文撞标识符，给可读的重复告警（R11）
    from sqlalchemy import select as _select

    if paper.doi is None and ctx.get("doi"):
        dup = session.scalar(
            _select(Paper).where(
                Paper.doi == ctx["doi"],
                Paper.id != paper.id,
                Paper.deleted_at.is_(None),
            )
        )
        if dup is not None:
            raise RuntimeError(
                f"识别出的 DOI 已存在于库内论文 #{dup.id}（{dup.display_title[:40]}）——"
                f"疑似同一篇论文，请在库里确认后合并/忽略"
            )
        paper.doi = ctx["doi"]
    if paper.arxiv_id is None and ctx.get("arxiv_id"):
        dup = session.scalar(
            _select(Paper).where(
                Paper.arxiv_id == ctx["arxiv_id"],
                Paper.id != paper.id,
                Paper.deleted_at.is_(None),
            )
        )
        if dup is not None:
            raise RuntimeError(
                f"识别出的 arXiv ID 已存在于库内论文 #{dup.id}（{dup.display_title[:40]}）——"
                f"疑似同一篇论文，请在库里确认后合并/忽略"
            )
        paper.arxiv_id = ctx["arxiv_id"]

    session.flush()


def run_metadata_job(session: Session, job: ProcessingJob, progress) -> None:
    """metadata 任务入口（由 jobs runner 调度）。progress(pct, stage)。"""
    paper = session.get(Paper, job.entity_id)
    if paper is None:
        raise RuntimeError(f"paper {job.entity_id} 不存在")

    progress(5, "读取文件")
    progress(20, "识别标识符")
    results, ctx = collect_candidates(session, paper)

    progress(60, "查询外部元数据完成")
    merge_results(session, paper, results, ctx)

    progress(90, "保存")
    session.commit()
    progress(100, "完成")


def refresh_suggestions(
    session: Session, paper_id: int, field: str, action: str
) -> dict:
    """采纳/拒绝 suggested_fields 中的影子值。"""
    meta = ensure_metadata_row(session, paper_id)
    sugg = dict(meta.suggested_fields or {})
    entry = sugg.pop(field, None)
    meta.suggested_fields = sugg
    if entry is None:
        raise LookupError("该字段没有待确认建议")
    if action == "accept":
        value = entry.get("value")
        src = (entry.get("from") or {}).get("source", "openalex")
        conf = (entry.get("from") or {}).get("confidence", "medium")
        prov = meta.field_provenance or {}
        setattr(meta, field, value)
        prov[field] = {
            "source": src,
            "confidence": conf,
            "fetched_at": utcnow().isoformat(),
        }
        meta.field_provenance = prov
        if field == "title":
            paper = session.get(Paper, paper_id)
            if paper and paper.display_title.startswith("未命名"):
                paper.display_title = value
    session.commit()
    return {"field": field, "action": action}
