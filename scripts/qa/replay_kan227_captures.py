"""Replay the two verified 2026 list captures without redistributing originals."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))

from app.admissions import CandidateEntry, PublishedSnapshot, Source, SourceSnapshot
from app.core.config import Settings
from app.core.database import make_engine
from app.main import create_app
from app.sources.fetcher import FetchResult
from app.sources.profile_registration import register_profile
from app.sources.publishing import binding_from_db, publish
from app.sources.registry import runtime_registry
from app.sources.storage import RawStore
from app.sources.table_profiles import PROFILES

RECEIPTS = (
    ('bgu-2026-080301-contract', '2026-12-14T11:01:35.672579+00:00',
     'e444a52cbf6f718e290921479d22181dccb8f235a584728f237cc967fb9cc541'),
    ('sgu-2026-4576', '2026-12-14T11:01:49.290242+00:00',
     '23837c01a749a21fbec00340ab10a5a3357df3b0bdc39f8196f5fee22256923a'),
)


def replay(engine, client, registry, originals, destination, receipt):
    source_id, captured_at, digest = receipt
    profile = PROFILES[source_id]
    raw = FetchResult(profile.url, originals.read(digest), 'text/html', digest,
                      datetime.fromisoformat(captured_at), 'utf-8')
    register_profile(engine, profile, enable=True, registry=registry)
    with Session(engine) as db:
        binding = binding_from_db(db, db.get(Source, source_id))
    parsed = registry.resolve(binding).parse(raw, binding)
    first = publish(engine, source_id, parsed, raw, destination, registry=registry)
    second = publish(engine, source_id, parsed, raw, destination, registry=registry)
    assert first == second

    with Session(engine) as db:
        assert db.get(PublishedSnapshot, source_id).snapshot_id == first
        stored = db.scalars(select(SourceSnapshot).where(SourceSnapshot.source_id == source_id)).one()
        assert stored.payload_hash == digest and stored.source_updated_at is None
        row_count, distinct_candidates = db.execute(select(
            func.count(), func.count(func.distinct(CandidateEntry.candidate_key)),
        ).where(CandidateEntry.snapshot_id == first)).one()
        assert row_count == distinct_candidates == profile.rows

    endpoint = '/api/v1/competitions/' + binding.group_id
    value = client.get(endpoint).raise_for_status().json()
    assert value['snapshot']['id'] == first and value['snapshot']['kind'] == 'archive'
    assert len(value['history']) == 1 and value['history'][0]['sourceUpdatedAt'] is None
    rows = client.get(endpoint + '/rows').raise_for_status().json()
    assert rows['items'][0]['officialRank'] == 1 and rows['total'] == profile.rows
    return {
        'sourceId': source_id, 'groupId': binding.group_id, 'kind': value['snapshot']['kind'],
        'officialUrl': profile.url, 'retrievedAt': captured_at, 'sourceUpdatedAt': None,
        'sha256': digest, 'rows': row_count, 'seats': profile.seats,
        'firstSnapshot': first, 'repeatSnapshot': second, 'historyCount': len(value['history']),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--originals', type=Path, required=True)
    parser.add_argument('--destination', type=Path, required=True)
    args = parser.parse_args()
    settings = Settings.from_env()
    target = make_url(settings.database_url)
    if (target.get_backend_name() != 'postgresql' or target.host not in ('127.0.0.1', 'localhost')
            or not (target.database or '').startswith('admitflow_kan227_')):
        parser.error('DATABASE_URL must name a disposable local PostgreSQL admitflow_kan227_* database')
    if not args.originals.is_dir() or args.originals.resolve() == args.destination.resolve():
        parser.error('provide an existing private original store and a separate destination')
    engine = make_engine(settings.database_url)
    try:
        originals = RawStore(args.originals)
        destination = RawStore(args.destination)
        registry = runtime_registry()
        with TestClient(create_app(settings)) as client:
            receipts = [
                replay(engine, client, registry, originals, destination, receipt)
                for receipt in RECEIPTS
            ]
        print(json.dumps(receipts, indent=2))
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
