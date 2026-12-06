"""Verify the discovery page, exact counts, facets and SQL plans on disposable PostgreSQL."""
import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import event, insert, text
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session
from sqlalchemy.sql import ClauseElement, Executable

from app.admissions import CampaignProgram, CompetitionGroup, CompetitionGroupProgram, Program
from app.catalog import exam_requirements
from app.catalog.catalog_import import import_reviewed
from app.catalog.discovery import DiscoveryContext, discovery_page, discovery_statements
from app.catalog.discovery_types import DiscoveryQuery
from app.catalog.product_catalog import program_index
from app.catalog.program_catalog_import import _scope, scoped_id
from app.catalog.program_catalog_models import (
    ProgramCatalogFact, ProgramCatalogGroupFact, ProgramCatalogPublication, ProgramCatalogRevision,
)
from app.catalog.program_catalog_review import load_reviews
from app.catalog.read_projection import refresh_policy
from app.migrations import upgrade_schema
from pg_support import isolated_postgres
from reviewed_program_fixtures import publish_catalog_review_fixture, publish_reviewed_program_fixtures

CODE = '09.03.01'
FORM = 'full-time'
NAMESPACE = 'kan224-review-synthetic'
TITLE = 'Benchmark programme'


class Explain(Executable, ClauseElement):
    inherit_cache = False

    def __init__(self, query):
        self.query = query


@compiles(Explain, 'postgresql')
def explain_statement(explain, compiler, **kwargs):
    return 'EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) ' + compiler.process(explain.query, **kwargs)


def insert_batch(db, campaign, revision, start, stop, rules):
    programs, registrations, groups, links, facts, group_facts = [], [], [], [], [], []
    for number in range(start, stop):
        key = f'{NAMESPACE}-{number}'
        pid, gid = (scoped_id(kind, campaign.id, key) for kind in ('synthetic-program', 'synthetic-group'))
        programme = {'university_id': campaign.university_id, 'level': campaign.level}
        programs.append(dict(programme, id=pid, origin_campaign_id=campaign.id, source_namespace=NAMESPACE, source_key=key))
        registrations.append(dict(programme, program_id=pid, campaign_id=campaign.id))
        group = dict(official_id=key, title='Synthetic contest', study_form=FORM if number % 2 == 0 else 'part-time',
                     funding='budget', category='general', seats=number % 50)
        groups.append(dict(group, id=gid, campaign_id=campaign.id))
        links.append(dict(group_id=gid, program_id=pid, campaign_id=campaign.id))
        scope = dict(revision_id=revision.id, program_id=pid, campaign_id=campaign.id)
        title = f'{TITLE} {number % 50:02}'
        facts.append(dict(
            scope, public_id=scoped_id('program-scope', pid, campaign.id), source_key=key,
            title=title, code=CODE, study_form=group['study_form'], funding=None, category=None, seats=None,
            admission_totals=None, evidence={'fixture': NAMESPACE},
            search_text=f'{title} {CODE} {revision.university_name}'.casefold(), sort_text=title.casefold(),
        ))
        group_facts.append(dict(scope, group_id=gid, facts=dict(group, id=gid)))
        if number % 10 == 0:
            rules.append(dict(
                groupId=gid, year=campaign.year, level=campaign.level, code=CODE, studyForm=FORM,
                source=NAMESPACE, benefits=None, notes=[], additionalTests=[],
                tests=[dict(position=i, options=[dict(subject=subject, minScore=40)])
                       for i, subject in enumerate(('math', 'informatics'), 1)],
            ))
    for model, records in ((Program, programs), (CampaignProgram, registrations), (CompetitionGroup, groups),
                           (CompetitionGroupProgram, links), (ProgramCatalogFact, facts), (ProgramCatalogGroupFact, group_facts)):
        db.execute(insert(model.__table__), records)


def seed(engine, size, artifact_path):
    upgrade_schema(engine)
    refresh_policy(engine)
    import_reviewed(engine)
    publish_reviewed_program_fixtures(engine)
    reviews = {review['key']: review for review in load_reviews()}
    expanded = reviews.get('hse-bachelor-seats-2026')
    if expanded:
        publish_catalog_review_fixture(engine, expanded)
    artefact = json.loads(exam_requirements.DEFAULT_PATH.read_bytes())
    artefact['sources'].append(dict(
        id=NAMESPACE, universityId=reviews['hse-design-2027']['university_id'], title='Synthetic entrance rules',
        url='https://example.org/kan224-entrance', documentDate='2027-01-01', sha256='e3' * 32,
        pages=[1], checkedAt='2027-01-02T00:00:00Z', crossCheck=None,
    ))
    with Session(engine) as db, db.begin():
        review = deepcopy(reviews['hse-design-2027'])
        review['source_namespace'] = NAMESPACE
        university, campaign, document, _ = _scope(db, review)
        timestamp = datetime(2027, 1, 2, tzinfo=timezone.utc)
        revision = ProgramCatalogRevision(
            id=scoped_id('test-revision', document.id, size), document_id=document.id, campaign_id=campaign.id,
            original_url='https://example.org/kan224-programmes', final_url='https://example.org/kan224-programmes',
            content_type='text/html', document_type='test', verification_status='verified', publication_date=timestamp.date(),
            fetched_at=timestamp, checked_at=timestamp, original_sha256='e4' * 32, extractor_version=NAMESPACE,
            review_sha256='e5' * 32, normalized_sha256='e6' * 32, completeness='partial',
            program_count=size, group_count=size, university_name=university.name,
        )
        db.add(revision)
        db.flush()
        for start in range(0, size, 1000):
            insert_batch(db, campaign, revision, start, min(start + 1000, size), artefact['groups'])
        db.add(ProgramCatalogPublication(document_id=document.id, revision_id=revision.id))
    body = json.dumps(artefact, separators=(',', ':')).encode()
    exam_requirements.parse(body)
    artifact_path.write_bytes(body)
    with engine.begin() as conn:
        for name in ('program_catalog_read_facts', 'program_catalog_facts', 'program_catalog_group_facts'):
            conn.execute(text(f'ANALYZE {name}'))
    return len(expanded['programs']) if expanded else 0


def plan_nodes(plan):
    yield {key: plan[key] for key in ('Node Type', 'Index Name', 'Relation Name', 'Actual Rows', 'Sort Method') if key in plan}
    for child in plan.get('Plans', ()):
        yield from plan_nodes(child)


def explain(db, stmt):
    result = db.execute(Explain(stmt)).scalar_one()[0]
    plan = result['Plan']
    return {'planning_ms': result['Planning Time'], 'execution_ms': result['Execution Time'],
            'shared_hits': plan.get('Shared Hit Blocks'), 'nodes': list(plan_nodes(plan))}


def run(engine, size, expanded_count):
    known = size // 10
    sets = [
        ('confirmed', DiscoveryQuery(q=TITLE, subjects=['math', 'informatics'], sort='relevance', limit=50),
         known, size - known, known),
        ('deep_with_unknown', DiscoveryQuery(q=TITLE, subject='math', includeUnverified=True,
                                           sort='relevance', limit=50, offset=size - 100),
         size, 0, known),
        ('scoped_facets', DiscoveryQuery(q=TITLE, subject='chemistry', studyForm=FORM, funding='budget', limit=50),
         0, size // 2 - known, known),
    ]
    evidence = {'synthetic_programmes': size, 'expanded_reviewed_programmes': expanded_count, 'queries': {}}
    with Session(engine) as db:
        evidence['postgres'] = db.scalar(text('SHOW server_version'))
        index, archive = program_index(db)
        for name, query, total, hidden, expected_subjects in sets:
            page, counts, _, facets = discovery_statements(index, archive, query, DiscoveryContext(
                study_form=query.study_form, funding=query.funding,
            ))
            ids = [row.id for row in db.execute(page)]
            assert len(ids) == len(set(ids)) == min(max(0, total - query.offset), query.limit)
            assert tuple(db.execute(counts).one()) == (total, hidden)
            assert [row.id for row in db.execute(page)] == ids
            facet_row = db.execute(facets).one()._mapping
            assert facet_row['math'] == facet_row['informatics'] == expected_subjects and facet_row['chemistry'] == 0
            next_page, *_ = discovery_statements(index, archive,
                query.model_copy(update={'offset': query.offset + query.limit}), DiscoveryContext())
            assert set(ids).isdisjoint(row.id for row in db.execute(next_page))
            evidence['queries'][name] = {
                'total': total, 'hidden': hidden, 'offset': query.offset,
                'page': explain(db, page), 'count': explain(db, counts), 'facets': explain(db, facets),
            }
        issued = []
        def capture(_conn, _cursor, statement, _parameters, _context, _executemany):
            issued.append(statement)
        conn = db.connection()
        event.listen(conn, 'before_cursor_execute', capture)
        try:
            for limit in (1, 50):
                issued.clear()
                response = discovery_page(db, DiscoveryQuery(q=TITLE, subject='math', sort='relevance', limit=limit))
                assert response.total == known and len(response.items) == limit
                evidence.setdefault('statements_by_limit', {})[limit] = len(issued)
        finally:
            event.remove(conn, 'before_cursor_execute', capture)
        assert len(set(evidence['statements_by_limit'].values())) == 1
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sizes', nargs='+', type=int, choices=(5000, 50000))
    args = parser.parse_args()
    default_path = exam_requirements.DEFAULT_PATH
    evidence = []
    for size in args.sizes:
        with isolated_postgres(os.environ['TEST_DATABASE_URL']) as engine, TemporaryDirectory(prefix='kan224-bench-') as directory:
            destination = Path(directory) / 'exam-rules.json'
            expanded_count = seed(engine, size, destination)
            exam_requirements.DEFAULT_PATH = destination
            exam_requirements.load.cache_clear()
            try:
                evidence.append(run(engine, size, expanded_count))
            finally:
                exam_requirements.DEFAULT_PATH = default_path
                exam_requirements.load.cache_clear()
    print(json.dumps(evidence, indent=2))


if __name__ == '__main__':
    main()
