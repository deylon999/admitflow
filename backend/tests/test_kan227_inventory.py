import importlib.util
from pathlib import Path

from app.catalog.accreditation_registry import load_registry
from app.catalog.national_catalog import load_catalog


path = Path(__file__).resolve().parents[2] / 'scripts/qa/audit_kan227.py'
spec = importlib.util.spec_from_file_location('audit_kan227', path)
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def test_inventory_counts_domestic_heads_and_keeps_missing_profiles_unverified():
    registry = load_registry()
    catalog = load_catalog()
    domestic = {head.ogrn for head in registry.organisations if not head.abroad}
    head_by_university = audit.head_ogrn_by_university(registry, catalog)
    profile = next(p for p in audit.TABLE_PROFILES.values()
                   if dict(p.catalog).get('university_id') in head_by_university)
    reviewed = audit.profile_row(profile, 'html-table')
    unreviewed = dict(reviewed, sourceId='pending-review', attested=False)
    report = audit.head_inventory(registry, catalog, [reviewed, unreviewed])
    rows = report['institutions']

    assert len(rows) == len(domestic) == registry.denominator
    assert [row['ogrn'] for row in rows] == sorted(domestic)
    assert report['byState'] == {'reviewed_profile': 1, 'unverified': len(domestic) - 1}
    matched, = (row for row in rows if row['profiles'])
    source, = matched['profiles']
    assert matched['universityId'] == reviewed['universityId']
    assert source['sourceId'] == reviewed['sourceId']
    assert source['year'] == reviewed['year']
    assert source['kind'] == reviewed['kind']


def test_navigation_observations_require_matching_catalogue_and_institution():
    from hashlib import sha256
    import json
    import pytest

    catalog = b'catalogue\n'
    page_url = 'https://example.org/admissions/'
    artifact = {
        'format': 'admitflow-admissions-inventory-v1',
        'catalogSha256': sha256(b'catalogue\r\n').hexdigest(),
        'institutions': [{'registryId': '12', 'homepageState': 'discovered', 'selectedUrls': [page_url]}],
        'pages': [{'requestedUrl': page_url, 'registryIds': ['12'], 'state': 'discovered',
                   'pageKind': 'candidate-table', 'listEvidence': [{'observedRows': 38}]}],
    }
    observations = audit.navigation_evidence(json.dumps(artifact).encode(), catalog)
    result = audit.head_inventory(load_registry(), load_catalog(), [], observations)
    assert result['byState'] == {'unverified': 785}
    assert result['navigationSummary'] == dict(headsWithObservations=1, headsWithSelectedPages=1, headsWithListTables=1)
    evidence, = (row['navigationEvidence'] for row in result['institutions'] if row['navigationEvidence'])
    assert evidence['pages'][0]['observedTableCount'] == 1
    assert 'observedRows' not in evidence['pages'][0]
    with pytest.raises(ValueError, match='catalogue mismatch'):
        audit.navigation_evidence(json.dumps(artifact).encode(), b'other catalogue')
    artifact['pages'][0]['registryIds'] = ['13']
    with pytest.raises(ValueError, match='institution mismatch'):
        audit.navigation_evidence(json.dumps(artifact).encode(), catalog)
