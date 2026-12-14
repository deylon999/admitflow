"""Native PostgreSQL API and worker E2E with a temporary local TLS SMTP relay."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
import json
import os
from pathlib import Path
import shutil
import socketserver
import ssl
import subprocess
import sys
from threading import Event, Thread
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
import pytest

from account_support import KEY, csrf, postgres_engine  # noqa: F401
from notification_account_support import HEADERS, ORIGIN, smtp_app, smtp_client as auth_client  # noqa: F401
from app.config import Settings
from app.notifications.delivery import run_once
from app.notifications.mail import NotificationMailer
from app.sources.storage import RawStore
from source_helpers import parsed, seed_source
from test_notification_delivery import PREFERENCES, deliveries, permit
from test_notification_events import EVENTS, publish_synthetic, sign_in, subscribe

pytestmark = pytest.mark.postgres


class SMTPHandler(socketserver.StreamRequestHandler):
    def reply(self, answer):
        self.wfile.write(answer + b'\r\n')

    def handle(self):
        self.reply(b'220 localhost fixture SMTP')
        try:
            while line := self.rfile.readline():
                command = line.split(maxsplit=1)[0].upper() if line.strip() else b''
                if command == b'EHLO':
                    self.wfile.write(b'250-localhost\r\n250 AUTH PLAIN\r\n')
                elif command == b'AUTH':
                    self.reply(b'235 fixture authentication accepted')
                elif command in (b'MAIL', b'RCPT', b'RSET'):
                    self.reply(b'250 fixture command accepted')
                elif command == b'DATA':
                    self.reply(b'354 fixture waiting for data')
                    lines = []
                    while data := self.rfile.readline():
                        if data == b'.\r\n':
                            break
                        lines.append(data[1:] if data.startswith(b'..') else data)
                    if self.server.mode == 'timeout':
                        self.server.release.wait(timeout=3)
                        return
                    if self.server.mode == 'reject':
                        self.reply(b'450 synthetic provider rejection')
                    else:
                        self.server.messages.append(b''.join(lines))
                        self.reply(b'250 fixture message stored')
                elif command == b'QUIT':
                    self.reply(b'221 closing fixture connection')
                    return
                else:
                    self.reply(b'500 unknown fixture command')
        except OSError:
            return


class TLSRelay(socketserver.ThreadingTCPServer):
    daemon_threads = True

    def __init__(self, certificate, key):
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(certificate, key)
        self.messages = []
        self.mode = 'accept'
        self.release = Event()
        super().__init__(('127.0.0.1', 0), SMTPHandler)

    def get_request(self):
        peer, address = super().get_request()
        try:
            peer.settimeout(4)
            return self.context.wrap_socket(peer, server_side=True), address
        except OSError:
            peer.close()
            raise


@contextmanager
def local_relay(tmp_path, monkeypatch):
    openssl = shutil.which('openssl')
    if not openssl and os.name == 'nt':
        openssl = str(Path(os.environ.get('ProgramFiles', 'C:/Program Files')) / 'Git/usr/bin/openssl.exe')
    assert openssl and Path(openssl).is_file()
    certificate, key = tmp_path/'localhost.pem', tmp_path/'localhost-key.pem'
    subprocess.run([
        openssl, 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
        '-subj', '/CN=localhost', '-addext', 'subjectAltName=DNS:localhost',
        '-keyout', str(key), '-out', str(certificate),
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    monkeypatch.setenv('SSL_CERT_FILE', str(certificate))
    if os.name == 'nt':
        create = ssl.create_default_context
        monkeypatch.setattr(ssl, 'create_default_context', lambda **kwargs: create(cafile=str(certificate), **kwargs))
    with TLSRelay(certificate, key) as relay:
        thread = Thread(target=relay.serve_forever)
        thread.start()
        try:
            yield relay
        finally:
            relay.release.set()
            relay.shutdown()
            thread.join(timeout=5)


def smtp_settings(engine, relay):
    return Settings(database_url=engine.url.render_as_string(hide_password=False), auth_enabled=True, auth_rate_key=KEY,
                    public_origin='https://testserver', smtp_host='localhost', smtp_port=relay.server_address[1],
                    smtp_username='fixture-smtp', smtp_password='local-fixture-credential',
                    smtp_from='notify@example.org', smtp_security='ssl', smtp_timeout_seconds=1)


def live(engine, store, body, size):
    now = datetime.now(timezone.utc)
    data = parsed(size).model_copy(update={'kind': 'live', 'source_updated_at': now})
    return publish_synthetic(engine, store, body, at=now, data=data)


def worker_cli(config, tmp_path, *, smtp=True):
    env = os.environ | {
        'DATABASE_URL': config.database_url, 'AUTH_ENABLED': 'true', 'AUTH_RATE_KEY': KEY,
        'PUBLIC_ORIGIN': config.public_origin, 'SMTP_HOST': config.smtp_host, 'SMTP_PORT': str(config.smtp_port),
        'SMTP_USERNAME': config.smtp_username, 'SMTP_PASSWORD': config.smtp_password, 'SMTP_FROM': config.smtp_from,
        'SMTP_SECURITY': config.smtp_security, 'SMTP_TIMEOUT_SECONDS': str(config.smtp_timeout_seconds),
        'RAW_STORE_PATH': str(tmp_path/'worker-raw'),
    }
    if not smtp:
        for name in ('SMTP_HOST', 'SMTP_USERNAME', 'SMTP_PASSWORD', 'SMTP_FROM'):
            env.pop(name)
    result = subprocess.run([sys.executable, '-m', 'app.worker', 'once'], env=env, text=True,
                            capture_output=True, timeout=30, cwd=Path(__file__).resolve().parents[1])
    output = result.stdout + result.stderr
    assert config.smtp_password not in output and 'notification-owner@example.org' not in output and '#token=' not in output
    assert result.returncode == 0
    return json.loads(result.stdout.splitlines()[-1])


def test_real_publication_account_api_worker_and_tls_unsubscribe(
    auth_client, smtp_app, postgres_engine, tmp_path, monkeypatch,
):
    seed_source(postgres_engine, snapshot_kind='live')
    store = RawStore(tmp_path/'raw')
    live(postgres_engine, store, b'initial-publication', 3)
    sign_in(auth_client, smtp_app)
    assert subscribe(auth_client).status_code == 200
    permit(auth_client)
    assert auth_client.get(EVENTS).json()['items'] == []
    live(postgres_engine, store, b'confirmed-change', 4)
    feed = auth_client.get(EVENTS).json()['items']
    assert len(feed) == 1 and feed[0]['before'] == {'rowCount': 3} and feed[0]['after'] == {'rowCount': 4}
    assert feed[0]['provenance']['kind'] == 'live'
    assert auth_client.get(EVENTS + '/unread-count').json()['unreadCount'] == 1
    assert auth_client.post(EVENTS + '/' + feed[0]['id'] + '/read', headers=csrf(auth_client)).status_code == 204
    assert auth_client.get(EVENTS + '/unread-count').json()['unreadCount'] == 0
    with TestClient(smtp_app, base_url=ORIGIN, client=('192.0.2.58', 5000)) as other:
        sign_in(other, smtp_app, 'notification-e2e-other@example.org')
        assert other.get(EVENTS).json()['items'] == []
    with local_relay(tmp_path, monkeypatch) as relay:
        config = smtp_settings(postgres_engine, relay)
        assert worker_cli(config, tmp_path, smtp=False) == {'state': 'idle'}
        assert deliveries(postgres_engine) == [] and relay.messages == []
        assert auth_client.get(EVENTS).json()['items'][0]['id'] == feed[0]['id']
        assert worker_cli(config, tmp_path) == {'state': 'idle', 'notificationDelivery': 'sent'}
        assert worker_cli(config, tmp_path) == {'state': 'idle'}
        message, = [BytesParser(policy=policy.default).parsebytes(raw_mail) for raw_mail in relay.messages]
        assert message['To'] == 'notification-owner@example.org'
        assert 'конкурса' in str(message['Subject'])
        link = urlsplit(str(message['List-Unsubscribe']).strip('<>'))
        assert link.scheme == 'https' and link.hostname == 'testserver' and not link.query
        assert 'notification-owner@example.org' not in link.fragment
        assert auth_client.get(link.path).status_code == 200
        assert auth_client.get(PREFERENCES).json()['emailEnabled'] is True
        token = parse_qs(link.fragment)['token'][0]
        with TestClient(smtp_app, base_url=ORIGIN) as anonymous:
            assert anonymous.post('/api/v1/notification-unsubscribe', json={'token': token}, headers=HEADERS).status_code == 204
        assert auth_client.get(PREFERENCES).json()['emailEnabled'] is False
        live(postgres_engine, store, b'publication-after-unsubscribe', 5)
        assert worker_cli(config, tmp_path) == {'state': 'idle'}
        assert len(relay.messages) == 1


def test_daily_digest_over_tls_retries_rejection_and_provider_timeout(auth_client, smtp_app, postgres_engine, tmp_path, monkeypatch):
    seed_source(postgres_engine, snapshot_kind='live')
    store = RawStore(tmp_path/'raw')
    live(postgres_engine, store, b'initial-daily', 3)
    sign_in(auth_client, smtp_app)
    assert subscribe(auth_client).status_code == 200
    permit(auth_client, 'daily')
    for count in (4, 5):
        live(postgres_engine, store, f'published-daily-{count}'.encode(), count)
    now = datetime.now(timezone.utc) + timedelta(seconds=1)
    tomorrow = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    with local_relay(tmp_path, monkeypatch) as relay:
        transport = NotificationMailer(smtp_settings(postgres_engine, relay))
        assert run_once(postgres_engine, transport, clock=lambda: now) == 'idle'
        relay.mode = 'reject'
        assert run_once(postgres_engine, transport, clock=lambda: tomorrow) == 'pending'
        assert deliveries(postgres_engine) == [('pending', 'smtp_error')] * 2
        relay.mode = 'timeout'
        assert run_once(postgres_engine, transport, clock=lambda: tomorrow + timedelta(minutes=1)) == 'pending'
        assert deliveries(postgres_engine) == [('pending', 'smtp_timeout')] * 2
        relay.release.set()
        relay.mode = 'accept'
        assert run_once(postgres_engine, transport, clock=lambda: tomorrow + timedelta(minutes=3)) == 'sent'
        message, = [BytesParser(policy=policy.default).parsebytes(raw_mail) for raw_mail in relay.messages]
        assert 'ежедневные' in str(message['Subject'])
        assert 'Опубликованы конкурсные данные · 2' in message.get_body().get_content()
    assert deliveries(postgres_engine) == [('sent', None)] * 2
