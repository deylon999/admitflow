"""Import Postupashkin 2026 summaries and captured list rows into AdmitFlow.

Uses the complete summary snapshot from test-results/postupashkin-agg-all plus
enriched names from backend/var/postupashkin and detailed lists from
backend/var/postupashkin/lists.jsonl. Idempotent: deterministic IDs and upserts.
Does not delete existing AdmitFlow rows.
"""
import argparse
import csv
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.admissions import (
    Campaign, CampaignProgram, CandidateEntry, CompetitionGroup,
    CompetitionGroupProgram, Program, PublishedSnapshot, Source, SourceSnapshot, University,
)
from app.core.config import Settings
from app.core.database import make_engine

ROOT = Path(__file__).resolve().parents[2]
AGG = ROOT / 'test-results/live-pilot-manual/postupashkin-agg-all'
CAPTURE = ROOT / 'backend/var/postupashkin'
ADAPTER_VERSION = 'postupashkin-rows-json-v1'
SOURCE_NAMESPACE = 'postupashkin'
YEAR = 2026

LEVEL_MAP = {
    'Бакалавриат': 'bachelor',
    'Специалитет': 'specialist',
    'Магистратура': 'master',
    'Аспирантура': 'aspirantura',
    'Базовое высшее образование': 'basic_higher',
    'Специализированное высшее образование': 'specialized_higher',
    '': 'unknown',
}
FORM_MAP = {
    'Очная': 'full-time',
    'Очная форма обучения': 'full-time',
    'Очно-заочная': 'part-time',
    'Очно-заочная форма обучения': 'part-time',
    'Заочная': 'extramural',
    'Заочная форма обучения': 'extramural',
    '': 'unknown',
}
PLACES_MAP = {
    'Основные места в рамках КЦП': ('budget', 'general'),
    'Платные места': ('paid', 'general'),
    'Особая квота': ('budget', 'special-right'),
    'Отдельная квота': ('budget', 'separate-quota'),
    'Целевая квота': ('budget', 'target-quota'),
    'Целевая детализированная квота': ('budget', 'target-quota'),
    'Целевая недетализированная квота': ('budget', 'target-quota'),
    'Конкурсная группа (тип уточняется)': ('unknown', 'unknown'),
    '': ('unknown', 'unknown'),
}


def parse_dt(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    value = str(value).strip().replace('Z', '+00:00')
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d'):
            try:
                parsed = datetime.strptime(value, fmt)
                break
            except ValueError:
                parsed = None
        if parsed is None:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def stable_id(prefix, *parts):
    payload = json.dumps([prefix, *parts], ensure_ascii=False, separators=(',', ':'))
    return str(uuid5(NAMESPACE_URL, payload))


def university_id(slug):
    if len(slug) <= 70:
        return 'psh-' + slug
    digest = hashlib.sha1(slug.encode('utf-8')).hexdigest()[:8]
    return 'psh-' + slug[:60].rstrip('-') + '-' + digest


def display_name_from_page(value, slug):
    text_value = (value or '').strip()
    match = re.match(r'^Итоги при[её]ма-2026 в (.+?):\s', text_value)
    if match:
        name = match.group(1).strip()
    else:
        name = text_value or slug
    return name[:300]


def source_key_for(code, direction, program):
    key = json.dumps([code or '', direction or '', program or ''], ensure_ascii=False, separators=(',', ':'))
    if len(key) <= 300:
        return key
    return hashlib.sha256(key.encode('utf-8')).hexdigest()


def group_title(code, direction, program, places_type):
    parts = []
    if code:
        parts.append(code)
    if direction:
        parts.append(direction)
    title = ' '.join(parts)
    if program:
        title = (title + ' — ' if title else '') + program
    if places_type:
        title = (title + ' · ' if title else '') + places_type
    return (title or 'Без названия')[:300]


def upsert(db, table, rows, key_columns, update_columns):
    if not rows:
        return
    statement = pg_insert(table).values(rows)
    if update_columns:
        statement = statement.on_conflict_do_update(
            index_elements=key_columns,
            set_={column: getattr(statement.excluded, column) for column in update_columns},
        )
    else:
        statement = statement.on_conflict_do_nothing(index_elements=key_columns)
    db.execute(statement)


def insert_ignore(db, table, rows, key_columns=None):
    if not rows:
        return
    statement = pg_insert(table).values(rows)
    if key_columns:
        statement = statement.on_conflict_do_nothing(index_elements=key_columns)
    else:
        statement = statement.on_conflict_do_nothing()
    db.execute(statement)


def chunks(items, size):
    for start in range(0, len(items), size):
        yield items[start:start + size]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--agg', type=Path, default=AGG)
    parser.add_argument('--capture', type=Path, default=CAPTURE)
    parser.add_argument('--skip-lists', action='store_true')
    args = parser.parse_args()
    settings = Settings.from_env()
    engine = make_engine(settings.database_url)
    if engine.dialect.name != 'postgresql':
        raise SystemExit('Postupashkin import requires PostgreSQL')
    now = datetime.now(timezone.utc)

    # Old prikazy export provides short display names and a few extra metrics.
    old_index = {}
    index_path = args.capture / 'universities-index.jsonl'
    if index_path.exists():
        for line in index_path.open(encoding='utf-8'):
            item = json.loads(line)
            old_index[item['slug']] = item

    old_groups = {}
    old_groups_path = args.capture / 'groups.jsonl'
    if old_groups_path.exists():
        for line in old_groups_path.open(encoding='utf-8'):
            item = json.loads(line)
            gid = item.get('listGid')
            if gid is None:
                continue
            key = str(gid)
            if key not in old_groups:
                old_groups[key] = {
                    name: item.get(name)
                    for name in ('enrolled', 'orderEnrolled', 'section', 'levelForm', 'cutoff', 'enrolledText')
                }

    with (args.agg / 'universities.csv').open(encoding='utf-8-sig', newline='') as stream:
        university_rows = list(csv.DictReader(stream))
    if len(university_rows) != 1564:
        print(f'unexpected university count: {len(university_rows)}', flush=True)

    university_ids = {}
    universities = []
    for row in university_rows:
        slug = row['slug'].strip()
        uid = university_id(slug)
        university_ids[slug] = uid
        old = old_index.get(slug) or {}
        name = (old.get('displayName') or '').strip() or display_name_from_page(row.get('name'), slug)
        links = old.get('officialLinks') or []
        official_url = next((link.get('url') for link in links if isinstance(link, dict) and str(link.get('url', '')).startswith(('http://', 'https://'))), None)
        page_url = (row.get('pageUrl') or old.get('sourceUrl') or f'https://www.postupashkin.ru/catalog/{slug}/priem-2026')[:2048]
        universities.append({
            'id': uid,
            'name': name[:300],
            'search_name': name[:1000].casefold(),
            'region': ((row.get('city') or old.get('city') or '')[:120] or None),
            'parent_id': None,
            'official_url': (official_url or page_url)[:2048],
            'provenance_url': page_url,
            'verified_at': parse_dt(row.get('fetchedAt')) or now,
        })

    # Pass 1 over groups: discover campaigns and programmes.
    campaigns = {}
    programs = {}
    campaign_programs = {}
    group_count = 0
    known_group_ids = set()
    groups_path = args.agg / 'groups.jsonl'
    for line in groups_path.open(encoding='utf-8'):
        group = json.loads(line)
        group_count += 1
        group_id = 'psh-' + str(group['groupId'])
        known_group_ids.add(group_id)
        slug = group['slug']
        uid = university_ids[slug]
        level = LEVEL_MAP.get((group.get('level') or '').strip(), 'unknown')
        campaign_key = (uid, level)
        campaign = campaigns.get(campaign_key)
        if campaign is None:
            campaign = {
                'id': stable_id('psh-campaign', uid, YEAR, level),
                'university_id': uid,
                'year': YEAR,
                'level': level,
            }
            campaigns[campaign_key] = campaign
        source_key = source_key_for(group.get('code'), group.get('direction'), group.get('program'))
        program_key = (campaign['id'], source_key)
        program = programs.get(program_key)
        if program is None:
            program = {
                'id': stable_id('psh-program', campaign['id'], source_key),
                'university_id': uid,
                'level': level,
                'origin_campaign_id': campaign['id'],
                'source_namespace': SOURCE_NAMESPACE,
                'source_key': source_key,
            }
            programs[program_key] = program
            campaign_programs[(program['id'], campaign['id'])] = {
                'program_id': program['id'],
                'campaign_id': campaign['id'],
                'university_id': uid,
                'level': level,
            }

    print(f'pass1: groups={group_count} universities={len(universities)} campaigns={len(campaigns)} programs={len(programs)}', flush=True)

    with Session(engine) as db:
        for batch in chunks(universities, 500):
            upsert(db, University.__table__, batch, ['id'], [
                'name', 'search_name', 'region', 'official_url', 'provenance_url', 'verified_at',
            ])
        db.commit()
        for batch in chunks(list(campaigns.values()), 500):
            insert_ignore(db, Campaign.__table__, batch, ['id'])
        db.commit()
        for batch in chunks(list(programs.values()), 1000):
            insert_ignore(db, Program.__table__, batch, ['id'])
        db.commit()
        for batch in chunks(list(campaign_programs.values()), 2000):
            insert_ignore(db, CampaignProgram.__table__, batch, ['program_id', 'campaign_id'])
        db.commit()

        # Pass 2: upsert competition groups and their programme links.
        group_buffer = []
        link_buffer = []
        processed = 0
        for line in groups_path.open(encoding='utf-8'):
            group = json.loads(line)
            processed += 1
            gid_text = str(group['groupId'])
            group_id = 'psh-' + gid_text
            slug = group['slug']
            uid = university_ids[slug]
            level = LEVEL_MAP.get((group.get('level') or '').strip(), 'unknown')
            campaign = campaigns[(uid, level)]
            source_key = source_key_for(group.get('code'), group.get('direction'), group.get('program'))
            program = programs[(campaign['id'], source_key)]
            study_form = FORM_MAP.get((group.get('form') or '').strip(), 'unknown')
            funding, category = PLACES_MAP.get((group.get('placesType') or '').strip(), ('unknown', 'unknown'))
            title = group_title(group.get('code'), group.get('direction'), group.get('program'), group.get('placesType'))
            places = group.get('places')
            seats = int(places) if isinstance(places, (int, float)) else None
            stats = {
                'source': 'postupashkin',
                'universitySlug': slug,
                'code': group.get('code') or '',
                'direction': group.get('direction') or '',
                'program': group.get('program') or '',
                'levelLabel': group.get('level') or '',
                'formLabel': group.get('form') or '',
                'placesTypeLabel': group.get('placesType') or '',
                'applications': group.get('applications'),
                'consents': group.get('consents'),
                'bvi': group.get('bvi'),
                'passingScoreCurrent': group.get('passingScoreCurrent'),
                'passingScoreOrder': group.get('passingScoreOrder'),
                'orderEnrolled': group.get('orderEnrolled'),
                'bviOnlyCode': group.get('bviOnlyCode'),
                'passingDisplay': group.get('passingDisplay'),
                'listSource': group.get('listSource'),
                'listSourceLabel': group.get('listSourceLabel'),
                'listUrl': group.get('listUrl'),
            }
            old = old_groups.get(gid_text)
            if old:
                stats['prikazy'] = old
            group_buffer.append({
                'id': group_id,
                'campaign_id': campaign['id'],
                'official_id': gid_text[:160],
                'title': title,
                'search_text': f'{title} {gid_text}'.casefold(),
                'study_form': study_form,
                'funding': funding,
                'category': category,
                'seats': seats,
                'coverage': 'manual',
                'rules_version': None,
                'stats': stats,
            })
            link_buffer.append({
                'group_id': group_id,
                'program_id': program['id'],
                'campaign_id': campaign['id'],
            })
            if len(group_buffer) >= 2000:
                upsert(db, CompetitionGroup.__table__, group_buffer, ['id'], [
                    'campaign_id', 'official_id', 'title', 'search_text', 'study_form',
                    'funding', 'category', 'seats', 'coverage', 'rules_version', 'stats',
                ])
                insert_ignore(db, CompetitionGroupProgram.__table__, link_buffer, ['group_id', 'program_id'])
                db.commit()
                group_buffer.clear()
                link_buffer.clear()
                print(f'pass2: {processed}/{group_count} groups', flush=True)
        if group_buffer:
            upsert(db, CompetitionGroup.__table__, group_buffer, ['id'], [
                'campaign_id', 'official_id', 'title', 'search_text', 'study_form',
                'funding', 'category', 'seats', 'coverage', 'rules_version', 'stats',
            ])
            insert_ignore(db, CompetitionGroupProgram.__table__, link_buffer, ['group_id', 'program_id'])
            db.commit()
        print(f'pass2 done: {processed} groups', flush=True)

        # Detailed list rows already captured by scripts/data/capture_postupashkin.py.
        list_stats = {'listsSeen': 0, 'listsImported': 0, 'listsSkipped': 0, 'rowsImported': 0, 'unrankedSkipped': 0}
        lists_path = args.capture / 'lists.jsonl'
        if not args.skip_lists and lists_path.exists():
            for line in lists_path.open(encoding='utf-8'):
                list_stats['listsSeen'] += 1
                record = json.loads(line)
                gid = record.get('listGid')
                if gid is None:
                    list_stats['listsSkipped'] += 1
                    continue
                if record.get('gateLocked') or record.get('error') or not record.get('complete', False):
                    list_stats['listsSkipped'] += 1
                    continue
                group_id = 'psh-' + str(gid)
                if group_id not in known_group_ids:
                    list_stats['listsSkipped'] += 1
                    continue
                rows = record.get('rows') or []
                entries = []
                seen_ranks = set()
                seen_keys = set()
                skipped = 0
                for row_data in rows:
                    key = row_data.get('candidateKey')
                    rank = row_data.get('officialRank')
                    if not key or not isinstance(rank, int) or rank <= 0:
                        skipped += 1
                        continue
                    if rank in seen_ranks or key in seen_keys:
                        skipped += 1
                        continue
                    seen_ranks.add(rank)
                    seen_keys.add(key)
                    score = row_data.get('score')
                    score_value = Decimal(str(score)) if score is not None else None
                    consent_raw = str(row_data.get('consent')) if row_data.get('consent') is not None else ''
                    consent = True if consent_raw == '1' else False if consent_raw == '0' else None
                    priority = row_data.get('priority')
                    priority_value = int(priority) if isinstance(priority, int) and priority > 0 else None
                    participation = 'enrolled' if row_data.get('enrolled') else 'active'
                    row_ref = str(row_data.get('publicId'))[:100] if row_data.get('publicId') is not None else None
                    entries.append({
                        'candidate_key': str(key)[:100],
                        'official_rank': rank,
                        'score': score_value,
                        'consent': consent,
                        'priority': priority_value,
                        'participation': participation,
                        'row_ref': row_ref,
                    })
                if not entries:
                    list_stats['listsSkipped'] += 1
                    continue
                if skipped:
                    list_stats['unrankedSkipped'] += skipped
                canonical = json.dumps(
                    [(e['candidate_key'], e['official_rank'], None if e['score'] is None else str(e['score']),
                      e['consent'], e['priority'], e['participation'], e['row_ref']) for e in entries],
                    ensure_ascii=False, separators=(',', ':'))
                payload_hash = hashlib.sha256(canonical.encode('utf-8')).hexdigest()
                fetched_at = parse_dt(record.get('capturedAt')) or now
                list_meta = record.get('listMeta') or {}
                source_updated_at = parse_dt(list_meta.get('as_of'))
                source_id = stable_id('psh-source', str(gid))
                snapshot_id = stable_id('psh-snapshot', str(gid), payload_hash)
                slug = record.get('universitySlug')
                source_url = record.get('sourceUrl') or f'https://www.postupashkin.ru/catalog/{slug}/priem-2026/list/{gid}'
                source_row = {
                    'id': source_id,
                    'group_id': group_id,
                    'url': source_url[:2048],
                    'domain': 'www.postupashkin.ru',
                    'adapter_version': ADAPTER_VERSION,
                    'enabled': True,
                    'snapshot_kind': 'archive',
                    'last_checked_at': fetched_at,
                    'last_success_at': fetched_at,
                    'last_error_code': None,
                }
                upsert(db, Source.__table__, [source_row], ['id'], [
                    'group_id', 'url', 'domain', 'adapter_version', 'enabled', 'snapshot_kind',
                    'last_checked_at', 'last_success_at', 'last_error_code',
                ])
                existing = db.scalar(select(SourceSnapshot.id).where(SourceSnapshot.id == snapshot_id))
                if existing is None:
                    seats_value = list_meta.get('places')
                    if not isinstance(seats_value, int):
                        seats_value = record.get('places') if isinstance(record.get('places'), int) else None
                    warnings = []
                    if skipped:
                        warnings.append('unranked_or_duplicate_rows_skipped')
                    snapshot_row = {
                        'id': snapshot_id,
                        'source_id': source_id,
                        'group_id': group_id,
                        'payload_hash': payload_hash,
                        'fetched_at': fetched_at,
                        'source_updated_at': source_updated_at,
                        'kind': 'archive',
                        'row_count': len(entries),
                        'complete': not skipped,
                        'adapter_version': ADAPTER_VERSION,
                        'normalized_hash': payload_hash,
                        'seats': seats_value,
                        'warnings': warnings or None,
                        'fetched_url': source_url[:2048],
                        'content_type': 'application/json',
                        'charset': 'utf-8',
                    }
                    insert_ignore(db, SourceSnapshot.__table__, [snapshot_row], ['id'])
                    for batch in chunks(entries, 5000):
                        insert_ignore(db, CandidateEntry.__table__, [
                            {**entry, 'snapshot_id': snapshot_id} for entry in batch
                        ], ['snapshot_id', 'candidate_key'])
                insert_ignore(db, PublishedSnapshot.__table__, [{
                    'source_id': source_id,
                    'snapshot_id': snapshot_id,
                }], ['source_id'])
                db.execute(text(
                    'UPDATE published_snapshots SET snapshot_id = :snapshot_id WHERE source_id = :source_id'
                ), {'snapshot_id': snapshot_id, 'source_id': source_id})
                db.commit()
                list_stats['listsImported'] += 1
                list_stats['rowsImported'] += len(entries)
                if list_stats['listsImported'] % 10 == 0 or list_stats['listsImported'] == 1:
                    print(f'lists: {list_stats["listsImported"]} imported, {list_stats["rowsImported"]} rows', flush=True)

    with Session(engine) as db:
        summary = {}
        for table in (University, Campaign, Program, CampaignProgram, CompetitionGroup,
                      CompetitionGroupProgram, Source, SourceSnapshot, CandidateEntry, PublishedSnapshot):
            summary[table.__tablename__] = db.scalar(select(func.count()).select_from(table.__table__))
        summary['listImport'] = list_stats
        print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    engine.dispose()


if __name__ == '__main__':
    main()
