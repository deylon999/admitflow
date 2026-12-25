"""Read facade for v3. Old catalog and tracker contracts remain independent."""
from collections import OrderedDict
from contextlib import contextmanager
from datetime import datetime, time, timezone
from functools import lru_cache
import re
from threading import Lock
from typing import Annotated, Literal

from anyio import CapacityLimiter, to_thread
from fastapi import Depends, HTTPException, Query, Response
from sqlalchemy import BigInteger, Integer, String, Text, bindparam, case, cast, exists, func, inspect, literal, null, select, true, tuple_, union_all
from sqlalchemy.orm import Session, load_only

from ..admissions import Campaign, CompetitionGroup, CompetitionGroupProgram, University
from .catalog_import import REVIEWED_IDS, expected_fields, reviewed_profiles
from .accreditation_registry import SOURCE_URL as ACCREDITATION_URL, load_registry
from .national_catalog import load_catalog
from .exam_matching import ASSUMPTIONS, DISCLAIMER, STATUS_ORDER, MatchRequest, MatchResponse, assess, to_item
from .exam_requirements import SUBJECTS, for_group
from .discovery_types import DiscoveryPage, DiscoveryQuery
from .product_catalog_schemas import (
    Accreditation, CatalogCompetitionGroup, CatalogProgram, CatalogUniversity, ExamOption, ExamRequirements, ExamSource, ExamTest, ProgramPage,
    Provenance, UniversityPage, UniversityNameSource, BranchInfo,
)
from .university_names import choose_name
from .program_catalog_models import ProgramCatalogFact as Fact, ProgramCatalogRevision as Revision, ProgramCatalogPublication as Publication, ProgramCatalogGroupFact as GroupFact
from . import read_projection
from .program_catalog_models import (
    ProgramCatalogReadCodeTotal as CodeTotal, ProgramCatalogReadScope as ReadScope, ProgramCatalogReadTotal as ReadTotal,
)


@lru_cache(maxsize=2)
def legacy_rows_statement(joined_links):
    query = (select(CompetitionGroup, Campaign, University)
                      .join(Campaign, Campaign.id == CompetitionGroup.campaign_id)
                      .join(University, University.id == Campaign.university_id)
                      .where(CompetitionGroup.id.in_(bindparam('reviewed_group_ids', expanding=True))))
    if joined_links:
        linked_ids = (select(func.array_agg(CompetitionGroupProgram.program_id))
                      .where(CompetitionGroupProgram.group_id == CompetitionGroup.id).scalar_subquery())
        query = query.add_columns(linked_ids)
    return query


def legacy_programs(db, *, with_program_links=True, university_id='', joined_links=False):
    """The bounded, independently reviewed archive slice retains all old values."""
    profiles = {p.group_id: p for p in reviewed_profiles()
                if not university_id or dict(p.catalog)['university_id'] == university_id}
    if not profiles:
        return []
    institutions = load_catalog().by_id
    rows = db.execute(legacy_rows_statement(joined_links), {'reviewed_group_ids': list(profiles)}).all()
    result = []
    links = {}
    if with_program_links and not joined_links:
        for group_id, program_id in db.execute(select(CompetitionGroupProgram.group_id, CompetitionGroupProgram.program_id)
                                              .where(CompetitionGroupProgram.group_id.in_(profiles))):
            links.setdefault(group_id, []).append(program_id)
    for group, campaign, university, *projected_links in rows:
        profile = profiles[group.id]
        meta = dict(profile.catalog)
        # Operator-edited or manual rows are never silently promoted to facts.
        if (any(getattr(group, key) != value for key, value in expected_fields(profile).items())
                or (campaign.university_id, campaign.year, campaign.level)
                != (meta['university_id'], profile.year, meta['level'])
                or (university.name, university.official_url)
                != (meta['university_name'], meta['university_url'])
                or university.id not in institutions):
            continue
        code = re.match(r'^\d{2}\.\d{2}\.\d{2}\b', group.title)
        source = Provenance(url=profile.url, verified_at=profile.proof.verified_at,
                            kind='archive', original_sha256=profile.proof.original_sha256)
        linked = (projected_links[0] or []) if joined_links else links.get(group.id, [])
        result.append(CatalogProgram(
            id=group.id, program_id=linked[0] if len(linked) == 1 else None,
            competition_groups=[CatalogCompetitionGroup(id=group.id, campaign_id=campaign.id,
                official_id=group.official_id, title=group.title, study_form=group.study_form,
                funding=group.funding, category=group.category, seats=group.seats, provenance=source)],
            university_id=university.id, university_name=university.name,
            region=institutions[university.id].region, campaign_id=campaign.id,
            year=campaign.year, level=campaign.level, code=code[0] if code else None,
            title=group.title, study_form=group.study_form, funding=group.funding,
            category=group.category, seats=group.seats,
            exam_requirements=exam_requirements(group, campaign, code[0] if code else None),
            provenance=source,
        ))
    return result


def source_program_index(db):
    """SQL projection of current verified publications plus the bounded archive.

    Identity collisions are quarantined, never resolved by title or latest date.
    Queries materialize only requested pages; no applicant/raw data is selected.
    """
    legacy = {row.id: row for row in legacy_programs(db)}
    known = read_projection.policy()['known_ids']
    current = (select(Fact.public_id.label('id'), Fact.program_id.label('pid'), Fact.revision_id.label('rid'),
        Fact.campaign_id.label('cid'), Campaign.university_id, Campaign.year, Fact.sort_text, Fact.search_text)
        .join(Revision, Revision.id == Fact.revision_id)
        .join(Publication, Publication.revision_id == Revision.id)
        .join(Campaign, Campaign.id == Fact.campaign_id)
        .where(Revision.verification_status == 'verified', Campaign.university_id.in_(known)).cte('catalog_current'))
    # Global collision checks compare identity keys, never titles or request
    # filters. Anti joins avoid sorting wide strings for two windows.
    rival_public = current.alias('rival_public')
    rival_scope = current.alias('rival_scope')
    public_conflict = exists(select(1).select_from(rival_public).where(
        rival_public.c.id == current.c.id,
        (rival_public.c.rid != current.c.rid) | (rival_public.c.pid != current.c.pid))).correlate(current)
    scope_conflict = exists(select(1).select_from(rival_scope).where(
        rival_scope.c.pid == current.c.pid, rival_scope.c.cid == current.c.cid,
        rival_scope.c.rid != current.c.rid)).correlate(current)
    published = select(*(current.c[k] for k in ('id','pid','rid','university_id','year','sort_text','search_text'))).where(
        ~public_conflict, ~scope_conflict)
    published = published.where(current.c.id.not_in(REVIEWED_IDS))
    return archive_index(published,legacy),legacy


def archive_search_text(program):
    return f'{program.title} {program.code or ""} {program.university_name}'.casefold()


def archive_index(published,legacy):
    if legacy:
        archive = [select(literal(p.id).label('id'), literal(p.program_id).label('pid'), literal(None).label('rid'),
            literal(p.university_id).label('university_id'), literal(p.year).label('year'),
            literal(p.title.casefold()).label('sort_text'),
            literal(archive_search_text(p)).label('search_text')) for p in legacy.values()]
        return union_all(published, *archive).subquery()
    return published.subquery()


def program_index(db):
    prepared=read_projection.statement(db)
    if prepared is None:
        return source_program_index(db)
    legacy={p.id:p for p in legacy_programs(db)}
    return archive_index(prepared,legacy),legacy


def published_program(fact, revision, campaign, groups, institutions, registry_only, db_universities=None):
    source = Provenance(url=revision.original_url, verified_at=revision.checked_at,
                        kind='admissions', original_sha256=revision.original_sha256)
    institution = institutions.get(campaign.university_id)
    if institution is not None:
        region = institution.region
    else:
        registry_org = registry_only.get(campaign.university_id)
        if registry_org is not None:
            region = registry_org.region or 'Регион не указан'
        else:
            local = (db_universities or {}).get(campaign.university_id)
            region = (local.region if local is not None and local.region else 'Регион не указан')
    return CatalogProgram(id=fact.public_id, program_id=fact.program_id,
        university_id=campaign.university_id, university_name=revision.university_name,
        region=region, campaign_id=campaign.id, year=campaign.year, level=campaign.level,
        code=fact.code, title=fact.title, study_form=fact.study_form, funding=fact.funding,
        category=fact.category, seats=fact.seats, provenance=source,
        competition_groups=[CatalogCompetitionGroup(campaign_id=campaign.id, provenance=source,
            **{key:g[key] for key in ('id','official_id','title','study_form','funding','category','seats')})
            for g in sorted(groups, key=lambda g:g['id'])])


def hydrate_programs(db, keys, legacy):
    """Hydrate only the selected programme page and its explicitly reviewed links."""
    selected = [(r.rid, r.pid) for r in keys if r.rid is not None]
    result = dict(legacy)
    if selected:
        groups = {}
        for value in db.scalars(select(GroupFact).where(tuple_(GroupFact.revision_id, GroupFact.program_id).in_(selected))):
            groups.setdefault((value.revision_id, value.program_id), []).append(value.facts)
        institutions = load_catalog().by_id
        registry_only = load_registry().registry_only_by_id
        rows = db.execute(select(Fact, Revision, Campaign)
                .join(Revision, Revision.id == Fact.revision_id).join(Campaign, Campaign.id == Fact.campaign_id)
                .where(tuple_(Fact.revision_id, Fact.program_id).in_(selected))).all()
        missing = {campaign.university_id for _, _, campaign in rows
                   if campaign.university_id not in institutions and campaign.university_id not in registry_only}
        db_universities = ({university.id: university for university in db.scalars(
            select(University).where(University.id.in_(missing)))}
            if missing else {})
        for fact, revision, campaign in rows:
            result[fact.public_id] = published_program(fact, revision, campaign,
                groups.get((fact.revision_id, fact.program_id), []), institutions, registry_only, db_universities)
    return [result[r.id] for r in keys]


def published_keys(db: Session, public_ids: list[str]):
    if not public_ids:
        return []
    index, _ = program_index(db)
    return db.execute(select(index).where(index.c.id.in_(public_ids), index.c.rid.is_not(None))).all()


def catalogue_snapshot(db: Session):
    if db.get_bind().dialect.name == 'postgresql':
        db.connection(execution_options={'isolation_level': 'REPEATABLE READ'})


def programs(db):
    """Full export for coverage and offline checks against pre-upgrade schemas."""
    schema = inspect(db.connection())
    if not schema.has_table(Publication.__tablename__):
        return legacy_programs(db, with_program_links=schema.has_table(CompetitionGroupProgram.__tablename__))
    # Offline exports may run in READ COMMITTED outside the HTTP dependency.
    # One source statement captures all keys without a policy-check/read race;
    # their immutable revisions remain available throughout chunk hydration.
    index, legacy = source_program_index(db)
    result = []
    for keys in db.execute(select(index).order_by(index.c.sort_text, index.c.id)).partitions(1000):
        result.extend(hydrate_programs(db, keys, legacy))
    return result


CODE_TOKEN = re.compile(r'[0-9]{2}\.[0-9]{2}\.[0-9]{2}')


def code_token(tokens):
    return tokens[0] if len(tokens) == 1 and CODE_TOKEN.fullmatch(tokens[0]) else None


def published_count(university_id, year, code):
    table = CodeTotal if code else ReadTotal
    query = select(func.coalesce(func.sum(table.program_count), 0))
    if year is not None:
        query = query.where(table.year == year)
    if university_id:
        query = query.where(table.university_id == university_id)
    if code:
        query = query.where(CodeTotal.code == code)
    return query


def published_cohorts(university_id):
    """Aggregate the small year set once for both the total and the facets."""
    cohorts = select(ReadTotal.year, func.sum(ReadTotal.program_count).label('total')).group_by(ReadTotal.year)
    if university_id is not None:
        cohorts = cohorts.where(ReadTotal.university_id == university_id)
    return cohorts.subquery()


@lru_cache(maxsize=64)
def first_page_statement(by_university, by_year, by_code, sort, archive_size):
    """Reuse parameterized SQL shapes, never request data or a page result."""
    university_id = bindparam('catalog_university', type_=String) if by_university else None
    year = bindparam('catalog_year', type_=Integer) if by_year else None
    code = bindparam('catalog_code', type_=String) if by_code else None
    limit = bindparam('catalog_limit', type_=Integer)
    scope = select(ReadScope.scope_hash).where(ReadScope.id == 1).scalar_subquery()
    cohorts = published_cohorts(university_id)
    if by_code:
        counts = select(func.coalesce(func.sum(CodeTotal.program_count), 0)).where(CodeTotal.code == code)
        if by_year:
            counts = counts.where(CodeTotal.year == year)
        if by_university:
            counts = counts.where(CodeTotal.university_id == university_id)
        total = counts.scalar_subquery()
    else:
        amount = func.sum(cohorts.c.total)
        if by_year:
            amount = amount.filter(cohorts.c.year == year)
        total = func.coalesce(amount, 0)
    metadata = select(scope.label('policy_hash'), total.label('total'),
                      func.array_agg(cohorts.c.year).label('years')).select_from(cohorts)
    meta = metadata.cte('catalog_meta')

    def ordered(columns):
        return ((columns.sort_text.desc(), columns.id.desc()) if sort == 'name-desc'
                else (columns.sort_text, columns.id))

    def filtered(columns):
        query = select(columns.id, columns.pid, columns.rid, columns.sort_text)
        if by_university:
            query = query.where(columns.university_id == university_id)
        if by_year:
            query = query.where(columns.year == year)
        if by_code:
            query = query.where(select(meta.c.total).scalar_subquery() > 0, func.strpos(columns.search_text, code) > 0)
        return query.order_by(*ordered(columns)).limit(limit)

    # Limit the sorted canonical branch before combining it with the archive.
    published = read_projection.fact_statement().subquery()
    source_page = filtered(published.c)
    if archive_size:
        parts = [select(bindparam(f'archive_id_{i}', type_=String).label('id'),
                        bindparam(f'archive_program_{i}', type_=String).label('pid'),
                        literal(None).label('rid'), bindparam(f'archive_sort_{i}', type_=String).label('sort_text'))
                 for i in range(archive_size)]
        merged = union_all(source_page, *parts).subquery()
        source_page = select(merged).order_by(*ordered(merged.c)).limit(limit)
    page = source_page.cte('catalog_first_page')
    statement = select(meta.c.policy_hash, meta.c.total, meta.c.years, page.c.id).select_from(meta.outerjoin(page, true()))
    return with_page_payload(statement, page).order_by(*ordered(page.c))


def with_page_payload(statement, page):
    """Join immutable facts and group DTO data after selecting the page keys."""
    groups = (select(func.json_agg(GroupFact.facts))
        .where(GroupFact.revision_id == page.c.rid, GroupFact.program_id == page.c.pid).scalar_subquery())
    return (statement.add_columns(Fact, Revision, Campaign, groups)
        .options(load_only(Fact.public_id, Fact.program_id, Fact.title, Fact.code, Fact.study_form,
                           Fact.funding, Fact.category, Fact.seats, raiseload=True),
                 load_only(Revision.original_url, Revision.checked_at, Revision.original_sha256,
                           Revision.university_name, raiseload=True),
                 load_only(Campaign.university_id, Campaign.year, Campaign.level, raiseload=True))
        .outerjoin(Fact, (Fact.revision_id == page.c.rid) & (Fact.program_id == page.c.pid))
        .outerjoin(Revision, Revision.id == page.c.rid)
        .outerjoin(Campaign, Campaign.id == Fact.campaign_id))


def page_payload(db, rows, legacy):
    rows = list(rows)
    institutions = load_catalog().by_id
    registry_only = load_registry().registry_only_by_id
    missing = {campaign.university_id for _, _, _, campaign, _ in rows
               if campaign is not None and campaign.university_id not in institutions
               and campaign.university_id not in registry_only}
    db_universities = ({university.id: university for university in db.scalars(
        select(University).where(University.id.in_(missing)))} if missing else {})
    return [published_program(fact, revision, campaign, groups or [], institutions, registry_only, db_universities)
            if fact else legacy[identifier]
            for identifier, fact, revision, campaign, groups in rows if identifier is not None]


def first_prepared_page(db, *, university_id, year, code, limit, sort):
    """Read metadata, selected keys and payload in one statement, plus the bounded archive."""
    legacy = {p.id: p for p in legacy_programs(db, university_id=university_id, joined_links=True)}
    archive = [p for p in legacy.values()
               if (year is None or p.year == year) and (not code or code in archive_search_text(p))]
    statement = first_page_statement(bool(university_id), year is not None, bool(code), sort, len(archive))
    parameters = dict(catalog_university=university_id, catalog_year=year, catalog_code=code, catalog_limit=limit)
    for i, program in enumerate(archive):
        parameters[f'archive_id_{i}'] = program.id
        parameters[f'archive_program_{i}'] = program.program_id
        parameters[f'archive_sort_{i}'] = program.title.casefold()
    rows = db.execute(statement, parameters).all()
    policy_hash, source_count, available_years = rows[0][:3]
    if not read_projection.matches_policy(policy_hash):
        return None
    items = page_payload(db, (row[3:] for row in rows), legacy)
    total = source_count + len(archive)
    return ProgramPage(items=items, total=total, next_offset=limit if limit < total else None,
                       years=sorted(set(available_years or ()) | {p.year for p in legacy.values()}, reverse=True), subjects=[])


def program_page(db, *, q='', university_id='', year=None, subject='', offset=0, limit=12, sort='name'):
    tokens = q.casefold().split()
    code = code_token(tokens)
    if offset == 0 and not subject and (not tokens or code) and db.get_bind().dialect.name == 'postgresql':
        first = first_prepared_page(db, university_id=university_id, year=year, code=code, limit=limit, sort=sort)
        if first is not None:
            return first
        return source_program_page(db,q=q,university_id=university_id,year=year,subject=subject,offset=offset,limit=limit,sort=sort)
    if db.get_bind().dialect.name != 'postgresql':
        return source_program_page(db,q=q,university_id=university_id,year=year,subject=subject,offset=offset,limit=limit,sort=sort)

    cohorts = published_cohorts(university_id or None)
    metadata = (select(ReadScope.scope_hash, cohorts.c.year, cohorts.c.total)
                .select_from(ReadScope).outerjoin(cohorts, true()).where(ReadScope.id == 1))
    scope_counts = db.execute(metadata).all()
    if not scope_counts or not read_projection.matches_policy(scope_counts[0].scope_hash):
        return source_program_page(db,q=q,university_id=university_id,year=year,subject=subject,offset=offset,limit=limit,sort=sort)
    prepared = read_projection.fact_statement()
    legacy={p.id:p for p in legacy_programs(db, university_id=university_id, joined_links=True)}
    index=archive_index(prepared,legacy)
    base=select(index)
    if university_id:
        base=base.where(index.c.university_id==university_id)
    counts = {y: int(n) for _, y, n in scope_counts if y is not None}
    for p in legacy.values():
        if not university_id or p.university_id==university_id:
            counts[p.year]=counts.get(p.year,0)+1
    years=sorted(counts,reverse=True)
    if year is not None:
        base=base.where(index.c.year==year)
    if subject:
        base=base.where(literal(False))
    for token in tokens:
        base=base.where(func.strpos(index.c.search_text,token)>0)
    if subject:
        total = 0
    elif code:
        total = db.scalar(published_count(university_id, year, code)) + sum(
            (year is None or p.year == year) and code in archive_search_text(p) for p in legacy.values())
    elif tokens:
        total = db.scalar(select(func.count()).select_from(base.subquery()))
    else:
        total = counts.get(year, 0) if year is not None else sum(counts.values())
    # Exact counts and page keys share the HTTP REPEATABLE READ snapshot.
    # Seek from the nearer end without changing the external OFFSET contract.
    take=min(limit,max(0,total-offset))
    skip=offset
    reverse=False
    if take and total-offset-take < offset:
        skip=total-offset-take
        reverse=True
    items = []
    if take:
        descending=(sort=='name-desc') != reverse
        def filtered(query,columns):
            if university_id:query=query.where(columns.university_id==university_id)
            if year is not None:query=query.where(columns.year==year)
            for token in tokens:query=query.where(func.strpos(columns.search_text,token)>0)
            return query
        def ordered(columns):
            return (columns.sort_text.desc(),columns.id.desc()) if descending else (columns.sort_text,columns.id)
        # Bound the indexed branch before UNION with the reviewed archive.
        # The global prefix cannot contain more than skip+take source rows;
        # this lets PostgreSQL use its order index instead of sorting all rows.
        published=prepared.subquery()
        prefix=filtered(select(published),published.c).order_by(*ordered(published.c)).limit(skip+take).subquery()
        bounded=archive_index(select(prefix),legacy)
        page_query = filtered(select(bounded.c.id, bounded.c.pid, bounded.c.rid, bounded.c.sort_text), bounded.c)
        page = page_query.order_by(*ordered(bounded.c)).offset(skip).limit(take).cte('catalog_page')
        query = with_page_payload(select(page.c.id).select_from(page), page).order_by(*ordered(page.c))
        items = page_payload(db, db.execute(query), legacy)
        if reverse:
            items.reverse()
    return ProgramPage(items=items,total=total,
        next_offset=offset+limit if offset+limit<total else None,years=years,subjects=[])


def source_program_page(db, *, q='', university_id='', year=None, subject='', offset=0, limit=12, sort='name'):
    index, legacy = source_program_index(db)
    base = select(index).where(index.c.university_id == university_id) if university_id else select(index)
    # One statement reuses the verified/collision-checked scope for facets,
    # total and page. PostgreSQL materializes multiply referenced CTEs once.
    # Metadata rows survive empty/deep pages; no full catalogue reaches Python.
    scope = base.cte('catalog_scope')
    matches = select(scope.c.id, scope.c.pid, scope.c.rid, scope.c.sort_text)
    if year is not None:
        matches = matches.where(scope.c.year == year)
    if subject:
        matches = matches.where(literal(False))
    for token in q.casefold().split():
        matches = matches.where(scope.c.search_text.contains(token, autoescape=True))
    matches = matches.cte('catalog_matches')
    order = (matches.c.sort_text.desc(), matches.c.id.desc()) if sort == 'name-desc' else (matches.c.sort_text, matches.c.id)
    page = select(matches).order_by(*order).offset(offset).limit(limit).cte('catalog_page')
    page_order = (page.c.sort_text.desc(), page.c.id.desc()) if sort == 'name-desc' else (page.c.sort_text, page.c.id)
    records = union_all(
        select(literal('page').label('kind'), page.c.id, page.c.pid, page.c.rid,
               cast(null(), Integer).label('year'), cast(null(), BigInteger).label('total'),
               func.row_number().over(order_by=page_order).label('position')),
        select(literal('total'), null(), null(), null(), cast(null(), Integer),
               func.count(), literal(0)).select_from(matches),
        select(literal('year'), null(), null(), null(), scope.c.year,
               cast(null(), BigInteger), literal(0)).distinct(),
    ).order_by('kind', 'position')
    rows = db.execute(records).all()
    keys = [r for r in rows if r.kind == 'page']
    total = next(r.total for r in rows if r.kind == 'total')
    years = sorted((r.year for r in rows if r.kind == 'year'), reverse=True)
    return ProgramPage(items=hydrate_programs(db, keys, legacy), total=total,
                       next_offset=offset+limit if offset+limit < total else None, years=years, subjects=[])


def exam_requirements(group, campaign, code):
    rules = for_group(group.id, year=campaign.year, level=campaign.level, code=code, study_form=group.study_form) if code else None
    if rules is None:
        return None
    def tests(items):
        return [ExamTest(position=t.position, options=[ExamOption(subject=o.subject, title=SUBJECTS[o.subject], min_score=o.min_score)
                                                        for o in t.options]) for t in items]
    source = rules.source
    return ExamRequirements(
        tests=tests(rules.tests), additional_tests=None if rules.additional_tests is None else tests(rules.additional_tests),
        notes=list(rules.notes), source=ExamSource(url=source.url, title=source.title, document_date=source.document_date.isoformat(),
                                                   sha256=source.sha256, checked_at=source.checked_at, cross_check_url=source.cross_check_url))


def accreditation(org, registry, method):
    return Accreditation(status='active', ogrn=org.ogrn, inn=org.inn, certificate_number=org.certificate_number,
                         bachelor_programs=org.bachelor_programs, specialist_programs=org.specialist_programs,
                         branches_with_programs=org.branches_with_programs, departmental=org.departmental,
                         match_method=method, dataset_date=registry.dataset_date.isoformat(), source_url=ACCREDITATION_URL)


def region_key(value):
    value = ' '.join(re.sub(r'[^0-9a-zа-яё]+', ' ', (value or '').casefold().replace('ё', 'е')).split())
    value = re.sub(r'^(республика|г) ', '', value)
    return re.sub(r' \(.*', '', value).split(' ')[0] if value else ''


def display_name(org):
    """Short name from the register when it is a real name; some records hold a dash or nothing there."""
    short = (org.short_name or '').strip()
    return short if len(re.findall(r'[A-Za-zА-Яа-яЁё]', short)) >= 3 else org.name


def registry_only(snapshot, registry):
    """Domestic accredited organisations missing from the monitoring catalog, as their own records."""
    regions = {region_key(r.region): r.region for r in snapshot.institutions}
    verified = datetime.combine(registry.dataset_date, time.min, tzinfo=timezone.utc)
    return [CatalogUniversity(
        id=org.id, name=display_name(org), legal_name=org.name,
        region=regions.get(region_key(org.region), org.region or 'Регион не указан'), is_branch=False,
        official_url=org.official_url,
        provenance=Provenance(url=ACCREDITATION_URL, verified_at=verified, kind='accreditation'),
        known_program_count=0, years=[], accreditation=accreditation(org, registry, 'registry'),
    ) for org in registry.registry_only]


def with_display_names(rows, snapshot, registry):
    matched = registry.by_catalog_id
    by_id = {row.id: row for row in snapshot.institutions}
    only = {org.id: org for org in registry.registry_only}
    for row in rows:
        institution = by_id.get(row.id)
        org = matched.get(institution.registry_id) if institution else only.get(row.id)
        choice = choose_name(identifier=row.id, full_name=row.legal_name, is_branch=row.is_branch,
                             provenance=row.provenance, source_sha256=snapshot.sha256 if institution else registry.archive_sha256,
                             registry_org=org, registry=registry)
        row.display_name = choice.value
        row.display_name_source = UniversityNameSource(kind=choice.kind, url=choice.source_url, verified_at=choice.verified_at,
                                                      sha256=choice.source_sha256, rule_version=choice.rule_version)
        row.name_aliases = list(choice.aliases)
        if choice.branch_source_url:
            row.branch_info = BranchInfo(parent_university_name=choice.parent_name, city=choice.city,
                                         url=choice.branch_source_url, verified_at=choice.branch_verified_at,
                                         sha256=choice.branch_source_sha256)
    return rows


def universities(db, projection=None, *, course_tokens=(), course_matches=None):
    snapshot = load_catalog()
    registry = load_registry()
    matched = registry.by_catalog_id
    index, legacy = projection if projection is not None else program_index(db)
    by_university = {}
    token_flags = [func.max(case((index.c.search_text.contains(token, autoescape=True), 1), else_=0))
                   for token in course_tokens]
    for uid, year, count, *flags in db.execute(select(index.c.university_id, index.c.year, func.count(), *token_flags)
                                             .group_by(index.c.university_id, index.c.year)):
        stats = by_university.setdefault(uid, dict(count=0, years=[]))
        stats['count'] += count
        stats['years'].append(year)
        if course_matches is not None:
            for token, found in zip(course_tokens, flags):
                if found:
                    course_matches.setdefault(token, set()).add(uid)
    legacy_names = {p.university_id:p.university_name for p in legacy.values()}
    rows = with_display_names([CatalogUniversity(
        id=row.id, name=legacy_names.get(row.id, row.name),
        legal_name=row.name, region=row.region, is_branch=row.is_branch,
        official_url=row.official_url,
        provenance=Provenance(url=row.provenance_url, verified_at=snapshot.captured_at,
                              kind='monitoring', edition=snapshot.edition),
        known_program_count=0, years=[],
        accreditation=accreditation(matched[row.registry_id], registry, matched[row.registry_id].match_method)
        if row.registry_id in matched and not row.is_branch else None,
    ) for row in snapshot.institutions] + registry_only(snapshot, registry), snapshot, registry)
    snapshot_ids = {row.id for row in rows}
    for university in db.scalars(select(University).where(University.id.like('psh-%')).order_by(University.id)):
        if university.id in snapshot_ids:
            continue
        rows.append(CatalogUniversity(
            id=university.id, name=university.name, legal_name=university.name,
            region=university.region or 'Регион не указан', is_branch=university.parent_id is not None,
            official_url=university.official_url,
            provenance=Provenance(url=university.provenance_url, verified_at=university.verified_at, kind='admissions'),
            known_program_count=0, years=[],
        ))
    for row in rows:
        if row.id in by_university:
            row.known_program_count = by_university[row.id]['count']
            row.years = sorted(by_university[row.id]['years'], reverse=True)
    return rows


def paginate(rows, offset, limit):
    end = offset + limit
    return rows[offset:end], end if end < len(rows) else None


@lru_cache(maxsize=2)
def first_page_snapshot_statement(with_archive):
    statement = select(ReadScope.epoch, ReadScope.scope_hash, func.pg_postmaster_start_time(),
                       func.pg_relation_filenode(func.to_regclass(literal(ReadScope.__tablename__))))
    if with_archive:
        # A reviewed archive row can change independently of the publication pointer.
        links = select(func.array_agg(CompetitionGroupProgram.program_id)).where(
            CompetitionGroupProgram.group_id == CompetitionGroup.id).scalar_subquery()
        archive = (select(func.jsonb_agg(func.jsonb_build_array(
            func.to_jsonb(CompetitionGroup.__table__.table_valued()),
            func.to_jsonb(Campaign.__table__.table_valued()),
            func.to_jsonb(University.__table__.table_valued()), links)))
            .select_from(CompetitionGroup).join(Campaign, Campaign.id == CompetitionGroup.campaign_id)
            .join(University, University.id == Campaign.university_id)
            .where(CompetitionGroup.id.in_(bindparam('archive_ids', expanding=True))))
        statement = statement.add_columns(cast(archive.scalar_subquery(), Text))
    return statement.where(ReadScope.id == 1)


def first_page_snapshot_key(db, query):
    archive_ids = tuple(p.group_id for p in reviewed_profiles()
                        if not query.university_id or dict(p.catalog)['university_id'] == query.university_id)
    snapshot = db.execute(first_page_snapshot_statement(bool(archive_ids)), {'archive_ids': archive_ids}).first()
    if snapshot is None or not read_projection.matches_policy(snapshot.scope_hash):
        return None
    return (*snapshot, query.university_id, query.year, query.limit, query.sort)


def install(app, database, *, auth_enabled=False):
    database_session = contextmanager(database)
    # Keep ordinary page reads within the per-worker pool's retained connections.
    # Bursts above the retained pool size make PostgreSQL reopen overflow connections.
    catalog_reads = CapacityLimiter(6)
    first_page_bodies = OrderedDict()
    first_page_lock = Lock()

    def catalog_database(db: Session = Depends(database)):
        catalogue_snapshot(db)
        yield db

    @app.get('/api/v1/catalog/universities', response_model=UniversityPage)
    def university_list(
        q: str = Query('', max_length=120), region: str = Query('', max_length=120),
        offset: int = Query(0, ge=0, le=100000), limit: int = Query(12, ge=1, le=50),
        sort: Literal['name', 'name-desc'] = 'name', db: Session = Depends(catalog_database),
    ):
        projection = program_index(db)
        tokens = q.casefold().split()
        course_matches = {}
        rows = universities(db, projection, course_tokens=tokens, course_matches=course_matches)
        regions = sorted({row.region for row in rows})
        matches = [row for row in rows if (not region or row.region == region)
                   and all(token in f'{row.name} {row.legal_name} {row.display_name or ""} {" ".join(row.name_aliases)} {row.region} {row.id}'.casefold()
                           or row.id in course_matches.get(token, ()) for token in tokens)]
        matches.sort(key=lambda row: (row.name.casefold(), row.id), reverse=sort == 'name-desc')
        items, after = paginate(matches, offset, limit)
        return UniversityPage(items=items, total=len(matches), next_offset=after,
                              regions=regions, registry_edition=load_catalog().edition,
                              accreditation_date=load_registry().dataset_date.isoformat())

    @app.get('/api/v1/catalog/universities/{university_id}', response_model=CatalogUniversity)
    def university_detail(university_id: str, db: Session = Depends(catalog_database)):
        row = next((row for row in universities(db) if row.id == university_id), None)
        if row is None:
            raise HTTPException(404, 'Университет не найден.')
        return row

    def program_response(query, extended):
        with database_session() as db:
            cache_key = None
            cacheable = not extended and not query.q and not query.offset and db.get_bind().dialect.name == 'postgresql'
            if cacheable:
                # A hit only reads the version and archive stamp in one statement.
                db.connection(execution_options={'isolation_level': 'AUTOCOMMIT'})
                lookup = first_page_snapshot_key(db, query)
                if lookup is not None:
                    with first_page_lock:
                        if lookup in first_page_bodies:
                            first_page_bodies.move_to_end(lookup)
                            return Response(first_page_bodies[lookup], media_type='application/json')
                db.rollback()
            catalogue_snapshot(db)
            if cacheable:
                # A miss stamps and constructs the payload in the same repeatable-read snapshot.
                cache_key = first_page_snapshot_key(db, query)
            if extended:
                from .discovery import discovery_page
                page = discovery_page(db, query)
                page.personalization_available = auth_enabled
            else:
                page = program_page(db, q=query.q, university_id=query.university_id, year=query.year,
                                    offset=query.offset, limit=query.limit, sort=query.sort)
        body = page.model_dump_json(by_alias=True).encode()
        # Cache the immutable payload keyed by exactly the snapshot that built it.
        if cache_key is not None and len(body) <= 64 * 1024:
            with first_page_lock:
                first_page_bodies[cache_key] = body
                first_page_bodies.move_to_end(cache_key)
                if len(first_page_bodies) > 128:
                    first_page_bodies.popitem(last=False)
        return Response(body, media_type='application/json')

    @app.get('/api/v1/catalog/programs', response_model=DiscoveryPage | ProgramPage)
    async def program_list(query: Annotated[DiscoveryQuery, Query()]):
        extended = query.extended()
        return await to_thread.run_sync(program_response, query, extended,
                                        limiter=None if extended else catalog_reads)

    @app.get('/api/v1/catalog/programs/{program_id}', response_model=CatalogProgram)
    def program_detail(program_id: str, db: Session = Depends(catalog_database)):
        index, legacy = program_index(db)
        keys = db.execute(select(index).where(index.c.id == program_id)).all()
        if not keys:
            raise HTTPException(404, 'Направление не найдено.')
        return hydrate_programs(db, keys, legacy)[0]

    @app.post('/api/v1/catalog/match', response_model=MatchResponse)
    def match_exams(payload: MatchRequest, db: Session = Depends(catalog_database)):
        # A read-only comparison: no applicant data is stored and no forecast is produced.
        index, legacy = program_index(db)
        keys = db.execute(select(index).where(index.c.id.in_(payload.program_ids))).all()
        by_id = {program.id: program for program in hydrate_programs(db, keys, legacy)}
        if any(program_id not in by_id for program_id in payload.program_ids):
            raise HTTPException(404, 'Направление не найдено.')
        if any(by_id[program_id].year != payload.year for program_id in payload.program_ids):
            raise HTTPException(422, 'Направление относится к другой приёмной кампании.')
        scores = {exam.subject: exam.score for exam in payload.exams}
        items = [to_item(assess(by_id[program_id].exam_requirements, scores), by_id[program_id])
                 for program_id in payload.program_ids]
        items.sort(key=lambda item: (STATUS_ORDER[item.status], item.program.title.casefold(), item.program.id))
        return MatchResponse(year=payload.year, items=items, total=len(items),
                             assumptions=list(ASSUMPTIONS), disclaimer=DISCLAIMER)
