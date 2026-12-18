"""Authenticated owner-only profile, EGE score, preference and consent API."""
from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth.account_api import account_write_lock_timeout, AuthProblem, AuthRoute, csrf_context, current_account, utc
from app.auth.account_discovery_models import AccountDiscoveryPreference
from app.auth.account_profile_dto import (
    AccountConsentsRead, AccountPreferencesRead, AccountProfileRead, AccountProfileWrite,
    ExamScoreRead, ExamSubject,
)
from app.auth.account_profile_models import AccountExamScore, AccountProfile
from app.auth.accounts import AccountUser
from app.notifications.preferences import revoke_email


def profile_read(db: Session, user_id: str) -> AccountProfileRead:
    profile = db.get(AccountProfile, user_id)
    exams = db.scalars(select(AccountExamScore).where(AccountExamScore.user_id == user_id)
                       .order_by(AccountExamScore.subject)).all()
    if profile is None:
        return AccountProfileRead()
    return AccountProfileRead(
        display_name=profile.display_name,
        city=profile.city,
        target_year=profile.target_year,
        exams=[ExamScoreRead(subject=exam.subject, score=exam.score) for exam in exams],
        preferences=AccountPreferencesRead(theme=profile.theme, notifications=profile.notify_changes, notification_refresh=profile.notification_refresh),
        consents=AccountConsentsRead(personal_data=profile.personal_data_consent,
                                     notifications=profile.notifications_consent),
        updated_at=utc(profile.updated_at),
    )


def install(app, database, clock, config):
    router = APIRouter(prefix='/api/v1/account', route_class=AuthRoute)

    def owner(db: Session, request: Request):
        now = clock()
        csrf_context(db, request, now)
        return current_account(db, request, now)[1]

    @router.get('/profile', response_model=AccountProfileRead)
    def read_profile(request: Request, db: Session = Depends(database)):
        return profile_read(db, current_account(db, request, clock())[1].id)

    @router.put('/profile', response_model=AccountProfileRead)
    def replace_profile(body: AccountProfileWrite, request: Request, db: Session = Depends(database)):
        user: AccountUser = owner(db, request)
        # Keep a single writer per account without exposing or accepting an account id.
        with account_write_lock_timeout(db, config):
            db.execute(select(AccountUser.id).where(AccountUser.id == user.id).with_for_update())
        has_personal_data = bool(body.display_name is not None or body.city is not None
                                 or body.target_year is not None or body.exams)
        if has_personal_data and not body.consents.personal_data:
            raise AuthProblem(422, 'consent_required', 'Для хранения профиля и баллов нужно согласие на обработку персональных данных.')
        profile = db.get(AccountProfile, user.id)
        if profile is None:
            profile = AccountProfile(user_id=user.id)
            db.add(profile)
        profile.display_name = body.display_name if body.consents.personal_data else None
        profile.city = body.city if body.consents.personal_data else None
        profile.target_year = body.target_year if body.consents.personal_data else None
        profile.theme = body.preferences.theme
        profile.notify_changes = body.preferences.notifications
        if body.preferences.notification_refresh is not None:
            profile.notification_refresh = body.preferences.notification_refresh
        profile.personal_data_consent = body.consents.personal_data
        if profile.notifications_consent and not body.consents.notifications:
            revoke_email(db, user.id)
        profile.notifications_consent = body.consents.notifications
        profile.updated_at = clock()
        db.execute(delete(AccountExamScore).where(AccountExamScore.user_id == user.id))
        if body.consents.personal_data:
            for exam in body.exams:
                db.add(AccountExamScore(user_id=user.id, subject=exam.subject, score=exam.score))
        else:
            db.execute(delete(AccountDiscoveryPreference).where(AccountDiscoveryPreference.user_id == user.id))
        db.commit()
        return profile_read(db, user.id)

    @router.delete('/profile', status_code=204, response_class=Response)
    def delete_profile(request: Request, db: Session = Depends(database)):
        user = owner(db, request)
        with account_write_lock_timeout(db, config):
            db.execute(select(AccountUser.id).where(AccountUser.id == user.id).with_for_update())
        db.execute(delete(AccountExamScore).where(AccountExamScore.user_id == user.id))
        revoke_email(db, user.id)
        db.execute(delete(AccountProfile).where(AccountProfile.user_id == user.id))
        db.commit()
        return Response(status_code=204)

    @router.delete('/profile/exams/{subject}', status_code=204, response_class=Response)
    def delete_exam(subject: ExamSubject, request: Request, db: Session = Depends(database)):
        user = owner(db, request)
        result = db.execute(delete(AccountExamScore).where(
            AccountExamScore.user_id == user.id, AccountExamScore.subject == subject))
        if result.rowcount == 0:
            raise AuthProblem(404, 'not_found', 'Балл по этому предмету не найден.')
        db.commit()
        return Response(status_code=204)

    app.include_router(router)
