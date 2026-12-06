"""Controlled publication for the isolated Playwright PostgreSQL runtime."""
from datetime import datetime, timezone
from pathlib import Path
from threading import Event, Thread

from app.catalog.program_catalog_import import import_document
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
    receipt = directory / 'notification-receipt.txt'
    running = Event()
    program_body, program_review = source()
    program_review['source_namespace'] = 'notification-browser-test'


    def loop():
        while not running.wait(0.05):
            if not command.is_file():
                continue
            value = command.read_text(encoding='ascii')
            command.unlink()
            if value in ('4', '5'):
                capture = raw(('notification-browser-' + value).encode(), datetime.now(timezone.utc))
                publish(engine, 'source-1', parsed(int(value)), capture, store, registry=sources, allow_unattested=True)
            elif value in ('program-initial', 'program-next'):
                body, review = (program_body, program_review) if value == 'program-initial' else changed_source(program_body, program_review)
                result = import_document(engine, review, body, store)
                if result['outcome'] != 'published':
                    raise RuntimeError('The test program revision was not published.')
            elif value == 'guest':
                data, capture = changed_consent(app, directory)
                publish(engine, BINDING.source_id, data, capture, store, registry=app.state.source_registry)
            else:
                raise ValueError('Unexpected notification publication fixture')
            receipt.write_text(value, encoding='ascii')

    thread = Thread(target=loop, daemon=True)
    thread.start()
    return running.set
