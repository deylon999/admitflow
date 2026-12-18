from datetime import datetime, timezone
import os

from alembic import command

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from notification_account_support import HEADERS, ORIGIN, notification_app, smtp_app, smtp_client  # noqa: F401
from account_support import auth_app, auth_client, csrf, postgres_engine  # noqa: F401
from app.auth.accounts import AccountUser
from pg_support import isolated_postgres
from test_migrations import config
from app.notifications.delivery_models import NotificationPreferences
from test_notification_delivery import PREFERENCES, permit
from test_notification_events import sign_in

pytestmark = pytest.mark.postgres


@pytest.mark.parametrize('frequency', ['daily', 'instant'])
def test_disable_normalizes_even_for_direct_api_clients(smtp_client, smtp_app, postgres_engine, frequency):
    auth_client = smtp_client
    sign_in(auth_client, smtp_app)
    body = {'emailEnabled': False, 'frequency': frequency}
    assert auth_client.put(PREFERENCES, headers=HEADERS, json=body).status_code == 403
    permit(auth_client, frequency)
    with Session(postgres_engine) as db:
        prefs = db.scalar(select(NotificationPreferences))
        assert prefs.frequency == frequency and prefs.email_since is not None
    response = auth_client.put(PREFERENCES, headers=csrf(auth_client), json=body)
    assert response.status_code == 200 and response.json()['frequency'] == 'off'
    assert auth_client.get(PREFERENCES).json() == response.json()
    with Session(postgres_engine) as db:
        prefs = db.scalar(select(NotificationPreferences))
        assert not prefs.email_enabled and prefs.frequency == 'off' and prefs.email_since is None
    assert auth_client.put(PREFERENCES, headers=csrf(auth_client),
                           json={'emailEnabled': True, 'frequency': 'off'}).status_code == 422


def test_empty_event_selection_is_a_valid_opt_out(auth_client, auth_app):
    sign_in(auth_client, auth_app)
    response = auth_client.put(PREFERENCES, headers=csrf(auth_client), json={'eventTypes': []})
    assert response.status_code == 200 and response.json()['eventTypes'] == []
    assert auth_client.get(PREFERENCES).json()['eventTypes'] == []


def test_populated_upgrade_normalizes_disabled_rows_and_rejects_direct_writes():
    now = datetime.now(timezone.utc)
    with isolated_postgres(os.environ['TEST_DATABASE_URL']) as engine:
        with engine.connect() as conn:
            cfg = config()
            cfg.attributes['connection'] = conn
            command.upgrade(cfg, '0021')
        with Session(engine) as db, db.begin():
            for name in ('disabled', 'enabled', 'fresh'):
                db.add(AccountUser(id=name, email=name+'@example.org', password_hash='fixture-only',
                                   created_at=now, updated_at=now, password_changed_at=now))
            db.flush()
            db.add_all([
                NotificationPreferences(user_id='disabled', frequency='daily', cleared_at=now),
                NotificationPreferences(user_id='enabled', email_enabled=True, frequency='instant', email_since=now),
            ])
        with engine.connect() as conn:
            cfg.attributes['connection'] = conn
            command.upgrade(cfg, 'head')
            command.upgrade(cfg, 'head')
            command.check(cfg)
            rows = conn.execute(text('SELECT user_id, frequency, email_since, cleared_at FROM notification_preferences')).all()
            assert sorted(rows) == [('disabled', 'off', None, now), ('enabled', 'instant', now, None)]
        for statement in (
            "UPDATE notification_preferences SET frequency='instant' WHERE user_id='disabled'",
            "INSERT INTO notification_preferences (user_id,in_app,event_types,email_enabled,frequency)"
            " VALUES ('fresh',true,'[]',false,'daily')",
        ):
            with pytest.raises(IntegrityError, match='notification_preference_disabled_frequency'):
                with engine.begin() as conn:
                    conn.execute(text(statement))


@pytest.mark.parametrize('frequency', ['daily', 'instant'])
def test_smtp_unavailable_rejects_enable(auth_client, auth_app, frequency):
    sign_in(auth_client, auth_app)
    assert auth_client.put('/api/v1/account/profile', headers=csrf(auth_client),
                           json={'consents': {'notifications': True}}).status_code == 200
    response = auth_client.put(PREFERENCES, headers=csrf(auth_client),
                               json={'emailEnabled': True, 'frequency': frequency})
    assert response.status_code == 422 and response.json()['code'] == 'smtp_unavailable'
    assert auth_client.put(PREFERENCES, headers=csrf(auth_client),
                           json={'emailEnabled': False, 'frequency': frequency}).json()['frequency'] == 'off'


def test_paused_smtp_preserves_previously_enabled_preferences(smtp_client, smtp_app, postgres_engine):
    sign_in(smtp_client, smtp_app)
    permit(smtp_client, 'daily')
    offline = notification_app(postgres_engine, configured=False)
    with TestClient(offline, base_url=ORIGIN, cookies=smtp_client.cookies) as client:
        before = client.get(PREFERENCES).json()
        assert before['emailEnabled'] and not before['smtpConfigured']
        response = client.put(PREFERENCES, headers=csrf(client), json={'emailEnabled': True, 'frequency': 'instant'})
        assert response.status_code == 422 and response.json()['code'] == 'smtp_unavailable'
        assert client.get(PREFERENCES).json() == before
        assert client.put(PREFERENCES, headers=csrf(client), json={'emailEnabled': False}).json()['frequency'] == 'off'
    permit(smtp_client, 'daily')
    assert smtp_client.get(PREFERENCES).json()['smtpConfigured']
