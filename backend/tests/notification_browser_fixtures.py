"""Controlled publication for the isolated Playwright PostgreSQL runtime."""
from datetime import datetime, timedelta, timezone
import json
import traceback
from pathlib import Path
from threading import Event, Thread

from sqlalchemy.orm import Session

from app.catalog.program_catalog_import import import_document
from app.notifications.events import append_event
from app.sources.pilots import register_sgu
from app.sources.publishing import publish
from app.sources.storage import RawStore
from source_helpers import parsed, raw, registry, seed_source
from test_program_catalog_import import source
from test_program_publication_api import changed_source
from test_scenario_storage import changed_consent
from test_sgu_adapter import BINDING, response


def start_publications(app, engine, directory: Path):
    store = RawStore(directory / 'notification-raw')
    sources = registry()
    seed_source(engine)
    publish(engine, 'source-1', parsed(), raw(), store, registry=sources, allow_unattested=True)
    register_sgu(engine, enable=True, registry=app.state.source_registry)
    initial = response()
    initial_data = app.state.source_registry.resolve(BINDING).parse(initial, BINDING)
    publish(engine, BINDING.source_id, initial_data, initial, store, registry=app.state.source_registry)

    command = directory / 'notification-publish.txt'
    receipt = directory / 'notification-receipt.json'
    running = Event()
    program_body, program_review = source()
    program_review['source_namespace'] = 'notification-browser-test'


    def loop():
        while not running.wait(0.05):
            if not command.is_file():
                continue
            value = command.read_text(encoding='ascii')
            command.unlink()
            try:
                if value in ('4', '5'):
                    capture = raw(('notification-browser-' + value).encode(), datetime.now(timezone.utc))
                    publish(engine, 'source-1', parsed(int(value)), capture, store, registry=sources, allow_unattested=True)
                elif value in ('program-initial', 'program-next', 'broken-import'):
                    body, review = (program_body, program_review) if value != 'program-next' else changed_source(program_body, program_review)
                    if value == 'broken-import':
                        body += b'broken-checksum'
                    result = import_document(engine, review, body, store)
                    if result['outcome'] != 'published':
                        raise RuntimeError(f"Program publication rejected: {result.get('stage')}/{result.get('error')}")
                elif value == 'guest':
                    data, capture = changed_consent(app, directory)
                    publish(engine, BINDING.source_id, data, capture, store, registry=app.state.source_registry)
                elif value == 'guest-history':
                    now = datetime.now(timezone.utc)
                    with Session(engine) as db, db.begin():
                        for i in range(75):
                            append_event(db, event_type='snapshot_added', object_type='competition_group',
                                         object_id=BINDING.group_id, source=BINDING.source_id, before={}, after={'rowCount': i},
                                         provenance={'kind': 'archive', 'url': 'https://example.org/list', 'checkedAt': now.isoformat()},
                                         now=now + timedelta(microseconds=i), revision_key='browser-history-' + str(i))
                else:
                    raise ValueError('Unexpected notification publication fixture')
                result = {'command': value, 'ok': True}
            except Exception:
                result = {'command': value, 'ok': False, 'traceback': traceback.format_exc()}
            temp = receipt.with_suffix('.tmp')
            temp.write_text(json.dumps(result), encoding='utf-8')
            temp.replace(receipt)

    thread = Thread(target=loop, daemon=True)
    thread.start()
    def stop():
        running.set()
        thread.join(timeout=5)

    return stop
