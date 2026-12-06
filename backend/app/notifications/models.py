"""Persistent event journal and explicit account subscriptions."""
from datetime import datetime
from uuid import uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class NotificationEvent(Base):
    __tablename__ = 'notification_events'
    __table_args__ = (
        CheckConstraint("object_type IN ('program','competition_group')", name='notification_event_object'),
        CheckConstraint(
            "(guest_subscription_id IS NULL AND event_type IN ('snapshot_added','seats_changed','source_error'))"
            " OR (guest_subscription_id IS NOT NULL AND event_type IN ('rank_changed','score_changed','consent_changed')"
            " AND object_type = 'competition_group')",
            name='notification_event_audience',
        ),
        Index('ix_notification_events_object_time', 'object_type', 'object_id', 'created_at', 'id'),
        Index('ix_notification_events_time', 'created_at', 'id'),
        Index('ix_notification_events_snapshot', 'snapshot_id', 'event_type'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    dedupe_key: Mapped[str] = mapped_column(String(64), unique=True)
    event_type: Mapped[str] = mapped_column(String(24))
    object_type: Mapped[str] = mapped_column(String(24))
    object_id: Mapped[str] = mapped_column(String(80))
    snapshot_id: Mapped[str | None] = mapped_column(ForeignKey('source_snapshots.id', ondelete='CASCADE'))
    revision_id: Mapped[str | None] = mapped_column(ForeignKey('program_catalog_revisions.id', ondelete='CASCADE'))
    guest_subscription_id: Mapped[str | None] = mapped_column(ForeignKey('subscriptions.id', ondelete='CASCADE'), index=True)
    source: Mapped[str] = mapped_column(String(36))
    before: Mapped[dict] = mapped_column(JSON)
    after: Mapped[dict] = mapped_column(JSON)
    provenance: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class NotificationSubscription(Base):
    __tablename__ = 'notification_subscriptions'
    __table_args__ = (
        UniqueConstraint('user_id', 'object_type', 'object_id', name='uq_notification_subscription'),
        CheckConstraint("object_type IN ('program','competition_group')", name='notification_subscription_object'),
        Index('ix_notification_subscriptions_object', 'object_type', 'object_id', 'user_id'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey('account_users.id', ondelete='CASCADE'))
    object_type: Mapped[str] = mapped_column(String(24))
    object_id: Mapped[str] = mapped_column(String(80))
    event_types: Mapped[list[str]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    eligible_since: Mapped[datetime] = mapped_column(DateTime(timezone=True))
