"""PostgreSQL regression tests for the notification center contract."""
from datetime import datetime, timedelta, timezone
import hashlib

from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.orm import Session
import pytest

from account_support import csrf, postgres_engine  # noqa: F401
from notification_account_support import HEADERS, ORIGIN, smtp_app, smtp_client as auth_client  # noqa: F401
from test_notification_delivery import PREFERENCES, news, permit, prepared  # noqa: F401
from app.auth.accounts import AccountUser
from app.notifications.models import NotificationSubscription
from app.program_catalog_import import import_document
from app.sources.storage import RawStore
from test_notification_events import EVENTS, SUBSCRIPTIONS, sign_in
from test_program_catalog_import import source

pytestmark = pytest.mark.postgres


def test_filters_apply_before_pagination_and_keep_the_owner_scope(auth_client, smtp_app, postgres_engine, prepared):
    day = (datetime.now(timezone.utc) + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    for index, offset in enumerate((timedelta(), timedelta(hours=23), timedelta(days=1))):
        news(postgres_engine, prepared, day + offset, str(index))
    params = {'objectType': 'competition_group', 'objectId': 'group-1',
              'eventType': 'snapshot_added', 'limit': 1,
              'createdFrom': day.date().isoformat(), 'createdThrough': day.date().isoformat()}
    first = auth_client.get(EVENTS, params=params).json()
    assert len(first['items']) == 1 and first['items'][0]['createdAt'].startswith(day.date().isoformat() + 'T23')
    second = auth_client.get(EVENTS, params=params | {'before': first['nextCursor']}).json()
    assert len(second['items']) == 1 and second['nextCursor'] is None
    assert second['items'][0]['createdAt'].startswith(day.date().isoformat() + 'T00')
    assert auth_client.get(EVENTS, params=params | {'objectId': 'unavailable'}).json()['items'] == []
    for invalid in ({'createdFrom': '2026-02-29'}, {'objectId': 'private/member'}, {'createdFrom': '9999-12-31'}):
        assert auth_client.get(EVENTS, params=params | invalid).status_code == 422
    with TestClient(smtp_app, base_url=ORIGIN, client=('192.0.2.77', 5000)) as other:
        sign_in(other, smtp_app, 'notification-other-filter@example.org')
        assert other.get(EVENTS, params=params).json()['items'] == []
        assert other.get(EVENTS, params=params | {'before': first['nextCursor']}).status_code == 404


def test_reset_preferences_requires_csrf_and_preserves_cleared_history(auth_client, postgres_engine, prepared):
    permit(auth_client, 'daily')
    now = datetime.now(timezone.utc)
    news(postgres_engine, prepared, now, 'before-clear')
    assert len(auth_client.get(EVENTS).json()['items']) == 1
    assert auth_client.delete(EVENTS, headers=csrf(auth_client)).status_code == 204
    assert auth_client.delete(PREFERENCES, headers=HEADERS).status_code == 403
    for _ in range(2):
        reset = auth_client.delete(PREFERENCES, headers=csrf(auth_client)).json()
        assert reset['inApp'] and reset['notificationConsent']
        assert not reset['emailEnabled'] and not reset['supportsWeekly'] and reset['frequency'] == 'off'
        assert auth_client.get(PREFERENCES).json() == reset
    assert auth_client.get(EVENTS).json()['items'] == []
    news(postgres_engine, prepared, now + timedelta(minutes=1), 'after-clear')
    assert auth_client.get(EVENTS + '/unread-count').json() == {'unreadCount': 1}



def test_subscription_titles_are_current_scoped_and_loaded_in_batches(auth_client, smtp_app, postgres_engine, prepared, tmp_path):
    body, review = source()
    title = ('Example Fashion ' + 'Long synthetic catalogue title ' * 3).strip()
    body = body.replace(b'Example Fashion', title.encode())
    review['original_sha256'] = hashlib.sha256(body).hexdigest()
    review['programs'][0]['title'] = title
    assert import_document(postgres_engine, review, body, RawStore(tmp_path/'titles'))['outcome'] == 'published'
    public_id = auth_client.get('/api/v1/catalog/programs', params={'q': 'Example Fashion'}).json()['items'][0]['id']
    added = auth_client.post(SUBSCRIPTIONS, headers=csrf(auth_client), json={
        'objectType': 'program', 'objectId': public_id, 'eventTypes': ['snapshot_added'],
    })
    assert added.status_code == 200 and added.json()['displayTitle'] == title.strip()

    def read_titles():
        statements = []
        def count(_conn, _cursor, statement, _params, _context, _many):
            statements.append(statement)
        event.listen(postgres_engine, 'before_cursor_execute', count)
        try:
            rows = auth_client.get(SUBSCRIPTIONS).json()
        finally:
            event.remove(postgres_engine, 'before_cursor_execute', count)
        return {row['objectId']: row['displayTitle'] for row in rows}, len(statements)

    before, initial_queries = read_titles()
    assert before == {'group-1': 'Synthetic group', public_id: title.strip()}
    with Session(postgres_engine) as db, db.begin():
        owner = db.scalar(select(AccountUser.id))
        now = datetime.now(timezone.utc)
        for i in range(12):
            db.add(NotificationSubscription(user_id=owner, object_type='competition_group',
                                            object_id=f'removed-{i}', event_types=['snapshot_added'],
                                            created_at=now, eligible_since=now))
    after, new_queries = read_titles()
    assert after == before | {f'removed-{i}': None for i in range(12)}
    assert new_queries == initial_queries

    with TestClient(smtp_app, base_url=ORIGIN, client=('192.0.2.77', 5000)) as other:
        sign_in(other, smtp_app, 'notification-other-label@example.org')
        assert other.get(SUBSCRIPTIONS).json() == []


def test_feed_loads_card_titles_with_a_constant_query_budget(auth_client, postgres_engine, prepared):
    now = datetime.now(timezone.utc)
    for index in range(20):
        news(postgres_engine, prepared, now + timedelta(seconds=index), f'feed-{index}')

    def read_page(limit):
        statements = []

        def count(_conn, _cursor, statement, _params, _context, _many):
            statements.append(statement)

        event.listen(postgres_engine, 'before_cursor_execute', count)
        try:
            response = auth_client.get(EVENTS, params={'limit': limit})
        finally:
            event.remove(postgres_engine, 'before_cursor_execute', count)
        assert response.status_code == 200
        items = response.json()['items']
        assert len(items) == limit
        assert {item['objectTitle'] for item in items} == {'Synthetic group'}
        return len(statements)

    assert read_page(1) == read_page(20)
