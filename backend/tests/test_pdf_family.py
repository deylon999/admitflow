from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
from pathlib import Path
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

from app.admissions import Source
from app.config import Settings
from app.jobs import enqueue
from app.main import create_app
from app.sources.contracts import AdapterError, SourceBinding
from app.sources.fetcher import FetchResult
from app.sources.pdf_family import VERSION, make_pdf_adapter, parse_pdf
from app.sources.profile_registration import register_profile
from app.sources.publishing import publish
from app.sources.registry import Registry
from app.sources.status import source_status
from app.sources.storage import RawStore
from app.sources.table_profiles import PROFILES
from app.worker import run_once
from source_helpers import stub_worker_response

ROOT = Path(__file__).resolve().parents[2]
SCOPES = tuple(p for p in PROFILES.values() if p.version == VERSION)
KEY = b'synthetic-pdf-family-key-00000001'
NOW = datetime(2026, 12, 18, 12, tzinfo=timezone.utc)


def binding(profile, **changes):
    values = dict(
        source_id=profile.source_id, group_id=profile.group_id, year=profile.year, url=profile.url,
        domain=urlsplit(profile.url).hostname, adapter_version=profile.version, kind=profile.kind, enabled=True)
    values.update(changes)
    return SourceBinding(**values)


def response(profile, body=None, *, content_type='application/pdf'):
    body = (ROOT / profile.proof.fixture).read_bytes() if body is None else body
    return FetchResult(profile.url, body, content_type, hashlib.sha256(body).hexdigest(), NOW, None)


def test_reviewed_pdf_profiles_keep_dates_scopes_and_variants():
    assert len(SCOPES) == 4
    main = sorted((p for p in SCOPES if p.seats == 5), key=lambda p: p.source_updated_at)
    second = sorted((p for p in SCOPES if p.seats == 1), key=lambda p: p.source_updated_at)
    assert len(main) == len(second) == 2
    assert [p.source_updated_at.isoformat() for p in main] == [
        '2026-07-27T00:00:00+00:00', '2026-07-28T00:00:00+00:00']
    assert [p.extra_priority for p in main] == [False, True]
    assert [p.extra_priority for p in second] == [False, True]
    assert len({p.url for p in SCOPES}) == 2
    assert len({p.group_id for p in SCOPES}) == 2
    for profile in SCOPES:
        raw = response(profile)
        parsed = parse_pdf(raw, binding(profile), KEY, profile)
        assert raw.payload_hash == profile.proof.fixture_sha256
        assert (ROOT / profile.proof.passport).is_file()
        assert len(parsed.entries) == profile.rows and parsed.seats == profile.seats
        assert parsed.kind == 'archive' and parsed.source_updated_at == profile.source_updated_at
        assert [row.official_rank for row in parsed.entries] == list(range(1, profile.rows + 1))
        assert all(row.participation == 'unknown' and row.priority == 1 for row in parsed.entries)
        if profile.seats == 5:
            assert parsed.entries[0].score == Decimal('396.1')
            assert parsed.entries[0].consent is True and parsed.entries[-1].consent is None
            assert parsed.warnings == ('unknown_consent',)
        else:
            assert str(parsed.entries[0].score) == '273.53' and parsed.entries[0].consent is True
            assert parsed.warnings == ()


def test_adapter_shares_one_attestation_per_dated_pdf_and_requires_both_sections():
    adapter = make_pdf_adapter(KEY, SCOPES, version=VERSION)
    assert len(adapter.proofs) == 2
    assert {proof.sample_rows for proof in adapter.proofs} == {9}
    parsed = [adapter.parse(response(profile), binding(profile)) for profile in SCOPES]
    assert len({parsed_item.entries[0].candidate_key for parsed_item in parsed}) == 4
    main = next(p for p in SCOPES if p.seats == 5 and not p.extra_priority)
    other = next(p for p in SCOPES if p.seats == 5 and p.extra_priority)
    with pytest.raises(AdapterError):
        adapter.parse(response(other), binding(main))
    with pytest.raises(ValueError, match='incomplete_page_attestation'):
        make_pdf_adapter(KEY, [main], version=VERSION)
    sections = [p for p in SCOPES if p.url == main.url]
    conflicting = [sections[0], replace(sections[1], proof=replace(
        sections[1].proof, verified_at=datetime(2026, 12, 18, 16, tzinfo=timezone.utc)))]
    with pytest.raises(ValueError, match='conflicting_page_attestation'):
        make_pdf_adapter(KEY, conflicting, version=VERSION)
    with pytest.raises(ValueError, match='duplicate_reviewed_scope'):
        make_pdf_adapter(KEY, [main, replace(main, source_id='duplicate-pdf-scope', group_id='other-group')], version=VERSION)


@pytest.mark.parametrize('damage', [
    'truncated', 'not-pdf', 'wrong-content-type', 'wrong-hash', 'seats', 'rows', 'title',
    'variant', 'columns', 'year', 'group', 'kind',
])
def test_changed_pdf_or_profile_fails_closed(damage):
    profile = next(p for p in SCOPES if p.seats == 5 and not p.extra_priority)
    raw = response(profile)
    current_profile = profile
    current_binding = binding(profile)
    if damage == 'truncated':
        raw = response(profile, raw.body[:len(raw.body) // 2])
    elif damage == 'not-pdf':
        raw = response(profile, b'not a pdf')
    elif damage == 'wrong-content-type':
        raw = response(profile, content_type='text/html')
    elif damage == 'wrong-hash':
        raw = replace(raw, payload_hash='0' * 64)
    elif damage == 'seats':
        current_profile = replace(profile, seats=4)
        current_binding = binding(current_profile)
    elif damage == 'rows':
        current_profile = replace(profile, rows=7)
        current_binding = binding(current_profile)
    elif damage == 'title':
        current_profile = replace(profile, section_title='53.05.06 Композиция Композиция (2 высшее бюджет)')
        current_binding = binding(current_profile)
    elif damage == 'variant':
        current_profile = replace(profile, extra_priority=True)
        current_binding = binding(current_profile)
    elif damage == 'columns':
        columns = tuple(('consent', 15) if name == 'consent' else (name, value) for name, value in profile.columns)
        current_profile = replace(profile, columns=columns)
        current_binding = binding(current_profile)
    elif damage == 'year':
        current_binding = binding(profile, year=2027)
    elif damage == 'group':
        current_binding = binding(profile, group_id='other-group')
    elif damage == 'kind':
        current_binding = binding(profile, kind='live')
    with pytest.raises(AdapterError):
        parse_pdf(raw, current_binding, KEY, current_profile)


@pytest.mark.parametrize(('damage', 'error_code', 'job_state'), [
    ('html', 'invalid_format', 'failed'),
    ('oversize', 'response_too_large', 'failed'),
    ('truncated-document', 'invalid_format', 'failed'),
    ('truncated-download', 'incomplete_response', 'queued'),
])
def test_live_pdf_worker_preserves_publication_after_bad_response(tmp_path, monkeypatch, damage, error_code, job_state):
    monkeypatch.setenv('SOURCE_IDENTITY_KEY', KEY.hex())
    app = create_app(Settings(database_url=f'sqlite:///{tmp_path}/pdf-live.db'))
    dated = next(p for p in SCOPES if p.seats == 5 and not p.extra_priority)
    live = [replace(p, kind='live', proof=replace(p.proof, kind='live')) for p in SCOPES if p.url == dated.url]
    profile = next(p for p in live if p.source_id == dated.source_id)
    registry = Registry((make_pdf_adapter(KEY, live),))
    store = RawStore(tmp_path / 'raw')
    body = (ROOT / profile.proof.fixture).read_bytes()
    headers = {'Content-Type': 'application/pdf', 'Content-Length': str(len(body))}
    endpoint = f'/api/v1/competitions/{profile.group_id}'
    later = NOW + timedelta(minutes=15)

    with TestClient(app) as client:
        engine = app.state.engine
        register_profile(engine, profile, enable=True, registry=registry)
        assert enqueue(engine, profile.source_id, now=NOW)
        stub_worker_response(monkeypatch, headers, body, at=NOW)
        assert run_once(engine, store, registry=registry, now=lambda: NOW)['state'] == 'success'

        snapshot_id = client.get(endpoint).raise_for_status().json()['snapshot']['id']
        rows = client.get(endpoint + '/rows').raise_for_status().json()
        assert rows['total'] == profile.rows and rows['items'][0]['officialRank'] == 1
        with Session(engine) as db:
            status = source_status(db, profile.source_id, now=NOW, registry=registry)
            assert status['state'] == 'fresh' and status['dataKind'] == 'live'
            assert status['workerState'] == 'idle' and status['adapterVersion'] == VERSION
            assert status['publishedSnapshotId'] == snapshot_id

        if damage == 'html':
            body = b'<html><title>Service unavailable</title></html>'
            headers['Content-Length'] = str(len(body))
        elif damage == 'oversize':
            headers['Content-Length'] = str(8 * 1024 * 1024 + 1)
        else:
            body = body[:len(body) // 2]
            if damage == 'truncated-document':
                headers['Content-Length'] = str(len(body))

        assert enqueue(engine, profile.source_id, now=later)
        stub_worker_response(monkeypatch, headers, body, at=later)
        assert run_once(engine, store, registry=registry, now=lambda: later)['state'] == 'failed'
        with Session(engine) as db:
            status = source_status(db, profile.source_id, now=later, registry=registry)
            assert db.get(Source, profile.source_id).last_error_code == error_code
            assert status['workerState'] == job_state
            assert status['publishedSnapshotId'] == snapshot_id
        current = client.get(endpoint).raise_for_status().json()
        assert current['snapshot']['id'] == snapshot_id
        assert [item['id'] for item in current['history']] == [snapshot_id]
        assert client.get(endpoint + '/rows').raise_for_status().json() == rows


def test_two_dated_sources_feed_one_group_history_on_sqlite(tmp_path, monkeypatch):
    monkeypatch.setenv('SOURCE_IDENTITY_KEY', KEY.hex())
    app = create_app(Settings(database_url=f'sqlite:///{tmp_path}/pdf-history.db'))
    group_id = next(p.group_id for p in SCOPES if p.seats == 5)
    profiles = sorted((p for p in SCOPES if p.group_id == group_id), key=lambda p: p.source_updated_at)
    endpoint = f'/api/v1/competitions/{group_id}'
    with TestClient(app) as client:
        registry = app.state.source_registry
        store = RawStore(tmp_path / 'raw')
        snapshots = []
        for index, profile in enumerate(profiles):
            register_profile(app.state.engine, profile, enable=True, registry=registry)
            raw = replace(response(profile), fetched_at=NOW + timedelta(hours=index + 1))
            parsed = registry.resolve(binding(profile)).parse(raw, binding(profile))
            snapshots.append(publish(app.state.engine, profile.source_id, parsed, raw, store, registry=registry))
        value = client.get(endpoint).raise_for_status().json()
        assert value['groupId'] == group_id and value['snapshot']['id'] == snapshots[1]
        assert value['snapshot']['seats'] == 5 and value['snapshot']['sourceUpdatedAt'] == '2026-07-28T00:00:00+00:00'
        assert [(item['id'], item['sourceUpdatedAt'], item['published']) for item in value['history']] == [
            (snapshots[1], '2026-07-28T00:00:00+00:00', True),
            (snapshots[0], '2026-07-27T00:00:00+00:00', False),
        ]
        rows = client.get(endpoint + '/rows').raise_for_status().json()
        assert rows['total'] == 8 and rows['items'][0]['officialRank'] == 1
