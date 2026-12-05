"""Native PostgreSQL discovery, catalogue compatibility and ranking parity."""
from copy import deepcopy

import pytest
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from account_support import auth_app, auth_client, csrf, postgres_engine  # noqa: F401
from app.catalog.catalog_identity import competition_group_id
from app.catalog.discovery import eligibility
from app.catalog.exam_matching import STATUS_ORDER, assess
from app.catalog.program_catalog_review import load_reviews
from app.catalog_import import import_reviewed
from reviewed_program_fixtures import FAVORITE_PROGRAMS, publish_catalog_review_fixture, publish_reviewed_program_fixtures
from test_account_login import login, verified

pytestmark = pytest.mark.postgres
PROGRAMS = '/api/v1/catalog/programs'
PERSONAL = '/api/v1/account/program-discovery'


@pytest.fixture
def catalogue(auth_client, postgres_engine):
    import_reviewed(postgres_engine)
    publish_reviewed_program_fixtures(postgres_engine)
    review = deepcopy(next(s for s in load_reviews() if s['key'] == 'hse-design-2027'))
    review.update(key='kan224-test-scope', source_namespace='kan224-test-scope', programs=[])
    campaign = FAVORITE_PROGRAMS[0]['campaignId']
    for number in range(56):
        key = f'test-discovery-{number}'
        form = 'full-time' if number < 54 else 'part-time'
        group = dict(official_id=key, title='Synthetic confirmed contest', study_form=form,
                     funding='budget' if number < 54 else 'paid',
                     category='target-quota' if number == 0 else 'general', seats=number + 1)
        group['id'] = competition_group_id(campaign, review['source_namespace'], key,
                                          study_form=form, funding=group['funding'], category=group['category'])
        review['programs'].append(dict(
            source_key=key, title='Discovery Test', code='01.03.01' if number < 54 else '01.03.02',
            study_form=form, category=None, funding=None, seats=None,
            admission_totals={'budget_total': number if number < 54 else 0}, groups=[group],
        ))
    return [value[0] for value in publish_catalog_review_fixture(postgres_engine, review).values()]


def read(client, **params):
    response = client.get(PROGRAMS, params=params)
    assert response.status_code == 200, response.text
    result = response.json()
    if 'ranking' in result:
        assert [row['id'] for row in result['ranking']] == [item['id'] for item in result['items']]
    return result


@pytest.mark.parametrize(('filters', 'total'), [
    ({'q': '01.03.01'}, 54), ({'q': 'DISCOVERY TEST'}, 56), ({'year': 2027}, 58),
    ({'region': 'г.Москва'}, 58), ({'studyForm': 'part-time'}, 2),
    ({'funding': 'paid', 'q': 'Discovery Test'}, 2), ({'funding': 'paid', 'universityId': 'sgu-saratov'}, 2), ({'funding': 'target'}, 1), ({'funding': 'budget', 'q': 'Discovery Test'}, 54),
    ({'hasBudgetSeats': True, 'q': 'Discovery Test'}, 53),
    ({'hasBudgetSeats': False, 'q': 'Discovery Test'}, 3), ({'minBudgetSeats': 51}, 3),
    ({'level': 'master'}, 0), ({'level': 'bachelor', 'q': 'Discovery'}, 56),
    ({'universityId': 'sgu-saratov'}, 4), ({'subject': 'math'}, 2),
    ({'subjects': ['math', 'informatics']}, 2), ({'subjects': ['math', 'chemistry']}, 0),
    ({'sourceKind': 'archive'}, 2), ({'sourceKind': 'admissions'}, 60),
    ({'region': 'г.Москва', 'year': 2027, 'studyForm': 'part-time', 'funding': 'budget'}, 0),
])
def test_sql_filters(auth_client, catalogue, filters, total):
    assert read(auth_client, discovery=True, **filters)['total'] == total


@pytest.mark.parametrize(('field', 'value'), [
    ('year', 1900), ('region', 'unmapped'), ('studyForm', 'virtual'), ('funding', 'loan'),
    ('level', 'invalid'), ('hasBudgetSeats', 'maybe'), ('subject', 'invalid'),
    ('sort', 'random'), ('offset', -1), ('limit', 51), ('sourceKind', 'demo'), ('minBudgetSeats', 0),
])
def test_filter_validation(auth_client, field, value):
    assert auth_client.get(PROGRAMS, params={field: value}).status_code == 422


def test_stable_order_exact_deep_pages_and_bounded_queries(auth_client, catalogue, auth_app):
    expected = sorted(catalogue)
    for sort, ids in [('name', expected), ('name-desc', expected[::-1])]:
        first = read(auth_client, q='discovery test', discovery=True, sort=sort, limit=50)
        second = read(auth_client, q='discovery test', discovery=True, sort=sort, limit=50, offset=50)
        assert [row['id'] for row in first['items'] + second['items']] == ids
        assert first['total'] == second['total'] == 56
        assert first['nextOffset'] == 50 and second['nextOffset'] is None
    assert read(auth_client, q='Discovery Test', sort='relevance', offset=100000)['items'] == []

    seen = []
    def capture(_conn, _cursor, statement, _params, _context, _executemany):
        seen.append(statement)
    engine = auth_app.state.engine
    event.listen(engine, 'before_cursor_execute', capture)
    try:
        ranked = read(auth_client, q='discovery test', sort='relevance', limit=50)
        large = len(seen)
        assert any('ORDER BY' in stmt and 'LIMIT' in stmt and 'region_match' in stmt for stmt in seen)
        seen.clear()
        read(auth_client, q='discovery test', sort='relevance', limit=1)
        assert len(seen) == large <= 10
    finally:
        event.remove(engine, 'before_cursor_execute', capture)
    rank = ranked['ranking']
    assert all(row['status'] == 'unknown' and row['requirements'] == 'missing' and row['textMatch'] == 'exact' for row in rank)
    assert [row['id'] for row in rank] == sorted(set(catalogue[:54]) - {catalogue[0]})[:50]


@pytest.mark.parametrize(('scores', 'expected'), [
    ({'math': 90, 'russian': 90, 'informatics': 90}, 'eligible'),
    ({'math': 0, 'russian': 90, 'informatics': 90}, 'ineligible'),
    ({'math': 90, 'russian': 90, 'informatics': 0, 'physics': 90}, 'unknown'),
    ({'math': 90, 'russian': 90}, 'unknown'),
])
def test_profile_rank_uses_only_consented_scores_and_exact_campaign(
    auth_client, auth_app, catalogue, postgres_engine, scores, expected,
):
    query = {'sort': 'relevance', 'limit': 50, 'year': 2026}
    assert auth_client.get(PERSONAL, params=query).status_code == 401
    verified(auth_client, auth_app)
    assert login(auth_client).status_code == 200
    assert {row['status'] for row in auth_client.get(PERSONAL, params=query).json()['ranking']} == {'unknown'}
    profile = {'city': 'Саратовская область', 'targetYear': 2026, 'consents': {'personalData': True},
               'exams': [{'subject': sub, 'score': score} for sub, score in scores.items()]}
    assert auth_client.put('/api/v1/account/profile', headers=csrf(auth_client), json=profile).status_code == 200
    response = auth_client.get(PERSONAL, params=query)
    assert response.status_code == 200, response.text
    result = response.json()
    statuses = {row['id']: row['status'] for row in result['ranking']}
    assert statuses['sgu-2026-4588'] == statuses['sgu-2026-4576'] == expected
    assert [statuses[row['id']] for row in result['ranking']] == sorted(statuses.values(), key=STATUS_ORDER.get)
    assert all(row['matchedRegion'] for row in result['ranking'])
    assert 'providedScore' not in response.text and 'targetYear' not in response.text and 'person@example.org' not in response.text
    assert {row['status'] for row in read(auth_client, year=2026, sort='relevance')['ranking']} == {'unknown'}
    remaining = auth_client.get(PERSONAL, params=query | {'excludeIneligible': True}).json()
    assert remaining['total'] == (2 if expected == 'ineligible' else 4)
    from app.catalog.product_catalog import legacy_programs
    with Session(postgres_engine) as db:
        rules = next(row.exam_requirements for row in legacy_programs(db) if row.id == 'sgu-2026-4588')
        assert db.scalar(select(eligibility(rules, scores))) == STATUS_ORDER[assess(rules, scores).status]
