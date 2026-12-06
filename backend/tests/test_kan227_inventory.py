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
