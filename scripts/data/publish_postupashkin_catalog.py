"""Publish imported Postupashkin programmes into the product catalogue tables.

Creates one document/revision per imported campaign, programme facts, group
facts and publication pointers. The existing PostgreSQL read projection
triggers populate the fast read index. Idempotent for unchanged source rows.
"""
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

from app.admissions import Campaign, CompetitionGroup, CompetitionGroupProgram, Program, University
from app.catalog.program_catalog_models import (
    ProgramCatalogDocument as Document,
    ProgramCatalogFact as Fact,
    ProgramCatalogGroupFact as GroupFact,
    ProgramCatalogPublication as Publication,
    ProgramCatalogReadFact as ReadFact,
    ProgramCatalogReadTotal as ReadTotal,
    ProgramCatalogRevision as Revision,
)
from app.core.config import Settings
from app.core.database import make_engine

ROOT = Path(__file__).resolve().parents[2]
AGG = ROOT / 'test-results/live-pilot-manual/postupashkin-agg-all'
EXTRACTOR = 'postupashkin-summary-v1'
SOURCE_NAMESPACE = 'postupashkin'


def stable_id(prefix, *parts):
    payload = json.dumps([prefix, *parts], ensure_ascii=False, separators=(',', ':'))
    return str(uuid5(NAMESPACE_URL, payload))


def parse_dt(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    value = str(value).strip().replace('Z', '+00:00')
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        parsed = None
        for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d'):
            try:
                parsed = datetime.strptime(value, fmt)
                break
            except ValueError:
                pass
        if parsed is None:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def chunks(items, size):
    for start in range(0, len(items), size):
        yield items[start:start + size]


def insert_ignore(db, table, rows):
    if not rows:
        return
    db.execute(pg_insert(table).values(rows).on_conflict_do_nothing())


def single_value(values):
    unique = {value for value in values if value not in (None, '', 'unknown')}
    return next(iter(unique)) if len(unique) == 1 else None


def main():
    settings = Settings.from_env()
    engine = make_engine(settings.database_url)
    if engine.dialect.name != 'postgresql':
        raise SystemExit('Postupashkin catalogue publication requires PostgreSQL')

    with (AGG / 'universities.csv').open(encoding='utf-8-sig', newline='') as stream:
        university_rows = list(csv.DictReader(stream))
    by_page_url = {(row.get('pageUrl') or '').strip(): row for row in university_rows}

    with Session(engine) as db:
        campaign_rows = db.execute(
            select(Campaign.id, Campaign.university_id, Campaign.year, Campaign.level,
                   University.name, University.provenance_url, University.verified_at)
            .join(University, University.id == Campaign.university_id)
            .where(University.id.like('psh-%'))
            .order_by(Campaign.id)
        ).all()
        campaign_ids = [row.id for row in campaign_rows]
        print(f'campaigns={len(campaign_ids)}', flush=True)

        group_rows = db.execute(
            select(
                CompetitionGroup.id, CompetitionGroup.campaign_id, CompetitionGroup.official_id,
                CompetitionGroup.title, CompetitionGroup.study_form, CompetitionGroup.funding,
                CompetitionGroup.category, CompetitionGroup.seats,
                CompetitionGroup.stats['code'].as_string().label('code'),
                CompetitionGroup.stats['direction'].as_string().label('direction'),
                CompetitionGroup.stats['program'].as_string().label('program'),
                CompetitionGroupProgram.program_id, Program.source_key,
            )
            .join(CompetitionGroupProgram, CompetitionGroupProgram.group_id == CompetitionGroup.id)
            .join(Program, Program.id == CompetitionGroupProgram.program_id)
            .where(CompetitionGroup.campaign_id.in_(campaign_ids))
        ).all()
        print(f'group rows={len(group_rows)}', flush=True)

    campaigns = {}
    for row in campaign_rows:
        campaigns[row.id] = {
            'row': row,
            'programs': {},
            'group_count': 0,
        }
    for row in group_rows:
        campaign = campaigns.get(row.campaign_id)
        if campaign is None:
            continue
        program = campaign['programs'].setdefault(row.program_id, {
            'source_key': row.source_key,
            'groups': [],
        })
        program['groups'].append(row)
        campaign['group_count'] += 1

    documents = []
    revisions = []
    facts = []
    group_facts = []
    publications = []
    skipped_campaigns = 0
    now = datetime.now(timezone.utc)

    for campaign_id, data in campaigns.items():
        c = data['row']
        university_name = (c.name or '')[:300]
        page_url = c.provenance_url or ''
        page_meta = by_page_url.get(page_url) or {}
        page_sha = (page_meta.get('pageSha256') or '').strip().lower()
        if not re.fullmatch(r'[a-f0-9]{64}', page_sha):
            page_sha = hashlib.sha256((page_url or campaign_id).encode('utf-8')).hexdigest()
        fetched_at = parse_dt(page_meta.get('fetchedAt')) or parse_dt(c.verified_at) or now
        updated_at = parse_dt(page_meta.get('updatedAt'))
        checked_at = max(fetched_at, updated_at) if updated_at else fetched_at
        document_id = stable_id('psh-doc', campaign_id)
        program_items = data['programs']
        if not program_items:
            skipped_campaigns += 1
            continue
        revision_id = stable_id('psh-rev', document_id, page_sha)
        normalized = hashlib.sha256(
            json.dumps([campaign_id, data['group_count'], sorted(program_items)], ensure_ascii=False).encode('utf-8')
        ).hexdigest()
        review_sha = hashlib.sha256(f'{EXTRACTOR}:{page_sha}'.encode('utf-8')).hexdigest()
        documents.append({
            'id': document_id,
            'campaign_id': campaign_id,
            'source_namespace': SOURCE_NAMESPACE,
            'last_checked_at': checked_at,
            'last_error_code': None,
        })
        revisions.append({
            'id': revision_id,
            'document_id': document_id,
            'campaign_id': campaign_id,
            'original_url': page_url[:2048],
            'final_url': page_url[:2048],
            'content_type': 'text/html',
            'document_type': 'postupashkin-summary',
            'verification_status': 'verified',
            'publication_date': None,
            'fetched_at': fetched_at,
            'checked_at': checked_at,
            'original_sha256': page_sha,
            'extractor_version': EXTRACTOR,
            'review_sha256': review_sha,
            'normalized_sha256': normalized,
            'completeness': 'complete',
            'program_count': len(program_items),
            'group_count': data['group_count'],
            'university_name': university_name,
        })
        for program_id, program_data in program_items.items():
            groups = program_data['groups']
            first = groups[0]
            direction = (first.direction or '').strip()
            program_name = (first.program or '').strip()
            title = direction + ((' — ' + program_name) if program_name else '')
            title = (title or first.title or 'Программа')[:300]
            code = (first.code or '').strip()[:16] or None
            forms = {g.study_form for g in groups}
            fundings = {g.funding for g in groups}
            categories = {g.category for g in groups}
            study_form = single_value(forms)
            funding = single_value(fundings)
            category = single_value(categories)
            seats_values = [g.seats for g in groups]
            seats = sum(value for value in seats_values if value is not None) if (
                study_form is not None and funding is not None and category is not None
                and all(value is not None for value in seats_values)) else None
            evidence = {
                'source': 'postupashkin',
                'url': page_url,
                'sha256': page_sha,
                'extractor': EXTRACTOR,
            }
            facts.append({
                'revision_id': revision_id,
                'program_id': program_id,
                'campaign_id': campaign_id,
                'public_id': program_id,
                'source_key': program_data['source_key'][:300],
                'title': title,
                'code': code,
                'study_form': study_form,
                'funding': funding,
                'category': category,
                'seats': seats,
                'admission_totals': None,
                'evidence': evidence,
                'search_text': f'{title} {code or ""} {university_name}'.casefold()[:1500],
                'sort_text': title.casefold()[:300],
            })
            for g in groups:
                group_facts.append({
                    'revision_id': revision_id,
                    'program_id': program_id,
                    'group_id': g.id,
                    'campaign_id': campaign_id,
                    'facts': {
                        'id': g.id,
                        'campaign_id': campaign_id,
                        'official_id': g.official_id,
                        'title': g.title,
                        'study_form': g.study_form,
                        'funding': g.funding,
                        'category': g.category,
                        'seats': g.seats,
                    },
                })
        publications.append({'document_id': document_id, 'revision_id': revision_id})

    print(f'documents={len(documents)} revisions={len(revisions)} facts={len(facts)} '
          f'group_facts={len(group_facts)} publications={len(publications)} skipped={skipped_campaigns}', flush=True)

    with Session(engine) as db:
        for batch in chunks(documents, 500):
            insert_ignore(db, Document.__table__, batch)
        db.commit()
        for batch in chunks(revisions, 250):
            insert_ignore(db, Revision.__table__, batch)
        db.commit()
        for i, batch in enumerate(chunks(facts, 2000), 1):
            insert_ignore(db, Fact.__table__, batch)
            if i % 10 == 0:
                db.commit()
        db.commit()
        for i, batch in enumerate(chunks(group_facts, 2000), 1):
            insert_ignore(db, GroupFact.__table__, batch)
            if i % 10 == 0:
                db.commit()
                print(f'group facts: {min(i * 2000, len(group_facts))}/{len(group_facts)}', flush=True)
        db.commit()
        for i, batch in enumerate(chunks(publications, 100), 1):
            insert_ignore(db, Publication.__table__, batch)
            db.commit()
            if i % 5 == 0:
                print(f'publications: {min(i * 100, len(publications))}/{len(publications)}', flush=True)
        db.execute(text('ANALYZE program_catalog_read_facts'))
        db.execute(text('ANALYZE program_catalog_read_totals'))
        db.commit()
        summary = {}
        for table in (Document, Revision, Fact, GroupFact, Publication, ReadFact, ReadTotal):
            summary[table.__tablename__] = db.scalar(select(func.count()).select_from(table.__table__))
        summary['postupashkinReadFacts'] = db.scalar(select(func.count()).select_from(ReadFact.__table__).where(ReadFact.university_id.like('psh-%')))
        summary['postupashkinReadEligible'] = db.scalar(select(func.count()).select_from(ReadFact.__table__).where(ReadFact.university_id.like('psh-%'), ReadFact.eligible.is_(True)))
        print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    engine.dispose()


if __name__ == '__main__':
    main()
