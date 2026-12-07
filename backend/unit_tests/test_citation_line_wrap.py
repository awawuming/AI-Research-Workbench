"""End-to-end extractor checks with original, synthetic PDF text (no network)."""
import hashlib
import os
from pathlib import Path

import pymupdf
import pytest

from app.adapters.citations import extract, normalized_rect
from unit_tests.test_reading_safety import db  # Isolated in-memory SQLite only.


def parse_pdf(doc, tmp_path):
    content = doc.tobytes()
    doc.close()
    path = tmp_path / 'wrapped.pdf'
    path.write_bytes(content)
    return extract(str(path), hashlib.sha256(content).hexdigest())


@pytest.mark.parametrize('rotation', [0, 90])
def test_wrapped_group_preserves_both_anchor_rectangles(tmp_path, rotation):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 60), 'Earlier [8]. Compare methods [2, 4,\n7 - 9] and see [3].', fontsize=12)
    page.set_rotation(rotation)
    expected = [normalized_rect(page, page.search_for(fragment)[0]) for fragment in ('[2, 4,', '7 - 9]')]
    result = parse_pdf(doc, tmp_path)
    groups = result['markers']
    assert [m['numbers'] for m in groups] == [[8], [2, 4, 7, 8, 9], [3]]
    wrapped = groups[1]
    assert wrapped['rects'] == expected
    assert wrapped['label'] == '[2, 4, 7 - 9]'
    assert wrapped['page'] == 1 and 'Compare methods' in wrapped['context']
    assert len({m['id'] for m in groups}) == 3


def test_does_not_join_unrelated_or_invalid_fragments(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    # Different paragraphs even if the fragments would form a valid citation.
    page.insert_text((50, 50), 'Sentence ending [2,', fontsize=12)
    page.insert_text((50, 140), '3] is somewhere else.', fontsize=12)
    # Adjacent lines must still have an explicit number separator.
    page.insert_text((50, 210), 'Array [12\n34] is not a citation.', fontsize=12)
    # Too wide a range even across a real line break.
    page.insert_text((50, 290), 'Excessive [1-\n9999].', fontsize=12)
    page = doc.new_page()
    page.insert_text((50, 50), 'References\n[1] Author. Title with [2,\n3] in it.', fontsize=12)
    assert parse_pdf(doc, tmp_path)['markers'] == []


def test_numbered_reference_continuations_stay_with_their_entry(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 60), 'References', fontsize=15)
    page.insert_text((50, 100), '[2] Alpha and Beta,', fontsize=11)
    # A new text block is not necessarily a new bibliography entry.
    page.insert_text((50, 130), 'Smith, et al. Learning Hidden Targets. 2017.', fontsize=11)
    page.insert_text((50, 160), '2018. 1, 4, 5', fontsize=11)
    page.insert_text((50, 200), '[3] An actual next entry.', fontsize=11)
    references = parse_pdf(doc, tmp_path)['references']
    assert [r['number'] for r in references] == [2, 3]
    assert 'Learning Hidden Targets' in references[0]['text'] and '2018. 1, 4, 5' in references[0]['text']


def public_pdf(env_var, expected_sha):
    # Never fetch a PDF, touch a live library or call a model.
    supplied = os.environ.get(env_var)
    if not supplied:
        pytest.skip(f'set {env_var} to the published CVF proceedings PDF')
    path = Path(supplied)
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    assert sha == expected_sha, 'expected the documented CVF edition, not an arXiv revision'
    return extract(str(path), sha)


def test_opt_in_dino_iccv21_public_pdf():
    result = public_pdf('ARW_DINO_ICCV21_PDF', 'fa218769e59512c0f2ffc73f2280ddfa2a2d23821837833082510b51b991daac')
    numbers = [9, 14, 11, 23, 26]
    groups = [m for m in result['markers'] if m['page'] == 3 and m['numbers'] == numbers]
    assert len(groups) == 1 and len(groups[0]['rects']) == 2
    # The proceedings bibliography is numbered [1] through [69], not a second
    # set of author-year entries or extra items numbered after publication years.
    assert sorted(ref['number'] for ref in result['references']) == list(range(1, 70))


def test_opt_in_mae_cvpr22_reference_targets(db):
    from app.domain.models import Paper
    from app.modules.citations.service import match_reference
    result = public_pdf('ARW_MAE_CVPR22_PDF', '81bbc64bc197a64362927010470e46601a0f0311aa4c2014a355dfff0e5b3b6c')
    assert sorted(ref['number'] for ref in result['references']) == list(range(1, 73))
    vit = db.get(Paper, 2)
    vit.display_title = 'An Image is Worth 16x16 Words: Transformers for Image Recognition at Scale'
    db.add(Paper(id=3, workspace_id=vit.workspace_id, display_title='BEiT', arxiv_id='2106.08254'))
    db.commit()
    entries = {ref['number']: ref for ref in result['references']}
    for number, target, basis in [(16, 2, 'title'), (2, 3, 'arxiv')]:
        assert any(m['page'] == 3 and m['numbers'] == [number] for m in result['markers'])
        assert [(r['paper_id'], r['basis']) for r in match_reference(db, 1, entries[number])] == [(target, basis)]


@pytest.mark.parametrize('rotation', [0, 90, 180, 270])
def test_two_column_groups_and_bibliography_use_unrotated_layout(tmp_path, rotation):
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=840)
    for x, y, text in [
        (40, 50, 'This paper has two text columns.'),
        (40, 100, 'Left numbered group [1,\n2] fits its paragraph.'),
        (40, 155, 'Left block ends with a fragment [8,'),
        (320, 55, 'Right reference anchors follow their own order.'),
        (320, 109, 'Right numbered group [3,\n4] fits its paragraph.'),
        (320, 170, '9] starts in a separate column.'),
    ]:
        page.insert_text((x, y), text, fontsize=12)
    page.set_rotation(rotation)

    bib = doc.new_page(width=600, height=840)
    # Despite being higher on the page, the right-column items follow the
    # left-column heading and items in the reading order.
    for x, y, text in [
        (320, 36, '[4] Reference near the top of the right column.'),
        (320, 78, '[5] Independent bibliography item.'),
        (40, 110, 'References'),
        (320, 143, '[6] Third entry from the right column.'),
        (40, 180, '[1] First entry from the left column.'),
        (40, 220, '[2] Independent bibliography item.'),
        (40, 260, '[3] Third entry from the left column.'),
    ]:
        bib.insert_text((x, y), text, fontsize=11)
    bib.set_rotation(rotation)

    result = parse_pdf(doc, tmp_path)
    assert [r['number'] for r in result['references']] == [1, 2, 3, 4, 5, 6]
    # Each group has two clickable rectangles. Never join [8, and 9] across
    # columns, or publish the early right-column bibliography as body markers.
    assert [(m['page'], m['numbers'], len(m['rects'])) for m in result['markers']] == [
        (1, [1, 2], 2), (1, [3, 4], 2),
    ]
