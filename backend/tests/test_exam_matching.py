"""Eligibility from published EGE rules: three honest states, no probabilities."""
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.catalog.exam_matching import assess
from app.catalog.product_catalog_schemas import ExamOption, ExamRequirements, ExamSource, ExamTest
from native_support import postgres_engine  # noqa: F401

HEADERS = {'X-Requested-With': 'abiturient'}
BASE = '/api/v1/catalog/match'
SOURCE = ExamSource(
    url='https://example.org/rules', title='Правила приёма', document_date='2026-06-08',
    sha256='a' * 64, checked_at=datetime(2026, 11, 11, tzinfo=timezone.utc), cross_check_url=None,
)
TESTS = [
    ExamTest(position=1, options=[ExamOption(subject='math', title='Математика (профильная)', min_score=40)]),
    ExamTest(position=2, options=[
        ExamOption(subject='informatics', title='Информатика', min_score=46),
        ExamOption(subject='physics', title='Физика', min_score=None),
    ]),
    ExamTest(position=3, options=[ExamOption(subject='russian', title='Русский язык', min_score=40)]),
]


def requirements(additional_tests=()):
    return ExamRequirements(tests=TESTS,
                            additional_tests=None if additional_tests is None else list(additional_tests),
                            benefits=None, notes=[], source=SOURCE)


def passing_scores():
    return {'math': 40, 'informatics': 46, 'russian': 40}


def test_eligible_requires_every_published_minimum():
    result = assess(requirements(), passing_scores())
    assert result.status == 'eligible'
    assert [reason.code for reason in result.reasons] == ['meets_requirements']
    assert [test.state for test in result.tests] == ['passed', 'passed', 'passed']


def test_known_failure_is_ineligible_and_names_the_subject():
    result = assess(requirements(), {**passing_scores(), 'math': 39})
    assert result.status == 'ineligible'
    assert [(reason.code, reason.subject, reason.score, reason.min_score) for reason in result.reasons] == [
        ('score_below_minimum', 'math', 39, 40)]
    assert result.tests[0].state == 'failed'


def test_missing_subject_is_unknown_not_ineligible():
    result = assess(requirements(), {'math': 40, 'russian': 40})
    assert result.status == 'unknown'
    assert {'score_missing'} == {reason.code for reason in result.reasons}
    assert {reason.subject for reason in result.reasons} == {'informatics', 'physics'}
    assert result.tests[1].state == 'unknown'


def test_unconfirmed_minimum_can_never_prove_eligibility():
    result = assess(requirements(), {'math': 40, 'physics': 80, 'russian': 40})
    assert result.status == 'unknown'
    assert 'minimum_unknown' in {reason.code for reason in result.reasons}
    assert result.tests[1].state == 'unknown'


def test_alternative_that_meets_its_minimum_passes_the_test():
    result = assess(requirements(), {**passing_scores(), 'informatics': 50})
    assert result.status == 'eligible'


def test_low_alternative_with_unconfirmed_second_option_stays_unknown():
    result = assess(requirements(), {'math': 40, 'informatics': 40, 'physics': 60, 'russian': 40})
    assert result.status == 'unknown'
    assert {'score_below_minimum', 'minimum_unknown'} <= {reason.code for reason in result.reasons}


def test_uncollected_additional_tests_block_eligibility():
    result = assess(requirements(additional_tests=None), passing_scores())
    assert result.status == 'unknown'
    assert [reason.code for reason in result.reasons] == ['additional_tests_unknown']


def test_empty_additional_tests_mean_none_are_required():
    result = assess(requirements(additional_tests=[]), passing_scores())
    assert result.status == 'eligible'


def test_additional_test_is_evaluated_when_present():
    extra = [ExamTest(position=1, options=[ExamOption(subject='chemistry', title='Химия', min_score=40)])]
    missing = assess(requirements(extra), passing_scores())
    assert missing.status == 'unknown'
    assert [reason.code for reason in missing.reasons] == ['score_missing']
    failed = assess(requirements(extra), {**passing_scores(), 'chemistry': 39})
    assert failed.status == 'ineligible'
    assert [reason.code for reason in failed.reasons] == ['score_below_minimum']
    passed = assess(requirements(extra), {**passing_scores(), 'chemistry': 40})
    assert passed.status == 'eligible'


def test_missing_rules_are_unknown_and_never_an_allowance():
    result = assess(None, passing_scores())
    assert result.status == 'unknown'
    assert [reason.code for reason in result.reasons] == ['rules_missing']
    assert result.tests == ()


@pytest.mark.parametrize('scores', [
    {'math': 101}, {'math': -1}, {'math': True}, {'math': '40'}, {'astrology': 80},
])
def test_invalid_scores_are_rejected_before_evaluation(scores):
    with pytest.raises(ValueError):
        assess(requirements(), scores)


@pytest.fixture
def catalog(client, application):
    from app.catalog_import import import_reviewed
    import_reviewed(application.state.engine)
    return client


def payload(**overrides):
    return {
        'year': 2026,
        'programIds': ['sgu-2026-4588'],
        'exams': [{'subject': 'math', 'score': 40}, {'subject': 'informatics', 'score': 46},
                  {'subject': 'russian', 'score': 40}],
        **overrides,
    }


def test_api_returns_eligible_with_source_and_no_probability(catalog):
    response = catalog.post(BASE, json=payload(), headers=HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert body['modelVersion'] == 'exam-match-v1'
    assert body['officialResultAvailable'] is False
    assert body['total'] == 1 and body['assumptions']
    item = body['items'][0]
    assert item['status'] == 'eligible'
    assert item['program']['id'] == 'sgu-2026-4588'
    assert item['program']['forecast'] is None and item['program']['historicalCutoff'] is None
    assert item['program']['examRequirements']['source']['url'] == 'https://www.sgu.ru/sites/default/files/page/files/perechen-napravleniy-podgotovki-bakalavriata-i-specialiteta-v-sgu-2026-08-06-2026.pdf'
    assert [reason['code'] for reason in item['reasons']] == ['meets_requirements']
    assert 'chance' not in item and 'probability' not in item


def test_api_returns_ineligible_with_reason(catalog):
    body = catalog.post(BASE, json=payload(exams=[
        {'subject': 'math', 'score': 39}, {'subject': 'informatics', 'score': 50},
        {'subject': 'russian', 'score': 40}]), headers=HEADERS).json()
    item = body['items'][0]
    assert item['status'] == 'ineligible'
    assert item['reasons'][0]['code'] == 'score_below_minimum'
    assert item['reasons'][0]['subject'] == 'math'


def test_api_returns_unknown_for_missing_score_and_unconfirmed_physics(catalog):
    body = catalog.post(BASE, json=payload(exams=[
        {'subject': 'math', 'score': 40}, {'subject': 'physics', 'score': 80},
        {'subject': 'russian', 'score': 40}]), headers=HEADERS).json()
    item = body['items'][0]
    assert item['status'] == 'unknown'
    codes = {reason['code'] for reason in item['reasons']}
    assert {'score_missing', 'minimum_unknown'} <= codes


def test_api_returns_unknown_when_rules_are_missing(catalog, monkeypatch):
    monkeypatch.setattr('app.catalog.product_catalog.for_group', lambda *args, **kwargs: None)
    body = catalog.post(BASE, json=payload(), headers=HEADERS).json()
    item = body['items'][0]
    assert item['status'] == 'unknown'
    assert item['program']['examRequirements'] is None
    assert [reason['code'] for reason in item['reasons']] == ['rules_missing']


def test_api_evaluates_several_programs_and_sorts_eligible_first(catalog):
    body = catalog.post(BASE, json=payload(programIds=['sgu-2026-4576', 'sgu-2026-4588']), headers=HEADERS).json()
    assert body['total'] == 2
    assert all(item['status'] == 'eligible' for item in body['items'])
    assert [item['program']['title'] for item in body['items']] == sorted(
        item['program']['title'] for item in body['items'])


@pytest.mark.parametrize(('change', 'status'), [
    ({'exams': []}, 422),
    ({'exams': [{'subject': 'math', 'score': 101}]}, 422),
    ({'exams': [{'subject': 'math', 'score': -1}]}, 422),
    ({'exams': [{'subject': 'math', 'score': '40'}]}, 422),
    ({'exams': [{'subject': 'astrology', 'score': 80}]}, 422),
    ({'exams': [{'subject': 'math', 'score': 40}, {'subject': 'math', 'score': 50}]}, 422),
    ({'programIds': []}, 422),
    ({'programIds': ['sgu-2026-4588', 'sgu-2026-4588']}, 422),
    ({'programIds': ['bad/id']}, 422),
    ({'programIds': ['missing']}, 404),
    ({'year': 2027}, 422),
])
def test_api_validates_inputs(catalog, change, status):
    assert catalog.post(BASE, json=payload(**change), headers=HEADERS).status_code == status


def test_api_requires_the_interface_header(catalog):
    assert catalog.post(BASE, json=payload()).status_code == 403


@pytest.mark.postgres
def test_native_postgres_match_uses_the_read_projection(postgres_engine):
    from app.catalog_import import import_reviewed
    from app.config import Settings
    from app.main import create_app

    app = create_app(Settings(database_url=postgres_engine.url.render_as_string(hide_password=False),
                              auto_create_schema=False))
    with TestClient(app) as client:
        import_reviewed(app.state.engine)
        response = client.post(BASE, json=payload(), headers=HEADERS)
    assert response.status_code == 200
    item = response.json()['items'][0]
    assert item['status'] == 'eligible'
    assert item['program']['id'] == 'sgu-2026-4588'
