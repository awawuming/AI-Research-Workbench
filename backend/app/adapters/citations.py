"""Numbered-citation extraction from immutable PDFs. No network/model calls."""
from copy import deepcopy
from functools import lru_cache
import re

import pymupdf

from app.adapters.parsers.pymupdf_pipeline import _detect_two_column

MARKER = re.compile(r"\[(\d{1,4}(?:\s*[,，;；–—-]\s*\d{1,4})*)\]")
ENTRY = re.compile(r"^\s*(?:\[(\d{1,4})\]\s*|(\d{1,4})[.)]\s+)(.*)$")
HEADING = re.compile(r"^(?:\d+[.\s]+)?(?:references|bibliography|参考文献)\s*$", re.I)
STOP = re.compile(r"^(?:appendix|supplementary material|附录)(?:\s|$)", re.I)


def expand_numbers(value: str) -> list[int]:
    result = []
    for part in re.split(r"[,，;；]", value):
        ends = re.split(r"[–—-]", part.strip())
        if len(ends) == 1 and ends[0].isdigit():
            result.append(int(ends[0]))
        elif len(ends) == 2 and all(e.isdigit() for e in ends):
            start, end = map(int, ends)
            if 0 < start <= end <= start + 19:
                result.extend(range(start, end + 1))
        if len(result) > 20:
            return []
    return list(dict.fromkeys(n for n in result if n > 0))


def identifiers(text: str) -> dict:
    flat = re.sub(r"\s+", " ", text)
    doi = re.search(r"10\.\d{4,9}/[^\s<>\"\]}]+", flat, re.I)
    arxiv = re.search(r"(?:arxiv\s*:\s*|arxiv\.org/(?:abs|pdf)/)(\d{4}\.\d{4,5})(?:v\d+)?", flat, re.I)
    return {"doi": doi.group().rstrip(".,;)").lower() if doi else None,
            "arxiv_id": arxiv.group(1) if arxiv else None}


def normalized_rect(page, rect) -> list[float]:
    # PyMuPDF text coordinates are unrotated; PDF.js renders page rotation.
    r = pymupdf.Rect(rect) * page.rotation_matrix
    bounds = page.rect
    return [round(max(0, min(1, n)), 6) for n in (
        r.x0 / bounds.width, r.y0 / bounds.height,
        r.x1 / bounds.width, r.y1 / bounds.height)]


@lru_cache(maxsize=12)
def _extract(path: str, sha256: str) -> dict:
    """Cache by immutable file identity, not paper ID or mutable current-version state."""
    entries = []
    markers = []
    in_references = False
    current = None
    warnings = []
    with pymupdf.open(path) as doc:
        for pno, page in enumerate(doc):
            blocks = [b for b in page.get_text('dict')['blocks'] if b.get('type') == 0]
            two_columns = _detect_two_column(page)
            blocks.sort(key=lambda b: (
                int(b['bbox'][0] >= page.rect.width * .42) if two_columns else 0,
                round(b['bbox'][1] / 4), b['bbox'][0]))
            for bi, block in enumerate(blocks):
                lines = block.get('lines', [])
                paragraph = ' '.join(''.join(s['text'] for s in ln['spans']) for ln in lines)
                for li, line in enumerate(lines):
                    text = ''.join(s['text'] for s in line['spans']).strip()
                    if HEADING.fullmatch(text):
                        in_references = True
                        current = None
                        continue
                    if in_references:
                        if STOP.match(text):
                            in_references = False
                            current = None
                            continue
                        entry = ENTRY.match(text)
                        if entry:
                            current = {'number': int(entry.group(1) or entry.group(2)), 'text': text,
                                       'page': pno + 1, 'rects': [normalized_rect(page, line['bbox'])]}
                            entries.append(current)
                        elif current and text and not text.isdigit() and len(current['text']) < 8000:
                            current['text'] += '\n' + text
                        continue
                    for mi, match in enumerate(MARKER.finditer(text)):
                        numbers = expand_numbers(match.group(1))
                        if not numbers:
                            continue
                        rects = page.search_for(match.group(), clip=pymupdf.Rect(line['bbox']))
                        # Keep only the occurrence at this text offset, not every repeated [1] in the line.
                        occurrence = sum(1 for earlier in MARKER.finditer(text[:match.start()])
                                         if earlier.group() == match.group())
                        chosen = rects[occurrence:occurrence + 1]
                        if chosen:
                            offset = sum(len(''.join(s['text'] for s in earlier['spans'])) + 1 for earlier in lines[:li])
                            start = max(0, offset + match.start() - 1000)
                            end = offset + match.end() + 1000
                            markers.append({'id': f'{pno + 1}:{bi}:{li}:{mi}', 'page': pno + 1,
                                            'label': match.group(), 'numbers': numbers,
                                            'rects': [normalized_rect(page, r) for r in chosen],
                                            'context': paragraph[start:end]})
        if not entries:
            warnings.append('未识别到编号参考文献列表；本阶段支持 [1]、[1,2]、[1–3]，作者—年份格式暂未支持。')
        duplicates = {e['number'] for e in entries if sum(x['number'] == e['number'] for x in entries) > 1}
        if duplicates:
            warnings.append('参考文献编号重复，需要人工核对，系统不会自动选择重复条目。')
        for entry in entries:
            entry.update(identifiers(entry['text']))
        return {'page_count': len(doc), 'references': entries, 'markers': markers, 'warnings': warnings}


def extract(path: str, sha256: str) -> dict:
    return deepcopy(_extract(path, sha256))
