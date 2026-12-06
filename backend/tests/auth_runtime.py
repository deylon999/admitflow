"""Owned PostgreSQL browser runtime. Test-only mailbox and clock, never HTTP APIs."""
import json
import os
from pathlib import Path
import sys
import threading
from datetime import datetime, timedelta, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import uvicorn
from app import account_api
from app.catalog import exam_requirements, program_catalog_import, seed_catalog
from app.catalog.program_catalog_review import load_reviews
from app.catalog_import import import_reviewed
from app.config import Settings
from app.main import create_app
from app.sources import publishing
from app.migrations import upgrade_schema
from discovery_group_fixtures import seed_group_discovery
from pg_support import isolated_postgres
from notification_browser_fixtures import start_publications
from test_sgu_adapter import KEY as SOURCE_FIXTURE_KEY
from reviewed_program_fixtures import publish_catalog_review_fixture, publish_reviewed_program_fixtures


def main():
    directory = Path(os.environ['AUTH_TEST_DIRECTORY']).resolve()
    if not directory.name.startswith('admitflow-auth-') or not directory.is_dir():
        raise RuntimeError('An owned private test directory is required.')
    mailbox = directory / 'mailbox.jsonl'
    mailbox.touch(mode=0o600, exist_ok=False)
    clock_file = directory / 'clock.json'
    clock_file.write_text('0')
    mail_mode = directory / 'mail-mode.json'
    mail_mode.write_text('available')

    class TestClock(datetime):
        @staticmethod
        def now(_zone):
            return datetime.now(timezone.utc) + timedelta(seconds=int(clock_file.read_text()))
    account_api.datetime = publishing.datetime = program_catalog_import.datetime = TestClock

    class FileMailer:
        available = True
        lock = threading.Lock()

        def deliver(self, email, token, purpose):
            if mail_mode.read_text() == 'fail':
                raise RuntimeError('Synthetic isolated mail transport failure.')
            with self.lock:
                with mailbox.open('a') as output:
                    output.write(json.dumps(dict(email=email, token=token, purpose=purpose)) + '\n')
        def deliver_registration(self, email, token): self.deliver(email, token, 'verify')
        def deliver_verification(self, email, token): self.deliver(email, token, 'verify')
        def deliver_recovery(self, email, token): self.deliver(email, token, 'reset')

    with isolated_postgres(os.environ['TEST_DATABASE_URL']) as engine:
        upgrade_schema(engine)
        seed_catalog(engine)
        import_reviewed(engine)
        publish_reviewed_program_fixtures(engine)
        if extra_key := os.environ.get('FAVORITES_TEST_EXTRA_REVIEW'):
            extra, = (review for review in load_reviews() if review['key'] == extra_key)
            publish_catalog_review_fixture(engine, extra)
        rules_path = directory / 'exam-rules.json'
        seed_group_discovery(engine, rules_path)
        exam_requirements.DEFAULT_PATH = rules_path
        exam_requirements.load.cache_clear()
        os.environ['SOURCE_IDENTITY_KEY'] = SOURCE_FIXTURE_KEY.hex()
        app = create_app(Settings(database_url=engine.url.render_as_string(hide_password=False),
                                  auto_create_schema=False, auth_enabled=True,
                                  auth_rate_key='isolated-browser-test-key-with-32-bytes',
                                  public_origin='http://127.0.0.1:5301'), registration_mailer=FileMailer())
        stop_publications = start_publications(app, engine, directory)
        server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=5303, log_level='warning'))
        def control():
            sys.stdin.readline()
            server.should_exit = True
        threading.Thread(target=control, daemon=True).start()
        try:
            server.run()
        finally:
            stop_publications()


if __name__ == '__main__':
    main()
