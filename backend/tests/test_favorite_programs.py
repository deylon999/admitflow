"""Native PostgreSQL tests for favorite writes, account isolation and public comparison."""
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, event, func, select
from sqlalchemy.orm import Session

from account_support import HEADERS, auth_app, auth_client, csrf, postgres_engine  # noqa: F401
from app.auth import account_favorite_api
from app.auth.account_favorite_models import AccountFavoriteProgram as Favorite
from app.auth.accounts import AccountUser
from app.catalog import program_comparison
from app.catalog.program_catalog_models import ProgramCatalogFact, ProgramCatalogPublication
from test_account_login import login, verified
from test_program_catalog_import import store  # noqa: F401
from test_program_publication_api import publish

pytestmark = pytest.mark.postgres
BASE = '/api/v1/account/favorites'
COMPARE = '/api/v1/catalog/compare'


@pytest.fixture
def publications(auth_client, postgres_engine, store):
    publish(postgres_engine, store)
    publish(postgres_engine, store, 'sgu')
    return auth_client.get('/api/v1/catalog/programs').json()['items']


def signed_in(client, app, email='favorites@example.org'):
    user_id = verified(client, app, email)
    assert login(client, email=email).status_code == 200
    return user_id


def test_crud_persists_across_sessions_and_cascades(auth_client, auth_app, publications, postgres_engine):
    resource = auth_app.openapi()['paths'][BASE + '/{program_id}']
    assert set(resource) == {'put', 'delete'}
    user_id = signed_in(auth_client, auth_app)
    first, second = publications[:2]
    assert auth_client.get(BASE).json() == {'items': [], 'limit': 100}
    assert first['id'] != first['programId']
    assert auth_client.put(f"{BASE}/{first['programId']}", headers=csrf(auth_client)).status_code == 404
    for program in (first, first, second):
        assert auth_client.put(f"{BASE}/{program['id']}", headers=csrf(auth_client)).status_code == 204
    saved = auth_client.get(BASE)
    assert saved.headers['cache-control'] == 'no-store'
    assert user_id not in saved.text
    assert {row['programId'] for row in saved.json()['items']} == {first['programId'], second['programId']}
    with TestClient(auth_app, client=('192.0.2.31', 5000)) as device:
        assert login(device, email='favorites@example.org').status_code == 200
        assert device.get(BASE).json() == saved.json()
        assert device.delete(f"{BASE}/{first['id']}", headers=csrf(device)).status_code == 204
        assert device.get(BASE).json() == saved.json()
        for _ in range(2):
            assert device.delete(f"{BASE}/{first['programId']}", headers=csrf(device)).status_code == 204
        assert len(auth_client.get(BASE).json()['items']) == 1
        assert device.delete(BASE, headers=csrf(device)).status_code == 204
    assert auth_client.get(BASE).json()['items'] == []
    assert auth_client.put(f"{BASE}/{first['id']}", headers=csrf(auth_client)).status_code == 204
    with postgres_engine.begin() as db:
        db.execute(delete(AccountUser).where(AccountUser.id == user_id))
        assert db.scalar(select(func.count()).select_from(Favorite)) == 0
    assert auth_client.get(BASE).status_code == 401


def test_security_owner_and_csrf(auth_client, auth_app, publications):
    program = publications[0]
    path = f"{BASE}/{program['id']}"
    assert auth_client.get(BASE).status_code == 401
    assert auth_client.put(path, headers=HEADERS).status_code == 401
    first = signed_in(auth_client, auth_app)
    assert auth_client.put(path, headers=HEADERS).status_code == 403
    assert auth_client.put(path, headers=csrf(auth_client) | {'Origin': 'https://other.example'}).status_code == 403
    assert auth_client.put(path, headers=csrf(auth_client)).status_code == 204
    with TestClient(auth_app, client=('192.0.2.32', 5000)) as other:
        signed_in(other, auth_app, 'other-favorites@example.org')
        assert other.get(f'{BASE}?user_id={first}').json()['items'] == []
        assert other.post(f'{BASE}/import', headers=csrf(other),
                          json={'programIds': [program['id']], 'userId': first}).status_code == 422
        assert other.delete(f"{BASE}/{program['programId']}", headers=csrf(other)).status_code == 204
        assert other.delete(BASE, headers=csrf(other)).status_code == 204
    assert len(auth_client.get(BASE).json()['items']) == 1


def test_invalid_csrf_never_takes_a_write_lock(auth_client, auth_app, publications):
    signed_in(auth_client, auth_app)
    proof = csrf(auth_client)
    path = f"{BASE}/{publications[0]['id']}"
    lock_queries = []

    def record(_connection, _cursor, statement, _parameters, _context, _executemany):
        if 'FOR UPDATE' in statement.upper():
            lock_queries.append(statement)

    engine = auth_app.state.engine
    event.listen(engine, 'before_cursor_execute', record)
    try:
        forbidden = auth_client.put(path, headers=proof | {'X-CSRF-Token': 'wrong-proof'})
        assert (forbidden.status_code, forbidden.json()['code']) == (403, 'csrf_invalid')
        assert lock_queries == []
        assert auth_client.put(path, headers=proof).status_code == 204
        assert len(lock_queries) == 1 and 'account_users' in lock_queries[0]
    finally:
        event.remove(engine, 'before_cursor_execute', record)


def test_import_deduplicates_and_preserves_partial_outcome(auth_client, auth_app, publications, monkeypatch):
    signed_in(auth_client, auth_app)
    # Lower the write guard to exercise capacity with this small catalogue.
    monkeypatch.setattr(account_favorite_api, 'FAVORITE_LIMIT', 2)
    first, second, third = [row['id'] for row in publications[:3]]
    assert auth_client.put(f'{BASE}/{first}', headers=csrf(auth_client)).status_code == 204
    ids = [first, 'unknown', second, second, third]
    result = auth_client.post(f'{BASE}/import', headers=csrf(auth_client), json={'programIds': ids})
    assert result.status_code == 200
    assert result.json()['items'] == [
        {'publicId': key, 'status': status} for key, status in zip(
            (first, 'unknown', second, third), ('already_saved', 'unavailable', 'added', 'limit_reached'),
            strict=True)
    ]
    retry = auth_client.post(f'{BASE}/import', headers=csrf(auth_client), json={'programIds': ids})
    assert retry.json()['items'][2]['status'] == 'already_saved'
    assert auth_client.put(f'{BASE}/{second}', headers=csrf(auth_client)).status_code == 204
    assert auth_client.put(f'{BASE}/{third}', headers=csrf(auth_client)).status_code == 409
    assert auth_client.post(f'{BASE}/import', headers=csrf(auth_client),
                            json={'programIds': [first] * 101}).status_code == 422
    assert auth_client.put(f'{BASE}/unknown', headers=csrf(auth_client)).status_code == 404


def test_unpublished_program_is_unavailable_without_leaking_its_facts(
    auth_client, auth_app, publications, postgres_engine,
):
    signed_in(auth_client, auth_app)
    program, alternative = publications[:2]
    url = f"{BASE}/{program['id']}"
    assert auth_client.put(url, headers=csrf(auth_client)).status_code == 204
    with postgres_engine.begin() as db:
        revision_id = db.scalar(select(ProgramCatalogFact.revision_id)
                                .where(ProgramCatalogFact.public_id == program['id']))
        db.execute(delete(ProgramCatalogPublication).where(ProgramCatalogPublication.revision_id == revision_id))
    assert auth_client.put(url, headers=csrf(auth_client)).status_code == 404
    imported = auth_client.post(f'{BASE}/import', headers=csrf(auth_client), json={'programIds': [program['id']]})
    assert imported.status_code == 200
    assert imported.json() == {'limit': 100, 'items': [{'publicId': program['id'], 'status': 'unavailable'}]}
    assert auth_client.get(BASE).json()['items'][0]['program'] is None
    assert auth_client.get(COMPARE, params={'programId': [program['id'], alternative['id']]}).status_code == 404
    assert auth_client.delete(f"{BASE}/{program['programId']}", headers=csrf(auth_client)).status_code == 204
    assert auth_client.get(BASE).json()['items'] == []


def test_concurrent_devices_cannot_exceed_limit(auth_client, auth_app, publications, monkeypatch):
    signed_in(auth_client, auth_app)
    monkeypatch.setattr(account_favorite_api, 'FAVORITE_LIMIT', 1)
    with TestClient(auth_app, client=('192.0.2.35', 5000)) as device, ThreadPoolExecutor(2) as pool:
        assert login(device, email='favorites@example.org').status_code == 200
        jobs = [
            pool.submit(client.put, f"{BASE}/{row['id']}", headers=csrf(client))
            for client, row in zip((auth_client, device), publications[:2], strict=True)
        ]
        assert sorted(job.result().status_code for job in jobs) == [204, 409]
    assert len(auth_client.get(BASE).json()['items']) == 1


@pytest.mark.parametrize('count', [2, 3, 4])
def test_public_comparison_matches_only_verified_catalogue_fields(auth_client, publications, count):
    expected = publications[:count][::-1]
    response = auth_client.get(COMPARE, params={'programId': [row['id'] for row in expected]})
    assert response.status_code == 200, response.text
    for actual, public in zip(response.json()['items'], expected, strict=True):
        assert actual == {key: public[key] for key in (
            'id', 'title', 'universityName', 'year', 'code', 'studyForm', 'funding', 'seats', 'region',
            'examRequirements', 'provenance',
        )} | {'sourceCompleteness': 'partial', 'verificationStatus': 'verified'}
        assert actual['seats'] is None


def test_comparison_rejects_bad_cardinality_and_duplicates(auth_client, publications):
    ids = [row['id'] for row in publications]
    for selection in ([], ids[:1], ids + ['other'], [ids[0], ids[0]], [ids[0], 'bad/id']):
        assert auth_client.get(COMPARE, params={'programId': selection}).status_code == 422
    assert auth_client.get(COMPARE, params={'programId': [ids[0], 'unknown']}).status_code == 404


@pytest.mark.parametrize('missing', ['revision', 'fact'])
def test_comparison_reports_inconsistent_publication_as_retryable(auth_client, publications, monkeypatch, missing):
    original = program_comparison.published_keys

    def stale_keys(db, ids):
        first, second = original(db, ids)
        stale = SimpleNamespace(id=first.id, rid=first.rid, pid=first.pid)
        setattr(stale, 'rid' if missing == 'revision' else 'pid', 'missing-in-snapshot')
        return [stale, second]

    monkeypatch.setattr(program_comparison, 'published_keys', stale_keys)
    response = auth_client.get(COMPARE, params={'programId': [row['id'] for row in publications[:2]]})
    assert response.status_code == 503
    assert response.headers['retry-after'] == '5'
    assert set(response.json()) == {'detail'}
    assert 'missing-in-snapshot' not in response.text
