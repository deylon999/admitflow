"""Exercise the archive rehearsal without distributing any private captures."""
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

from app.core.config import Settings
from app.main import create_app
from app.sources.storage import RawStore
from app.sources.table_profiles import PROFILES
from native_support import postgres_engine

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def rehearsal(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))
    from scripts.qa import replay_kan227_captures
    return replay_kan227_captures


@pytest.mark.parametrize('date', ['2026-12-14', '2026-12-21'])
def test_selects_only_one_verified_pair(rehearsal, tmp_path, monkeypatch, date):
    store = RawStore(tmp_path)
    pair = tuple(dict(digest=store.put(body)) for body in (b'synthetic BGU', b'synthetic SGU'))
    monkeypatch.setitem(rehearsal.HTML_CAPTURES, date, pair)
    assert rehearsal.select_html_date(store, None) == date
    rehearsal.check_originals(store, pair)
    other = next(key for key in rehearsal.HTML_CAPTURES if key != date)
    assert rehearsal.select_html_date(store, other) == other
    with pytest.raises(SystemExit, match='raw_unavailable'):
        rehearsal.check_originals(store, rehearsal.HTML_CAPTURES[other])


def test_multiple_dates_require_explicit_selection_even_if_one_is_incomplete(rehearsal, tmp_path):
    store = RawStore(tmp_path)
    old = rehearsal.HTML_CAPTURES['2026-12-14']
    new = rehearsal.HTML_CAPTURES['2026-12-21']
    (tmp_path / old[0]['digest']).write_bytes(b'wrong body')
    for item in (new[1], new[0], old[1]):
        (tmp_path / item['digest']).write_bytes(b'wrong body')
        with pytest.raises(SystemExit, match='--html-capture-date'):
            rehearsal.select_html_date(store, None)


@pytest.mark.parametrize('capture_date', [None, '2026-12-21'])
def test_reports_all_missing_or_corrupt_originals_before_replay(rehearsal, monkeypatch, tmp_path, capture_date):
    originals = tmp_path / 'originals'
    originals.mkdir()
    destination = tmp_path / 'destination'
    args = ['replay', '--originals', str(originals), '--destination', str(destination), '--include-mosconsv']
    if capture_date:
        args.extend(['--html-capture-date', capture_date])
    monkeypatch.setattr(sys, 'argv', args)
    monkeypatch.setenv('DATABASE_URL', 'postgresql+psycopg://localhost/admitflow_kan227_unreachable')
    html = rehearsal.HTML_CAPTURES[capture_date or '2026-12-14']
    (originals / html[0]['digest']).write_bytes(b'wrong body')
    with pytest.raises(SystemExit) as exc:
        rehearsal.main()
    errors = str(exc.value).splitlines()[1:]
    assert errors == [
        html[0]['digest'] + ' (raw_hash_mismatch)',
        html[1]['digest'] + ' (raw_unavailable)',
        rehearsal.MOSCONSV_RECEIPTS[0]['digest'] + ' (raw_unavailable)',
        rehearsal.MOSCONSV_RECEIPTS[2]['digest'] + ' (raw_unavailable)',
    ]
    assert not destination.exists()


@pytest.mark.postgres
def test_replay_preserves_both_pdf_histories_on_postgres(rehearsal, postgres_engine, tmp_path, monkeypatch):
    monkeypatch.setenv('SOURCE_IDENTITY_KEY', 'ab' * 32)
    settings = Settings(database_url=postgres_engine.url.render_as_string(hide_password=False),
                        auto_create_schema=False)
    originals = RawStore(tmp_path / 'originals')
    destination = RawStore(tmp_path / 'destination')
    receipts = []
    for item in rehearsal.MOSCONSV_RECEIPTS:
        proof = PROFILES[item['source_id']].proof
        digest = originals.put((ROOT / proof.fixture).read_bytes(), proof.fixture_sha256)
        receipts.append(dict(item, digest=digest))
    app = create_app(settings)
    with TestClient(app) as client:
        runs = []
        for _ in range(2):
            results = [rehearsal.replay(postgres_engine, app.state.source_registry, originals, destination, item)
                       for item in receipts]
            runs.append([item['firstSnapshot'] for item in results])
            groups = rehearsal.verify_group_history(client, results)
            assert len(groups) == 2
            assert [(item['seats'], item['rows']) for item in results] == [(5, 8), (1, 1)] * 2
            for group in groups:
                assert group['sourceState'] == 'archived' and group['historyCount'] == 2
                assert group['sourceUpdatedAt'] == ['2026-07-28T00:00:00+00:00', '2026-07-27T00:00:00+00:00']
                assert group['fetchedAt'] == ['2026-12-18T12:05:00+00:00', '2026-12-18T12:00:00+00:00']
        assert len(set(runs[0])) == 4 and runs[0] == runs[1]
