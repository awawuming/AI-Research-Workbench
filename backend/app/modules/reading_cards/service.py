"""Reading-card persistence and deterministic Markdown exports. No model calls."""
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.models import Paper, PaperChunk, ParsedDocument, ReadingCard, utcnow

FIELDS = {
    "problem": "解决的问题", "method": "核心方法", "objective": "学习目标与损失",
    "shapes": "张量形状与公式", "experiment": "关键实验证据",
    "limitations": "局限", "questions": "待查问题", "retelling": "我的复述",
}


class ConflictError(ValueError):
    pass


def get_paper(session: Session, paper_id: int) -> Paper:
    paper = session.get(Paper, paper_id)
    if paper is None or paper.deleted_at is not None:
        raise LookupError("论文不存在或已删除")
    return paper


def get_card(session: Session, paper_id: int) -> dict:
    get_paper(session, paper_id)
    card = session.get(ReadingCard, paper_id)
    return {
        "paper_id": paper_id, "notes": card.notes if card else {},
        "ai_drafts": card.ai_drafts if card else {},
        "ai_evidence": card.ai_evidence if card else {},
        "evidence": card.evidence if card else {},
        "review_date": card.review_date if card else None,
        "revision": card.revision if card else 0,
        "updated_at": card.updated_at.isoformat() if card else None,
    }


def save_card(session: Session, paper_id: int, body: dict) -> dict:
    # Lock the paper too so two first-time saves cannot race creating the card.
    paper = session.scalar(select(Paper).where(Paper.id == paper_id).with_for_update())
    if paper is None or paper.deleted_at is not None:
        raise LookupError("论文不存在或已删除")
    card = session.get(ReadingCard, paper_id)
    if body["revision"] != (card.revision if card else 0):
        raise ConflictError("阅读卡片已在其他窗口更新。请先复制当前内容，再重新打开加载最新版。")
    def snapshot(chunk_id):
        chunk = session.get(PaperChunk, chunk_id)
        if chunk is None or chunk.paper_id != paper_id:
            raise ValueError("证据块不属于这篇论文")
        parsed = session.get(ParsedDocument, chunk.parsed_document_id)
        return {
            "chunk_id": chunk.id, "parsed_document_id": parsed.id,
            "paper_file_id": parsed.paper_file_id,
            "page_start": chunk.page_start, "page_end": chunk.page_end,
            "breadcrumb": chunk.breadcrumb, "quote": chunk.text[:1200],
        }

    evidence = {}
    for field, refs in body["evidence"].items():
        snapshots = []
        for chunk_id in dict.fromkeys(refs):
            snapshots.append(snapshot(chunk_id))
        evidence[field] = snapshots
    ai_evidence = {}
    for field, refs in body["ai_evidence"].items():
        if len({r["index"] for r in refs}) != len(refs):
            raise ValueError("AI 草稿引用编号重复")
        ai_evidence[field] = [{**snapshot(ref["chunk_id"]), "index": ref["index"]} for ref in refs]
    if card is None:
        card = ReadingCard(paper_id=paper_id)
        session.add(card)
    card.notes = body["notes"]
    card.ai_drafts = body["ai_drafts"]
    card.ai_evidence = ai_evidence
    card.evidence = evidence
    card.review_date = body["review_date"]
    card.revision = body["revision"] + 1
    card.updated_at = utcnow()
    session.commit()
    return get_card(session, paper_id)


def paper_link(paper: Paper) -> str:
    if paper.doi:
        return "https://doi.org/" + quote(paper.doi, safe="/")
    if paper.arxiv_id:
        return "https://arxiv.org/abs/" + quote(paper.arxiv_id, safe="")
    return ""


def markdown_card(session: Session, paper_id: int) -> str:
    paper = get_paper(session, paper_id)
    card = get_card(session, paper_id)
    out = [f"# {paper.display_title}", "", f"论文链接：{paper_link(paper) or '未提供'}",
           f"复习日期：{card['review_date'] or '未设置'}", ""]
    for field, label in FIELDS.items():
        out += [f"## {label}", "", card["notes"].get(field) or "（未填写）", ""]
        for ref in card["evidence"].get(field, []):
            out += [f"证据：第 {ref['page_start']}–{ref['page_end']} 页；解析版本 {ref['parsed_document_id']}；文件 {ref['paper_file_id']}",
                    "", "> " + ref["quote"].replace("\n", "\n> "), ""]
        if card["ai_drafts"].get(field):
            out += ["### AI 草稿（未自动采纳）", "", card["ai_drafts"][field], ""]
            for ref in card["ai_evidence"].get(field, []):
                out += [f"[{ref['index']}] 第 {ref['page_start']}–{ref['page_end']} 页；解析版本 {ref['parsed_document_id']}；文件 {ref['paper_file_id']}",
                        "", "> " + ref["quote"].replace("\n", "\n> "), ""]
    return "\n".join(out)


def compare_cards(session: Session, paper_ids: list[int]) -> list[dict]:
    return [{"title": get_paper(session, pid).display_title,
             "url": paper_link(get_paper(session, pid)), **get_card(session, pid)}
            for pid in dict.fromkeys(paper_ids)]


def markdown_comparison(rows: list[dict]) -> str:
    def cell(value):
        return str(value or "未填写").replace("\\", "\\\\").replace("|", "\\|").replace("\r", "").replace("\n", "<br>")
    out = ["# 论文阅读对比", "", "仅比较自己填写的笔记；AI 草稿不自动纳入。", "",
           "| 论文 | " + " | ".join(FIELDS.values()) + " |",
           "| " + " | ".join(["---"] * (len(FIELDS) + 1)) + " |"]
    for row in rows:
        title = cell(row["title"])
        if row["url"]:
            title = f"[{title.replace('[', r'\[').replace(']', r'\]')}]({row['url']})"
        out.append("| " + title + " | " + " | ".join(cell(row["notes"].get(f)) for f in FIELDS) + " |")
    return "\n".join(out) + "\n"
