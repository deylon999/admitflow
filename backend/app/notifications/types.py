"""Wire contracts for the account and guest notification feeds."""
from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field, field_validator

from app.core.schema_base import CamelModel

PublicEvent = Literal['snapshot_added', 'seats_changed', 'source_error']
EventType = Literal['snapshot_added', 'seats_changed', 'source_error', 'rank_changed', 'score_changed', 'consent_changed']
ObjectType = Literal['program', 'competition_group']
PUBLIC_EVENTS = ('snapshot_added', 'seats_changed', 'source_error')
Identifier = Annotated[str, Field(min_length=1, max_length=80, pattern=r'^[A-Za-z0-9_-]+$')]


class SubscriptionWrite(CamelModel):
    object_type: ObjectType
    object_id: Identifier
    event_types: list[PublicEvent] = Field(min_length=1, max_length=len(PUBLIC_EVENTS))

    @field_validator('event_types')
    @classmethod
    def unique_types(cls, value):
        if len(set(value)) != len(value):
            raise ValueError('duplicate_event_type')
        return sorted(value)


class SubscriptionRead(SubscriptionWrite, from_attributes=True):
    id: str
    created_at: datetime


class Provenance(CamelModel):
    kind: Literal['archive', 'live', 'admissions']
    url: str | None
    checked_at: datetime
    sha256: str | None = None


class NotificationRead(CamelModel):
    id: str
    event_type: EventType
    object_type: ObjectType
    object_id: str
    snapshot_id: str | None
    revision_id: str | None
    source: str
    before: dict[str, int | str | bool]
    after: dict[str, int | str | bool]
    created_at: datetime
    provenance: Provenance
    read_at: datetime | None = None


class NotificationPage(CamelModel):
    items: list[NotificationRead]
    next_cursor: str | None


class UnreadCount(CamelModel):
    unread_count: int
