"""Strict account-profile DTOs shared by HTTP and tests."""
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, Field

from app.auth.account_profile_models import EXAM_SUBJECT_CODES
from app.auth.account_security import InvalidAccountInput
from app.core.schema_base import CamelModel


ExamSubject = Literal[
    'russian', 'math', 'informatics', 'physics', 'chemistry', 'biology',
    'history', 'geography', 'social', 'literature', 'foreign',
]


def _optional_text(limit: int):
    def clean(value: str) -> str | None:
        if not isinstance(value, str) or len(value) > limit:
            raise InvalidAccountInput('Некорректная длина текстового поля.')
        value = value.strip()
        if not value:
            return None
        if any(ord(character) < 32 or ord(character) == 127 for character in value):
            raise InvalidAccountInput('Некорректные символы в текстовом поле.')
        return value
    return clean


def _unique_exams(value: list['ExamScoreWrite']) -> list['ExamScoreWrite']:
    if len({exam.subject for exam in value}) != len(value):
        raise InvalidAccountInput('Предметы ЕГЭ не должны повторяться.')
    return value


OptionalName = Annotated[str, Field(strict=True, max_length=80), AfterValidator(_optional_text(80))] | None
OptionalCity = Annotated[str, Field(strict=True, max_length=120), AfterValidator(_optional_text(120))] | None
TargetYear = Annotated[int, Field(strict=True, ge=2020, le=2100)] | None


class ExamScoreWrite(CamelModel):
    subject: ExamSubject
    score: Annotated[int, Field(strict=True, ge=0, le=100)]


NotificationRefresh = Literal['manual', 'minute', 'five_minutes']


class AccountPreferencesWrite(CamelModel):
    theme: Literal['system', 'light', 'dark'] = 'system'
    notifications: Annotated[bool, Field(strict=True)] = False
    notification_refresh: NotificationRefresh | None = None


class AccountConsentsWrite(CamelModel):
    personal_data: Annotated[bool, Field(strict=True)] = False
    notifications: Annotated[bool, Field(strict=True)] = False


class AccountProfileWrite(CamelModel):
    display_name: OptionalName = None
    city: OptionalCity = None
    target_year: TargetYear = None
    exams: Annotated[list[ExamScoreWrite], Field(max_length=len(EXAM_SUBJECT_CODES)), AfterValidator(_unique_exams)] = Field(default_factory=list)
    preferences: AccountPreferencesWrite = Field(default_factory=AccountPreferencesWrite)
    consents: AccountConsentsWrite = Field(default_factory=AccountConsentsWrite)


class ExamScoreRead(CamelModel):
    subject: ExamSubject
    score: int


class AccountPreferencesRead(CamelModel):
    theme: Literal['system', 'light', 'dark']
    notifications: bool
    notification_refresh: NotificationRefresh = 'manual'


class AccountConsentsRead(CamelModel):
    personal_data: bool
    notifications: bool


class AccountProfileRead(CamelModel):
    display_name: str | None = None
    city: str | None = None
    target_year: int | None = None
    exams: list[ExamScoreRead] = Field(default_factory=list)
    preferences: AccountPreferencesRead = Field(default_factory=lambda: AccountPreferencesRead(theme='system', notifications=False))
    consents: AccountConsentsRead = Field(default_factory=lambda: AccountConsentsRead(personal_data=False, notifications=False))
    updated_at: datetime | None = None
