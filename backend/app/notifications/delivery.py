"""PostgreSQL scheduling, recovery and guarded delivery of public notifications."""
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from uuid import uuid4

from sqlalchemy import String, exists, func, literal, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.auth.account_mail import MailDeliveryError, MailTimeoutError
from app.auth.account_profile_models import AccountProfile
from app.auth.accounts import AccountUser
from app.core.time import utc
from .delivery_models import (
    NotificationDelivery as Delivery, NotificationMailAttempt as Attempt, NotificationMailBatch as Batch,
    NotificationPreferences as Preferences,
)
from .models import NotificationEvent as Event, NotificationSubscription as Subscription
from .subscriptions import account_visibility, matching_subscription

MAX_ATTEMPTS = 4
MAX_AGE = timedelta(days=7)
LEASE = timedelta(minutes=3)
PROVIDER_WINDOW = timedelta(minutes=1)
USER_WINDOW = timedelta(hours=1)
SCHEDULE_LOCK = 67332001
PROVIDER_LOCK = 67332002
EMAIL_KINDS = ('live', 'admissions')


@dataclass(frozen=True)
class Claim:
    batch_id: str
    token: str


def advisory(db, key):
    return db.scalar(select(func.pg_try_advisory_xact_lock(key)))


def stage_email(db, now, limit=100):
    """Materialize the durable event journal for current subscriptions in bounded batches."""
    if not advisory(db, SCHEDULE_LOCK):
        return 0
    delta = Event.created_at >= now - MAX_AGE
    delivered = exists(select(1).where(
        Delivery.event_id == Event.id, Delivery.user_id == Subscription.user_id, Delivery.channel == 'email',
    )).correlate(Event, Subscription)
    pairs = db.execute(select(Event.id, Event.created_at, Subscription.user_id, Preferences.frequency).select_from(Event)
        .join(Subscription, matching_subscription())
        .join(Preferences, Preferences.user_id == Subscription.user_id)
        .join(AccountProfile, AccountProfile.user_id == Subscription.user_id)
        .join(AccountUser, AccountUser.id == Subscription.user_id)
        .where(Preferences.email_enabled.is_(True), Preferences.email_since <= Event.created_at,
               AccountProfile.notifications_consent.is_(True), AccountUser.status == 'active',
               AccountUser.email_verified_at.is_not(None), Event.provenance['kind'].as_string().in_(EMAIL_KINDS),
               Preferences.event_types.cast(String).contains(literal('"') + Event.event_type + literal('"')),
               delta, Event.created_at <= now, ~delivered)
        .distinct().order_by(Event.created_at, Event.id, Subscription.user_id).limit(limit)).all()
    day = utc(now).date()
    tomorrow = datetime.combine(day + timedelta(days=1), time.min, tzinfo=timezone.utc)
    scheduled = 0
    for event_id, _, user_id, frequency in pairs:
        key = 'daily:' + day.isoformat() if frequency == 'daily' else 'event:' + event_id
        batch_id = db.scalar(insert(Batch).values(
            user_id=user_id, batch_key=key, frequency=frequency, next_attempt_at=tomorrow if frequency == 'daily' else now,
        ).on_conflict_do_nothing(index_elements=['user_id', 'batch_key']).returning(Batch.id))
        if batch_id is None:
            batch_id = db.scalar(select(Batch.id).where(
                Batch.user_id == user_id, Batch.batch_key == key, Batch.finished_at.is_(None),
            ).with_for_update())
            # A poll that crossed UTC midnight can find its previous day closed.
            # Leave the event in the journal so the next poll can schedule it.
            if batch_id is None:
                continue
        db.execute(insert(Delivery).values(event_id=event_id, user_id=user_id, channel='email', batch_id=batch_id,
                                          updated_at=now).on_conflict_do_nothing())
        scheduled += 1
    return scheduled


def finish(db, batch, now, state, reason=None):
    db.execute(update(Delivery).where(Delivery.batch_id == batch.id, Delivery.status == 'pending')
               .values(status=state, reason=reason, updated_at=now))
    batch.finished_at = now
    batch.lease_token = batch.lease_until = None
    return state


def claim_batch(db, now, *, available, provider_limit=30, user_limit=10):
    if not advisory(db, PROVIDER_LOCK):
        return None
    batch = db.scalar(select(Batch).where(
        Batch.finished_at.is_(None), Batch.next_attempt_at <= now,
        or_(Batch.lease_until.is_(None), Batch.lease_until <= now),
    ).order_by(Batch.next_attempt_at, Batch.id).with_for_update(skip_locked=True).limit(1))
    if batch is None:
        return None
    if batch.attempts >= MAX_ATTEMPTS:
        finish(db, batch, now, 'failed', 'attempt_limit')
        return None
    if available:
        provider_count = db.scalar(select(func.count()).where(Attempt.attempted_at > now - PROVIDER_WINDOW))
        user_count = db.scalar(select(func.count()).where(
            Attempt.user_id == batch.user_id, Attempt.attempted_at > now - USER_WINDOW,
        ))
        if provider_count >= provider_limit or user_count >= user_limit:
            batch.next_attempt_at = now + PROVIDER_WINDOW
            batch.lease_token = batch.lease_until = None
            return None
    batch.lease_token = str(uuid4())
    batch.lease_until = now + LEASE
    if available:
        batch.attempts += 1
        db.add(Attempt(id=batch.lease_token, user_id=batch.user_id, batch_id=batch.id, attempted_at=now))
    return Claim(batch.id, batch.lease_token)


def current_events(db, batch, owner, now):
    prefs = db.get(Preferences, owner.id)
    profile = db.get(AccountProfile, owner.id)
    if (owner.status != 'active' or owner.email_verified_at is None or not profile or not profile.notifications_consent
            or not prefs or not prefs.email_enabled or prefs.frequency != batch.frequency or not prefs.email_since):
        return []
    return db.scalars(select(Event).join(Delivery, Delivery.event_id == Event.id).where(
        Delivery.batch_id == batch.id, Delivery.status == 'pending', Delivery.user_id == owner.id,
        account_visibility(owner.id), Event.event_type.in_(prefs.event_types),
        Event.created_at >= max(utc(prefs.email_since), now - MAX_AGE),
        Event.provenance['kind'].as_string().in_(EMAIL_KINDS),
    ).order_by(Event.created_at, Event.id)).all()


def deliver(db, claim, mailer, clock):
    # This lock is also taken by consent, preference and subscription writes.
    # It closes the race between a final authorization check and SMTP.
    target = db.get(Batch, claim.batch_id)
    if target is None:
        return 'skipped'
    owner = db.scalar(select(AccountUser).where(AccountUser.id == target.user_id).with_for_update(key_share=True))
    batch = db.scalar(select(Batch).where(Batch.id == claim.batch_id)
                      .with_for_update().execution_options(populate_existing=True))
    now = clock()
    if (not owner or not batch or batch.finished_at or batch.lease_token != claim.token
            or utc(batch.lease_until) <= now):
        return 'skipped'

    db.execute(update(Delivery).where(
        Delivery.batch_id == batch.id, Delivery.status == 'pending',
        Delivery.event_id.in_(select(Event.id).where(Event.created_at < now - MAX_AGE)),
    ).values(status='skipped', reason='event_expired', updated_at=now))
    if not db.scalar(select(exists(select(1).where(Delivery.batch_id == batch.id, Delivery.status == 'pending')))):
        return finish(db, batch, now, 'skipped', 'no_pending_events')
    events = current_events(db, batch, owner, now)
    if not events:
        return finish(db, batch, now, 'suppressed', 'authorization_changed')
    if not mailer.available:
        return finish(db, batch, now, 'suppressed', 'smtp_unavailable')
    db.execute(update(Delivery).where(Delivery.batch_id == batch.id, Delivery.status == 'pending',
        Delivery.event_id.not_in([event.id for event in events]))
        .values(status='suppressed', reason='subscription_changed', updated_at=now))

    try:
        mailer.send(owner.email, batch, events, now)
    except MailDeliveryError as error:
        reason = 'smtp_timeout' if isinstance(error, MailTimeoutError) else 'smtp_error'
        completed_at = clock()
        if batch.attempts >= MAX_ATTEMPTS:
            return finish(db, batch, completed_at, 'failed', reason)
        db.execute(update(Delivery).where(Delivery.batch_id == batch.id, Delivery.status == 'pending')
                   .values(reason=reason, updated_at=completed_at))
        batch.next_attempt_at = completed_at + timedelta(minutes=2 ** (batch.attempts - 1))
        batch.lease_token = batch.lease_until = None
        return 'pending'
    return finish(db, batch, clock(), 'sent')


def run_once(engine, mailer, *, clock=lambda: datetime.now(timezone.utc), provider_limit=30, user_limit=10):
    if engine.dialect.name != 'postgresql':
        return 'idle'
    now = clock()
    with Session(engine) as db, db.begin():
        stage_email(db, now)
    with Session(engine) as db, db.begin():
        claim = claim_batch(db, now, available=mailer.available, provider_limit=provider_limit, user_limit=user_limit)
    if claim is None:
        return 'idle'
    with Session(engine) as db, db.begin():
        return deliver(db, claim, mailer, clock)
