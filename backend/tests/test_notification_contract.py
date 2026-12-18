"""KAN-231 route contract and KAN-225 explicit opt-in regression."""
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from account_support import auth_app, auth_client, csrf, postgres_engine  # noqa: F401
from app.notifications.models import NotificationEvent
from app.program_catalog_import import import_document
from app.sources.storage import RawStore
from test_notification_events import ACCOUNT, EVENTS, SUBSCRIPTIONS, sign_in
from test_program_catalog_import import source

pytestmark = pytest.mark.postgres


def test_openapi_contract_for_guest_and_account(auth_client):
    schema = auth_client.get('/api/openapi.json').json()
    expected = {
        '/api/v1/notifications': {'get'},
        '/api/v1/notifications/query': {'post'},
        EVENTS: {'get', 'delete'},
        EVENTS + '/unread-count': {'get'},
        EVENTS + '/{event_id}/read': {'post'},
        EVENTS + '/read-all': {'post'},
        ACCOUNT + '/notification-preferences': {'get', 'put', 'delete'},
        SUBSCRIPTIONS: {'get', 'post', 'delete'},
        '/api/v1/notification-unsubscribe': {'post'},
    }
    for path, methods in expected.items():
        assert set(schema['paths'][path]) == methods
    types = schema['components']['schemas']
    fields = types['NotificationRead']['properties']
    assert {'readAt', 'source', 'snapshotId', 'revisionId', 'provenance', 'eventType', 'before', 'after'} <= fields.keys()
    assert {'ownerId', 'email', 'token', 'candidateKey'}.isdisjoint(fields)
    assert types['PreferencesWrite']['properties']['frequency']['enum'] == ['off', 'instant', 'daily']
    assert types['PreferencesRead']['properties']['supportsWeekly']['const'] is False
    assert types['SubscriptionWrite']['additionalProperties'] is False


def test_program_publication_journal_and_favorite_is_not_subscription(auth_client, auth_app, postgres_engine, tmp_path):
    body, review = source('hse')
    store = RawStore(tmp_path/'raw')
    initial = import_document(postgres_engine, review, body, store)
    assert initial['outcome'] == 'published'
    assert import_document(postgres_engine, review, body, store)['outcome'] == 'unchanged'
    with Session(postgres_engine) as db:
        events = db.scalars(select(NotificationEvent).where(NotificationEvent.object_type == 'program')).all()
        assert len(events) == initial['programs']
        assert all(row.revision_id == initial['revisionId'] and row.event_type == 'snapshot_added'
                   and row.provenance['kind'] == 'admissions' for row in events)
        program = events[0].object_id
    sign_in(auth_client, auth_app)
    assert auth_client.put(ACCOUNT + '/favorites/' + program, headers=csrf(auth_client)).status_code == 204
    assert auth_client.get(SUBSCRIPTIONS).json() == []
    assert auth_client.get(EVENTS).json()['items'] == []
    response = auth_client.post(SUBSCRIPTIONS, headers=csrf(auth_client), json={
        'objectType': 'program', 'objectId': program, 'eventTypes': ['snapshot_added'],
    })
    assert response.status_code == 200 and response.json()['objectId'] == program
    assert auth_client.get(EVENTS).json()['items'] == []
