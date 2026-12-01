"""PostgreSQL card persistence and concurrent first-save protection."""
from concurrent.futures import ThreadPoolExecutor


def test_concurrent_initial_saves_do_not_overwrite_notes(client):
    paper = client.post('/api/v1/papers/import-identifier',
                        json={'identifier': '10.1000/reading-concurrency'}).json()
    paper_id = paper['paper_id']
    url = f'/api/v1/papers/{paper_id}/reading-card'

    def save(text):
        return client.put(url, json={'revision': 0, 'notes': {'method': text}})

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(save, ['first interpretation', 'second interpretation']))
    assert sorted(r.status_code for r in responses) == [200, 409]
    winner = next(r.json() for r in responses if r.status_code == 200)
    reloaded = client.get(url).json()
    assert reloaded['revision'] == 1
    assert reloaded['notes'] == winner['notes']
    assert reloaded['ai_drafts'] == {} and reloaded['ai_evidence'] == {}
