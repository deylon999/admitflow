"""Replay verified 2026 list captures without redistributing originals."""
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
    dict(source_id='bgu-2026-080301-contract', captured_at='2026-12-14T11:01:35.672579+00:00',
         digest='e444a52cbf6f718e290921479d22181dccb8f235a584728f237cc967fb9cc541',
         content_type='text/html', charset='utf-8'),
    dict(source_id='sgu-2026-4576', captured_at='2026-12-14T11:01:49.290242+00:00',
         digest='23837c01a749a21fbec00340ab10a5a3357df3b0bdc39f8196f5fee22256923a',
         content_type='text/html', charset='utf-8'),
)
MOSCONSV_RECEIPTS = (
    dict(source_id='mosconsv-2707-530506-main', captured_at='2026-12-18T12:00:00+00:00',
         digest='8a36e24c5ad4547e7b94261b81235b54b0dc7bbf6f83e653a46686e08b384967',
         content_type='application/pdf', charset=None),
    dict(source_id='mosconsv-2707-530506-second', captured_at='2026-12-18T12:00:00+00:00',
         digest='8a36e24c5ad4547e7b94261b81235b54b0dc7bbf6f83e653a46686e08b384967',
         content_type='application/pdf', charset=None),
    dict(source_id='mosconsv-2807-530506-main', captured_at='2026-12-18T12:05:00+00:00',
         digest='0f822f7b8a0afeeea0d0b0f045d962407c18984d48d052fbbd1e6a0e771a5715',
         content_type='application/pdf', charset=None),
    dict(source_id='mosconsv-2807-530506-second', captured_at='2026-12-18T12:05:00+00:00',
         digest='0f822f7b8a0afeeea0d0b0f045d962407c18984d48d052fbbd1e6a0e771a5715',
         content_type='application/pdf', charset=None),
)


def fixed(value):
    return value.isoformat() if value is not None else None


def replay(engine, registry, originals, destination, receipt):
    source_id = receipt['source_id']
    profile = PROFILES[source_id]
    digest = receipt['digest']
    raw = FetchResult(profile.url, originals.read(digest), receipt['content_type'], digest,
                      datetime.fromisoformat(receipt['captured_at']), receipt['charset'])
    register_profile(engine, profile, enable=True, registry=registry)
    with Session(engine) as db:
        binding = binding_from_db(db, db.get(Source, source_id))
    parsed = registry.resolve(binding).parse(raw, binding)
    assert parsed.source_updated_at == getattr(profile, 'source_updated_at', None)
    first = publish(engine, source_id, parsed, raw, destination, registry=registry)
    second = publish(engine, source_id, parsed, raw, destination, registry=registry)
    assert first == second

    with Session(engine) as db:
        assert db.get(PublishedSnapshot, source_id).snapshot_id == first
        stored = db.scalars(select(SourceSnapshot).where(SourceSnapshot.source_id == source_id)).one()
        assert stored.payload_hash == digest and stored.source_updated_at == parsed.source_updated_at
        row_count, distinct_candidates = db.execute(select(
            func.count(), func.count(func.distinct(CandidateEntry.candidate_key)),
        ).where(CandidateEntry.snapshot_id == first)).one()
        assert row_count == distinct_candidates == profile.rows
        source_updated_at = fixed(stored.source_updated_at)
    return {
        'sourceId': source_id, 'groupId': binding.group_id, 'kind': parsed.kind,
        'officialUrl': profile.url, 'retrievedAt': receipt['captured_at'],
        'sourceUpdatedAt': source_updated_at, 'sha256': digest,
        'rows': row_count, 'seats': profile.seats,
        'firstSnapshot': first, 'repeatSnapshot': second,
    }


def verify_group_history(client, results):
    groups = {}
    for item in results:
        groups.setdefault(item['groupId'], []).append(item)
    summaries = []
    for group_id, items in groups.items():
        endpoint = '/api/v1/competitions/' + group_id
        value = client.get(endpoint).raise_for_status().json()
        ordered = sorted(items, key=lambda item: item['retrievedAt'], reverse=True)
        assert value['snapshot']['id'] == ordered[0]['firstSnapshot']
        assert value['snapshot']['kind'] == 'archive'
        assert len(value['history']) == len(items)
        assert [(entry['id'], entry['sourceUpdatedAt'], entry['published']) for entry in value['history']] == [
            (item['firstSnapshot'], item['sourceUpdatedAt'], index == 0)
            for index, item in enumerate(ordered)
        ]
        rows = client.get(endpoint + '/rows').raise_for_status().json()
        assert rows['items'][0]['officialRank'] == 1 and rows['total'] == ordered[0]['rows']
        for item in items:
            item['historyCount'] = len(value['history'])
            item.pop('firstSnapshot')
            item.pop('repeatSnapshot')
        summaries.append(dict(groupId=group_id, historyCount=len(value['history']),
                              sourceUpdatedAt=[item['sourceUpdatedAt'] for item in ordered]))
    return summaries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--originals', type=Path, required=True)
    parser.add_argument('--destination', type=Path, required=True)
    parser.add_argument('--include-mosconsv', action='store_true',
                        help='Also replay the dated 27 and 28 July Conservatory PDF pair')
    args = parser.parse_args()
    settings = Settings.from_env()
    target = make_url(settings.database_url)
    if (target.get_backend_name() != 'postgresql' or target.host not in ('127.0.0.1', 'localhost')
            or not (target.database or '').startswith('admitflow_kan227_')):
        parser.error('DATABASE_URL must name a disposable local PostgreSQL admitflow_kan227_* database')
    if not args.originals.is_dir() or args.originals.resolve() == args.destination.resolve():
        parser.error('provide an existing private original store and a separate destination')
    receipts = RECEIPTS + (MOSCONSV_RECEIPTS if args.include_mosconsv else ())
    engine = make_engine(settings.database_url)
    try:
        originals = RawStore(args.originals)
        destination = RawStore(args.destination)
        registry = runtime_registry()
        with TestClient(create_app(settings)) as client:
            results = [replay(engine, registry, originals, destination, receipt) for receipt in receipts]
            summaries = verify_group_history(client, results)
        print(json.dumps(dict(receipts=results, groups=summaries), indent=2, ensure_ascii=False))
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
