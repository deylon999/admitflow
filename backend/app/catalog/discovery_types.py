"""Query and public result contracts for program discovery."""
from datetime import datetime
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator

from app.core.schema_base import CamelModel
from .accreditation_registry import load_registry
from .exam_requirements import SUBJECTS
from .national_catalog import load_catalog
from .product_catalog_schemas import ProgramPage

StudyForm = Literal['full-time', 'part-time', 'extramural', 'mixed']
Funding = Literal['budget', 'paid', 'contract', 'target']
Level = Literal['bachelor', 'specialist', 'master']
Sort = Literal['relevance', 'name', 'name-desc']


@lru_cache(maxsize=1)
def universities_by_region():
    from .read_projection import postupashkin_regions
    result = {}
    for school in (*load_catalog().institutions, *load_registry().registry_only):
        if school.region:
            result.setdefault(school.region, []).append(school.id)
    for region, ids in postupashkin_regions().items():
        if region and ids:
            result.setdefault(region, []).extend(ids)
    return {region: tuple(dict.fromkeys(ids)) for region, ids in result.items()}


def known_subject(value: str) -> str:
    if value in SUBJECTS:
        return value
    aliases = {label.casefold(): code for code, label in SUBJECTS.items()}
    if value.casefold() in aliases:
        return aliases[value.casefold()]
    raise ValueError('unknown_subject')


class DiscoveryFilters(CamelModel):
    q: str = Field('', max_length=120)
    year: int | None = Field(None, ge=2000, le=2100)
    region: str = Field('', max_length=120)
    study_form: StudyForm | None = None
    funding: Funding | None = None
    level: Level | None = None
    has_budget_seats: bool | None = None
    min_budget_seats: int | None = Field(None, ge=1, le=100000)
    university_id: str = Field('', max_length=80, pattern=r'^[A-Za-z0-9_-]*$')
    subject: str = Field('', max_length=120)
    subjects: list[Annotated[str, Field(min_length=1, max_length=120)]] = Field(default_factory=list, max_length=len(SUBJECTS))
    source_kind: Literal['admissions', 'archive'] | None = None
    exclude_ineligible: bool = False
    include_unverified: bool = False
    sort: Sort = 'name'

    @field_validator('subject')
    @classmethod
    def subject_code(cls, value):
        return known_subject(value) if value else ''

    @field_validator('subjects', mode='before')
    @classmethod
    def subject_list(cls, values):
        if not isinstance(values, list):
            return values
        return [part.strip() if isinstance(part, str) else part
                for value in values for part in (value.split(',') if isinstance(value, str) else [value])]

    @field_validator('subjects')
    @classmethod
    def subject_codes(cls, values):
        return list(dict.fromkeys(known_subject(value) for value in values))

    @field_validator('region')
    @classmethod
    def valid_region(cls, value):
        if value and value not in universities_by_region():
            raise ValueError('unknown_region')
        return value


class DiscoveryQuery(DiscoveryFilters, extra='ignore'):
    offset: int = Field(0, ge=0, le=100000)
    limit: int = Field(12, ge=1, le=50)
    discovery: bool = False

    def extended(self):
        return (self.discovery or self.sort == 'relevance' or bool(self.region or self.study_form or self.funding
                or self.level or self.subject or self.subjects or self.source_kind or self.min_budget_seats
                or self.exclude_ineligible or self.include_unverified or self.has_budget_seats is not None))


class SubjectFacet(CamelModel):
    subject: str
    count: int


class GroupRequirementSource(CamelModel):
    url: str
    sha256: str
    checked_at: datetime


class DiscoveryRank(CamelModel):
    id: str
    status: Literal['eligible', 'unknown', 'ineligible']
    matched_region: bool
    matched_study_form: bool
    matched_funding: bool
    has_budget_seats: bool | None
    budget_seats: int | None
    budget_seats_minimum: int | None
    budget_seats_basis: Literal['plan', 'direct', 'group-minimum'] | None
    requirements_known: bool
    requirements_source: GroupRequirementSource | None
    matched_group_id: str | None
    matched_group_title: str | None
    matched_group_reason: Literal['meets-minimums', 'below-minimum', 'insufficient-data', 'unverified-requirements']
    requirements: Literal['missing', 'partial', 'complete']
    text_match: Literal['exact', 'prefix', 'title', 'other'] | None
    source_completeness: Literal['partial', 'complete'] | None


class DiscoveryPage(ProgramPage):
    personalization_available: bool = True
    regions: list[str]
    ranking: list[DiscoveryRank]
    subject_facets: list[SubjectFacet]
    hidden_without_requirements: int
