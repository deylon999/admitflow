"""Native PostgreSQL controls for read receipts, email claims and consent."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit
from threading import Event
from time import monotonic

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from account_support import csrf, postgres_engine  # noqa: F401
from notification_account_support import HEADERS, ORIGIN, smtp_app, smtp_client as auth_client  # noqa: F401
from app.auth.account_mail import MailTimeoutError
from app.auth.accounts import AccountUser
from app.config import Settings
from app.notifications.delivery import claim_batch, deliver, finish, run_once, stage_email
from app.notifications.delivery_models import NotificationDelivery, NotificationMailAttempt, NotificationMailBatch
from app.notifications.events import append_event
from app.notifications.models import NotificationEvent
from app.notifications.unsubscribe import unsubscribe_link
from app.sources.storage import RawStore
from source_helpers import NOW, seed_source
from test_account_login import login
from test_notification_events import ACCOUNT, EVENTS, SUBSCRIPTIONS, publish_synthetic, sign_in, subscribe

pytestmark = pytest.mark.postgres
PREFERENCES = ACCOUNT + '/notification-preferences'


class Mailbox:
    def __init__(self, *, available=True, timeout=False):
        self.available = available
        self.timeout = timeout
        self.messages = []

    def send(self, recipient, batch, events, now):
        if self.timeout:
            raise MailTimeoutError()
        self.messages.append((recipient, batch.id, tuple(event.id for event in events), now))


@pytest.fixture
def prepared(auth_client, smtp_app, postgres_engine, tmp_path):
    seed_source(postgres_engine)
    snapshot = publish_synthetic(postgres_engine, RawStore(tmp_path/'raw'), at=NOW)
    sign_in(auth_client, smtp_app)
    assert subscribe(auth_client).status_code == 200
    return snapshot


def permit(client, frequency='instant'):
    profile = client.put(ACCOUNT + '/profile', headers=csrf(client), json={'consents': {'notifications': True}})
    assert profile.status_code == 200
    response = client.put(PREFERENCES, headers=csrf(client), json={'emailEnabled': True, 'frequency': frequency})
    assert response.status_code == 200, response.text


def news(engine, snapshot, now, suffix):
    with Session(engine) as db, db.begin():
        append_event(db, event_type='snapshot_added', object_type='competition_group', object_id='group-1',
                     source='source-1', snapshot_id=snapshot, revision_key=suffix, before={}, after={'rowCount': 3},
                     provenance={'kind': 'live', 'url': 'https://example.org/list', 'checkedAt': now.isoformat()},
                     now=now)


def deliveries(engine):
    with Session(engine) as db:
        return [(row.status, row.reason) for row in db.scalars(select(NotificationDelivery)).all()]


def test_account_read_clear_and_preferences_are_owner_scoped(auth_client, smtp_app, postgres_engine, prepared):
    assert auth_client.get(PREFERENCES).json()['supportsWeekly'] is False
    assert auth_client.put(PREFERENCES, headers=csrf(auth_client), json={'frequency': 'weekly'}).status_code == 422
    assert auth_client.put(PREFERENCES, headers=csrf(auth_client), json={
        'emailEnabled': True, 'frequency': 'daily',
    }).status_code == 422
    with TestClient(smtp_app, base_url=ORIGIN, client=('192.0.2.17', 5000)) as other:
        email = 'notification-reader@example.org'
        sign_in(other, smtp_app, email)
        assert subscribe(other).status_code == 200
        now = datetime.now(timezone.utc)
        for i in range(2):
            news(postgres_engine, prepared, now, str(i))
        assert other.get(EVENTS + '/unread-count').json() == {'unreadCount': 2}
        item = auth_client.get(EVENTS, params={'limit': 1}).json()['items'][0]
        path = EVENTS + '/' + item['id'] + '/read'
        assert auth_client.post(path, headers=HEADERS).status_code == 403
        assert auth_client.post(path, headers=csrf(auth_client)).status_code == 204
        read_at = auth_client.get(EVENTS, params={'limit': 1}).json()['items'][0]['readAt']
        assert read_at
        assert auth_client.post(path, headers=csrf(auth_client)).status_code == 204
        assert auth_client.get(EVENTS, params={'limit': 1}).json()['items'][0]['readAt'] == read_at
        assert auth_client.get(EVENTS + '/unread-count').json() == {'unreadCount': 1}
        assert auth_client.post(EVENTS + '/read-all', headers=csrf(auth_client)).status_code == 204
        assert auth_client.get(EVENTS, params={'unread': True}).json()['items'] == []
        assert auth_client.delete(EVENTS, headers=csrf(auth_client)).status_code == 204
        assert auth_client.get(EVENTS).json()['items'] == []
        assert auth_client.post(path, headers=csrf(auth_client)).status_code == 404
        assert other.get(EVENTS + '/unread-count').json() == {'unreadCount': 2}
        assert other.put(PREFERENCES, headers=csrf(other), json={'inApp': False}).status_code == 200
        assert other.get(EVENTS).json()['items'] == []
        assert other.put(PREFERENCES, headers=csrf(other), json={'inApp': True}).status_code == 200
        assert other.get(EVENTS + '/unread-count').json() == {'unreadCount': 2}
        assert other.post(ACCOUNT.replace('/account', '/auth') + '/logout',
                          headers=csrf(other), json={}).status_code == 204
        assert other.get(EVENTS).status_code == 401
        assert login(other, email=email).status_code == 200
        assert other.get(EVENTS + '/unread-count').json() == {'unreadCount': 2}


def test_missing_smtp_defers_until_restored(auth_client, postgres_engine, prepared):
    permit(auth_client)
    now = datetime.now(timezone.utc) + timedelta(seconds=1)
    news(postgres_engine, prepared, now, 'offline')
    box = Mailbox(available=False)
    assert run_once(postgres_engine, box, clock=lambda: now) == 'idle'
    assert run_once(postgres_engine, box, clock=lambda: now) == 'idle'
    assert box.messages == [] and deliveries(postgres_engine) == []
    with Session(postgres_engine) as db:
        event_id = db.scalar(select(NotificationEvent.id).where(NotificationEvent.created_at == now))
        assert event_id
        assert db.scalar(select(NotificationMailBatch.id)) is None
        assert db.scalar(select(NotificationMailAttempt.id)) is None
    restored = Mailbox()
    assert run_once(postgres_engine, restored, clock=lambda: now) == 'sent'
    assert run_once(postgres_engine, restored, clock=lambda: now) == 'idle'
    assert len(restored.messages) == 1 and restored.messages[0][2] == (event_id,)


def test_timeout_retry_backoff_and_terminal_attempt_limit(auth_client, postgres_engine, prepared, caplog):
    permit(auth_client)
    t = datetime.now(timezone.utc) + timedelta(seconds=1)
    news(postgres_engine, prepared, t, 'provider-timeout')
    box = Mailbox(timeout=True)
    for delay in (1, 2, 4):
        assert run_once(postgres_engine, box, clock=lambda: t) == 'pending'
        assert deliveries(postgres_engine) == [('pending', 'smtp_timeout')]
        assert run_once(postgres_engine, box, clock=lambda: t) == 'idle'
        t += timedelta(minutes=delay)
    assert run_once(postgres_engine, box, clock=lambda: t) == 'failed'
    assert deliveries(postgres_engine) == [('failed', 'smtp_timeout')]
    assert run_once(postgres_engine, box, clock=lambda: t + timedelta(days=1)) == 'idle'
    with Session(postgres_engine) as db:
        assert len(db.scalars(select(NotificationMailAttempt)).all()) == 4
    assert '@example.org' not in caplog.text


def test_daily_digest_and_parallel_worker_reserve_one_batch(auth_client, postgres_engine, prepared):
    permit(auth_client, frequency='daily')
    t = datetime.now(timezone.utc) + timedelta(seconds=1)
    for i in range(2):
        news(postgres_engine, prepared, t, f'digest-{i}')
    box = Mailbox()
    assert run_once(postgres_engine, box, clock=lambda: t) == 'idle'
    assert deliveries(postgres_engine) == [('pending', None), ('pending', None)]
    following = t.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    with ThreadPoolExecutor(max_workers=2) as pool:
        states = list(pool.map(lambda _: run_once(postgres_engine, box, clock=lambda: following), range(2)))
    assert sorted(states) == ['idle', 'sent']
    assert len(box.messages) == 1 and len(set(box.messages[0][2])) == 2
    assert deliveries(postgres_engine) == [('sent', None), ('sent', None)]


def test_daily_digest_never_appends_to_a_finished_day(auth_client, postgres_engine, prepared):
    permit(auth_client, frequency='daily')
    first = (datetime.now(timezone.utc) + timedelta(days=1)).replace(hour=12, minute=0, second=0, microsecond=0)
    following = first.replace(hour=0) + timedelta(days=1)
    box = Mailbox()

    news(postgres_engine, prepared, first, 'published-before-midnight')
    assert run_once(postgres_engine, box, clock=lambda: first) == 'idle'
    assert run_once(postgres_engine, box, clock=lambda: following) == 'sent'
    news(postgres_engine, prepared, first, 'committed-during-rollover')
    with Session(postgres_engine) as db, db.begin():
        assert stage_email(db, first) == 0
    assert deliveries(postgres_engine) == [('sent', None)]
    assert run_once(postgres_engine, box, clock=lambda: following) == 'idle'
    assert run_once(postgres_engine, box, clock=lambda: following + timedelta(days=1)) == 'sent'
    assert len(box.messages) == 2
    assert set(box.messages[0][2]).isdisjoint(box.messages[1][2])
    assert deliveries(postgres_engine) == [('sent', None)] * 2


@pytest.mark.parametrize('rate_key', ['provider_limit', 'user_limit'])
def test_rate_limit_and_expired_worker_claim(auth_client, postgres_engine, prepared, rate_key):
    permit(auth_client)
    now = datetime.now(timezone.utc) + timedelta(seconds=1)
    for i in range(2):
        news(postgres_engine, prepared, now, str(i))
    box = Mailbox()
    with Session(postgres_engine) as db, db.begin():
        assert stage_email(db, now) == 2
    with Session(postgres_engine) as db, db.begin():
        abandoned = claim_batch(db, now)
    assert run_once(postgres_engine, box, clock=lambda: now, **{rate_key: 1}) == 'idle'
    assert box.messages == []
    with Session(postgres_engine) as db, db.begin():
        assert deliver(db, abandoned, box, lambda: now + timedelta(minutes=4)) == 'skipped'
    later = now + timedelta(hours=2)
    assert run_once(postgres_engine, box, clock=lambda: later) == 'sent'
    assert run_once(postgres_engine, box, clock=lambda: later) == 'sent'
    assert len(box.messages) == 2


@pytest.mark.parametrize('change', ['revoke', 'delete', 'unverified', 'unsubscribe'])
def test_delivery_rechecks_authorization_after_claim(auth_client, smtp_app, postgres_engine, prepared, change):
    permit(auth_client)
    now = datetime.now(timezone.utc) + timedelta(seconds=1)
    news(postgres_engine, prepared, now, change)
    box = Mailbox()
    with Session(postgres_engine) as db, db.begin():
        stage_email(db, now)
    with Session(postgres_engine) as db, db.begin():
        claim = claim_batch(db, now)
    if change == 'revoke':
        assert auth_client.put(ACCOUNT + '/profile', headers=csrf(auth_client), json={}).status_code == 200
        assert auth_client.get(PREFERENCES).json()['emailEnabled'] is False
    elif change == 'delete':
        row, = auth_client.get(SUBSCRIPTIONS).json()
        assert auth_client.delete(SUBSCRIPTIONS, params={'id': row['id']}, headers=csrf(auth_client)).status_code == 204
    elif change == 'unverified':
        with Session(postgres_engine) as db, db.begin():
            db.scalar(select(AccountUser)).email_verified_at = None
    else:
        config = Settings(auth_enabled=True, auth_rate_key='isolated-test-key-with-at-least-32-bytes',
                          public_origin='http://testserver')
        link = urlsplit(unsubscribe_link(config, claim.batch_id, now))
        token = parse_qs(link.fragment)['token'][0]
        with TestClient(smtp_app, base_url=ORIGIN) as anonymous:
            assert anonymous.get(link.path).status_code == 200
            assert auth_client.get(PREFERENCES).json()['emailEnabled'] is True
            path = '/api/v1/notification-unsubscribe'
            assert anonymous.post(path, headers=HEADERS, json={'token': 'a' + token}).status_code == 404
            expired = parse_qs(urlsplit(unsubscribe_link(config, claim.batch_id, now - timedelta(days=15))).fragment)['token'][0]
            assert anonymous.post(path, headers=HEADERS, json={'token': expired}).status_code == 404
            for _ in range(2):
                result = anonymous.post(path, headers=HEADERS, json={'token': token})
                assert result.status_code == 204 and token not in result.text
    with Session(postgres_engine) as db, db.begin():
        assert deliver(db, claim, box, lambda: now) == 'suppressed'
    assert deliveries(postgres_engine) == [('suppressed', 'authorization_changed')]
    assert box.messages == []


def test_in_flight_smtp_serializes_a_concurrent_owner_write(auth_client, postgres_engine, prepared):
    permit(auth_client)
    now = datetime.now(timezone.utc) + timedelta(seconds=1)
    news(postgres_engine, prepared, now, 'lock-measurement')
    entered, release = Event(), Event()

    class HeldTransport(Mailbox):
        def send(self, recipient, batch, events, now):
            entered.set()
            assert release.wait(5)
            super().send(recipient, batch, events, now)

    headers = csrf(auth_client)
    transport = HeldTransport()
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(run_once, postgres_engine, transport, clock=lambda: now)
        try:
            assert entered.wait(5)
            requests = [
                lambda: auth_client.put(ACCOUNT + '/profile', headers=headers, json={}),
                lambda: auth_client.put(PREFERENCES, headers=headers, json={'emailEnabled': False}),
                lambda: auth_client.get('/api/v1/auth/csrf', headers=HEADERS),
            ]
            for request in requests:
                started = monotonic()
                response = request()
                assert response.status_code == 503 and response.json()['code'] == 'account_busy'
                assert response.headers['Retry-After'] == '1'
                assert 0.15 <= monotonic() - started < 1.5
            assert auth_client.get(PREFERENCES).json()['emailEnabled'] is True
        finally:
            release.set()
        assert future.result(timeout=5) == 'sent'

    assert auth_client.put(ACCOUNT + '/profile', headers=csrf(auth_client), json={}).status_code == 200
    assert auth_client.get(PREFERENCES).json()['emailEnabled'] is False
    news(postgres_engine, prepared, now + timedelta(seconds=1), 'after-revoke')
    assert run_once(postgres_engine, transport, clock=lambda: now + timedelta(seconds=2)) == 'idle'
    assert len(transport.messages) == 1


def test_paused_worker_preserves_claims_and_does_not_replay_historical_suppression(auth_client, postgres_engine, prepared):
    permit(auth_client)
    now = datetime.now(timezone.utc) + timedelta(seconds=1)
    for value in ('old', 'pending'):
        news(postgres_engine, prepared, now, value)
    with Session(postgres_engine) as db, db.begin():
        stage_email(db, now)
    with Session(postgres_engine) as db, db.begin():
        historical = claim_batch(db, now)
        batch = db.get(NotificationMailBatch, historical.batch_id)
        finish(db, batch, now, 'suppressed', 'smtp_unavailable')
    with Session(postgres_engine) as db, db.begin():
        claim = claim_batch(db, now)
    paused = Mailbox(available=False)
    assert run_once(postgres_engine, paused, clock=lambda: now + timedelta(minutes=4)) == 'idle'
    with Session(postgres_engine) as db:
        assert db.get(NotificationMailBatch, claim.batch_id).lease_token == claim.token
    restored = Mailbox()
    assert run_once(postgres_engine, restored, clock=lambda: now + timedelta(minutes=4)) == 'sent'
    assert run_once(postgres_engine, restored, clock=lambda: now + timedelta(days=8)) == 'idle'
    assert len(restored.messages) == 1
    assert {status for status, _ in deliveries(postgres_engine)} == {'sent', 'suppressed'}
