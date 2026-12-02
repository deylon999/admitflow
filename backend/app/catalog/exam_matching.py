"""Pure eligibility rules for published entrance tests. This is not a forecast."""
from dataclasses import dataclass
from typing import Literal, Mapping

from pydantic import Field, field_validator, model_validator

from app.core.schema_base import CamelModel

from .exam_requirements import SUBJECTS
from .product_catalog_schemas import CatalogProgram, ExamRequirements

MODEL_VERSION = 'exam-match-v1'
STATUS_ORDER = {'eligible': 0, 'unknown': 1, 'ineligible': 2}
ASSUMPTIONS = [
    'Проверка использует только перечень вступительных испытаний и минимальные баллы из опубликованного документа вуза.',
    'Особые права, льготы, квоты, целевой приём и индивидуальные достижения не учитываются.',
    'Это проверка условий допуска по ЕГЭ, а не прогноз, вероятность или гарантия зачисления.',
]
DISCLAIMER = 'Итоговое решение принимает приёмная комиссия. Отсутствие подтверждённых правил не означает допуск.'

Status = Literal['eligible', 'ineligible', 'unknown']
OptionState = Literal['passed', 'failed', 'missing', 'unknown']
TestState = Literal['passed', 'failed', 'unknown']


@dataclass(frozen=True)
class Reason:
    code: str
    message: str
    test_position: int | None = None
    subject: str | None = None
    score: int | None = None
    min_score: int | None = None


@dataclass(frozen=True)
class OptionResult:
    subject: str
    title: str
    min_score: int | None
    score: int | None
    state: OptionState


@dataclass(frozen=True)
class TestResult:
    position: int
    kind: Literal['required', 'additional']
    options: tuple[OptionResult, ...]
    state: TestState


@dataclass(frozen=True)
class Assessment:
    status: Status
    reasons: tuple[Reason, ...]
    tests: tuple[TestResult, ...]


def _score_map(scores: Mapping[str, int]) -> dict[str, int]:
    result = {}
    for subject, score in scores.items():
        if subject not in SUBJECTS:
            raise ValueError('unknown_subject')
        if type(score) is not int or not 0 <= score <= 100:
            raise ValueError('invalid_score')
        result[subject] = score
    return result


def _option(option, scores: Mapping[str, int]) -> OptionResult:
    provided = scores.get(option.subject)
    if option.subject not in scores:
        state = 'missing'
    elif option.min_score is None:
        # A subject present without a confirmed minimum can never prove eligibility.
        state = 'unknown'
    elif provided >= option.min_score:
        state = 'passed'
    else:
        state = 'failed'
    return OptionResult(option.subject, option.title, option.min_score, provided, state)


def _test(test, kind: Literal['required', 'additional'], scores: Mapping[str, int]) -> TestResult:
    options = tuple(_option(option, scores) for option in test.options)
    if any(option.state == 'passed' for option in options):
        state = 'passed'
    elif options and all(option.state == 'failed' for option in options):
        state = 'failed'
    else:
        state = 'unknown'
    return TestResult(test.position, kind, options, state)


def _reasons(tests: tuple[TestResult, ...]) -> list[Reason]:
    reasons = []
    for test in tests:
        if test.state == 'passed':
            continue
        for option in test.options:
            if option.state == 'failed':
                reasons.append(Reason(
                    'score_below_minimum', f'{option.title}: {option.score} баллов, минимум {option.min_score}.',
                    test.position, option.subject, option.score, option.min_score))
            elif option.state == 'missing':
                reasons.append(Reason(
                    'score_missing', f'Не указан балл: {option.title}.',
                    test.position, option.subject, None, option.min_score))
            elif option.state == 'unknown':
                reasons.append(Reason(
                    'minimum_unknown', f'Минимальный балл по предмету «{option.title}» не подтверждён в документе.',
                    test.position, option.subject, option.score, option.min_score))
    return reasons


def assess(requirements: ExamRequirements | None, scores: Mapping[str, int]) -> Assessment:
    """Return eligibility only from reviewed rules; unknown rules never become an allowance."""
    scores = _score_map(scores)
    if requirements is None or not requirements.tests:
        return Assessment('unknown', (Reason(
            'rules_missing', 'Официальные требования ЕГЭ для этой программы и года не подтверждены. Это не означает допуск.'),), ())
    tests = [_test(test, 'required', scores) for test in requirements.tests]
    additional_unknown = requirements.additional_tests is None
    if requirements.additional_tests:
        tests.extend(_test(test, 'additional', scores) for test in requirements.additional_tests)
    results = tuple(tests)
    if any(test.state == 'failed' for test in results):
        return Assessment('ineligible', tuple(_reasons(results)), results)
    if additional_unknown:
        return Assessment('unknown', tuple(_reasons(results) + [Reason(
            'additional_tests_unknown', 'Дополнительные испытания не собраны в официальном документе. Допуск нельзя подтвердить.')]), results)
    if all(test.state == 'passed' for test in results):
        return Assessment('eligible', (Reason(
            'meets_requirements', 'Баллы соответствуют всем опубликованным минимальным требованиям.'),), results)
    reasons = _reasons(results)
    if not reasons:
        reasons = [Reason('insufficient_data', 'Для проверки не хватает подтверждённых данных.')]
    return Assessment('unknown', tuple(reasons), results)


class ExamScoreInput(CamelModel):
    subject: str = Field(min_length=1, max_length=40)
    score: int = Field(strict=True, ge=0, le=100)

    @field_validator('subject')
    @classmethod
    def known_subject(cls, value: str) -> str:
        if value not in SUBJECTS:
            raise ValueError('unknown_subject')
        return value


class MatchRequest(CamelModel):
    year: int = Field(strict=True, ge=2000, le=2100)
    program_ids: list[str] = Field(min_length=1, max_length=50)
    exams: list[ExamScoreInput] = Field(min_length=1, max_length=len(SUBJECTS))

    @field_validator('program_ids')
    @classmethod
    def valid_program_ids(cls, values: list[str]) -> list[str]:
        if len(values) != len(set(values)):
            raise ValueError('duplicate_program')
        for value in values:
            if (not value or len(value) > 80 or any(character.isspace() or character in '/\\?#' or ord(character) < 32
                                                     or ord(character) == 127 for character in value)):
                raise ValueError('invalid_program_id')
        return values

    @model_validator(mode='after')
    def unique_subjects(self):
        if len(self.exams) != len({exam.subject for exam in self.exams}):
            raise ValueError('duplicate_subject')
        return self


class MatchReason(CamelModel):
    code: str
    message: str
    test_position: int | None = None
    subject: str | None = None
    score: int | None = None
    min_score: int | None = None


class MatchOption(CamelModel):
    subject: str
    title: str
    min_score: int | None
    provided_score: int | None
    state: OptionState


class MatchTest(CamelModel):
    position: int
    kind: Literal['required', 'additional']
    options: list[MatchOption]
    state: TestState


class MatchItem(CamelModel):
    program: CatalogProgram
    status: Status
    reasons: list[MatchReason]
    tests: list[MatchTest]


class MatchResponse(CamelModel):
    model_version: Literal['exam-match-v1'] = MODEL_VERSION
    year: int
    items: list[MatchItem]
    total: int
    assumptions: list[str]
    disclaimer: str
    official_result_available: Literal[False] = False


def to_item(assessment: Assessment, program: CatalogProgram) -> MatchItem:
    return MatchItem(
        program=program,
        status=assessment.status,
        reasons=[MatchReason(code=reason.code, message=reason.message, test_position=reason.test_position,
                             subject=reason.subject, score=reason.score, min_score=reason.min_score)
                 for reason in assessment.reasons],
        tests=[MatchTest(position=test.position, kind=test.kind, state=test.state,
                         options=[MatchOption(subject=option.subject, title=option.title, min_score=option.min_score,
                                              provided_score=option.score, state=option.state)
                                  for option in test.options])
               for test in assessment.tests],
    )
