"""Fresh request consistency checks against disposable application state."""
from hashlib import sha256
import json

from fastapi.testclient import TestClient
import pytest

from backend.main import app, store


def protected_state():
    with store.transaction(write=False) as db:
        tables = [row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
                  if not row[0].startswith(('sqlite_', 'audit_'))]
        rows = {name: [[value.hex() if isinstance(value, bytes) else value for value in row]
                       for row in db.execute(f'SELECT * FROM "{name}" ORDER BY rowid')] for name in tables}
    return sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


@pytest.mark.parametrize('name,first,second', [
    ('host', 'localhost:8000', '127.0.0.1:8000'),
    ('origin', 'http://localhost:5173', 'http://127.0.0.1:5173'),
    ('content-length', '2', '3'),
    ('content-type', 'application/json', 'text/plain'),
    ('sec-fetch-site', 'same-origin', 'same-site'),
    ('transfer-encoding', 'chunked', 'identity'),
])
@pytest.mark.parametrize('reverse', [False, True])
def test_ambiguous_boundary_headers_are_rejected_without_business_writes(name, first, second, reverse):
    values = [first, second][::-1] if reverse else [first, second]
    before = protected_state()
    with TestClient(app) as client:
        response = client.post('/api/workspaces', content=b'{}',
                               headers=[(name, value) for value in values])
    assert response.status_code == 400
    assert 'set-cookie' not in response.headers
    assert protected_state() == before


def test_conflicting_transport_framing_is_rejected_before_dispatch():
    before = protected_state()
    with TestClient(app) as client:
        response = client.post('/api/workspaces', content=b'{}',
                               headers={'Content-Type': 'application/json',
                                        'Content-Length': '2', 'Transfer-Encoding': 'chunked'})
    assert response.status_code == 400
    assert protected_state() == before
