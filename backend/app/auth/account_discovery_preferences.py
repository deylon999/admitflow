"""Explicit preference writes, protected by account consent and owner locks."""
from datetime import datetime
import re

from fastapi import APIRouter, Depends, Request, Response
from pydantic import field_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth.account_api import AuthProblem, AuthRoute, csrf_invalid, current_account, read_csrf_context, unauthenticated, utc
from app.auth.account_discovery_models import AccountDiscoveryPreference
from app.auth.account_profile_models import AccountProfile
from app.auth.accounts import AccountUser
from app.catalog.accreditation_registry import load_registry
from app.catalog.discovery_types import DiscoveryFilters, Sort
from app.catalog.national_catalog import load_catalog
from app.catalog.product_catalog import catalogue_snapshot
from app.core.schema_base import CamelModel


class SavedFilters(DiscoveryFilters):
    sort: Sort = 'relevance'

    @field_validator('q')
    @classmethod
    def public_text(cls, value):
        value = ' '.join(value.split())
        if not value:
            return ''
        if (re.search(r"[^\w .,&+()'«»\-]", value) or re.search(r'[a-z0-9_-]{20,}', value, re.I)
                or (re.fullmatch(r'[\d .,+-]+', value) and not re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', value))):
            raise ValueError('public_search_only')
        return value

    @field_validator('university_id')
    @classmethod
    def public_university(cls, value):
        if value and value not in load_catalog().by_id and value not in load_registry().registry_only_by_id:
            raise ValueError('unknown_public_university')
        return value


class SavedPreferences(CamelModel):
    can_save: bool
    filters: SavedFilters | None = None
    updated_at: datetime | None = None


def install(app, database, clock):
    router = APIRouter(prefix='/api/v1/account', route_class=AuthRoute)

    def write_owner(db, request):
        now = clock()
        account_session, user = current_account(db, request, now)
        if read_csrf_context(db, request, now).session_id != account_session.id:
            raise csrf_invalid()
        owner = db.scalar(select(AccountUser.id).where(AccountUser.id == user.id).with_for_update())
        if owner is None:
            raise unauthenticated()
        current_account(db, request, clock())
        return owner

    @router.get('/discovery-preferences', response_model=SavedPreferences)
    def read_preferences(request: Request, db: Session = Depends(database)):
        catalogue_snapshot(db)
        _, owner = current_account(db, request, clock())
        profile = db.get(AccountProfile, owner.id)
        if not profile or not profile.personal_data_consent:
            return SavedPreferences(can_save=False)
        row = db.get(AccountDiscoveryPreference, owner.id)
        return SavedPreferences(can_save=True, filters=row.filters, updated_at=utc(row.updated_at)) if row else SavedPreferences(can_save=True)

    @router.put('/discovery-preferences', response_model=SavedPreferences)
    def save_preferences(filters: SavedFilters, request: Request, db: Session = Depends(database)):
        owner = write_owner(db, request)
        profile = db.get(AccountProfile, owner)
        if not profile or not profile.personal_data_consent:
            raise AuthProblem(422, 'consent_required', 'Для сохранения фильтров требуется согласие на обработку персональных данных.')
        row = db.get(AccountDiscoveryPreference, owner)
        if row is None:
            row = AccountDiscoveryPreference(user_id=owner)
            db.add(row)
        row.filters = filters.model_dump(mode='json', by_alias=True)
        now = clock()
        row.updated_at = now
        db.commit()
        return SavedPreferences(can_save=True, filters=filters, updated_at=now)

    @router.delete('/discovery-preferences', status_code=204, response_class=Response)
    def delete_preferences(request: Request, db: Session = Depends(database)):
        owner = write_owner(db, request)
        db.execute(delete(AccountDiscoveryPreference).where(AccountDiscoveryPreference.user_id == owner))
        db.commit()
        return Response(status_code=204)

    app.include_router(router)
