from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest

from app.sources.contracts import AdapterError, SourceBinding
from app.sources.fetcher import FetchResult
from app.sources.table_family import DETAILS_VERSION, make_table_adapter
from app.sources.table_profiles import PROFILES


def test_mspi_archive_rejects_changed_bytes_and_scopes_selected_sections():
    profiles = [profile for profile in PROFILES.values() if profile.version == DETAILS_VERSION]
    assert sorted((profile.section_index, profile.rows, profile.seats) for profile in profiles) == [
        (0, 27, 2), (1, 39, 15), (3, 25, 10),
    ]
    first = profiles[0]
    fixture = Path(__file__).resolve().parents[2] / first.proof.fixture
    body = fixture.read_bytes()
    fixture_hash = sha256(body).hexdigest()
    assert fixture_hash == first.proof.fixture_sha256
    fixture_profiles = [replace(profile, proof=replace(profile.proof, original_sha256=fixture_hash))
                        for profile in profiles]
    decoder = make_table_adapter(b't' * 32, fixture_profiles, version=DETAILS_VERSION)
    real_decoder = make_table_adapter(b't' * 32, profiles, version=DETAILS_VERSION)
    first_keys = set()
    for profile in profiles:
        binding = SourceBinding(profile.source_id, profile.group_id, profile.year, profile.url,
                                'mspi.moscow', DETAILS_VERSION, 'archive', True)
        response = FetchResult(profile.url, body, 'text/html', fixture_hash, first.proof.verified_at, 'utf-8')
        parsed = decoder.parse(response, binding)
        assert parsed.complete and (len(parsed.entries), parsed.seats) == (profile.rows, profile.seats)
        assert first_keys.isdisjoint(row.candidate_key for row in parsed.entries)
        first_keys.update(row.candidate_key for row in parsed.entries)
        with pytest.raises(AdapterError, match='invalid_format'):
            real_decoder.parse(response, binding)
