"""Preferences share the account profile's notification consent."""
from typing import Literal

from pydantic import Field, field_validator, model_validator
from sqlalchemy import false, update

from app.auth.account_profile_models import AccountProfile
from app.core.schema_base import CamelModel
from .delivery_models import NotificationPreferences
from .models import NotificationEvent
from .subscriptions import account_visibility
from .types import PUBLIC_EVENTS, PublicEvent

Frequency = Literal['off', 'instant', 'daily']


class PreferencesWrite(CamelModel):
    in_app: bool = True
    event_types: list[PublicEvent] = Field(default_factory=lambda: list(PUBLIC_EVENTS), max_length=len(PUBLIC_EVENTS))
    email_enabled: bool = False
    frequency: Frequency = 'off'

    @field_validator('event_types')
    @classmethod
    def unique_types(cls, value):
        if len(set(value)) != len(value):
            raise ValueError('duplicate_event_type')
        return sorted(value)

    @model_validator(mode='after')
    def email_frequency(self):
        if not self.email_enabled:
            self.frequency = 'off'
        elif self.frequency == 'off':
            raise ValueError('email_frequency_required')
        return self


class PreferencesRead(PreferencesWrite, from_attributes=True):
    notification_consent: bool
    smtp_configured: bool
    supports_weekly: Literal[False] = False


def consented(db, user_id):
    profile = db.get(AccountProfile, user_id)
    return bool(profile and profile.notifications_consent)


def ensure_preferences(db, user_id):
    row = db.get(NotificationPreferences, user_id)
    if row is None:
        row = NotificationPreferences(user_id=user_id, in_app=True, event_types=list(PUBLIC_EVENTS),
                                      email_enabled=False, frequency='off')
        db.add(row)
        db.flush()
    return row


def preference_dto(db, row, user_id, config):
    fields = {name: getattr(row, name) for name in PreferencesWrite.model_fields} if row else {}
    return PreferencesRead(**fields, notification_consent=consented(db, user_id),
                           smtp_configured=bool(config.auth_enabled and config.smtp_host))


def revoke_email(db, user_id):
    db.execute(update(NotificationPreferences).where(NotificationPreferences.user_id == user_id)
               .values(email_enabled=False, frequency='off', email_since=None))


def in_app_visibility(db, user_id):
    visibility = account_visibility(user_id)
    prefs = db.get(NotificationPreferences, user_id)
    if prefs is None:
        return visibility
    if not prefs.in_app or not prefs.event_types:
        return false()
    visibility = visibility & NotificationEvent.event_type.in_(prefs.event_types)
    if prefs.cleared_at is not None:
        visibility = visibility & (NotificationEvent.created_at > prefs.cleared_at)
    return visibility
