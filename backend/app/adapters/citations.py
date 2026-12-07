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
AUTHOR_GROUP = re.compile(r'\([^()]{2,160}\b(?:19|20)\d{2}[a-z]?[^()]{0,40}\)')
AUTHOR_NARRATIVE = re.compile(r"[A-Z][A-Za-z’'-]+(?:\s+et\s+al\.?|\s+and\s+[A-Z][A-Za-z’'-]+)?\s*\((?:19|20)\d{2}[a-z]?\)")
AUTHOR_QUERY = re.compile(r"([A-Z][A-Za-z’'-]+)(?:\s+(?:et\s+al\.?|and\s+[A-Z][A-Za-z’'-]+))?\s*,?\s*\(?((?:19|20)\d{2}[a-z]?)")
AUTHOR_ENTRY = re.compile(r"^[A-Z][A-Za-z’'-]+(?:,|\s+[A-Z](?:\.|[a-z]))")


def expand_numbers(value: str) -> list[int]:
    result = []
    for part in re.split(r"[,，;；]", value):
        ends = [n.strip() for n in re.split(r"[–—-]", part.strip())]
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


def _wrapped_group(page, left_line, right_line, left: str, right: str) -> dict | None:
    """Join one numeric marker across adjacent lines of the same text block."""
    start, end = left.rfind('['), right.find(']')
    if start < 0 or end < 0:
        return None
    tail, head = left[start:], right[:end + 1]
    label = f'{tail} {head}'
    match = MARKER.fullmatch(label)
    if not match or not (numbers := expand_numbers(match.group(1))):
        return None
    # Text extraction can group table cells or columns into one block. Only
    # join horizontally overlapping, consecutive left-to-right physical lines.
    a, b = pymupdf.Rect(left_line['bbox']), pymupdf.Rect(right_line['bbox'])
    if (min(left_line['dir'][0], right_line['dir'][0]) < .99
            or min(a.x1, b.x1) <= max(a.x0, b.x0)
            or not 0 < b.y0 - a.y0 <= 1.8 * max(a.height, b.height)):
        return None
    first = page.search_for(tail, clip=a)
    second = page.search_for(head, clip=b)
    if not first or not second:
        return None
    return {'label': label, 'numbers': numbers,
            'rects': [normalized_rect(page, first[-1]), normalized_rect(page, second[0])]}


@lru_cache(maxsize=12)
def _extract(path: str, sha256: str) -> dict:
    """Cache by immutable file identity, not paper ID or mutable current-version state."""
    entries = []
    markers = []
    in_references = False
    numbered_references = False
    current = None
    warnings = []
    with pymupdf.open(path) as doc:
        for pno, page in enumerate(doc):
            blocks = [b for b in page.get_text('dict')['blocks'] if b.get('type') == 0]
            two_columns = _detect_two_column(page)
            blocks.sort(key=lambda b: (
                int(b['bbox'][0] >= page.cropbox.width * .42) if two_columns else 0,
                round(b['bbox'][1] / 4), b['bbox'][0]))
            for bi, block in enumerate(blocks):
                lines = block.get('lines', [])
                raw_lines = [''.join(s['text'] for s in ln['spans']) for ln in lines]
                paragraph = ' '.join(raw_lines)
                next_offset = 0
                for li, line in enumerate(lines):
                    raw = raw_lines[li]
                    text = raw.strip()
                    offset = next_offset + len(raw) - len(raw.lstrip())
                    next_offset += len(raw) + 1
                    if HEADING.fullmatch(text):
                        in_references = True
                        numbered_references = False
                        current = None
                        continue
                    if in_references:
                        if STOP.match(text):
                            in_references = False
                            current = None
                            continue
                        entry = ENTRY.match(text)
                        # A line-wrapped publication year (e.g. '2018. 1, 4')
                        # is not a new decimal item in the middle of a bibliography.
                        if (entry and entry.group(2) and current
                                and 1900 <= int(entry.group(2)) <= 2099
                                and int(entry.group(2)) != current['number'] + 1):
                            entry = None
                        if entry:
                            numbered_references = True
                            current = {'number': int(entry.group(1) or entry.group(2)), 'text': text,
                                       'page': pno + 1, 'rects': [normalized_rect(page, line['bbox'])]}
                            entries.append(current)
                        elif (not numbered_references and (li == 0 or current is None) and AUTHOR_ENTRY.match(text)
                              and re.search(r'\b(?:19|20)\d{2}[a-z]?\b', paragraph)):
                            current = {'number': 0, 'style': 'author-year', 'text': text,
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
                            start = max(0, offset + match.start() - 1000)
                            end = offset + match.end() + 1000
                            markers.append({'id': f'{pno + 1}:{bi}:{li}:{mi}', 'page': pno + 1,
                                            'label': match.group(), 'numbers': numbers,
                                            'rects': [normalized_rect(page, r) for r in chosen],
                                            'context': paragraph[start:end]})
                    if li + 1 < len(lines) and '[' in text and not text.endswith(']'):
                        wrapped = _wrapped_group(page, line, lines[li + 1], text, raw_lines[li + 1].strip())
                        if wrapped:
                            at = offset + text.rfind('[')
                            markers.append({**wrapped, 'id': f'{pno + 1}:{bi}:{li}:w', 'page': pno + 1,
                                            'context': paragraph[max(0, at - 1000):at + len(wrapped['label']) + 1000]})
                    for ai, match in enumerate(list(AUTHOR_GROUP.finditer(text)) + list(AUTHOR_NARRATIVE.finditer(text))):
                        queries = AUTHOR_QUERY.findall(match.group())
                        if not queries:
                            continue
                        hits = page.search_for(match.group(), clip=pymupdf.Rect(line['bbox']))
                        if hits:
                            markers.append({'id': f'{pno + 1}:{bi}:{li}:a{ai}', 'page': pno + 1,
                                'label': match.group(), 'numbers': [], 'style': 'author-year', '_queries': queries,
                                'rects': [normalized_rect(page, hits[0])], 'context': paragraph[:2400]})
        used = {e['number'] for e in entries if e['number']}
        next_number = 1
        for entry in entries:
            if not entry['number']:
                while next_number in used:
                    next_number += 1
                entry['number'] = next_number; used.add(next_number)
        for marker in markers:
            if '_queries' not in marker:
                continue
            labels = {}; ambiguous = False
            for author, year in marker.pop('_queries'):
                matches = [entry for entry in entries
                    if re.search(r'\b' + re.escape(author) + r'\b', entry['text'][:180], re.I)
                    and re.search(r'\b' + re.escape(year) + r'\b', entry['text'])]
                ambiguous = ambiguous or len(matches) > 1
                for entry in matches:
                    labels[entry['number']] = entry['text'].replace('\n', ' ')[:100]
            marker['numbers'] = list(labels)
            marker['reference_labels'] = labels
            marker['ambiguous'] = ambiguous
        if not entries:
            warnings.append('未识别到参考文献列表；支持数字编号及常见作者—年份格式，复杂排版需人工核对。')
        duplicates = {e['number'] for e in entries if sum(x['number'] == e['number'] for x in entries) > 1}
        if duplicates:
            warnings.append('参考文献编号重复，需要人工核对，系统不会自动选择重复条目。')
        for entry in entries:
            entry.update(identifiers(entry['text']))
        return {'page_count': len(doc), 'references': entries, 'markers': markers, 'warnings': warnings}


def extract(path: str, sha256: str) -> dict:
    return deepcopy(_extract(path, sha256))
