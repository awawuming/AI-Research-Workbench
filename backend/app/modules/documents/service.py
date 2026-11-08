"""文献导入与文件管理（ARCHITECTURE 模块 1）。

边界（import-linter 强制）：不得 import 任何 AI/解析/检索/任务/组织模块。
任务派发由 API 路由层完成（编排点）。
"""
from __future__ import annotations

from dataclasses import dataclass

import pymupdf
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.adapters.parsers import pymupdf_adapter
from app.adapters.storage import BlobStore
from app.core.config import get_settings
from app.domain import identifiers
from app.domain.models import (
    DocumentVersion,
    Paper,
    PaperFile,
    utcnow,
)


@dataclass
class ImportItem:
    filename: str
    kind: str          # imported | duplicate_file | failed | new_version
    paper_id: int | None = None
    message: str | None = None


class DuplicatePaperError(Exception):
    def __init__(self, paper_id: int, field: str):
        self.paper_id = paper_id
        self.field = field
        super().__init__(f"标识符已存在（paper_id={paper_id}, field={field}）")


def _clean_stem(filename: str) -> str:
    stem = filename.rsplit(".", 1)[0].strip()
    return stem or "未命名论文"


def import_file(
    session: Session, workspace_id: int, filename: str, content: bytes, *, on_duplicate: str = "skip",
    target_paper_id: int | None = None,
) -> ImportItem:
    """导入一个 PDF 文件。

    on_duplicate: skip=报告重复；new_version=作为同一论文的新版本。
    target_paper_id: 显式指定挂到已有论文（上传新版本入口）。
    """
    settings = get_settings()
    store = BlobStore(settings.data_dir)
    sha = None

    # 1) 内容校验：必须能作为 PDF 打开（拒绝静默入库损坏文件）
    try:
        with pymupdf.open(stream=content, filetype="pdf") as doc:
            if doc.needs_pass:
                return ImportItem(filename, "failed", message="PDF 已加密，暂不支持")
            page_count = doc.page_count
            has_text_layer = any(
                len(doc[i].get_text("text").strip()) >= 30 for i in range(min(page_count, 2))
            )
    except Exception as exc:  # noqa: BLE001
        return ImportItem(filename, "failed", message=f"无法解析的 PDF: {exc}")

    # 2) 精确去重：同一物理文件
    import hashlib

    sha = hashlib.sha256(content).hexdigest()
    existing_file = session.scalar(select(PaperFile).where(PaperFile.sha256 == sha))
    if existing_file is not None:
        ver = session.scalar(
            select(DocumentVersion).where(DocumentVersion.paper_file_id == existing_file.id)
        )
        return ImportItem(
            filename, "duplicate_file",
            paper_id=ver.paper_id if ver else None,
            message=f"与库内文件相同（sha256 前 8 位 {sha[:8]}）",
        )

    # 3) 挂载目标：新论文 or 已有论文的新版本
    if target_paper_id is not None:
        paper = session.get(Paper, target_paper_id)
        if paper is None or paper.deleted_at is not None:
            return ImportItem(filename, "failed", message="目标论文不存在或已删除")
    else:
        paper = Paper(workspace_id=workspace_id, display_title=_clean_stem(filename))
        session.add(paper)
        session.flush()  # 拿 paper.id

    # 4) 落盘 + 建记录（blob 只读，永不修改）
    _, rel = store.put_bytes(content)
    pf = PaperFile(
        sha256=sha,
        original_filename=filename,
        size_bytes=len(content),
        page_count=page_count,
        has_text_layer=has_text_layer,
        storage_path=rel,
    )
    session.add(pf)
    session.flush()

    if target_paper_id is not None:
        max_no = session.scalar(
            select(DocumentVersion.version_no)
            .where(DocumentVersion.paper_id == paper.id)
            .order_by(DocumentVersion.version_no.desc())
            .limit(1)
        ) or 0
        version_no = max_no + 1
        session.query(DocumentVersion).filter(
            DocumentVersion.paper_id == paper.id, DocumentVersion.is_current.is_(True)
        ).update({"is_current": False})
        session.add(DocumentVersion(
            paper_id=paper.id, version_no=version_no, label=f"v{version_no}",
            paper_file_id=pf.id, is_current=True, origin="replace",
        ))
        kind = "new_version"
    else:
        version_no = 1
        session.add(DocumentVersion(
            paper_id=paper.id, version_no=1, label="v1", paper_file_id=pf.id,
            is_current=True, origin="import",
        ))
        kind = "imported"
    session.flush()
    return ImportItem(filename, kind, paper_id=paper.id)


def import_identifier(session: Session, workspace_id: int, raw: str) -> ImportItem:
    """通过 DOI / arXiv ID / 链接导入（无文件的元数据条目）。"""
    try:
        ids = identifiers.parse_identifier_input(raw)
    except ValueError as exc:
        return ImportItem(raw, "failed", message=str(exc))
    existing = session.scalar(
        select(Paper).where(
            (Paper.doi == ids["doi"]) | (Paper.arxiv_id == ids["arxiv_id"]),
            Paper.deleted_at.is_(None),
        )
    )
    if existing is not None and (ids["doi"] or ids["arxiv_id"]):
        if (ids["doi"] and existing.doi == ids["doi"]) or (
            ids["arxiv_id"] and existing.arxiv_id == ids["arxiv_id"]
        ):
            return ImportItem(
                raw, "duplicate_file", paper_id=existing.id,
                message=f"库内已存在该标识符（paper_id={existing.id}）",
            )
    display = f"未命名（{'doi:' + ids['doi'] if ids['doi'] else 'arXiv:' + ids['arxiv_id']}）"
    paper = Paper(
        workspace_id=workspace_id,
        display_title=display,
        doi=ids["doi"],
        arxiv_id=ids["arxiv_id"],
    )
    session.add(paper)
    session.flush()
    return ImportItem(raw, "imported", paper_id=paper.id)


def new_version_from_file(session: Session, paper_id: int, filename: str, content: bytes) -> ImportItem:
    """为已有论文上传新文件版本（旧版本保留，DATA-MODEL §4.4）。"""
    return import_file(
        session, paper.workspace_id if (paper := session.get(Paper, paper_id)) else 0,
        filename, content, on_duplicate="skip", target_paper_id=paper_id,
    )


def soft_delete(session: Session, paper_id: int) -> bool:
    paper = session.get(Paper, paper_id)
    if paper is None or paper.deleted_at is not None:
        return False
    paper.deleted_at = utcnow()
    session.commit()
    return True


def restore(session: Session, paper_id: int) -> bool:
    paper = session.get(Paper, paper_id)
    if paper is None or paper.deleted_at is None:
        return False
    paper.deleted_at = None
    session.commit()
    return True


def update_paper(session: Session, paper_id: int, **fields) -> Paper:
    paper = session.get(Paper, paper_id)
    if paper is None:
        raise LookupError("paper 不存在")
    allowed = {"display_title", "status", "starred"}
    for k, v in fields.items():
        if k in allowed and v is not None:
            setattr(paper, k, v)
    session.commit()
    session.refresh(paper)
    return paper


def get_paper_or_404(session: Session, paper_id: int, *, include_deleted: bool = False) -> Paper:
    paper = (
        session.query(Paper)
        .options(selectinload(Paper.topics))
        .filter(Paper.id == paper_id)
        .first()
    )
    if paper is None or (paper.deleted_at is not None and not include_deleted):
        raise LookupError("paper 不存在")
    return paper


def open_blob_path(session: Session, paper_id: int) -> str | None:
    """当前版本的原始文件绝对路径（供下载/预览）。"""
    settings = get_settings()
    ver = session.scalar(
        select(DocumentVersion)
        .where(DocumentVersion.paper_id == paper_id, DocumentVersion.is_current.is_(True))
        .limit(1)
    )
    if ver is None or ver.file is None:
        return None
    store = BlobStore(settings.data_dir)
    path = store.resolve(ver.file.storage_path)
    return str(path) if path.exists() else None
