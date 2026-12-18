"""Third KAN-227 stage: follow list-shaped links from cached admissions pages.

Reads the admissions inventory and its private body cache, extracts deeper
official links that look like ranking/competition lists, then fetches only those
pages with the same bounded fetcher. No source is registered and no candidate
row values are exported.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'backend'), str(ROOT)]

from app.sources.navigation import admissions_link_score
from scripts.data.admissions_inventory import inspect_observation
from scripts.data.source_inventory import discover, target


def cached_body(cache, page):
    name = page.get('bodyFile')
    if not name:
        return None
    path = cache / name
    if not path.is_file():
        return None
    body = path.read_bytes()
    if hashlib.sha256(body).hexdigest() != page.get('payloadHash'):
        return None
    return body


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, default=ROOT / 'test-results/kan227-admissions-inventory.json')
    parser.add_argument('--cache', type=Path, default=ROOT / 'backend/var/research/kan227-admissions-pages')
    parser.add_argument('--output', type=Path, default=ROOT / 'test-results/kan227-deep-admissions.json')
    parser.add_argument('--workers', type=int, choices=range(1, 9), default=6)
    parser.add_argument('--per-page', type=int, choices=range(1, 4), default=2)
    parser.add_argument('--max-pages', type=int, default=0, help='0 fetches every selected deep link')
    args = parser.parse_args()
    report = json.loads(args.input.read_text(encoding='utf-8'))
    if report.get('format') != 'admitflow-admissions-inventory-v1':
        raise SystemExit('Unsupported admissions inventory format')
    seen = {page['requestedUrl'] for page in report.get('pages', [])}
    selected = {}
    no_body = 0
    for page in report.get('pages', []):
        body = cached_body(args.cache, page)
        if body is None:
            no_body += 1
            continue
        base = page.get('finalUrl') or page['requestedUrl']
        discovered = discover(body, base, page.get('charset'))
        ranked = []
        for link in discovered.get('links', []):
            score = admissions_link_score(link['url'], link.get('label', ''))
            if score < 90:
                continue
            try:
                url = target(link['url'])
            except (ValueError, UnicodeError):
                continue
            if url in seen or url == page['requestedUrl']:
                continue
            ranked.append((score, url, link.get('label', '')))
        for score, url, label in sorted(ranked, key=lambda item: (-item[0], item[1]))[:args.per_page]:
            entry = selected.setdefault(url, dict(url=url, score=score, label=label, registryIds=set(), parents=[]))
            entry['score'] = max(entry['score'], score)
            entry['registryIds'].update(page.get('registryIds', []))
            entry['parents'].append(page['requestedUrl'])

    urls = sorted(selected, key=lambda url: (-selected[url]['score'], url))
    if args.max_pages:
        urls = urls[:args.max_pages]
    pages = {}
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        jobs = {pool.submit(inspect_observation, url, args.cache): url for url in urls}
        for index, job in enumerate(as_completed(jobs)):
            url = jobs[job]
            try:
                pages[url] = job.result()
            except Exception as error:
                pages[url] = {'requestedUrl': url, 'state': 'error', 'error': type(error).__name__,
                              'listEvidence': []}
            if (index + 1) % 25 == 0:
                print(f'deep pages {index + 1}/{len(urls)}', flush=True)

    rows = []
    for url in urls:
        page = pages[url]
        entry = selected[url]
        rows.append(dict(
            requestedUrl=url,
            state=page.get('state'),
            error=page.get('error'),
            finalUrl=page.get('finalUrl'),
            contentType=page.get('contentType'),
            formatHints=page.get('formatHints', []),
            pageKind=page.get('pageKind'),
            listEvidence=page.get('listEvidence', []),
            score=entry['score'],
            label=entry['label'],
            registryIds=sorted(entry['registryIds']),
            parents=sorted(set(entry['parents'])),
        ))
    output = dict(
        format='admitflow-kan227-deep-admissions-v1',
        sourceInventorySha256=report.get('sourceInventorySha256'),
        inputPages=len(report.get('pages', [])),
        cachedBodiesWithoutBody=no_body,
        selectedDeepPages=len(urls),
        fetchedDeepPages=len(rows),
        candidateTablePages=sum(bool(row['listEvidence']) for row in rows),
        counts=dict(sorted(Counter(row['state'] for row in rows).items())),
        pages=rows,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: value for key, value in output.items() if key != 'pages'}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
