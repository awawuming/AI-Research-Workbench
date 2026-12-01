import json

import httpx
from openai import OpenAI

from app.adapters import model_adapter


def test_chat_transport_sends_real_identity_and_closes_client(monkeypatch):
    requests = []
    def respond(request):
        requests.append(request)
        return httpx.Response(200, headers={'content-type': 'text/event-stream'}, text=
            'data: ' + json.dumps({'id': 'test', 'object': 'chat.completion.chunk', 'created': 0,
              'model': 'sample', 'choices': [{'index': 0, 'delta': {'content': 'text [1]'}, 'finish_reason': None}]}) + '\n\ndata: [DONE]\n\n')
    http = httpx.Client(transport=httpx.MockTransport(respond))
    client = OpenAI(base_url='https://example.test/v1', api_key='private-key', http_client=http)
    monkeypatch.setattr(model_adapter, '_make_client', lambda *a: client)
    profile = model_adapter.ProviderProfile('opencode-go', 'https://example.test/v1', 'private-key', 'sample')
    assert list(model_adapter.stream_profile(profile, [{'role': 'user', 'content': 'question'}], session_id='actual-workbench-session')) == ['text [1]']
    assert requests[0].url.path == '/v1/chat/completions'
    assert requests[0].headers['x-opencode-session'] == 'actual-workbench-session'
    assert http.is_closed


def test_responses_transport_extracts_only_output_text(monkeypatch):
    def respond(request):
        assert request.url.path == '/v1/responses'
        return httpx.Response(200, headers={'content-type': 'text/event-stream'}, text=
            'event: response.output_text.delta\ndata: {"type":"response.output_text.delta","delta":"answer [1]","item_id":"i","output_index":0,"content_index":0,"sequence_number":1}\n\n')
    http = httpx.Client(transport=httpx.MockTransport(respond))
    client = OpenAI(base_url='https://example.test/v1', api_key='private-key', http_client=http)
    monkeypatch.setattr(model_adapter, '_make_client', lambda *a: client)
    profile = model_adapter.ProviderProfile('custom', 'https://example.test/v1', 'private-key', 'sample', protocol='responses')
    assert list(model_adapter.stream_profile(profile, [{'role': 'user', 'content': 'question'}])) == ['answer [1]']
    assert http.is_closed
