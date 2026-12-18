"""Owner isolation, validation and privacy for the account profile API."""
from datetime import datetime

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import pytest

from app.auth.account_profile_models import AccountExamScore, AccountProfile
from account_support import HEADERS, auth_app, auth_client, csrf, postgres_engine  # noqa: F401
from test_account_login import login, verified

pytestmark = pytest.mark.postgres

DEFAULT = {
    'displayName': None,
    'city': None,
    'targetYear': None,
    'exams': [],
    'preferences': {'theme': 'system', 'notifications': False, 'notificationRefresh': 'manual'},
    'consents': {'personalData': False, 'notifications': False},
    'updatedAt': None,
}


def authenticated(client, app, email='profile@example.org'):
    user_id = verified(client, app, email=email)
    assert login(client, email=email).status_code == 200
    return user_id


def put(client, body, headers=None):
    return client.put('/api/v1/account/profile', json=body,
                      headers=headers if headers is not None else csrf(client))


def full_profile(**overrides):
    body = {
        'displayName': '  Анна  ',
        'city': '  Москва  ',
        'targetYear': 2027,
        'exams': [{'subject': 'math', 'score': 90}, {'subject': 'russian', 'score': 88}],
        'preferences': {'theme': 'dark', 'notifications': True},
        'consents': {'personalData': True, 'notifications': True},
    }
    body.update(overrides)
    return body


def test_empty_profile_is_an_explicit_server_state(auth_client, auth_app):
    assert auth_client.get('/api/v1/account/profile').status_code == 401
    authenticated(auth_client, auth_app)
    response = auth_client.get('/api/v1/account/profile')
    assert response.status_code == 200
    assert response.json() == DEFAULT


def test_profile_round_trip_is_visible_after_another_login(auth_client, auth_app):
    user_id = authenticated(auth_client, auth_app)
    response = put(auth_client, full_profile())
    assert response.status_code == 200, response.text
    saved = response.json()
    assert set(saved) == set(DEFAULT)
    assert saved['displayName'] == 'Анна'
    assert saved['city'] == 'Москва'
    assert saved['targetYear'] == 2027
    assert saved['exams'] == [{'subject': 'math', 'score': 90}, {'subject': 'russian', 'score': 88}]
    assert saved['preferences'] == {'theme': 'dark', 'notifications': True, 'notificationRefresh': 'manual'}
    assert saved['consents'] == {'personalData': True, 'notifications': True}
    assert datetime.fromisoformat(saved['updatedAt'].replace('Z', '+00:00')).tzinfo is not None
    assert user_id not in response.text and 'profile@example.org' not in response.text

    with TestClient(auth_app, client=('192.0.2.30', 5000)) as second_device:
        assert login(second_device, email='profile@example.org').status_code == 200
        assert second_device.get('/api/v1/account/profile').json() == saved
    with Session(auth_app.state.engine) as db:
        profile = db.get(AccountProfile, user_id)
        assert profile is not None and profile.user_id == user_id
        assert db.scalar(select(func.count()).select_from(AccountExamScore)
                         .where(AccountExamScore.user_id == user_id)) == 2


def test_notification_refresh_is_owner_scoped_and_legacy_writes_preserve_it(auth_client, auth_app):
    authenticated(auth_client, auth_app, 'refresh-first@example.org')
    chosen = full_profile(preferences={'theme': 'dark', 'notifications': False, 'notificationRefresh': 'minute'})
    assert put(auth_client, chosen).json()['preferences']['notificationRefresh'] == 'minute'
    assert put(auth_client, full_profile()).json()['preferences']['notificationRefresh'] == 'minute'
    with TestClient(auth_app, client=('192.0.2.31', 5000)) as other:
        authenticated(other, auth_app, 'refresh-second@example.org')
        assert other.get('/api/v1/account/profile').json()['preferences']['notificationRefresh'] == 'manual'
    assert auth_client.get('/api/v1/account/profile').json()['preferences']['notificationRefresh'] == 'minute'


def test_exam_edit_and_delete_are_owner_scoped(auth_client, auth_app):
    user_id = authenticated(auth_client, auth_app)
    assert put(auth_client, full_profile()).status_code == 200

    edited = put(auth_client, full_profile(exams=[{'subject': 'math', 'score': 95}]))
    assert edited.status_code == 200
    assert edited.json()['exams'] == [{'subject': 'math', 'score': 95}]
    with Session(auth_app.state.engine) as db:
        assert db.scalar(select(AccountExamScore.score)
                         .where(AccountExamScore.user_id == user_id)) == 95

    assert auth_client.delete('/api/v1/account/profile/exams/math', headers=csrf(auth_client)).status_code == 204
    assert auth_client.get('/api/v1/account/profile').json()['exams'] == []
    missing = auth_client.delete('/api/v1/account/profile/exams/math', headers=csrf(auth_client))
    assert missing.status_code == 404 and missing.json()['code'] == 'not_found'


def test_profile_delete_removes_only_the_current_account(auth_client, auth_app):
    first_id = authenticated(auth_client, auth_app, 'first-profile@example.org')
    assert put(auth_client, full_profile()).status_code == 200

    with TestClient(auth_app, client=('192.0.2.31', 5000)) as second:
        second_id = authenticated(second, auth_app, 'second-profile@example.org')
        assert second.get('/api/v1/account/profile').json() == DEFAULT
        assert put(second, full_profile(displayName='Борис',
                    exams=[{'subject': 'math', 'score': 72}])).status_code == 200
        assert second.get('/api/v1/account/profile').json()['displayName'] == 'Борис'
        assert second.delete('/api/v1/account/profile/exams/math', headers=csrf(second)).status_code == 204
        assert second.delete('/api/v1/account/profile', headers=csrf(second)).status_code == 204
        assert second.get('/api/v1/account/profile').json() == DEFAULT

    first = auth_client.get('/api/v1/account/profile').json()
    assert first['displayName'] == 'Анна'
    assert first['exams'] == [{'subject': 'math', 'score': 90}, {'subject': 'russian', 'score': 88}]
    with Session(auth_app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(AccountProfile)) == 1
        assert db.scalar(select(func.count()).select_from(AccountExamScore)
                         .where(AccountExamScore.user_id == first_id)) == 2
        assert db.scalar(select(func.count()).select_from(AccountExamScore)
                         .where(AccountExamScore.user_id == second_id)) == 0


def test_profile_rejects_invalid_values_and_missing_consent(auth_client, auth_app):
    authenticated(auth_client, auth_app)
    invalid = [
        full_profile(exams=[{'subject': 'math', 'score': 101}]),
        full_profile(exams=[{'subject': 'math', 'score': -1}]),
        full_profile(exams=[{'subject': 'math', 'score': 1.5}]),
        full_profile(exams=[{'subject': 'math', 'score': True}]),
        full_profile(exams=[{'subject': 'math', 'score': 90}, {'subject': 'math', 'score': 80}]),
        full_profile(exams=[{'subject': 'astronomy', 'score': 90}]),
        full_profile(displayName='x' * 81),
        full_profile(displayName='bad\nname'),
        full_profile(city='x' * 121),
        full_profile(targetYear=2019),
        full_profile(preferences={'theme': 'neon', 'notifications': True}),
        full_profile(unknown='value'),
    ]
    for body in invalid:
        response = put(auth_client, body)
        assert response.status_code == 422, (body, response.text)
        assert 'Анна' not in response.text and 'bad' not in response.text

    missing = put(auth_client, full_profile(consents={'personalData': False, 'notifications': True}))
    assert missing.status_code == 422
    assert missing.json()['code'] == 'consent_required'
    assert auth_client.get('/api/v1/account/profile').json() == DEFAULT


def test_consent_revocation_clears_personal_fields_but_keeps_private_preferences(auth_client, auth_app):
    user_id = authenticated(auth_client, auth_app)
    assert put(auth_client, full_profile()).status_code == 200
    revoked = put(auth_client, full_profile(displayName=None, city=None, targetYear=None, exams=[],
                                            consents={'personalData': False, 'notifications': True}))
    assert revoked.status_code == 200
    assert revoked.json()['displayName'] is None
    assert revoked.json()['exams'] == []
    assert revoked.json()['preferences'] == {'theme': 'dark', 'notifications': True, 'notificationRefresh': 'manual'}
    assert revoked.json()['consents'] == {'personalData': False, 'notifications': True}
    with Session(auth_app.state.engine) as db:
        assert db.get(AccountProfile, user_id).personal_data_consent is False
        assert db.scalar(select(func.count()).select_from(AccountExamScore)
                         .where(AccountExamScore.user_id == user_id)) == 0


def test_profile_writes_require_the_owner_csrf_context(auth_client, auth_app):
    authenticated(auth_client, auth_app)
    assert auth_client.put('/api/v1/account/profile', json=full_profile(), headers=HEADERS).status_code == 403
    assert auth_client.delete('/api/v1/account/profile', headers=HEADERS).status_code == 403

    with TestClient(auth_app, client=('192.0.2.32', 5000)) as other:
        authenticated(other, auth_app, 'other-profile@example.org')
        foreign = csrf(other)
    denied = auth_client.put('/api/v1/account/profile', json=full_profile(), headers=foreign)
    assert denied.status_code == 403
    assert auth_client.get('/api/v1/account/profile').json() == DEFAULT
