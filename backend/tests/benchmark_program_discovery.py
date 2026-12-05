"""Record PostgreSQL plans against isolated reviewed and clearly synthetic discovery fixtures."""
from copy import deepcopy
import json
import os

from sqlalchemy import event, text
from sqlalchemy.orm import Session

from app.catalog.catalog_import import import_reviewed
from app.catalog.catalog_identity import competition_group_id
from app.catalog.discovery import DiscoveryContext, discovery_page, discovery_statements
from app.catalog.discovery_types import DiscoveryQuery
from app.catalog.product_catalog import program_index
from app.catalog.program_catalog_review import load_reviews
from app.catalog.read_projection import refresh_policy
from app.migrations import upgrade_schema
from pg_support import isolated_postgres
from reviewed_program_fixtures import FAVORITE_PROGRAMS, publish_catalog_review_fixture, publish_reviewed_program_fixtures

SIZE = 5000


def seed(engine):
    upgrade_schema(engine)
    refresh_policy(engine)
    import_reviewed(engine)
    publish_reviewed_program_fixtures(engine)
    reviews = {review['key']: review for review in load_reviews()}
    expanded = reviews.get('hse-bachelor-seats-2026')
    if expanded:
        publish_catalog_review_fixture(engine, expanded)
    catalogue = deepcopy(reviews['hse-design-2027'])
    catalogue.update(
        key='kan224-benchmark', source_namespace='kan224-benchmark',
        url='https://example.org/kan224-synthetic', final_url='https://example.org/kan224-synthetic',
        original_sha256='e5' * 32, programs=[],
    )
    campaign = FAVORITE_PROGRAMS[0]['campaignId']
    for number in range(SIZE):
        key = f'synthetic-{number:05}'
        form = 'part-time' if number % 2 else 'full-time'
        seats = None if number % 10 == 1 else number % 50
        group = dict(official_id=key, title='Synthetic contest', study_form=form, funding='budget',
                     category='general', seats=seats)
        group['id'] = competition_group_id(campaign, catalogue['source_namespace'], key,
                                          study_form=form, funding='budget', category='general')
        catalogue['programs'].append(dict(
            source_key=key, title=f'Benchmark programme {number % 50:02}',
            code='09.03.01' if number % 2 else '09.03.02', study_form=form,
            funding=None, category=None, seats=None,
            admission_totals={'budget_total': seats} if seats is not None else {}, groups=[group],
        ))
    publish_catalog_review_fixture(engine, catalogue)
    with engine.begin() as conn:
        for name in ('program_catalog_read_facts', 'program_catalog_facts', 'program_catalog_group_facts'):
            conn.execute(text(f'ANALYZE {name}'))
    return len(expanded['programs']) if expanded else 0


def nodes(plan):
    yield {key: plan[key] for key in ('Node Type', 'Index Name', 'Relation Name', 'Actual Rows', 'Sort Method') if key in plan}
    for child in plan.get('Plans', ()):
        yield from nodes(child)


def explain(db, stmt):
    sql = stmt.compile(dialect=db.bind.dialect, compile_kwargs={'literal_binds': True})
    result = db.connection().exec_driver_sql('EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) ' + str(sql)).scalar_one()[0]
    plan = result['Plan']
    return {'planning_ms': result['Planning Time'], 'execution_ms': result['Execution Time'],
            'shared_hits': plan.get('Shared Hit Blocks'), 'nodes': list(nodes(plan))}


def run(engine, expanded_count):
    queries = {
        'filtered_relevance': (DiscoveryQuery(q='benchmark programme', year=2027, studyForm='full-time',
                                              funding='budget', minBudgetSeats=20, sort='relevance', limit=50), 1500),
        'deep_relevance': (DiscoveryQuery(q='benchmark programme', year=2027, sort='relevance', offset=4900, limit=50), SIZE),
        'deep_name_desc': (DiscoveryQuery(q='benchmark programme', year=2027, sort='name-desc', offset=4900, limit=50), SIZE),
        'university_name': (DiscoveryQuery(q='benchmark programme', year=2027, universityId='miccedu-1766',
                                           sort='name', limit=50), SIZE),
    }
    evidence = {'synthetic_programmes': SIZE, 'expanded_reviewed_programmes': expanded_count, 'queries': {}}
    with Session(engine) as db:
        evidence['postgres'] = db.scalar(text('SHOW server_version'))
        index, archive = program_index(db)
        evidence['catalogue_total'] = db.scalar(
            discovery_statements(index, archive, DiscoveryQuery(), DiscoveryContext())[1])
        for name, (query, expected) in queries.items():
            context = DiscoveryContext(study_form=query.study_form, funding=query.funding)
            page, total, _ = discovery_statements(index, archive, query, context)
            ids = [row.id for row in db.execute(page)]
            assert len(ids) == len(set(ids)) == query.limit
            assert db.scalar(total) == expected
            assert [row.id for row in db.execute(page)] == ids
            evidence['queries'][name] = {
                'total': expected, 'offset': query.offset, 'limit': query.limit,
                'page': explain(db, page), 'count': explain(db, total),
            }
        issued = []
        def capture(_conn, _cursor, statement, _parameters, _context, _executemany):
            issued.append(statement)
        event.listen(db.connection(), 'before_cursor_execute', capture)
        try:
            for limit in (1, 50):
                issued.clear()
                response = discovery_page(db, DiscoveryQuery(q='benchmark programme', sort='relevance', limit=limit))
                assert response.total == SIZE and len(response.items) == limit
                evidence.setdefault('statements_by_limit', {})[limit] = len(issued)
        finally:
            event.remove(db.connection(), 'before_cursor_execute', capture)
        assert len(set(evidence['statements_by_limit'].values())) == 1
    return evidence


if __name__ == '__main__':
    with isolated_postgres(os.environ['TEST_DATABASE_URL']) as engine:
        expanded_count = seed(engine)
        print(json.dumps(run(engine, expanded_count), indent=2))
