"""Native PostgreSQL publication, subscription and guest privacy coverage."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from account_support import HEADERS, auth_app, auth_client, csrf, postgres_engine  # noqa: F401
from app.admissions import PublishedSnapshot, SourceSnapshot
from app.notifications.models import NotificationEvent
from app.operations.jobs import claim, enqueue, fail
from app.sources.publishing import publish
from app.sources.storage import RawStore
from app.sources.validation import Quarantined
from source_helpers import NOW, parsed, raw, registry, seed_source
from test_account_login import login, verified
from test_subscriptions import confirm
from test_api import start
from test_postgres_sgu import lookup_context, source_engine  # noqa: F401
from test_scenario_storage import changed_consent
from test_sgu_adapter import BINDING

pytestmark = pytest.mark.postgres
ACCOUNT = '/api/v1/account'
EVENTS = ACCOUNT + '/notifications'
SUBSCRIPTIONS = ACCOUNT + '/notification-subscriptions'


def publish_synthetic(engine, store, body=b'fixture-first', *, at=None, data=None):
    return publish(engine, 'source-1', data or parsed(), raw(body, at or datetime.now(timezone.utc)),
                   store, registry=registry(), allow_unattested=True)


def sign_in(client, app, email='notification-owner@example.org'):
    verified(client, app, email)
    assert login(client, email=email).status_code == 200


def subscribe(client, *, types=None, object_id='group-1'):
    return client.post(SUBSCRIPTIONS, headers=csrf(client), json={
        'objectType': 'competition_group', 'objectId': object_id, 'eventTypes': types or ['snapshot_added'],
    })


def test_snapshot_deduplication_concurrency_and_rollback(postgres_engine, tmp_path):
    seed_source(postgres_engine)
    store = RawStore(tmp_path / 'raw')
    at = datetime.now(timezone.utc)
    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(lambda _: publish_synthetic(postgres_engine, store, at=at), range(2)))
    assert ids[0] == ids[1]
    with Session(postgres_engine) as db:
        events = db.scalars(select(NotificationEvent)).all()
        assert len(events) == 1
        assert events[0].snapshot_id == ids[0] and events[0].after == {'rowCount': 3}
        assert events[0].provenance['kind'] == 'archive'
    with pytest.raises(Quarantined):
        publish_synthetic(postgres_engine, store, b'fixture-bad', at=at + timedelta(seconds=1),
                          data=parsed().model_copy(update={'complete': False}))

    def reject_insert(_conn, _cursor, statement, _params, _context, _executemany):
        if 'INSERT INTO notification_events' in statement:
            raise RuntimeError('notification-rollback-test')
    event.listen(postgres_engine, 'before_cursor_execute', reject_insert)
    try:
        with pytest.raises(RuntimeError, match='notification-rollback-test'):
            publish_synthetic(postgres_engine, store, b'fixture-next', at=at + timedelta(seconds=2), data=parsed(4))
    finally:
        event.remove(postgres_engine, 'before_cursor_execute', reject_insert)
    with Session(postgres_engine) as db:
        assert db.get(PublishedSnapshot, 'source-1').snapshot_id == ids[0]
        assert len(db.scalars(select(SourceSnapshot)).all()) == 1


def test_owner_scope_and_source_error_receipt(auth_client, auth_app, postgres_engine, tmp_path):
    seed_source(postgres_engine)
    store = RawStore(tmp_path / 'raw')
    publish_synthetic(postgres_engine, store, at=NOW)
    assert auth_client.get(EVENTS).status_code == 401
    sign_in(auth_client, auth_app)
    assert subscribe(auth_client, object_id='unknown').status_code == 404
    assert auth_client.post(SUBSCRIPTIONS, headers=HEADERS, json={
        'objectType': 'competition_group', 'objectId': 'group-1', 'eventTypes': ['snapshot_added'],
    }).status_code == 403
    original = subscribe(auth_client, types=['source_error', 'snapshot_added'])
    assert original.status_code == 200, original.text
    saved = original.json()
    assert saved == subscribe(auth_client, types=['snapshot_added', 'source_error']).json()
    assert auth_client.get(EVENTS).json()['items'] == []

    at = datetime.now(timezone.utc) + timedelta(seconds=2)
    publish_synthetic(postgres_engine, store, b'fixture-further', at=at, data=parsed(4))
    assert enqueue(postgres_engine, 'source-1', now=at)
    lease = claim(postgres_engine, now=at)
    fail(postgres_engine, lease, 'timeout', now=at + timedelta(seconds=1))
    first = auth_client.get(EVENTS, params={'limit': 1}).json()
    assert first['items'][0]['after'] == {'errorCode': 'timeout'}
    second = auth_client.get(EVENTS, params={'before': first['nextCursor']}).json()
    assert second['items'][0]['before'] == {'rowCount': 3}
    assert second['items'][0]['after'] == {'rowCount': 4}
    assert 'dedupeKey' not in str(first) and 'userId' not in str(saved)
    with TestClient(auth_app, client=('192.0.2.2', 5000)) as other:
        sign_in(other, auth_app, 'notification-other@example.org')
        assert other.get(EVENTS).json()['items'] == []
        assert other.get(EVENTS, params={'before': first['nextCursor']}).status_code == 404
        assert other.delete(SUBSCRIPTIONS, params={'id': saved['id']}, headers=csrf(other)).status_code == 404
    assert auth_client.delete(SUBSCRIPTIONS, params={'id': saved['id']}, headers=csrf(auth_client)).status_code == 204
    assert auth_client.get(EVENTS).json()['items'] == []


def test_candidate_changes_belong_only_to_the_confirmed_guest(lookup_context, tmp_path):
    client, app = lookup_context
    start(client)
    result = client.post('/api/v1/subscriptions', json=confirm(client, 1), headers=HEADERS)
    assert result.status_code == 201, result.text
    feed = '/api/v1/notifications'
    data, fetched = changed_consent(app, tmp_path)
    rows = list(data.entries)
    rows[0], rows[1] = (rows[1].model_copy(update={'official_rank': 1}),
                        rows[0].model_copy(update={'official_rank': 2, 'score': rows[0].score - 1}))
    data = data.model_copy(update={'entries': tuple(rows)})
    for _ in range(2):
        publish(app.state.engine, BINDING.source_id, data, fetched, RawStore(tmp_path/'raw'), registry=app.state.source_registry)
    mine = client.get(feed).json()['items']
    personal = {row['eventType']: row for row in mine}
    assert personal['rank_changed']['before'] == {'rank': 1}
    assert personal['rank_changed']['after'] == {'rank': 2}
    assert 'score_changed' in personal and 'consent_changed' in personal
    assert len(mine) == len(personal)
    rank = personal['rank_changed']
    date = rank['createdAt'][:10]
    filters = {'eventType': 'rank_changed', 'objectId': rank['objectId'], 'createdFrom': date, 'createdThrough': date}
    assert client.get(feed, params=filters).json()['items'] == [rank]
    assert client.get(feed, params=filters | {'createdThrough': '2000-01-01'}).status_code == 422
    assert 'candidateKey' not in str(mine) and 'rowRef' not in str(mine)
    with TestClient(app) as other:
        assert other.get(feed).status_code == 401
        start(other)
        assert other.get(feed).json()['items'] == []
        assert other.get(feed, params={'before': personal['rank_changed']['id']}).status_code == 404
    assert client.delete('/api/v1/session', headers=HEADERS).status_code == 204
    with Session(app.state.engine) as db:
        assert db.scalars(select(NotificationEvent).where(NotificationEvent.guest_subscription_id.is_not(None))).all() == []


def test_seats_compare_only_known_values_in_matching_scope(postgres_engine, tmp_path):
    from app.admissions import CompetitionGroup
    seed_source(postgres_engine)
    store = RawStore(tmp_path/'raw')
    at = datetime.now(timezone.utc)
    with Session(postgres_engine) as db, db.begin():
        db.get(CompetitionGroup, 'group-1').seats = None
    for index, value in enumerate((10, 11, None), 1):
        publish_synthetic(postgres_engine, store, f'fixture-seats-{index}'.encode(), at=at + timedelta(seconds=index),
                          data=parsed().model_copy(update={'seats': value}))
    with Session(postgres_engine) as db, db.begin():
        db.get(CompetitionGroup, 'group-1').category = 'target-quota'
    publish_synthetic(postgres_engine, store, b'fixture-seats-other-scope', at=at + timedelta(seconds=4),
                      data=parsed().model_copy(update={'seats': 12}))
    with Session(postgres_engine) as db:
        seats, = db.scalars(select(NotificationEvent).where(NotificationEvent.event_type == 'seats_changed')).all()
        assert (seats.before, seats.after) == ({'seats': 10}, {'seats': 11})
