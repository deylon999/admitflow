"""KAN-227 national head inventory over the accreditation registry.

Scans one official homepage per domestic head organisation, using the same
bounded fetcher, robots policy and cache as the reviewed source inventory.
It never downloads candidate lists, registers a Source, or enables a worker.
The output is an observation registry, not a coverage claim.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'backend'), str(ROOT)]

from app.catalog.accreditation_registry import load_registry
from app.catalog.national_catalog import load_catalog
from app.sources.navigation import admissions_link_score
from app.sources.table_profiles import PROFILES as TABLE_PROFILES
from app.sources.structured_family import PROFILES as STRUCTURED_PROFILES
from scripts.data.source_inventory import observe, target


def reviewed_universities():
    result = {}
    for profile in (*TABLE_PROFILES.values(), *STRUCTURED_PROFILES):
        fields = dict(profile.catalog)
        result.setdefault(fields.get('university_id'), []).append(dict(
            sourceId=profile.source_id,
            groupId=profile.group_id,
            adapterVersion=profile.version,
            year=profile.year,
            kind=profile.kind,
            rows=profile.rows,
            seats=profile.seats,
            attested=profile.proof is not None,
        ))
    return result


def candidate_links(links):
    ranked = []
    for link in links or []:
        score = admissions_link_score(link['url'], link.get('label', ''))
        if score:
            ranked.append(dict(url=link['url'], label=link.get('label', ''), score=score,
                               external=bool(link.get('external'))))
    return sorted(ranked, key=lambda row: (-row['score'], row['url']))[:20]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--limit', type=int, default=0, help='0 scans every domestic head')
    parser.add_argument('--workers', type=int, choices=range(1, 9), default=6)
    parser.add_argument('--cache', type=Path, default=ROOT / 'backend/var/research/kan227-homepages')
    parser.add_argument('--output', type=Path, default=ROOT / 'test-results/kan227-national-inventory.json')
    parser.add_argument('--offline', action='store_true', help='Use cache observations only')
    args = parser.parse_args()

    registry = load_registry()
    catalog = load_catalog()
    catalog_by_registry = {row.registry_id: row for row in catalog.institutions if not row.is_branch}
    reviewed = reviewed_universities()
    heads = [org for org in registry.organisations if not org.abroad]
    if args.limit:
        heads = heads[:args.limit]

    requests = {}
    rows = []
    for org in heads:
        catalog_row = catalog_by_registry.get(org.catalog_registry_id) if org.catalog_registry_id else None
        official = org.official_url or (catalog_row.official_url if catalog_row else None)
        entry = dict(
            ogrn=org.ogrn,
            registryId=org.catalog_registry_id,
            name=org.name,
            shortName=org.short_name,
            region=org.region,
            departmental=org.departmental,
            officialUrl=official,
            reviewedProfiles=reviewed.get(catalog_row.id, []) if catalog_row else [],
        )
        if not official:
            entry.update(state='unknown_site', error='official_site_missing', links=[], candidateLinks=[], formatHints=[])
            rows.append(entry)
            continue
        try:
            url = target(official)
        except (ValueError, UnicodeError):
            entry.update(state='invalid_site', error='invalid_official_site', links=[], candidateLinks=[], formatHints=[])
            rows.append(entry)
            continue
        entry['requestedUrl'] = url
        requests.setdefault(url, []).append(entry)

    observations = {}
    args.cache.mkdir(parents=True, exist_ok=True)
    if args.offline:
        for url in requests:
            key = hashlib.sha256(url.encode()).hexdigest()
            path = args.cache / (key + '.json')
            if path.exists():
                observations[url] = json.loads(path.read_text(encoding='utf-8'))
    else:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            jobs = {pool.submit(observe, url, args.cache): url for url in requests}
            for index, job in enumerate(as_completed(jobs)):
                url = jobs[job]
                observations[url] = job.result()
                if (index + 1) % 25 == 0:
                    print(f'homepages {index + 1}/{len(requests)}', flush=True)

    for url, entries in requests.items():
        observation = observations.get(url, {})
        links = observation.get('links', [])
        candidates = candidate_links(links)
        for entry in entries:
            entry.update(
                state=observation.get('state', 'not_scanned'),
                error=observation.get('error'),
                finalUrl=observation.get('finalUrl'),
                robotsState=observation.get('robotsState', 'unknown'),
                checkedAt=observation.get('checkedAt'),
                contentType=observation.get('contentType'),
                payloadHash=observation.get('payloadHash'),
                formatHints=observation.get('formatHints', []),
                links=links,
                candidateLinks=candidates,
            )
            if entry['reviewedProfiles']:
                entry['state'] = 'reviewed'
            rows.append(entry)

    rows.sort(key=lambda row: (not bool(row['reviewedProfiles']), row['name'], row['ogrn']))
    states = Counter(row['state'] for row in rows)
    reviewed_heads = sum(bool(row['reviewedProfiles']) for row in rows)
    report = dict(
        format='admitflow-kan227-national-inventory-v1',
        generatedAt=datetime.now(timezone.utc).isoformat(),
        registry=dict(datasetDate=registry.dataset_date.isoformat(), sha256=registry.sha256,
                      denominator=registry.denominator, scannedHeads=len(rows)),
        catalog=dict(sha256=catalog.sha256, edition=catalog.edition),
        catalogSha256=catalog.sha256,
        limits=dict(workers=args.workers, perHostConcurrent=1, timeoutSeconds=5,
                    maxBytes=2 * 1024 * 1024, network=not args.offline),
        counts=dict(sorted(states.items())),
        reviewedHeads=reviewed_heads,
        reviewedShare=round(reviewed_heads / registry.denominator, 4) if registry.denominator else None,
        headsWithCandidateLinks=sum(bool(row.get('candidateLinks')) for row in rows),
        headsWithReviewedProfiles=reviewed_heads,
        institutions=rows,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temporary.replace(args.output)
    print(json.dumps({key: value for key, value in report.items() if key != 'institutions'}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
