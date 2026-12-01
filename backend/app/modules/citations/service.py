"""Local bibliography matching. A matched paper is not a verified supporting passage."""
import re
import unicodedata
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.adapters import citations
from app.adapters.storage import BlobStore
from app.core.config import get_settings
from app.domain.models import DocumentVersion, Paper, PaperFile


def source_file(session: Session, paper_id: int, file_id: int | None = None):
    paper = session.get(Paper, paper_id)
    if paper is None or paper.deleted_at is not None:
        raise LookupError('论文不存在或已删除')
    stmt = select(DocumentVersion).where(DocumentVersion.paper_id == paper_id)
    stmt = stmt.where(DocumentVersion.paper_file_id == file_id) if file_id else stmt.where(DocumentVersion.is_current.is_(True))
    version = session.scalar(stmt.order_by(DocumentVersion.id.desc()))
    file = session.get(PaperFile, version.paper_file_id) if version and version.paper_file_id else None
    if file is None:
        raise LookupError('这篇论文还没有 PDF，请先导入文件')
    path = BlobStore(get_settings().data_dir).resolve(file.storage_path)
    if not path.exists():
        raise LookupError('原始 PDF 不可用，请检查文件或恢复备份')
    return file, path


def source_document(session: Session, paper_id: int, file_id: int | None = None):
    file, path = source_file(session, paper_id, file_id)
    return file, citations.extract(str(path), file.sha256)


def citation_page(session: Session, paper_id: int, page: int, file_id: int | None):
    file, doc = source_document(session, paper_id, file_id)
    if page > doc['page_count']:
        raise ValueError('页码超出论文范围')
    return {'paper_file_id': file.id, 'page_count': doc['page_count'],
            'markers': [m for m in doc['markers'] if m['page'] == page],
            'references': doc['references'], 'warnings': doc['warnings']}


def normalize(value: str) -> str:
    value = unicodedata.normalize('NFKD', value).casefold()
    return ' '.join(re.findall(r'[a-z0-9\u4e00-\u9fff]+', value))


def match_reference(session: Session, source_paper_id: int, entry: dict) -> list[dict]:
    papers = session.scalars(select(Paper).options(selectinload(Paper.metadata_row), selectinload(Paper.versions))
                             .where(Paper.deleted_at.is_(None), Paper.id != source_paper_id)).all()
    matches = []
    ref_text = normalize(entry['text'])
    for paper in papers:
        title = paper.metadata_row.title if paper.metadata_row and paper.metadata_row.title else paper.display_title
        basis = None
        if entry.get('doi') and paper.doi and entry['doi'].casefold() == paper.doi.casefold():
            basis = 'doi'
        elif (entry.get('arxiv_id') and paper.arxiv_id
              and entry['arxiv_id'] == re.sub(r'v\d+$', '', paper.arxiv_id)):
            basis = 'arxiv'
        else:
            normalized_title = normalize(title)
            words = set(normalized_title.split()) - {'a', 'an', 'the', 'of', 'for', 'in', 'and', 'to', 'with'}
            # Titles are suggestions, requiring explicit confirmation even for a unique result.
            if len(words) >= 4:
                coverage = len(words & set(ref_text.split())) / len(words)
                if normalized_title in ref_text or coverage >= .9:
                    basis = 'title'
        if basis:
            current = next((v for v in paper.versions if v.is_current and v.paper_file_id), None)
            matches.append({'paper_id': paper.id, 'title': title, 'basis': basis,
                            'paper_file_id': current.paper_file_id if current else None,
                            'url': ('https://doi.org/' + quote(paper.doi, safe='/') if paper.doi else
                                    'https://arxiv.org/abs/' + quote(paper.arxiv_id, safe='') if paper.arxiv_id else None)})
    # Identifier matches take priority over title suggestions, without hiding conflicts between identifiers.
    exact = [m for m in matches if m['basis'] in ('doi', 'arxiv')]
    return exact or matches[:12]


def resolve(session: Session, paper_id: int, file_id: int, marker_id: str, number: int) -> dict:
    file, doc = source_document(session, paper_id, file_id)
    marker = next((m for m in doc['markers'] if m['id'] == marker_id), None)
    if marker is None or (number not in marker['numbers'] and not (number == 0 and not marker['numbers'])):
        raise ValueError('引用位置与编号不匹配，请重新点击正文引用')
    entries = [e for e in doc['references'] if e['number'] == number]
    base = {'source_paper_id': paper_id, 'source_file_id': file.id, 'marker': marker, 'number': number,
            'matches': [], 'reference': entries[0] if len(entries) == 1 else None}
    if len(entries) != 1:
        return {**base, 'status': 'unresolved', 'message': '未唯一识别这处引用的参考文献，请对照文末列表核对。'}
    matches = match_reference(session, paper_id, entries[0])
    exact = len(matches) == 1 and matches[0]['basis'] in ('doi', 'arxiv') and not marker.get('ambiguous')
    return {**base, 'matches': matches, 'status': 'matched' if exact else 'confirm' if matches else 'missing',
            'message': '已依据标识符匹配文献；相关段落仍需检索和核对。' if exact else
                       '请确认目标论文，标题匹配不代表引用关系已经核实。' if matches else
                       '文献库中未匹配到此参考文献。可打开原文链接，导入 PDF 后重试。'}
