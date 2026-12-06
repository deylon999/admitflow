"""Account and guest routes with distinct authentication boundaries."""
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.auth.account_api import AuthProblem, AuthRoute, csrf_invalid, current_account, read_csrf_context
from app.auth.accounts import AccountUser
from app.core.time import utc
from .models import NotificationEvent as Event, NotificationSubscription as Subscription
from .subscriptions import account_visibility, available_object, guest_visibility
from .types import EventType, Identifier, NotificationPage, NotificationRead, ObjectType, SubscriptionRead, SubscriptionWrite


def event_dto(event, read_at=None):
    return NotificationRead(
        id=event.id, event_type=event.event_type, object_type=event.object_type, object_id=event.object_id,
        snapshot_id=event.snapshot_id, revision_id=event.revision_id, source=event.source,
        before=event.before, after=event.after, created_at=utc(event.created_at), read_at=utc(read_at) if read_at else None,
        provenance={key: event.provenance.get(key) for key in ('kind', 'url', 'checkedAt', 'sha256')},
    )


def page(db, visibility, *, before, limit, event_type, object_type):
    query = select(Event).where(visibility)
    if before:
        cursor = db.scalar(query.where(Event.id == before))
        if cursor is None:
            raise AuthProblem(404, 'not_found', 'Курсор уведомлений недоступен.')
        query = query.where(or_(Event.created_at < cursor.created_at,
                                and_(Event.created_at == cursor.created_at, Event.id < cursor.id)))
    if event_type:
        query = query.where(Event.event_type == event_type)
    if object_type:
        query = query.where(Event.object_type == object_type)
    rows = db.scalars(query.order_by(Event.created_at.desc(), Event.id.desc()).limit(limit + 1)).all()
    return NotificationPage(items=[event_dto(event) for event in rows[:limit]],
                            next_cursor=rows[limit - 1].id if len(rows) > limit else None)


def write_account(db, request, clock):
    session, user = current_account(db, request, clock())
    if read_csrf_context(db, request, clock()).session_id != session.id:
        raise csrf_invalid()
    db.execute(select(AccountUser.id).where(AccountUser.id == user.id).with_for_update())
    return current_account(db, request, clock())[1]


def install(app, database, guest_owner, clock):
    router = APIRouter(prefix='/api/v1/account', route_class=AuthRoute)
    guest = APIRouter(prefix='/api/v1', route_class=AuthRoute)

    @guest.get('/notifications', response_model=NotificationPage)
    def guest_notifications(owner: str = Depends(guest_owner), db: Session = Depends(database),
                            before: Annotated[str | None, Query(max_length=36)] = None,
                            limit: Annotated[int, Query(ge=1, le=50)] = 20,
                            event_type: Annotated[EventType | None, Query(alias='eventType')] = None,
                            object_type: Annotated[ObjectType | None, Query(alias='objectType')] = None):
        return page(db, guest_visibility(owner), before=before, limit=limit, event_type=event_type, object_type=object_type)

    @router.get('/notifications', response_model=NotificationPage)
    def account_notifications(request: Request, db: Session = Depends(database),
                              before: Annotated[str | None, Query(max_length=36)] = None,
                              limit: Annotated[int, Query(ge=1, le=50)] = 20,
                              event_type: Annotated[EventType | None, Query(alias='eventType')] = None,
                              object_type: Annotated[ObjectType | None, Query(alias='objectType')] = None):
        user = current_account(db, request, clock())[1]
        return page(db, account_visibility(user.id), before=before, limit=limit, event_type=event_type, object_type=object_type)

    @router.get('/notification-subscriptions', response_model=list[SubscriptionRead])
    def list_subscriptions(request: Request, db: Session = Depends(database)):
        owner = current_account(db, request, clock())[1]
        return db.scalars(select(Subscription).where(Subscription.user_id == owner.id)
                          .order_by(Subscription.created_at, Subscription.id)).all()

    @router.post('/notification-subscriptions', response_model=SubscriptionRead)
    def save_subscription(body: SubscriptionWrite, request: Request, db: Session = Depends(database)):
        owner = write_account(db, request, clock)
        if not available_object(db, body.object_type, body.object_id):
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
        result = SubscriptionRead.model_validate(subscription)
        db.commit()
        return result

    @router.delete('/notification-subscriptions', status_code=204)
    def delete_subscription(request: Request, id: Identifier, db: Session = Depends(database)):  # noqa: A002
        owner = write_account(db, request, clock)
        subscription = db.scalar(select(Subscription).where(Subscription.user_id == owner.id, Subscription.id == id))
        if subscription is None:
            raise AuthProblem(404, 'not_found', 'Подписка недоступна.')
        db.delete(subscription)
        db.commit()
        return Response(status_code=204)

    app.include_router(router)
    app.include_router(guest)
