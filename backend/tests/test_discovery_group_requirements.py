"""Regression scenarios use exact published groups and synthetic reviewed evidence."""
from contextlib import contextmanager

import pytest

from account_support import auth_app, auth_client, csrf, postgres_engine  # noqa: F401
from app.catalog import exam_requirements
from app.catalog.catalog_import import import_reviewed
from discovery_group_fixtures import seed_group_discovery
from test_account_login import login, verified
from test_program_discovery import PERSONAL, PROGRAMS, read

pytestmark = pytest.mark.postgres


@contextmanager
def rule_artifact(monkeypatch, path):
    with monkeypatch.context() as scoped:
        scoped.setattr(exam_requirements, 'DEFAULT_PATH', path)
        exam_requirements.load.cache_clear()
        try:
            yield
        finally:
            exam_requirements.load.cache_clear()


@pytest.fixture
def groups(auth_client, postgres_engine, monkeypatch, tmp_path):
    import_reviewed(postgres_engine)
    artifact = tmp_path / 'exam-rules.json'
    published = seed_group_discovery(postgres_engine, artifact)
    with rule_artifact(monkeypatch, artifact):
        yield published


def test_published_subjects_are_resolved_by_group(auth_client, groups):
    for subject in ('math', 'informatics'):
        result = read(auth_client, q='Group Discovery', subject=subject)
        assert groups['alpha']['id'] in {row['id'] for row in result['items']}
    expected = [groups['alpha']['id']]
    for subjects in ('math,informatics', ['math', 'informatics']):
        result = read(auth_client, q='Group Discovery', subjects=subjects)
        assert [row['id'] for row in result['items']] == expected
        assert result['total'] == 1
        assert result['ranking'][0]['requirementsKnown'] is True

def test_unknown_counter_and_toggle_do_not_advertise_matches(auth_client, groups):
    query = {'q': 'Group Discovery', 'subject': 'chemistry'}
    result = read(auth_client, **query)
    assert result['total'] == 0 and result['hiddenWithoutRequirements'] == 4
    result = read(auth_client, **query, includeUnverified=True)
    expected = {groups[name]['id'] for name in ('unknown', 'partial', 'no-rules', 'mismatched')}
    assert {row['id'] for row in result['items']} == expected
    assert result['total'] == 4 and result['hiddenWithoutRequirements'] == 0
    assert all(row['status'] == 'unknown' and not row['requirementsKnown'] for row in result['ranking'])
    result = read(auth_client, **query, includeUnverified=True, limit=2)
    second = read(auth_client, **query, includeUnverified=True, limit=2, offset=result['nextOffset'])
    assert len({row['id'] for row in result['items'] + second['items']}) == 4
    assert second['nextOffset'] is None


def test_facets_count_distinct_programs_across_group_and_archive_scopes(auth_client, groups):
    def counts(**query):
        return {row['subject']: row['count'] for row in read(auth_client, discovery=True, **query)['subjectFacets']}
    all_groups = counts(q='Group Discovery')
    assert len(all_groups) == 11
    assert (all_groups['math'], all_groups['informatics'], all_groups['chemistry']) == (4, 2, 0)
    filtered = counts(q='Group Discovery', funding='budget', studyForm='full-time', subject='chemistry', limit=1)
    assert (filtered['math'], filtered['informatics'], filtered['chemistry']) == (3, 1, 0)
    assert counts(sourceKind='archive')['math'] == 2
    assert counts()['math'] == all_groups['math'] + 2


def test_group_only_budget_is_a_common_non_additive_bound(auth_client, groups):
    query = dict(q='Group Discovery alpha')
    result = read(auth_client, **query, hasBudgetSeats=True, minBudgetSeats=21)
    assert result['total'] == 1
    rank, = result['ranking']
    assert rank['budgetSeats'] is None
    assert (rank['budgetSeatsMinimum'], rank['budgetSeatsBasis'], rank['hasBudgetSeats']) == (21, 'group-minimum', True)
    assert read(auth_client, **query, minBudgetSeats=22)['total'] == 0
    assert read(auth_client, **query, hasBudgetSeats=False)['total'] == 0
    unknown = read(auth_client, q='Group Discovery no-rules', discovery=True)['ranking'][0]
    assert unknown['budgetSeats'] is None and unknown['hasBudgetSeats'] is None


def test_best_group_determines_personal_status_and_scope(auth_client, auth_app, groups):
    verified(auth_client, auth_app)
    assert login(auth_client).status_code == 200
    profile = {'targetYear': 2027, 'consents': {'personalData': True},
               'exams': [{'subject': subject, 'score': 73} for subject in ('math', 'informatics')]}
    assert auth_client.put('/api/v1/account/profile', headers=csrf(auth_client), json=profile).status_code == 200
    query = {'q': 'Group Discovery', 'sort': 'relevance'}
    response = auth_client.get(PERSONAL, params=query)
    assert response.status_code == 200, response.text
    ranks = {row['id']: row for row in response.json()['ranking']}
    alpha = ranks[groups['alpha']['id']]
    assert alpha['matchedGroupId'] == groups['alpha']['groups'][0]
    assert alpha['matchedGroupTitle'] == 'Low minima'
    assert alpha['status'] == 'eligible' and alpha['matchedGroupReason'] == 'meets-minimums'
    assert alpha['requirementsSource'] == {
        'url': 'https://example.org/entrance-rules', 'sha256': 'e2' * 32, 'checkedAt': '2027-01-02T00:00:00Z',
    }
    assert ranks[groups['unknown']['id']]['status'] == 'unknown'
    assert ranks[groups['unknown']['id']]['matchedGroupId'] == groups['unknown']['groups'][1]
    scoped = auth_client.get(PERSONAL, params=query | {'q': 'Group Discovery unknown', 'subject': 'math'}).json()
    assert scoped['ranking'][0]['status'] == 'ineligible'
    revealed = auth_client.get(PERSONAL, params=query | {'q': 'Group Discovery unknown', 'subject': 'math',
                                                       'includeUnverified': True, 'excludeIneligible': True}).json()
    assert revealed['ranking'][0]['status'] == 'unknown'
    hidden = auth_client.get(PERSONAL, params=query | {'q': 'Group Discovery unknown', 'subject': 'math',
                                                     'excludeIneligible': True}).json()
    assert (hidden['total'], hidden['hiddenWithoutRequirements']) == (0, 1)
    assert ranks[groups['partial']['id']]['status'] == 'unknown'
    assert ranks[groups['partial']['id']]['requirements'] == 'partial'
    assert ranks[groups['mismatched']['id']]['requirements'] == 'missing'
    target = auth_client.get(PERSONAL, params=query | {'funding': 'target'}).json()
    high, = target['ranking']
    assert high['matchedGroupId'] == groups['alpha']['groups'][1] and high['status'] == 'ineligible'
    assert auth_client.get(PERSONAL, params=query | {'funding': 'target', 'excludeIneligible': True}).json()['total'] == 0
    assert 'providedScore' not in response.text and '"score":73' not in response.text
    profile['targetYear'] = 2026
    assert auth_client.put('/api/v1/account/profile', headers=csrf(auth_client), json=profile).status_code == 200
    assert {row['status'] for row in auth_client.get(PERSONAL, params=query).json()['ranking']} == {'unknown'}
