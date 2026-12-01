from app.core.db import SessionLocal
from app.domain.models import Paper, PaperChunk
from tests.conftest import fake_embed, make_pdf_bytes
from tests.test_parsing_retrieval import _run_jobs
from unit_tests.test_citations import citation_pdf


def setup_papers(client, monkeypatch):
    monkeypatch.setattr('app.adapters.model_adapter.embed', fake_embed)
    target = client.post('/api/v1/papers/import-files',
        files={'files': ('target.pdf', make_pdf_bytes('en_sections'), 'application/pdf')},
        data={'on_duplicate': 'skip'}).json()['items'][0]['paper_id']
    source = client.post('/api/v1/papers/import-files',
        files={'files': ('source.pdf', citation_pdf(), 'application/pdf')},
        data={'on_duplicate': 'skip'}).json()['items'][0]['paper_id']
    with SessionLocal() as session:
        session.get(Paper, target).doi = '10.1000/quilting'
        session.commit()
    _run_jobs(20)
    page = client.get(f'/api/v1/papers/{source}/citations').json()
    body = {'file_id': page['paper_file_id'], 'marker_id': page['markers'][0]['id'], 'number': 1}
    return source, target, page, body


def test_click_resolve_retrieve_and_locate_pipeline(client, monkeypatch):
    source, target, page, body = setup_papers(client, monkeypatch)
    assert len(page['markers']) == 2 and len(page['references']) == 4
    result = client.post(f'/api/v1/papers/{source}/citations/resolve', json=body).json()
    assert result['status'] == 'matched' and result['matches'][0]['paper_id'] == target
    file_id = result['matches'][0]['paper_file_id']
    response = client.post(f'/api/v1/papers/{source}/citations/related',
        json={**body, 'target_paper_id': target, 'target_file_id': file_id})
    assert response.status_code == 200, response.text
    related = response.json()
    assert related['status'] == 'candidates' and related['candidates']
    hit = related['candidates'][0]
    location = client.get(f"/api/v1/papers/{target}/chunks/{hit['chunk_id']}/locate").json()
    assert location['paper_file_id'] == file_id and location['locations']
    wrong = client.post(f'/api/v1/papers/{source}/citations/resolve', json={**body, 'number': 4})
    assert wrong.status_code == 422
    wrong_file = client.get(f'/api/v1/papers/{target}/citations', params={'file_id': page['paper_file_id']})
    assert wrong_file.status_code == 404


def test_absent_library_paper_and_model_failure_do_not_block_reading(client, monkeypatch):
    source, target, page, body = setup_papers(client, monkeypatch)
    grouped = page['markers'][1]
    result = client.post(f'/api/v1/papers/{source}/citations/resolve',
        json={**body, 'marker_id': grouped['id'], 'number': 2}).json()
    assert result['status'] == 'missing'
    def offline(*a, **kw):
        raise RuntimeError('private provider details must not leak')
    monkeypatch.setattr('app.modules.retrieval.service.hybrid_search', offline)
    target_file = client.post(f'/api/v1/papers/{source}/citations/resolve', json=body).json()['matches'][0]['paper_file_id']
    response = client.post(f'/api/v1/papers/{source}/citations/related',
        json={**body, 'target_paper_id': target, 'target_file_id': target_file})
    assert response.json()['status'] == 'unavailable' and 'private provider' not in response.text
    assert client.get(f'/api/v1/papers/{target}/files/{target_file}').status_code == 200


def test_version_change_is_not_silently_searched(client, monkeypatch):
    source, target, page, body = setup_papers(client, monkeypatch)
    result = client.post(f'/api/v1/papers/{source}/citations/related',
        json={**body, 'target_paper_id': target, 'target_file_id': page['paper_file_id']})
    assert result.json()['status'] == 'version_changed'


def test_body_locator_does_not_jump_to_repeated_heading_on_previous_page(client, monkeypatch):
    from app.domain.models import ParsedDocument
    source, target, page, body = setup_papers(client, monkeypatch)
    with SessionLocal() as session:
        parsed = session.query(ParsedDocument).filter_by(paper_id=target, is_active=True).one()
        chunk = PaperChunk(parsed_document_id=parsed.id, paper_id=target, chunk_index=999,
            text='2. Method\nOur method uses quilting attention over delta tables.', token_count=20,
            page_start=2, page_end=2, char_start=0, char_end=60, breadcrumb='Method')
        session.add(chunk); session.commit(); cid = chunk.id
    result = client.get(f'/api/v1/papers/{target}/chunks/{cid}/locate').json()
    assert result['locations'] and {r['page'] for r in result['locations']} == {2}


def test_reader_file_does_not_require_citation_extraction(client, monkeypatch):
    source, target, page, body = setup_papers(client, monkeypatch)
    def broken(*a, **kw):
        raise RuntimeError('citation parser unavailable')
    monkeypatch.setattr('app.adapters.citations.extract', broken)
    result = client.get(f'/api/v1/papers/{source}/reader-file')
    assert result.status_code == 200 and result.json()['paper_file_id'] == page['paper_file_id']
