"""Verify the catalogue upgrade and subject coverage on a populated disposable database."""
import json
import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog.catalog_import import import_reviewed
from app.catalog.program_catalog_models import ProgramCatalogFact, ProgramCatalogGroupFact
from app.catalog.program_catalog_review import load_reviews
from app.config import Settings
from app.main import create_app
from check_migrations import check_alignment
from pg_support import isolated_postgres
from reviewed_program_fixtures import publish_catalog_review_fixture, publish_reviewed_program_fixtures

PROGRAMS = '/api/v1/catalog/programs'


def catalogue_ids(engine):
    with Session(engine) as db:
        return (
            set(db.scalars(select(ProgramCatalogFact.public_id))),
            set(db.execute(select(ProgramCatalogGroupFact.revision_id, ProgramCatalogGroupFact.program_id,
                                  ProgramCatalogGroupFact.group_id)).tuples()),
        )


def run(engine):
    migration = Config(str(Path(__file__).resolve().parents[1] / 'alembic.ini'))
    with engine.connect() as conn:
        migration.attributes['connection'] = conn
        command.upgrade(migration, '0018')
    import_reviewed(engine)
    publish_reviewed_program_fixtures(engine)
    reviews = {review['key']: review for review in load_reviews()}
    added = ['hse-bachelor-seats-2026', 'nntu-bachelor-places-2026', 'itmo-ai-2026']
    for key in added:
        publish_catalog_review_fixture(engine, reviews[key])
    before = catalogue_ids(engine)
    with engine.connect() as conn:
        migration.attributes['connection'] = conn
        command.upgrade(migration, 'head')
        check_alignment(conn, migration)
    assert catalogue_ids(engine) == before

    settings = Settings(database_url=engine.url.render_as_string(hide_password=False), auto_create_schema=False)
    with TestClient(create_app(settings)) as client:
        def page(**params):
            result = client.get(PROGRAMS, params=params)
            assert result.status_code == 200, result.text
            return result.json()

        total = page(discovery=True)['total']
        unknown = page(subject='math')
        assert {it['id'] for it in unknown['items']} == {'sgu-2026-4576', 'sgu-2026-4588'}
        assert unknown['hiddenWithoutRequirements'] == total - unknown['total']
        reveal = page(subject='math', includeUnverified=True, limit=50, sort='relevance')
        assert reveal['total'] == total and reveal['hiddenWithoutRequirements'] == 0
        assert all(rank['status'] == 'unknown' for rank in reveal['ranking'])
        ids = {item['id'] for item in reveal['items']}
        last = reveal
        while last['nextOffset'] is not None:
            last = page(subject='math', includeUnverified=True, limit=50, sort='relevance', offset=last['nextOffset'])
            new_ids = {item['id'] for item in last['items']}
            assert ids.isdisjoint(new_ids)
            ids |= new_ids
        assert len(ids) == total >= len(before[0])
    return dict(publishedProgrammeIds=len(before[0]), groupLinks=len(before[1]), publicProgrammes=total,
                confirmedMath=unknown['total'], hiddenWithoutRequirements=unknown['hiddenWithoutRequirements'])


if __name__ == '__main__':
    with isolated_postgres(os.environ['TEST_DATABASE_URL']) as engine:
        print(json.dumps(run(engine)))
