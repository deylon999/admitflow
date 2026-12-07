"""Capture MICCEDU institution pages of past monitoring editions for KAN-232.

Fetches /iam/<edition>/_vpo/inst.php?id=<id> for every head organisation of the
2025 catalog and editions 2016-2025, keeps the page hash and only the tables
the dataset needs (institution info, education indicators, result series),
and writes JSON lines (gzip) for scripts/build_admission_history.py.

The site is reachable from Russian networks only. Two workers with a pause
after every request, as in scripts/capture_catalog.py. Already captured pages
are skipped, so an interrupted run can continue.

Usage:
    python scripts/capture_admission_history.py --output capture.jsonl.gz [--editions 2016-2025]
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import time
import sys
from urllib.error import HTTPError
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.data.build_admission_history import CATALOG, EDITIONS

PAGE = 'https://monitoring.miccedu.ru/iam/{edition}/_vpo/inst.php?id={id}'
MAX_PAGE_BYTES = 5 * 1024 * 1024


def extract(body):
    """Full page bytes -> the three tables the dataset uses, as HTML strings (None when absent)."""
    doc = BeautifulSoup(body.decode('utf-8'), 'html.parser')
    info = doc.select_one('table#info')
    edu = next((t for t in doc.find_all('table')
                if any(c.get_text(strip=True) == '1.1' for row in t.find_all('tr') for c in row.find_all('td', limit=1))), None)
    result = doc.select_one('table#result')
    return {k: None if v is None else str(v) for k, v in dict(info=info, edu=edu, result=result).items()}


def store_original(directory, body, digest):
    target = directory / f'{digest}.html'
    if target.exists():
        if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
            raise ValueError('cached historical page hash mismatch')
        return
    filename = None
    try:
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as pending:
            filename = Path(pending.name)
            pending.write(body)
        filename.replace(target)
    finally:
        if filename is not None:
            filename.unlink(missing_ok=True)


def record(registry_id, edition, fetch, *, originals=None):
    url = PAGE.format(edition=edition, id=registry_id)
    row = dict(registryId=registry_id, edition=edition, url=url, fetchedAt=datetime.now(timezone.utc).isoformat(),
               status=None, bytes=0, sha256=None, info=None, edu=None, result=None)
    status, body = fetch(url)
    row['status'] = status
    if status == 200:
        row.update(bytes=len(body), sha256=hashlib.sha256(body).hexdigest(), **extract(body))
        if originals is not None:
            store_original(originals, body, row['sha256'])
    return row


def http(url):
    request = Request(url, headers={'User-Agent': 'AdmitFlow-HistoryResearch/1.0', 'Accept': 'text/html'})
    try:
        response = urlopen(request, timeout=25)
    except HTTPError as error:
        return error.code, b''
    with response:
        if urlsplit(response.url).hostname != 'monitoring.miccedu.ru':
            raise ValueError('unexpected redirect')
        body = response.read(MAX_PAGE_BYTES + 1)
    if len(body) > MAX_PAGE_BYTES:
        raise ValueError('page too large')
    return response.status, body


def editions(value):
    """Parse one official monitoring edition or an inclusive range."""
    try:
        parts = value.split('-')
        start, end = int(parts[0]), int(parts[-1])
        if len(parts) > 2 or not (EDITIONS[0] <= start <= end <= EDITIONS[-1]):
            raise ValueError()
    except ValueError:
        raise argparse.ArgumentTypeError(f'expected an edition or range within {EDITIONS[0]}–{EDITIONS[-1]}') from None
    return tuple(range(start, end + 1))


def positive_count(value):
    try:
        count = int(value)
        if count <= 0:
            raise ValueError()
        return count
    except ValueError:
        raise argparse.ArgumentTypeError('expected a positive page count') from None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--pause', type=float, default=0.5)
    parser.add_argument('--editions', type=editions, default=EDITIONS)
    parser.add_argument('--max-pages', type=positive_count, help='Limit new requests in this invocation')
    parser.add_argument('--originals', type=Path, help='Save the exact bytes of new successful pages by SHA-256')
    args = parser.parse_args(argv)
    if args.originals is not None:
        args.originals.mkdir(mode=0o700, parents=True, exist_ok=True)
    heads = [r['registryId'] for r in json.loads(CATALOG.read_text(encoding='utf-8'))['institutions'] if not r['isBranch']]
    done = set()
    if args.output.exists():
        with gzip.open(args.output, 'rt', encoding='utf-8') as source:
            done = {(r['registryId'], r['edition']) for r in map(json.loads, source)}
    todo = [(i, e) for e in sorted(args.editions, reverse=True) for i in heads if (i, e) not in done]
    todo = todo[:args.max_pages]
    lock = threading.Lock()

    def run(item):
        try:
            row = record(*item, http, originals=args.originals)
            if row['status'] in (408, 429) or 500 <= row['status'] < 600:
                return False
        except (URLError, TimeoutError):
            return False
        finally:
            time.sleep(args.pause)
        with lock, gzip.open(args.output, 'at', encoding='utf-8') as sink:
            sink.write(json.dumps(row, ensure_ascii=False) + '\n')
        return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        stored = 0
        for count, written in enumerate(pool.map(run, todo), 1):
            stored += written
            if count % 100 == 0:
                print(f'{count}/{len(todo)}', flush=True)
    print(f'Attempted: {len(todo)}, saved: {stored}, retry on next run: {len(todo) - stored}', flush=True)
    return int(stored != len(todo))


if __name__ == '__main__':
    raise SystemExit(main())
