"""Resolve notification scopes against explicitly published catalogue identities."""
from sqlalchemy import String, and_, cast, exists, or_, select, literal

from app.admissions import PublishedSnapshot, Source, SourceSnapshot, Subscription
from app.catalog.product_catalog import legacy_programs, published_keys
from app.catalog.program_catalog_models import (
    ProgramCatalogFact as Fact, ProgramCatalogGroupFact as GroupFact,
    ProgramCatalogPublication as Publication, ProgramCatalogRevision as Revision,
)
from .models import NotificationEvent as Event, NotificationSubscription as AccountSubscription


def published_groups():
    return select(GroupFact.group_id, Fact.public_id).join(Fact, and_(
        Fact.revision_id == GroupFact.revision_id, Fact.program_id == GroupFact.program_id,
    )).join(Publication, Publication.revision_id == Fact.revision_id).join(
        Revision, Revision.id == Publication.revision_id,
    ).where(Revision.verification_status == 'verified').subquery()


def available_object(db, object_type, object_id):
    if object_type == 'program':
        return bool(published_keys(db, [object_id]))
    link = published_groups()
    current = select(1).select_from(Source).join(PublishedSnapshot, PublishedSnapshot.source_id == Source.id).join(
        SourceSnapshot, SourceSnapshot.id == PublishedSnapshot.snapshot_id,
    ).where(Source.group_id == object_id, Source.enabled.is_(True), SourceSnapshot.complete.is_(True),
            SourceSnapshot.normalized_hash.is_not(None))
    return (any(card.id == object_id for card in legacy_programs(db))
            or bool(db.scalar(select(exists(current) | exists(select(1).where(link.c.group_id == object_id))))))


def matching_subscription():
    sub = AccountSubscription
    direct = and_(sub.object_type == Event.object_type, sub.object_id == Event.object_id)
    link = published_groups()
    via_program = and_(
        sub.object_type == 'program', Event.object_type == 'competition_group',
        exists(select(1).where(link.c.public_id == sub.object_id, link.c.group_id == Event.object_id).correlate(sub, Event)),
    )
    # Both sides use closed event identifiers; quotes delimit JSON array items.
    enabled_type = cast(sub.event_types, String).contains(literal('"') + Event.event_type + literal('"'))
    return and_(Event.guest_subscription_id.is_(None), sub.eligible_since <= Event.created_at,
                enabled_type, or_(direct, via_program))


def account_visibility(user_id):
    return exists(select(1).where(AccountSubscription.user_id == user_id, matching_subscription()).correlate(Event))


def guest_visibility(owner_hash):
    return exists(select(1).where(
        Subscription.owner_hash == owner_hash, Subscription.group_id == Event.object_id,
        Event.object_type == 'competition_group', Subscription.created_at <= Event.created_at,
        or_(Event.guest_subscription_id.is_(None), Event.guest_subscription_id == Subscription.id),
    ).correlate(Event))
