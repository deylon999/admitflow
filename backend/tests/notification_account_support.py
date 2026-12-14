"""Notification API fixtures with opt-in SMTP configuration and no external sends."""
from fastapi.testclient import TestClient
import pytest

from account_support import KEY, RecordingMailer
from app.config import Settings
from app.main import create_app

ORIGIN = 'https://testserver'
HEADERS = {'X-Requested-With': 'abiturient', 'Origin': ORIGIN}


def notification_app(engine, *, configured=True):
    smtp = dict(smtp_host='localhost', smtp_username='fixture', smtp_password='fixture-only',
                smtp_from='notify@example.org') if configured else {}
    config = Settings(database_url=engine.url.render_as_string(hide_password=False),
                      auto_create_schema=False, auth_enabled=True, auth_rate_key=KEY,
                      public_origin=ORIGIN, notification_lock_timeout_ms=200, **smtp)
    app = create_app(config, registration_mailer=RecordingMailer())
    return app


@pytest.fixture
def smtp_app(postgres_engine):
    return notification_app(postgres_engine)


@pytest.fixture
def smtp_client(smtp_app):
    with TestClient(smtp_app, base_url=ORIGIN, client=('192.0.2.1', 5000)) as client:
        yield client
