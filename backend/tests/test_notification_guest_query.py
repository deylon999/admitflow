from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

from app.notifications.events import append_event
from native_support import postgres_engine  # noqa: F401
from test_api import HEADERS, start
from test_postgres_sgu import lookup_context, source_engine  # noqa: F401
from test_sgu_adapter import BINDING
from test_subscriptions import confirm

pytestmark = pytest.mark.postgres
QUERY = '/api/v1/notifications/query'


@pytest.mark.parametrize('size', [0, 3, 20, 21, 75])
def test_guest_count_is_exact_beyond_the_first_page(lookup_context, size):
    client, app = lookup_context
    start(client)
    assert client.post('/api/v1/subscriptions', json=confirm(client), headers=HEADERS).status_code == 201
    now = datetime.now(timezone.utc)
    with Session(app.state.engine) as db, db.begin():
        for i in range(size):
            append_event(db, event_type='snapshot_added', object_type='competition_group', object_id=BINDING.group_id,
                         source=BINDING.source_id, before={}, after={'rowCount': i},
                         provenance={'kind': 'archive', 'url': 'https://example.org/list', 'checkedAt': now.isoformat()},
                         now=now + timedelta(seconds=i), revision_key='fixture-' + str(i))

    def query(body=None, **params):
        response = client.post(QUERY, params=params, json=body or {}, headers=HEADERS)
        assert response.status_code == 200, response.text
        return response.json()

    first = query(limit=20)
    assert first['unreadCount'] == size and len(first['items']) == min(size, 20)
    assert bool(first['nextCursor']) == (size > 20)
    if size > 20:
        second = query(limit=20, before=first['nextCursor'])
        read_id = second['items'][0]['id']
        with_read = query({'readIds': [read_id, read_id]}, limit=3)
        assert with_read['unreadCount'] == size - 1
        filtered = query({'readIds': [read_id]}, limit=20, before=first['nextCursor'], unread=True)
        assert read_id not in {row['id'] for row in filtered['items']}
    if size:
        marked = query({'readThrough': first['latestId']}, unread=True)
        assert marked['items'] == [] and marked['unreadCount'] == 0
    with TestClient(app) as other:
        start(other)
        response = other.post(QUERY, headers=HEADERS, json={'readThrough': first['latestId']})
        assert response.status_code == 200 and response.json()['unreadCount'] == 0
        assert response.json()['latestId'] is None
