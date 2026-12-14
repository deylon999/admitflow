"""Personal ranking reads only the current consenting account's profile."""
import re
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.account_api import AuthRoute, current_account
from app.auth.account_discovery_models import AccountDiscoveryPreference
from app.auth.account_profile_models import AccountExamScore, AccountProfile
from app.catalog.discovery import DiscoveryContext, discovery_page
from app.catalog.discovery_types import DiscoveryPage, DiscoveryQuery, universities_by_region
from app.catalog.product_catalog import catalogue_snapshot


def profile_region(city):
    if not city:
        return ''

    def normalize(value):
        return re.sub(r'^г\.(?:\s*)', '', value.strip().casefold())

    matches = [region for region in universities_by_region() if normalize(region) == normalize(city)]
    return matches[0] if len(matches) == 1 else ''


def ranking_context(db: Session, user_id: str, query: DiscoveryQuery):
    profile = db.get(AccountProfile, user_id)
    if not profile or not profile.personal_data_consent:
        return None
    scores = dict(db.execute(select(AccountExamScore.subject, AccountExamScore.score)
                             .where(AccountExamScore.user_id == user_id)).all())
    saved = db.get(AccountDiscoveryPreference, user_id)
    filters = saved.filters if saved else {}
    return DiscoveryContext(scores=scores, target_year=profile.target_year, region=query.region or profile_region(profile.city),
                            study_form=query.study_form or filters.get('studyForm'),
                            funding=query.funding or filters.get('funding'))


def install(app, database, clock):
    router = APIRouter(prefix='/api/v1/account', route_class=AuthRoute)

    @router.get('/program-discovery', response_model=DiscoveryPage)
    def personal_programs(query: Annotated[DiscoveryQuery, Query()], request: Request,
                          db: Session = Depends(database)):
        catalogue_snapshot(db)
        _, owner = current_account(db, request, clock())
        return discovery_page(db, query, ranking_context(db, owner.id, query))

    app.include_router(router)
