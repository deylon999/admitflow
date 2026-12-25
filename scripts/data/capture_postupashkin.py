"""Capture public Postupashkin 2026 admission metadata and optionally list rows.

Owner-authorized import source. Raw HTML and JSON stay in the ignored backend/var
tree; only the fetch cache is reused on repeat runs. This script does not modify
the database, official coverage, or the source registry.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import re
import secrets
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[2]
ORIGIN = 'https://www.postupashkin.ru'
INDEX_URL = ORIGIN + '/priem-2026/prikazy'
USER_AGENT = 'Mozilla/5.0'
USER_AGENTS = (
    'Mozilla/5.0',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Safari/605.1.15',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 Edg/130.0.0.0',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:132.0) Gecko/20100101 Firefox/132.0',
    'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
    'Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0',
    'Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1',
    'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 YaBrowser/24.10.0.0 Safari/537.36',
)


def soup(body):
    return BeautifulSoup(body.decode('utf-8', errors='strict'), 'html.parser')


def number(value):
    digits = re.sub(r'[^\d-]', '', value or '')
    return int(digits) if digits else None


def leading_number(value):
    match = re.match(r'^([\d\s]+)', clean(value or ''))
    return number(match.group(1)) if match else None


def clean(value):
    return ' '.join((value or '').split())


def set_user_agent(index):
    global USER_AGENT
    USER_AGENT = USER_AGENTS[index % len(USER_AGENTS)]
    return USER_AGENT


def read_user_agent_index(path):
    try:
        value = int(path.read_text(encoding='ascii').strip())
    except (OSError, ValueError):
        value = 0
    return value % len(USER_AGENTS)


def write_user_agent_index(path, index):
    path.write_text(f'{index % len(USER_AGENTS)}\n', encoding='ascii')


class Fetcher:
    def __init__(self, cache, delay):
        self.cache = cache
        self.delay = delay
        self.cache.mkdir(parents=True, exist_ok=True)

    def fetch(self, url, *, accept='text/html'):
        name = hashlib.sha256(url.encode('utf-8')).hexdigest()[:32]
        path = self.cache / f'{name}.body'
        meta_path = self.cache / f'{name}.meta.json'
        if path.exists() and meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding='utf-8'))
            if meta.get('url') == url:
                return path.read_bytes(), meta
        if self.delay:
            time.sleep(self.delay)
        request = Request(url, headers={'User-Agent': USER_AGENT, 'Accept': accept})
        last_error = None
        for attempt in range(3):
            try:
                with urlopen(request, timeout=30) as response:
                    host = urlsplit(response.url).hostname
                    if host != 'www.postupashkin.ru':
                        raise ValueError('unexpected redirect host')
                    body = response.read(5 * 1024 * 1024 + 1)
                    if len(body) > 5 * 1024 * 1024:
                        raise ValueError('page exceeds 5 MiB bound')
                break
            except HTTPError as error:
                last_error = error
                if error.code not in (429, 500, 502, 503, 504) or attempt == 2:
                    raise
                delay = 2 + attempt * 3
                retry_after = error.headers.get('Retry-After') if error.headers else None
                if retry_after and retry_after.isdigit():
                    delay = max(delay, min(60, int(retry_after)))
                time.sleep(delay)
            except (URLError, TimeoutError) as error:
                last_error = error
                if attempt == 2:
                    raise
                time.sleep(1 + attempt * 2)
        else:
            raise last_error
        meta = {
            'url': url,
            'fetchedAt': datetime.now(timezone.utc).isoformat(),
            'sha256': hashlib.sha256(body).hexdigest(),
            'bytes': len(body),
        }
        path.write_bytes(body)
        meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding='utf-8')
        return body, meta

    def cached(self, url):
        name = hashlib.sha256(url.encode('utf-8')).hexdigest()[:32]
        return (self.cache / f'{name}.body').exists()

    def probe(self, url, *, accept='application/json'):
        """Check live access without reading or writing the response cache."""
        if self.delay:
            time.sleep(self.delay)
        request = Request(url, headers={'User-Agent': USER_AGENT, 'Accept': accept})
        with urlopen(request, timeout=30) as response:
            host = urlsplit(response.url).hostname
            if host != 'www.postupashkin.ru':
                raise ValueError('unexpected redirect host')
            response.read(64)
            return response.status


def parse_index(body, meta):
    doc = soup(body)
    universities = []
    for tr in doc.select('tbody#prBody tr'):
        link = tr.select_one('td a.vz')
        if link is None or not tr.get('data-q'):
            continue
        href = link.get('href', '')
        parts = [p for p in href.split('?')[0].split('/') if p]
        if len(parts) != 4 or parts[0] != 'catalog' or parts[2] != 'priem-2026' or parts[3] != 'prikazy':
            raise ValueError('unexpected university link')
        cells = [clean(cell.get_text(' ', strip=True)) for cell in tr.find_all('td', recursive=False)]
        external = []
        for anchor in tr.find_all('a', href=True):
            url = anchor['href']
            if url.startswith(('http://', 'https://')):
                external.append({'url': url, 'title': anchor.get('title') or ''})
        universities.append({
            'slug': parts[1],
            'sourceUrl': urljoin(ORIGIN, href),
            'name': clean(tr.get('data-q')),
            'displayName': clean(link.get_text(' ', strip=True)),
            'city': cells[1] if len(cells) > 1 else None,
            'statusFlags': clean(tr.get('data-f')).split(),
            'budgetPlaces': number(tr.get('data-bp')),
            'mainPlaces': number(tr.get('data-mp')),
            'quotaPlaces': number(tr.get('data-qp')),
            'paidPlaces': number(tr.get('data-pp')),
            'bvi': number(tr.get('data-bvi')),
            'enrolled': number(tr.get('data-enr')),
            'cells': cells,
            'officialLinks': external,
        })
    if not universities:
        raise ValueError('index table is empty')
    return {
        'capturedAt': meta['fetchedAt'],
        'sourceUrl': meta['url'],
        'sha256': meta['sha256'],
        'sourceDescription': (doc.find('meta', attrs={'name': 'description'}) or {}).get('content'),
        'universitiesCount': len(universities),
        'universities': universities,
    }


def parse_university(body, meta, slug):
    doc = soup(body)
    groups = []
    tables = doc.find_all('table')
    for table in tables:
        heading_node = table.find_previous(['h2', 'h3', 'h4'])
        heading = clean(heading_node.get_text(' ', strip=True)) if heading_node else None
        rows = table.find_all('tr')
        if not rows:
            continue
        headers = [clean(cell.get_text(' ', strip=True)) for cell in rows[0].find_all(['th', 'td'])]
        if not headers or headers[0] != 'Направление':
            continue
        index = {label: pos for pos, label in enumerate(headers)}
        for tr in rows[1:]:
            cells_el = tr.find_all('td', recursive=False)
            if not cells_el:
                continue
            cells = [clean(cell.get_text(' ', strip=True)) for cell in cells_el]
            def value(label):
                pos = index.get(label)
                return cells[pos] if pos is not None and pos < len(cells) else None
            links = [a['href'] for a in tr.find_all('a', href=True)]
            list_link = next((href for href in links if re.search(r'/list/\d+$', href)), None)
            enrolled_text = value('✅ Зачислено') or ''
            enrolled = re.search(r'(\d[\d\s]*)', enrolled_text)
            order_count = re.search(r'приказ вуза:\s*(\d[\d\s]*)', enrolled_text)
            groups.append({
                'universitySlug': slug,
                'sourceUrl': meta['url'],
                'section': heading,
                'direction': value('Направление'),
                'levelForm': value('Уровень · форма'),
                'places': number(value('Мест')),
                'applications': number(value('Заявл.')),
                'consents': number(value('Согласий')),
                'bvi': number(value('в т.ч. БВИ')),
                'enrolled': number(enrolled.group(1)) if enrolled else None,
                'enrolledText': enrolled_text or None,
                'orderEnrolled': number(order_count.group(1)) if order_count else None,
                'cutoff': value('Проходной по приказу'),
                'listPath': list_link,
                'listUrl': urljoin(ORIGIN, list_link) if list_link else None,
                'listGid': int(re.search(r'/list/(\d+)$', list_link).group(1)) if list_link else None,
                'cells': cells,
            })
    return {
        'capturedAt': meta['fetchedAt'],
        'sourceUrl': meta['url'],
        'sha256': meta['sha256'],
        'universitySlug': slug,
        'title': clean(doc.title.get_text()) if doc.title else None,
        'groupsCount': len(groups),
        'groups': groups,
    }


def candidate_key(secret, group_id, public_id):
    value = json.dumps(['postupashkin', str(group_id), 2026, public_id], ensure_ascii=False, separators=(',', ':'))
    return hmac.new(secret, value.encode('utf-8'), hashlib.sha256).hexdigest()


def parse_list(payload, meta, group, secret=None):
    rows = []
    if payload.get('gate_locked'):
        return {
            'capturedAt': meta['fetchedAt'],
            'sourceUrl': meta['url'],
            'sha256': meta['sha256'],
            'listGid': group['listGid'],
            'gateLocked': True,
            'rows': [],
        }
    doc = BeautifulSoup(payload.get('html') or '', 'html.parser')
    for tr in doc.select('tr[id^="app-"]'):
        cells_el = tr.find_all('td', recursive=False)
        cells = [clean(cell.get_text(' ', strip=True)) for cell in cells_el]
        if len(cells) < 7:
            continue
        app_no = cells[1]
        rank_text = cells[0]
        row = {
            'publicId': app_no,
            'officialRank': number(re.match(r'(\d[\d\s]*)', rank_text).group(1)) if re.match(r'(\d[\d\s]*)', rank_text) else None,
            'score': leading_number(cells[2]),
            'individualAchievements': cells[3],
            'bviVpp': cells[4],
            'priority': number(cells[5]) if cells[5] != '—' else None,
            'consentText': cells[6],
            'consent': tr.get('data-consent'),
            'place': number(tr.get('data-place')) if tr.get('data-place') else None,
            'review': tr.get('data-review'),
            'enrolled': 'зачислен' in rank_text.lower(),
            'rankText': rank_text,
            'rowClasses': tr.get('class') or [],
        }
        if secret is not None:
            row['candidateKey'] = candidate_key(secret, group['listGid'], app_no)
        rows.append(row)
    meta_fields = {k: v for k, v in payload.items() if k not in ('html', 'eff')}
    meta_fields.pop('gate_locked', None)
    return {
        'capturedAt': meta['fetchedAt'],
        'sourceUrl': meta['url'],
        'sha256': meta['sha256'],
        'listGid': group['listGid'],
        'rowCount': len(rows),
        'rows': rows,
        'listMeta': meta_fields,
    }


def write_jsonl(path, records):
    temporary = path.with_suffix(path.suffix + '.tmp')
    with temporary.open('w', encoding='utf-8', newline='\n') as out:
        for record in records:
            out.write(json.dumps(record, ensure_ascii=False, separators=(',', ':')) + '\n')
    temporary.replace(path)


def build_report(summary, universities, groups):
    return {
        'format': 'admitflow-postupashkin-prikazy-capture-v1',
        'sourceUrl': summary['sourceUrl'],
        'sourceCapturedAt': summary['capturedAt'],
        'sourceSha256': summary['sha256'],
        'generatedAt': datetime.now(timezone.utc).isoformat(),
        'universities': len(universities),
        'universitiesWithGroupTables': len({g['universitySlug'] for g in groups}),
        'groups': len(groups),
        'totalsFromIndex': {
            'budgetPlaces': sum(r['budgetPlaces'] or 0 for r in universities),
            'mainPlaces': sum(r['mainPlaces'] or 0 for r in universities),
            'quotaPlaces': sum(r['quotaPlaces'] or 0 for r in universities),
            'paidPlaces': sum(r['paidPlaces'] or 0 for r in universities),
            'bvi': sum(r['bvi'] or 0 for r in universities),
            'enrolled': sum(r['enrolled'] or 0 for r in universities),
        },
        'groupTotals': {
            'places': sum(g['places'] or 0 for g in groups),
            'applications': sum(g['applications'] or 0 for g in groups),
            'consents': sum(g['consents'] or 0 for g in groups),
            'bvi': sum(g['bvi'] or 0 for g in groups),
            'enrolled': sum(g['enrolled'] or 0 for g in groups),
            'orderEnrolled': sum(g['orderEnrolled'] or 0 for g in groups),
        },
        'statusCounts': {' '.join(flags): count for flags, count in Counter(tuple(r['statusFlags']) for r in universities).most_common()},
        'sectionCounts': dict(Counter((g['section'] or '').split(' · ')[0] for g in groups)),
        'notes': [
            'Captured from the public /priem-2026/prikazy page and each university /priem-2026/prikazy summary page.',
            'Raw HTML stays in ignored backend/var/research/postupashkin; normalized data stays in ignored backend/var/postupashkin.',
            'This is Postupashkin aggregator provenance, not an officially verified AdmitFlow catalog import.',
            'Individual applicant list rows require --lists; they live on separate /list/<gid> pages.',
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=ROOT / 'backend/var/research/postupashkin')
    parser.add_argument('--output', type=Path, default=ROOT / 'backend/var/postupashkin')
    parser.add_argument('--limit', type=int, default=None, help='only first N universities')
    parser.add_argument('--main-only', action='store_true')
    parser.add_argument('--lists', action='store_true', help='also capture per-group list rows (private)')
    parser.add_argument('--list-limit', type=int, default=None, help='only first N groups for --lists')
    parser.add_argument('--workers', type=int, default=3)
    parser.add_argument('--delay', type=float, default=0.2)
    parser.add_argument('--wait-access', action='store_true', help='wait for the first list request to stop returning 403')
    parser.add_argument('--access-check-interval', type=float, default=300.0)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    ua_state_path = args.output / 'ua-index.txt'
    ua_index = read_user_agent_index(ua_state_path)
    set_user_agent(ua_index)
    print(f'ua: index {ua_index} ({USER_AGENT})', flush=True)

    def advance_user_agent():
        nonlocal ua_index
        ua_index = (ua_index + 1) % len(USER_AGENTS)
        write_user_agent_index(ua_state_path, ua_index)
        return set_user_agent(ua_index)

    fetcher = Fetcher(args.cache, args.delay)
    body, meta = fetcher.fetch(INDEX_URL)
    index = parse_index(body, meta)
    universities = index.pop('universities')
    summary = dict(index)
    print(f"index: {len(universities)} universities", flush=True)
    (args.output / 'index-summary.json').write_text(json.dumps(index, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    write_jsonl(args.output / 'universities-index.jsonl', universities)
    if args.main_only:
        return
    selected = universities[:args.limit] if args.limit else universities
    failures = []

    def capture_university(university):
        try:
            body, meta = fetcher.fetch(university['sourceUrl'])
            parsed = parse_university(body, meta, university['slug'])
            print(f"{university['slug']}: {parsed['groupsCount']} groups", flush=True)
            return parsed
        except Exception as error:
            failures.append({'slug': university['slug'], 'error': type(error).__name__})
            print(f"{university['slug']}: ERROR {type(error).__name__}", flush=True)
            return None

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        captured = [item for item in pool.map(capture_university, selected) if item is not None]
    groups = []
    for item in captured:
        groups.extend(item['groups'])
    write_jsonl(args.output / 'universities-groups.jsonl', [
        {
            'universitySlug': item['universitySlug'],
            'sourceUrl': item['sourceUrl'],
            'capturedAt': item['capturedAt'],
            'sha256': item['sha256'],
            'title': item['title'],
            'groupsCount': item['groupsCount'],
            'groups': item['groups'],
        }
        for item in captured
    ])
    write_jsonl(args.output / 'groups.jsonl', groups)
    report = build_report(summary, selected, groups)
    (args.output / 'capture-report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f"universities: {len(captured)}/{len(selected)}, groups: {len(groups)}, failures: {len(failures)}", flush=True)
    if failures:
        print(json.dumps(failures, ensure_ascii=False), flush=True)
    if args.lists:
        key_value = os.getenv('SOURCE_IDENTITY_KEY')
        if key_value is None:
            key_path = args.output / 'identity.key'
            if key_path.exists():
                key_value = key_path.read_text(encoding='ascii').strip()
            else:
                key_value = secrets.token_hex(32)
                key_path.write_text(key_value + '\n', encoding='ascii')
        if not re.fullmatch(r'(?:[a-fA-F0-9]{2}){32,64}', key_value):
            raise SystemExit('SOURCE_IDENTITY_KEY must be 32-64 bytes hex')
        secret = bytes.fromhex(key_value)
        lists_path = args.output / 'lists.jsonl'
        completed_gids = set()
        if lists_path.exists():
            for line in lists_path.read_text(encoding='utf-8').splitlines():
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if record.get('listGid') is not None and record.get('complete'):
                    completed_gids.add(record['listGid'])
        list_groups = groups[:args.list_limit] if args.list_limit else groups
        list_groups = [g for g in list_groups if g.get('listGid') not in completed_gids]
        print(f"lists: {len(list_groups)} groups to capture ({len(completed_gids)} already complete)", flush=True)
        failures_path = args.output / 'lists-failures.jsonl'
        stop_event = threading.Event()

        if args.wait_access and list_groups:
            probe_group = next((g for g in list_groups if g.get('listUrl')), None)
            if probe_group is not None:
                probe_url = probe_group['listUrl'] + '/rows-json?page=1'
                while True:
                    try:
                        status = fetcher.probe(probe_url)
                        print(f'lists: access probe succeeded (HTTP {status})', flush=True)
                        break
                    except HTTPError as error:
                        if error.code != 403:
                            raise
                        next_ua = advance_user_agent()
                        print(f'lists: HTTP 403 on access probe; switching UA -> {next_ua}; sleeping {args.access_check_interval:.0f}s', flush=True)
                        time.sleep(args.access_check_interval)
                    except (URLError, TimeoutError, ConnectionResetError) as error:
                        print(f'lists: access probe network error {type(error).__name__}; sleeping {args.access_check_interval:.0f}s', flush=True)
                        time.sleep(args.access_check_interval)

        def capture_list(group):
            gid = group['listGid']
            if stop_event.is_set():
                return {'listGid': gid, 'complete': False, 'error': 'stopped', 'rows': []}
            if not group.get('listUrl'):
                return {'listGid': gid, 'complete': False, 'error': 'missing_list_url'}
            expected_rows = max(group.get('applications') or 0, 0)
            rows = []
            pages = 0
            list_meta = None
            gate_locked = False
            first_meta = None
            page = 1
            max_pages = None
            while True:
                if stop_event.is_set():
                    return {'listGid': gid, 'complete': False, 'error': 'stopped', 'rows': []}
                url = group['listUrl'] + f'/rows-json?page={page}'
                body, meta = fetcher.fetch(url, accept='application/json')
                payload = json.loads(body.decode('utf-8'))
                parsed = parse_list(payload, meta, group, secret=secret)
                if first_meta is None:
                    first_meta = meta
                if page == 1:
                    list_meta = parsed.get('listMeta')
                    count = max(payload.get('count') or 0, payload.get('ranked_count') or 0, expected_rows)
                    max_pages = max(1, math.ceil(count / 500)) + 1
                if payload.get('gate_locked'):
                    gate_locked = True
                    pages += 1
                    break
                page_rows = parsed.get('rows') or []
                rows.extend(page_rows)
                pages += 1
                if len(page_rows) < 500:
                    break
                if page >= max_pages:
                    break
                page += 1
            return {
                'capturedAt': first_meta['fetchedAt'] if first_meta else datetime.now(timezone.utc).isoformat(),
                'sourceUrl': group['listUrl'],
                'sha256': first_meta['sha256'] if first_meta else None,
                'listGid': gid,
                'universitySlug': group['universitySlug'],
                'direction': group['direction'],
                'levelForm': group.get('levelForm'),
                'section': group.get('section'),
                'places': group.get('places'),
                'gateLocked': gate_locked,
                'rowCount': len(rows),
                'expectedRows': expected_rows,
                'pages': pages,
                'complete': not gate_locked,
                'rows': rows,
                'listMeta': list_meta,
            }

        captured_count = 0
        started_at = time.monotonic()
        stop_reason = None
        needs_newline = lists_path.exists() and lists_path.stat().st_size > 0 and not lists_path.read_bytes().endswith(b'\n')
        pool = ThreadPoolExecutor(max_workers=max(1, args.workers))
        try:
            with lists_path.open('a', encoding='utf-8', newline='\n') as out:
                if needs_newline:
                    out.write('\n')
                future_map = {pool.submit(capture_list, group): group for group in list_groups}
                try:
                    for future in as_completed(future_map):
                        group = future_map[future]
                        try:
                            parsed = future.result()
                        except Exception as error:
                            error_name = f'HTTPError:{error.code}' if isinstance(error, HTTPError) else type(error).__name__
                            parsed = {
                                'listGid': group.get('listGid'),
                                'universitySlug': group.get('universitySlug'),
                                'direction': group.get('direction'),
                                'capturedAt': datetime.now(timezone.utc).isoformat(),
                                'complete': False,
                                'error': error_name,
                                'rows': [],
                            }
                        if parsed.get('complete'):
                            out.write(json.dumps(parsed, ensure_ascii=False, separators=(',', ':')) + '\n')
                            out.flush()
                        else:
                            with failures_path.open('a', encoding='utf-8', newline='\n') as fail_out:
                                fail_out.write(json.dumps({
                                    'listGid': parsed.get('listGid'),
                                    'universitySlug': parsed.get('universitySlug'),
                                    'error': parsed.get('error') or ('gate_locked' if parsed.get('gateLocked') else 'incomplete'),
                                    'capturedAt': parsed.get('capturedAt'),
                                }, ensure_ascii=False, separators=(',', ':')) + '\n')
                        captured_count += 1
                        if str(parsed.get('error', '')).startswith('HTTPError:403'):
                            stop_reason = 'HTTP 403'
                            next_ua = advance_user_agent()
                            print(f'lists: switching UA for next run -> {next_ua}', flush=True)
                            stop_event.set()
                            for other in future_map:
                                if other is not future:
                                    other.cancel()
                            break
                        if captured_count % 250 == 0:
                            elapsed = time.monotonic() - started_at
                            print(f"lists: {captured_count}/{len(list_groups)} groups, {elapsed:.1f}s", flush=True)
                finally:
                    stop_event.set()
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
        if stop_reason:
            print(f"lists: stopped on {stop_reason}; completed this run: {captured_count}", flush=True)
            raise SystemExit(2)
        print(f"lists: wrote {captured_count} groups to {lists_path}", flush=True)
    if failures:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
