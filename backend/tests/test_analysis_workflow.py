import json
import stat
import sys

import pytest

from app.adapters import analysis_config
from app.core.db import SessionLocal
from app.domain.models import AnalysisRun
from tests.test_citation_workflow import setup_papers


@pytest.fixture(autouse=True)
def private_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(analysis_config, 'config_path', lambda: tmp_path / 'private-analysis.json')
    monkeypatch.delenv('ARW_ANALYSIS_API_KEY', raising=False)


def configure(client, **updates):
    body = {'enabled': True, 'provider': 'custom', 'base_url': 'http://127.0.0.1:9999/v1',
            'model': 'mock-review', 'api_key': 'test-private-key-never-return', 'protocol': 'chat',
            'timeout': 30, 'stream': True, 'use_proxy': False}
    response = client.put('/api/v1/analysis/settings', json={**body, **updates})
    assert response.status_code == 200, response.text
    return response


def events(response):
    assert response.status_code == 200, response.text
    return [(block.split('\n')[0][7:], json.loads(block.split('data: ')[1]))
            for block in response.text.strip().split('\n\n')]


def test_settings_do_not_return_or_reuse_keys_for_changed_endpoint(client):
    response = configure(client)
    assert response.json()['has_api_key'] is True and 'test-private-key' not in response.text
    assert '_api_key' not in client.get('/api/v1/analysis/settings').json()
    # POSIX 上配置文件必须是 0600（只有属主可读写）。Windows 的 os.chmod 只支持只读位，
    # 拿不到 0600 语义，强行断言只会得到一个永远失败的平台相关测试，所以这里跳过断言。
    if sys.platform != 'win32':
        assert stat.S_IMODE(analysis_config.config_path().stat().st_mode) == 0o600
    assert stat.S_IMODE(analysis_config.config_path().stat().st_mode) & stat.S_IRUSR
    changed = client.put('/api/v1/analysis/settings', json={
        'enabled': False, 'provider': 'custom', 'base_url': 'http://127.0.0.1:9998/v1',
        'model': 'another', 'protocol': 'chat', 'timeout': 30, 'stream': True, 'use_proxy': False})
    assert changed.status_code == 200 and changed.json()['has_api_key'] is False


def test_invalid_configuration_does_not_echo_secret(client):
    response = client.put('/api/v1/analysis/settings', json={
        'base_url': 'https://host.example', 'model': 'test', 'timeout': 'not-an-int',
        'api_key': 'very-private-value'})
    assert response.status_code == 422 and 'very-private-value' not in response.text
    response = client.put('/api/v1/analysis/settings', json={
        'base_url': 'https://user:password@host.example', 'model': 'test'})
    assert response.status_code == 422 and 'password' not in response.text


def test_selection_analysis_persists_numbered_sources_and_reuses_cache(client, monkeypatch):
    source, target, page, _ = setup_papers(client, monkeypatch)
    configure(client)
    calls = []
    def tokens(profile, messages, **kw):
        calls.append(messages)
        yield '这段原文讨论检索方法 [1]。'
    monkeypatch.setattr('app.adapters.model_adapter.stream_profile', tokens)
    body = {'mode': 'explain', 'paper_ids': [source], 'question': '解释这句话', 'selection': {
        'paper_id': source, 'file_id': page['paper_file_id'], 'page': 1,
        'text': 'Quilting delta retrieval uses attention [1].'}}
    preview = client.post('/api/v1/analysis/preview', json=body).json()
    assert len(preview['sources']) == 1
    first = events(client.post('/api/v1/analysis/run', json=body))
    result = first[-1][1]
    assert result['status'] == 'complete' and result['provider'] == 'custom'
    assert result['sources'][0]['paper_file_id'] == page['paper_file_id']
    again = events(client.post('/api/v1/analysis/run', json=body))
    assert again[0][1]['cached'] is True and len(calls) == 1
    assert client.get(f'/api/v1/papers/{source}/analysis-runs').json()[0]['id'] == result['id']
    md = client.get(f"/api/v1/analysis/runs/{result['id']}.md").text
    assert 'Quilting delta' in md and 'test-private-key' not in md
    invalid = client.post('/api/v1/analysis/run', json={**body, 'selection': {**body['selection'], 'text': 'Fabricated passage'}})
    assert invalid.status_code == 422 and len(calls) == 1


def test_uncited_answers_are_not_marked_complete_or_cached(client, monkeypatch):
    source, target, page, _ = setup_papers(client, monkeypatch); configure(client)
    monkeypatch.setattr('app.adapters.model_adapter.stream_profile', lambda *a, **kw: iter(['unsupported statement']))
    result = events(client.post('/api/v1/analysis/run', json={'mode': 'review', 'paper_ids': [source]}))[-1][1]
    assert result['status'] == 'invalid' and 'unsupported statement' not in result['answer']


def test_cancel_is_persisted_and_does_not_become_completed(client, monkeypatch):
    source, target, page, _ = setup_papers(client, monkeypatch); configure(client)
    def tokens(*a, **kw):
        yield 'part [1]'
        with SessionLocal() as db:
            run = db.query(AnalysisRun).order_by(AnalysisRun.id.desc()).first()
            run.status = 'cancelled'; db.commit()
        yield 'more text'
    monkeypatch.setattr('app.adapters.model_adapter.stream_profile', tokens)
    result = events(client.post('/api/v1/analysis/run', json={'mode': 'review', 'paper_ids': [source]}))[-1][1]
    assert result['status'] == 'cancelled' and result['answer'] == ''


def test_provider_errors_are_safe_and_pdf_reading_remains_available(client, monkeypatch):
    source, target, page, _ = setup_papers(client, monkeypatch); configure(client)
    class ProviderError(Exception):
        status_code = 401
    def broken(*a, **kw):
        raise ProviderError('very-private-provider-response-and-key')
        yield
    monkeypatch.setattr('app.adapters.model_adapter.stream_profile', broken)
    response = client.post('/api/v1/analysis/run', json={'mode': 'review', 'paper_ids': [source]})
    assert 'very-private' not in response.text and '认证' in response.text
    assert client.get(f"/api/v1/papers/{source}/files/{page['paper_file_id']}").status_code == 200


def test_cross_paper_annotations_verify_source_and_protect_edits(client, monkeypatch):
    source, target, page, _ = setup_papers(client, monkeypatch)
    target_file = client.get(f'/api/v1/papers/{target}/reader-file').json()['paper_file_id']
    body = {'selection': {'paper_id': target, 'file_id': target_file, 'page': 1,
        'text': 'We study transformer quilting methods for delta retrieval.'}, 'note': '我的跨论文理解'}
    result = client.post(f'/api/v1/papers/{source}/annotations', json=body)
    assert result.status_code == 200, result.text
    entry = result.json()
    assert entry['source_paper_id'] == target and entry['owner_paper_id'] == source
    updated = client.put(f"/api/v1/annotations/{entry['id']}", json={'note': '修改后的理解', 'revision': 1})
    assert updated.status_code == 200 and updated.json()['revision'] == 2
    assert client.put(f"/api/v1/annotations/{entry['id']}", json={'note': 'stale', 'revision': 1}).status_code == 409
    md = client.get(f'/api/v1/papers/{source}/annotations.md').text
    assert '修改后的理解' in md and 'delta retrieval' in md
    forged = {**body, 'selection': {**body['selection'], 'file_id': page['paper_file_id']}}
    assert client.post(f'/api/v1/papers/{source}/annotations', json=forged).status_code == 422
    client.delete(f"/api/v1/annotations/{entry['id']}")
    assert client.get(f'/api/v1/papers/{source}/annotations').json() == []


def test_pdf_find_is_version_scoped_and_independent_of_models(client, monkeypatch):
    source, target, page, _ = setup_papers(client, monkeypatch)
    result = client.post(f'/api/v1/papers/{source}/find-text', json={'file_id': page['paper_file_id'], 'query': 'attention'}).json()
    assert result['locations'] and result['locations'][0]['page'] == 1
    assert client.post(f'/api/v1/papers/{target}/find-text', json={'file_id': page['paper_file_id'], 'query': 'attention'}).status_code == 404
