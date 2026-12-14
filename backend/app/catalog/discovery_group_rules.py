"""Project the reviewed group evidence as a small typed SQL relation."""
from functools import lru_cache

from sqlalchemy import JSON, String, bindparam, case, column, exists, false, func, literal, null, select

from . import exam_requirements
from .exam_matching import STATUS_ORDER

SUBJECT_BITS = {subject: 1 << number for number, subject in enumerate(exam_requirements.SUBJECTS)}


@lru_cache(maxsize=1)
def _values(artifact_hash):
    rows = {}
    artifact = exam_requirements.load()
    for group_id, rules in artifact.groups.items():
        tests = (*rules.tests, *(rules.additional_tests or ()))
        incomplete = rules.additional_tests is None
        scores_known = all(option.min_score is not None for test in tests for option in test.options)
        subjects = {option.subject for test in tests for option in test.options}
        rows[group_id] = {
            'year': rules.year, 'level': rules.level, 'code': rules.code, 'form': rules.study_form,
            'university': rules.source.university_id, 'mask': sum(SUBJECT_BITS[subject] for subject in subjects),
            'quality': 2 if not incomplete and scores_known else 1, 'incomplete': incomplete,
            'tests': {str(i): {option.subject: {'minimum': option.min_score} for option in test.options}
                      for i, test in enumerate(tests)},
            'url': rules.source.url, 'sha': rules.source.sha256, 'checked': rules.source.checked_at.isoformat(),
        }
    return rows


def json_entries(value, name):
    return func.json_each(value).table_valued(column('key', String), column('value', JSON)).alias(name)


def reviewed_rules():
    rows = _values(exam_requirements.load().sha256)
    return json_entries(bindparam('reviewed_group_rules', rows, type_=JSON), 'reviewed_rules')


def group_eligible_status(rules, year, scores, target_year):
    unknown = STATUS_ORDER['unknown']
    if not scores:
        return literal(unknown)
    value = rules.c.value
    tests = json_entries(value['tests'], 'reviewed_tests')
    options = json_entries(tests.c.value, 'reviewed_alternatives')
    supplied = case(scores, value=options.c.key, else_=null())
    passes = supplied >= options.c.value['minimum'].as_integer()

    def test_has(condition):
        return exists(select(1).select_from(options).where(condition).correlate(tests))

    def some_test(condition):
        return exists(select(1).select_from(tests).where(condition).correlate(rules))

    valid_year = year == target_year if target_year is not None else literal(True)
    return case(
        (rules.c.key.is_(None) | ~valid_year, unknown),
        (some_test(~test_has(passes.is_not(false()))), STATUS_ORDER['ineligible']),
        (~value['incomplete'].as_boolean() & ~some_test(~test_has(passes)), STATUS_ORDER['eligible']),
        else_=unknown,
    )
