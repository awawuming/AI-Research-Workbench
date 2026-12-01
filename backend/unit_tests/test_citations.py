import hashlib

import pymupdf
import pytest

from app.adapters.citations import expand_numbers, extract, identifiers
from app.modules.citations.service import match_reference
from unit_tests.test_reading_safety import db  # Reuse isolated SQLite fixture for matching only.


def citation_pdf(*, duplicate=False, rotation=0, heading=True):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((60, 60), 'Quilting delta retrieval uses attention [1].', fontsize=12)
    page.insert_text((60, 100), 'Grouped methods are compared [2, 3-4].', fontsize=12)
    page.set_rotation(rotation)
    ref = doc.new_page()
    if heading:
        ref.insert_text((60, 60), 'References', fontsize=16)
    ref.insert_text((60, 100), '[1] A. Author. Quilting Attention Methods. doi:10.1000/quilting', fontsize=10)
    ref.insert_text((60, 140), '[2] B. Author. Data Efficient Transformers. arXiv:2012.12877v2', fontsize=10)
    ref.insert_text((60, 180), '[3] C. Author. A third paper. 2020.', fontsize=10)
    ref.insert_text((60, 220), '[4] D. Author. A fourth paper. 2021.', fontsize=10)
    if duplicate:
        ref.insert_text((60, 260), '[1] Another reference with conflicting number.', fontsize=10)
    value = doc.tobytes()
    doc.close()
    return value


@pytest.mark.parametrize('rotation', [0, 90])
def test_extract_numbered_groups_and_rotated_anchors(tmp_path, rotation):
    content = citation_pdf(rotation=rotation)
    path = tmp_path / 'source.pdf'; path.write_bytes(content)
    data = extract(str(path), hashlib.sha256(content).hexdigest())
    assert len(data['references']) == 4
    assert [m['numbers'] for m in data['markers']] == [[1], [2, 3, 4]]
    assert data['references'][0]['doi'] == '10.1000/quilting'
    assert data['references'][1]['arxiv_id'] == '2012.12877'
    assert all(0 <= value <= 1 for marker in data['markers'] for rect in marker['rects'] for value in rect)
    assert all(m['page'] == 1 for m in data['markers'])
    # The cached extraction cannot be mutated by a request consumer.
    data['references'].clear()
    assert len(extract(str(path), hashlib.sha256(content).hexdigest())['references']) == 4


def test_unrecognized_bibliography_and_duplicates_are_explicit(tmp_path):
    for heading, duplicate in [(False, False), (True, True)]:
        content = citation_pdf(heading=heading, duplicate=duplicate)
        path = tmp_path / f'{heading}.pdf'; path.write_bytes(content)
        data = extract(str(path), hashlib.sha256(content).hexdigest())
        assert data['warnings']


@pytest.mark.parametrize('text,expected', [('1, 3-5', [1, 3, 4, 5]), ('1–9999', []),
                                         ('1,1,2', [1, 2]), ('0', []), ('5-2', [])])
def test_bounded_number_expansion(text, expected):
    assert expand_numbers(text) == expected


def test_identifier_matching_overrides_title_suggestions_and_excludes_deleted(db):
    from app.domain.models import Paper, utcnow
    paper = db.get(Paper, 2)
    paper.doi = '10.1000/quilting'
    db.commit()
    result = match_reference(db, 1, {'text': 'anything', 'doi': '10.1000/QUILTING', 'arxiv_id': None})
    assert result[0]['paper_id'] == 2 and result[0]['basis'] == 'doi'
    paper.deleted_at = utcnow(); db.commit()
    assert match_reference(db, 1, {'text': 'anything', 'doi': '10.1000/quilting'}) == []


def test_title_suggestions_require_substantial_overlap(db):
    from app.domain.models import Paper
    paper = db.get(Paper, 2)
    paper.display_title = 'Training Data Efficient Image Transformers'
    db.commit()
    assert match_reference(db, 1, {'text': '[2] Author. Training Data Efficient Image Transformers. 2021.'})[0]['basis'] == 'title'
    assert match_reference(db, 1, {'text': 'An unrelated efficient method'}) == []


def test_identifier_urls_strip_versions_and_trailing_punctuation():
    assert identifiers('https://arxiv.org/abs/2012.12877v2. doi:10.1000/abc).') == {
        'doi': '10.1000/abc', 'arxiv_id': '2012.12877'}
