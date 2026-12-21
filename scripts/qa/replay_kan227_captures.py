"""Replay verified 2026 list captures without redistributing originals."""
import argparse
from datetime import datetime
import json
import os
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
from app.core.time import utc
from app.main import create_app
from app.sources.fetcher import FetchResult
from app.sources.profile_registration import register_profile
from app.sources.publishing import binding_from_db, publish
from app.sources.registry import runtime_registry
from app.sources.storage import RawStore, StorageError
from app.sources.table_profiles import PROFILES

RECEIPTS = (
    dict(source_id='bgu-2026-080301-contract', captured_at='2026-12-14T11:01:35.672579+00:00',
         digest='e444a52cbf6f718e290921479d22181dccb8f235a584728f237cc967fb9cc541',
         content_type='text/html', charset='utf-8'),
    dict(source_id='sgu-2026-4576', captured_at='2026-12-14T11:01:49.290242+00:00',
         digest='23837c01a749a21fbec00340ab10a5a3357df3b0bdc39f8196f5fee22256923a',
         content_type='text/html', charset='utf-8'),
)
# Keep each pair together. Never substitute one university's response from another capture.
HTML_CAPTURES = {
    '2026-12-14': RECEIPTS,
    '2026-12-21': (
        dict(RECEIPTS[0], captured_at='2026-12-21T23:11:20.078543+00:00',
             digest='d59d421b493a2f81107d5d7bffd2ce0818ac3772b21e95ccd8e7d7a2ad35a6a1'),
        dict(RECEIPTS[1], captured_at='2026-12-21T23:11:28.592010+00:00',
             digest='24e00b2ded586dbb72f94697a494b64b2ad16cea4bb331b51b1816c9ec7a91c1'),
    ),
}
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
    return utc(value).isoformat() if value is not None else None


def select_html_date(originals, requested):
    if requested is not None:
        return requested
    # Check names before validating bytes so a damaged or incomplete pair is never
    # silently ignored in favour of another date. RawStore.read verifies each hash.
    dates = [date for date, pair in HTML_CAPTURES.items()
             if any(os.path.lexists(originals.root / item['digest']) for item in pair)]
    if len(dates) > 1:
        raise SystemExit('Multiple HTML capture dates present. Select --html-capture-date from: '
                         + ', '.join(dates))
    # Preserve the original missing-hash diagnostics for an empty store.
    return dates[0] if dates else '2026-12-14'


def check_originals(originals, receipts):
    errors = []
    for digest in dict.fromkeys(item['digest'] for item in receipts):
        try:
            originals.read(digest)
        except StorageError as exc:
            errors.append(f'{digest} ({exc.code})')
    if errors:
        raise SystemExit('Unavailable or invalid originals by SHA-256:\n' + '\n'.join(errors))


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
        assert stored.id == first and stored.group_id == binding.group_id
        assert stored.kind == parsed.kind == 'archive' and stored.complete
        assert stored.payload_hash == digest and stored.source_updated_at == parsed.source_updated_at
        assert stored.fetched_at == raw.fetched_at
        assert stored.seats == profile.seats and stored.row_count == profile.rows
        row_count, distinct_candidates = db.execute(select(
            func.count(), func.count(func.distinct(CandidateEntry.candidate_key)),
        ).where(CandidateEntry.snapshot_id == first)).one()
        assert row_count == distinct_candidates == profile.rows
        source_updated_at = fixed(stored.source_updated_at)
        fetched_at = fixed(stored.fetched_at)
    return {
        'sourceId': source_id, 'groupId': binding.group_id, 'kind': parsed.kind,
        'officialUrl': profile.url, 'retrievedAt': receipt['captured_at'],
        'fetchedAt': fetched_at, 'sourceUpdatedAt': source_updated_at, 'sha256': digest,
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
        ordered = sorted(items, key=lambda item: item['fetchedAt'], reverse=True)
        assert value['groupId'] == group_id and value['sourceState'] == 'archived'
        snapshot = value['snapshot']
        assert snapshot['kind'] == 'archive' and snapshot['complete']
        assert 'archive' in value['warnings']
        expected = [
            dict(id=item['firstSnapshot'], fetchedAt=item['fetchedAt'], sourceUpdatedAt=item['sourceUpdatedAt'],
                 seats=item['seats'], rowCount=item['rows'], published=index == 0)
            for index, item in enumerate(ordered)
        ]
        assert value['history'] == expected
        for key in ('id', 'fetchedAt', 'sourceUpdatedAt', 'seats', 'rowCount'):
            assert snapshot[key] == expected[0][key]
        rows = client.get(endpoint + '/rows').raise_for_status().json()
        assert rows['items'][0]['officialRank'] == 1 and rows['total'] == ordered[0]['rows']
        for item in items:
            item['historyCount'] = len(value['history'])
            item.pop('firstSnapshot')
            item.pop('repeatSnapshot')
        summaries.append(dict(groupId=group_id, historyCount=len(value['history']), sourceState=value['sourceState'],
                              fetchedAt=[item['fetchedAt'] for item in ordered],
                              sourceUpdatedAt=[item['sourceUpdatedAt'] for item in ordered]))
    return summaries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--originals', type=Path, required=True)
    parser.add_argument('--destination', type=Path, required=True)
    parser.add_argument('--html-capture-date', choices=HTML_CAPTURES,
                        help='Require this exact BGU and SGU pair (UTC). Required for a store with multiple dates.')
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
    originals = RawStore(args.originals)
    html_date = select_html_date(originals, args.html_capture_date)
    receipts = HTML_CAPTURES[html_date] + (MOSCONSV_RECEIPTS if args.include_mosconsv else ())
    check_originals(originals, receipts)
    print(f'Using verified BGU and SGU captures from {html_date} UTC', file=sys.stderr)
    engine = make_engine(settings.database_url)
    try:
        destination = RawStore(args.destination)
        registry = runtime_registry()
        with TestClient(create_app(settings)) as client:
            results = [replay(engine, registry, originals, destination, receipt) for receipt in receipts]
            summaries = verify_group_history(client, results)
            if args.include_mosconsv:
                assert sorted(group['historyCount'] for group in summaries) == [1, 1, 2, 2]
        print(json.dumps(dict(htmlCaptureDate=html_date, receipts=results, groups=summaries),
                         indent=2, ensure_ascii=False))
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
