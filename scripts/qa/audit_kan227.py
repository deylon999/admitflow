"""Read-only KAN-227 baseline audit over committed registry and reviewed profiles.

This script never fetches a site, writes a database, registers a source, or enables
a worker. It reports what the checked-out repository can prove about reviewed
competition-list sources and the national denominator.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))

from app.catalog.accreditation_registry import load_registry
from app.catalog.national_catalog import load_catalog
from app.catalog.national_coverage import head_ogrn_by_university
from app.sources.profile_catalog import active_catalog, read_profile_data
from app.sources.structured_family import PROFILES as STRUCTURED_PROFILES
from app.sources.table_profiles import PROFILES as TABLE_PROFILES


def catalog_fields(profile):
    return dict(profile.catalog)


def profile_row(profile, family):
    fields = catalog_fields(profile)
    return {
        'sourceId': profile.source_id,
        'groupId': profile.group_id,
        'family': family,
        'adapterVersion': profile.version,
        'year': profile.year,
        'kind': profile.kind,
        'universityId': fields.get('university_id'),
        'universityName': fields.get('university_name'),
        'title': fields.get('title'),
        'studyForm': fields.get('study_form'),
        'funding': fields.get('funding'),
        'category': fields.get('category'),
        'urlHost': urlsplit(profile.url).hostname,
        'rows': profile.rows,
        'seats': profile.seats,
        'attested': profile.proof is not None,
        'verifiedAt': profile.proof.verified_at.isoformat() if profile.proof else None,
    }


def head_inventory(registry, catalog, profiles):
    """Include every domestic head, retaining unknown as an explicit state."""
    head_by_university = head_ogrn_by_university(registry, catalog)
    catalog_by_id = {row.registry_id: row for row in catalog.institutions}
    profiles_by_head = defaultdict(list)
    for profile in profiles:
        ogrn = head_by_university.get(profile['universityId'])
        if ogrn and profile['attested']:
            profiles_by_head[ogrn].append(dict(
                sourceId=profile['sourceId'], groupId=profile['groupId'], year=profile['year'],
                kind=profile['kind'], adapterVersion=profile['adapterVersion'],
                urlHost=profile['urlHost'], verifiedAt=profile['verifiedAt'],
            ))

    institutions = []
    for head in sorted(registry.organisations, key=lambda row: row.ogrn):
        if head.abroad:
            continue
        catalog_row = catalog_by_id.get(head.catalog_registry_id)
        reviewed = sorted(profiles_by_head[head.ogrn], key=lambda row: row['sourceId'])
        institutions.append(dict(
            ogrn=head.ogrn, name=head.name, region=head.region, departmental=head.departmental,
            universityId=catalog_row.id if catalog_row else None,
            officialSite=(catalog_row.official_url if catalog_row else None) or head.official_url,
            state='reviewed_profile' if reviewed else 'unverified',
            profiles=reviewed,
        ))
    if len(institutions) != registry.denominator:
        raise ValueError('head inventory does not match the accreditation denominator')
    return dict(byState=dict(sorted(Counter(row['state'] for row in institutions).items())),
                institutions=institutions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='Write JSON report instead of stdout')
    args = parser.parse_args()

    catalog = load_catalog()
    registry = load_registry()
    by_catalog_id = {row.id: row for row in catalog.institutions}
    profiles = [profile_row(profile, 'html-table') for profile in TABLE_PROFILES.values()]
    profiles += [profile_row(profile, 'json-csv') for profile in STRUCTURED_PROFILES]
    profiles.sort(key=lambda row: row['sourceId'])

    profile_catalog_path = active_catalog(ROOT / 'backend/app/sources/profiles')
    profile_catalog_bytes = profile_catalog_path.read_bytes()
    profile_catalog = read_profile_data(profile_catalog_path)

    inventory = head_inventory(registry, catalog, profiles)
    reviewed_heads = inventory['byState'].get('reviewed_profile', 0)
    universities = set()
    missing_catalog = []
    for row in profiles:
        university = by_catalog_id.get(row['universityId'])
        if university is None:
            missing_catalog.append(row['sourceId'])
            continue
        universities.add(university.id)

    denominator = registry.denominator
    summary = {
        'registryDenominator': denominator,
        'registryOrganisations': len(registry.organisations),
        'registryOnlyOrganisations': len(registry.registry_only),
        'catalogEntries': len(catalog.institutions),
        'catalogEdition': catalog.edition,
        'reviewedProfiles': len(profiles),
        'reviewedTableProfiles': len(TABLE_PROFILES),
        'reviewedStructuredProfiles': len(STRUCTURED_PROFILES),
        'reviewedProfileCatalogEntries': len(profile_catalog['profiles']),
        'attestedProfiles': sum(row['attested'] for row in profiles),
        'reviewedUniversities': len(universities),
        'reviewedHeads': reviewed_heads,
        'reviewedHeadShare': round(reviewed_heads / denominator, 4) if denominator else None,
        'profilesWithoutCatalogUniversity': len(missing_catalog),
        'byYear': dict(sorted(Counter(row['year'] for row in profiles).items())),
        'byKind': dict(sorted(Counter(row['kind'] for row in profiles).items())),
        'byFamily': dict(sorted(Counter(row['family'] for row in profiles).items())),
        'byAdapterVersion': dict(sorted(Counter(row['adapterVersion'] for row in profiles).items())),
        'byHost': dict(sorted(Counter(row['urlHost'] for row in profiles).items())),
    }

    report = {
        'format': 'admitflow-kan227-baseline-audit-v1',
        'scope': 'committed registry, catalog and reviewed source profiles only',
        'network': 'not scanned',
        'database': 'not read',
        'inputs': {
            'catalogSha256': catalog.sha256,
            'catalogEdition': catalog.edition,
            'registrySha256': registry.sha256,
            'registryDatasetDate': registry.dataset_date.isoformat(),
            'profileCatalog': str(profile_catalog_path.relative_to(ROOT)).replace('\\', '/'),
            'profileCatalogSha256': hashlib.sha256(profile_catalog_bytes).hexdigest(),
        },
        'summary': summary,
        'profiles': profiles,
        'headInventory': inventory,
        'gaps': {
            'profilesWithoutCatalogUniversity': missing_catalog,
            'noStructuredProfiles': len(STRUCTURED_PROFILES) == 0,
            'noCurrentYearLiveProfiles': not any(row['kind'] == 'live' for row in profiles),
            'nationalInventoryNotScanned': True,
            'productionRegistryStartsEmpty': True,
        },
        'limits': {
            'sourceSitesChecked': 0,
            'officialOriginalsChecked': 0,
            'coverageClaim': 'reviewed committed profiles only; not national coverage',
        },
    }
    body = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(body, encoding='utf-8')
    else:
        print(body, end='')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
