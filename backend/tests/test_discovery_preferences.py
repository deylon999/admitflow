"""Consent, ownership and deletion of saved filters on PostgreSQL."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from account_support import HEADERS, auth_app, auth_client, csrf, postgres_engine  # noqa: F401
from app.auth.account_discovery_models import AccountDiscoveryPreference
from test_account_login import login, verified

pytestmark = pytest.mark.postgres
BASE = '/api/v1/account/discovery-preferences'
PROFILE = '/api/v1/account/profile'
FILTERS = {'q': 'Мода', 'year': 2027, 'studyForm': 'full-time', 'sort': 'relevance', 'universityId': 'miccedu-1766'}


def sign_in(client, app, email):
    verified(client, app, email)
    assert login(client, email=email).status_code == 200


def consent(client, allowed=True):
    return client.put(PROFILE, json={'consents': {'personalData': allowed}}, headers=csrf(client))


def save(client, filters=FILTERS):
    return client.put(BASE, json=filters, headers=csrf(client))


def test_preferences_require_explicit_write_and_consent(auth_client, auth_app):
    assert auth_client.get(BASE).status_code == 401
    sign_in(auth_client, auth_app, 'discovery@example.org')
    assert auth_client.get(BASE).json() == {'canSave': False, 'filters': None, 'updatedAt': None}
    denied = save(auth_client)
    assert (denied.status_code, denied.json()['code']) == (422, 'consent_required')
    assert consent(auth_client).status_code == 200
    assert auth_client.get(BASE).json() == {'canSave': True, 'filters': None, 'updatedAt': None}
    assert auth_client.get('/api/v1/account/program-discovery').status_code == 200
    assert auth_client.get(BASE).json()['filters'] is None
    assert auth_client.put(BASE, json=FILTERS, headers=HEADERS).status_code == 403
    response = save(auth_client)
    assert response.status_code == 200
    assert {key: response.json()['filters'][key] for key in FILTERS} == FILTERS
    assert auth_client.get(BASE).json() == response.json()
    assert save(auth_client, FILTERS | {'year': 2026}).json()['filters']['year'] == 2026
    for _ in range(2):
        assert auth_client.delete(BASE, headers=csrf(auth_client)).status_code == 204
    assert auth_client.get(BASE).json()['filters'] is None


@pytest.mark.parametrize('operation', ['revoke', 'delete-profile'])
def test_withdrawal_erases_rows_and_reconsent_does_not_restore_preferences(
    auth_client, auth_app, postgres_engine, operation,
):
    sign_in(auth_client, auth_app, 'discovery-delete@example.org')
    assert consent(auth_client).status_code == 200
    assert save(auth_client).status_code == 200
    if operation == 'revoke':
        assert consent(auth_client, False).status_code == 200
    else:
        assert auth_client.delete(PROFILE, headers=csrf(auth_client)).status_code == 204
    assert auth_client.get(BASE).json() == {'canSave': False, 'filters': None, 'updatedAt': None}
    with Session(postgres_engine) as db:
        assert db.scalar(select(func.count()).select_from(AccountDiscoveryPreference)) == 0
    assert consent(auth_client).status_code == 200
    assert auth_client.get(BASE).json()['filters'] is None


def test_owner_isolation_and_persistence_across_new_login(auth_client, auth_app):
    owner = 'first-discovery@example.org'
    sign_in(auth_client, auth_app, owner)
    assert consent(auth_client).status_code == 200
    saved = save(auth_client).json()
    with TestClient(auth_app, client=('192.0.2.61', 5000)) as other:
        assert login(other, email=owner).status_code == 200
        assert other.get(BASE).json() == saved
        sign_in(other, auth_app, 'second-discovery@example.org')
        assert consent(other).status_code == 200
        assert other.get(BASE).json()['filters'] is None
        assert save(other, {'year': 2028}).status_code == 200
        assert other.delete(BASE, headers=csrf(other)).status_code == 204
        assert other.get(BASE).json()['filters'] is None
    assert auth_client.get(BASE).json() == saved


@pytest.mark.parametrize('extra', [
    {'userId': 'not-your-account'}, {'score': 95}, {'exams': [{'subject': 'math', 'score': 95}]},
    {'q': 'person@example.org'}, {'q': '90 91 89'}, {'q': '90. 91. 89'}, {'q': 'token=private'}, {'universityId': 'private-id'},
])
def test_private_fields_and_unsafe_search_cannot_be_saved(auth_client, auth_app, extra):
    sign_in(auth_client, auth_app, 'discovery-validation@example.org')
    assert consent(auth_client).status_code == 200
    assert save(auth_client, FILTERS | extra).status_code == 422
    assert auth_client.get(BASE).json()['filters'] is None


def test_public_search_policy_and_redaction(auth_client, auth_app):
    source = Path(__file__).resolve().parents[2] / 'shared/discovery-search-cases.json'
    cases = json.loads(source.read_text(encoding='utf-8'))
    sign_in(auth_client, auth_app, 'discovery-search@example.org')
    assert consent(auth_client).status_code == 200
    headers = csrf(auth_client)
    for value in cases['reject']:
        response = auth_client.put(BASE, json={'q': value}, headers=headers)
        assert response.status_code == 422, value
        assert value not in response.text
        assert auth_client.get(BASE).json()['filters'] is None
    for value in cases['accept']:
        response = auth_client.put(BASE, json={'q': value}, headers=headers)
        assert response.status_code == 200, value
        assert response.json()['filters']['q'] == value
        assert auth_client.get(BASE).json()['filters']['q'] == value


def test_group_filter_preferences_and_safe_legacy_reads(auth_client, auth_app, postgres_engine):
    sign_in(auth_client, auth_app, 'discovery-group-filters@example.org')
    assert consent(auth_client).status_code == 200
    applied = save(auth_client, {'subject': 'math', 'subjects': ['informatics'], 'includeUnverified': True}).json()
    assert applied['filters']['includeUnverified'] is True
    assert applied['filters']['sort'] == 'relevance'
    assert auth_client.get(BASE).json() == applied
    private_search = '+7 (999) 123-45-67'
    with Session(postgres_engine) as db, db.begin():
        db.execute(update(AccountDiscoveryPreference).values(filters=applied['filters'] | {'q': private_search}))
    response = auth_client.get(BASE)
    assert response.status_code == 200 and private_search not in response.text
    assert response.json() == applied
