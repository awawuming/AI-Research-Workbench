"""Validate selected text against its exact immutable PDF version."""
import re
import unicodedata

import pymupdf

from app.adapters.citations import normalized_rect


def normalize(text):
    text = unicodedata.normalize('NFKC', text).replace('\u00ad', '')
    text = re.sub(r'-\s*\n\s*', '', text)
    return re.sub(r'\s+', '', text).casefold()


def verify(path, page_number: int, text: str) -> dict:
    with pymupdf.open(path) as doc:
        if not 1 <= page_number <= len(doc):
            raise ValueError('选区页码超出文件范围')
        page = doc[page_number - 1]
        if len(normalize(text)) < 2 or normalize(text) not in normalize(page.get_text('text')):
            raise ValueError('无法在此版本原文核实选中文字，请重新选择；复杂布局可先定位到页再记录')
        rects = page.search_for(text.strip())
        return {'page': page_number, 'quote': text.strip(),
                'rects': [normalized_rect(page, r) for r in rects[:80]],
                'location_status': 'exact' if rects else 'page_only'}
