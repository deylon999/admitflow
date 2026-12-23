"""Account and guest routes with distinct authentication boundaries."""
from datetime import date, datetime, time, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import and_, false, func, or_, select
from sqlalchemy.orm import Session

from app.auth.account_api import account_write_lock_timeout, AuthProblem, AuthRoute, csrf_invalid, current_account, read_csrf_context
from app.auth.accounts import AccountUser
from app.core.time import utc
from .models import NotificationEvent as Event, NotificationSubscription as Subscription
from .delivery_models import NotificationPreferences, NotificationReadState
from .preferences import (PreferencesRead, PreferencesWrite, consented, ensure_preferences,
                          in_app_visibility, preference_dto)
from .read_state import mark_read, read_join, unread_for
from .subscriptions import display_titles, guest_visibility
from .types import (EventType, GuestNotificationPage, GuestReadState, Identifier, NotificationPage, NotificationRead,
                    ObjectType, SubscriptionRead, SubscriptionWrite, UnreadCount)


def event_dto(event, read_at=None, *, title=None):
    return NotificationRead(
        id=event.id, event_type=event.event_type, object_type=event.object_type, object_id=event.object_id, object_title=title,
        snapshot_id=event.snapshot_id, revision_id=event.revision_id, source=event.source,
        before=event.before, after=event.after, created_at=utc(event.created_at), read_at=utc(read_at) if read_at else None,
        provenance={key: event.provenance.get(key) for key in ('kind', 'url', 'checkedAt', 'sha256')},
    )


def feed_filters(
    event_type: Annotated[EventType | None, Query(alias='eventType')] = None,
    object_type: Annotated[ObjectType | None, Query(alias='objectType')] = None,
    object_id: Annotated[str | None, Query(alias='objectId', min_length=1, max_length=80, pattern=r'^[A-Za-z0-9_-]+$')] = None,
    created_from: Annotated[date | None, Query(alias='createdFrom')] = None,
    created_through: Annotated[date | None, Query(alias='createdThrough')] = None,
):
    if created_from and created_through and created_from > created_through:
        raise AuthProblem(422, 'invalid_period', 'Проверьте даты начала и окончания.')
    filters = [
        column == value
        for column, value in ((Event.event_type, event_type), (Event.object_type, object_type), (Event.object_id, object_id))
        if value is not None
    ]
    if created_from:
        filters.append(Event.created_at >= datetime.combine(created_from, time.min, timezone.utc))
    if created_through:
        filters.append(Event.created_at <= datetime.combine(created_through, time.max, timezone.utc))
    return filters


def page(db, visibility, *, before, limit, filters, reader=None, unread=False):
    query = select(Event).where(visibility)
    if before:
        cursor = db.scalar(query.where(Event.id == before))
        if cursor is None:
            raise AuthProblem(404, 'not_found', 'Курсор уведомлений недоступен.')
        query = query.where(or_(Event.created_at < cursor.created_at,
                                and_(Event.created_at == cursor.created_at, Event.id < cursor.id)))
    query = query.where(*filters)
    if reader:
        query = query.outerjoin(NotificationReadState, read_join(reader)).add_columns(NotificationReadState.read_at)
        if unread:
            query = query.where(NotificationReadState.read_at.is_(None))
    rows = db.execute(query.order_by(Event.created_at.desc(), Event.id.desc()).limit(limit + 1)).all()
    visible = rows[:limit]
    titles = display_titles(db, {row[0].object_id for row in visible if row[0].object_type == 'program'},
                           {row[0].object_id for row in visible if row[0].object_type == 'competition_group'},
                           require_snapshot=True)
    return NotificationPage(items=[event_dto(*row, title=titles.get((row[0].object_type, row[0].object_id)))
                                   for row in visible],
                            next_cursor=rows[limit - 1][0].id if len(rows) > limit else None)


def write_account(db, request, clock, config):
    session, user = current_account(db, request, clock())
    if read_csrf_context(db, request, clock()).session_id != session.id:
        raise csrf_invalid()
    with account_write_lock_timeout(db, config):
        db.execute(select(AccountUser.id).where(AccountUser.id == user.id).with_for_update())
    return current_account(db, request, clock())[1]


def install(app, database, guest_owner, clock, config):
    router = APIRouter(prefix='/api/v1/account', route_class=AuthRoute)
    guest = APIRouter(prefix='/api/v1', route_class=AuthRoute)

    @guest.get('/notifications', response_model=NotificationPage)
    def guest_notifications(owner: str = Depends(guest_owner), db: Session = Depends(database),
                            before: Annotated[str | None, Query(max_length=36)] = None,
                            limit: Annotated[int, Query(ge=1, le=50)] = 20,
                            filters=Depends(feed_filters)):
        return page(db, guest_visibility(owner), before=before, limit=limit, filters=filters)

    @guest.post('/notifications/query', response_model=GuestNotificationPage)
    def guest_query(body: GuestReadState, owner: str = Depends(guest_owner), db: Session = Depends(database),
                    before: Annotated[str | None, Query(max_length=36)] = None,
                    limit: Annotated[int, Query(ge=1, le=50)] = 20,
                    filters=Depends(feed_filters), unread: bool = False):
        visibility = guest_visibility(owner)
        read_ids = set(body.read_ids)
        read = Event.id.in_(read_ids) if read_ids else false()
        anchor = db.execute(select(Event.created_at, Event.id).where(visibility, Event.id == body.read_through)).one_or_none() if body.read_through else None
        if anchor:
            read = read | (Event.created_at < anchor.created_at) | ((Event.created_at == anchor.created_at) & (Event.id <= anchor.id))
        latest = db.scalar(select(Event.id).where(visibility).order_by(Event.created_at.desc(), Event.id.desc()).limit(1))
        count = db.scalar(select(func.count()).select_from(Event).where(visibility, ~read))
        result = page(db, visibility, before=before, limit=limit, filters=[*filters, ~read] if unread else filters)
        marked = [item.id for item in result.items if item.id in read_ids or
                  (anchor and (item.created_at, item.id) <= (utc(anchor.created_at), anchor.id))]
        return GuestNotificationPage(**result.model_dump(), unread_count=count, latest_id=latest, read_ids=marked)

    @router.get('/notifications', response_model=NotificationPage)
    def account_notifications(request: Request, db: Session = Depends(database),
                              before: Annotated[str | None, Query(max_length=36)] = None,
                              limit: Annotated[int, Query(ge=1, le=50)] = 20,
                              filters=Depends(feed_filters), unread: bool = False):
        user = current_account(db, request, clock())[1]
        return page(db, in_app_visibility(db, user.id), before=before, limit=limit, filters=filters,
                    reader=user.id, unread=unread)

    @router.get('/notifications/unread-count', response_model=UnreadCount)
    def unread_count(request: Request, db: Session = Depends(database)):
        owner = current_account(db, request, clock())[1]
        count = db.scalar(select(func.count()).select_from(Event)
                          .where(in_app_visibility(db, owner.id), unread_for(owner.id)))
        return UnreadCount(unread_count=count)

    @router.post('/notifications/read-all', status_code=204)
    def read_all(request: Request, db: Session = Depends(database)):
        owner = write_account(db, request, clock, config)
        mark_read(db, owner.id, in_app_visibility(db, owner.id), clock())
        db.commit()
        return Response(status_code=204)

    @router.post('/notifications/{event_id}/read', status_code=204)
    def read_one(event_id: Identifier, request: Request, db: Session = Depends(database)):
        owner = write_account(db, request, clock, config)
        target = in_app_visibility(db, owner.id) & (Event.id == event_id)
        if db.scalar(select(Event.id).where(target)) is None:
            raise AuthProblem(404, 'not_found', 'Уведомление недоступно.')
        mark_read(db, owner.id, target, clock())
        db.commit()
        return Response(status_code=204)

    @router.delete('/notifications', status_code=204)
    def clear_history(request: Request, db: Session = Depends(database)):
        owner = write_account(db, request, clock, config)
        prefs = ensure_preferences(db, owner.id)
        now = clock()
        prefs.cleared_at = max(utc(prefs.cleared_at), now) if prefs.cleared_at else now
        db.commit()
        return Response(status_code=204)

    @router.get('/notification-preferences', response_model=PreferencesRead)
    def get_preferences(request: Request, db: Session = Depends(database)):
        owner = current_account(db, request, clock())[1]
        return preference_dto(db, db.get(NotificationPreferences, owner.id), owner.id, config)

    @router.put('/notification-preferences', response_model=PreferencesRead)
    def put_preferences(body: PreferencesWrite, request: Request, db: Session = Depends(database)):
        owner = write_account(db, request, clock, config)
        if body.email_enabled and not consented(db, owner.id):
            raise AuthProblem(422, 'consent_required', 'Для доставки требуется согласие на уведомления.')
        if body.email_enabled and not config.notification_smtp_configured:
            raise AuthProblem(422, 'smtp_unavailable', 'Почтовый сервис для уведомлений сейчас недоступен.')
        prefs = ensure_preferences(db, owner.id)
        changed = (prefs.email_enabled, prefs.frequency, set(prefs.event_types)) != (
                   body.email_enabled, body.frequency, set(body.event_types))
        if not body.email_enabled:
            prefs.email_since = None
        elif changed:
            prefs.email_since = clock()
        for name, value in body.model_dump().items():
            setattr(prefs, name, value)
        result = preference_dto(db, prefs, owner.id, config)
        db.commit()
        return result

    @router.delete('/notification-preferences', response_model=PreferencesRead)
    def reset_preferences(request: Request, db: Session = Depends(database)):
        owner = write_account(db, request, clock, config)
        prefs = db.get(NotificationPreferences, owner.id)
        if prefs is not None:
            if prefs.cleared_at is None:
                db.delete(prefs)
                prefs = None
            else:
                for name, value in PreferencesWrite().model_dump().items():
                    setattr(prefs, name, value)
                prefs.email_since = None
        result = preference_dto(db, prefs, owner.id, config)
        db.commit()
        return result

    @router.get('/notification-subscriptions', response_model=list[SubscriptionRead])
    def list_subscriptions(request: Request, db: Session = Depends(database)):
        owner = current_account(db, request, clock())[1]
        rows = db.scalars(select(Subscription).where(Subscription.user_id == owner.id)
                          .order_by(Subscription.created_at, Subscription.id)).all()
        titles = display_titles(db, {row.object_id for row in rows if row.object_type == 'program'},
                                {row.object_id for row in rows if row.object_type == 'competition_group'})
        return [SubscriptionRead.model_validate(row).model_copy(update={
            'display_title': titles.get((row.object_type, row.object_id)),
        }) for row in rows]

    @router.post('/notification-subscriptions', response_model=SubscriptionRead)
    def save_subscription(body: SubscriptionWrite, request: Request, db: Session = Depends(database)):
        owner = write_account(db, request, clock, config)
        key = (body.object_type, body.object_id)
        title = display_titles(db, {body.object_id} if body.object_type == 'program' else set(),
                               {body.object_id} if body.object_type == 'competition_group' else set()).get(key)
        if title is None:
            raise AuthProblem(404, 'not_found', 'Объект подписки недоступен.')
        subscription = db.scalar(select(Subscription).where(Subscription.user_id == owner.id,
            Subscription.object_type == body.object_type, Subscription.object_id == body.object_id))
        now = clock()
        if subscription is None:
            subscription = Subscription(user_id=owner.id, object_type=body.object_type, object_id=body.object_id,
                                        event_types=body.event_types, created_at=now, eligible_since=now)
            db.add(subscription)
        elif subscription.event_types != body.event_types:
            subscription.event_types, subscription.eligible_since = body.event_types, now
        db.flush()
        result = SubscriptionRead.model_validate(subscription).model_copy(update={'display_title': title})
        db.commit()
        return result

    @router.delete('/notification-subscriptions', status_code=204)
    def delete_subscription(request: Request, id: Identifier, db: Session = Depends(database)):  # noqa: A002
        owner = write_account(db, request, clock, config)
        subscription = db.scalar(select(Subscription).where(Subscription.user_id == owner.id, Subscription.id == id))
        if subscription is None:
            raise AuthProblem(404, 'not_found', 'Подписка недоступна.')
        db.delete(subscription)
        db.commit()
        return Response(status_code=204)

    app.include_router(router)
    if not config.local_demo:
        app.include_router(guest)
