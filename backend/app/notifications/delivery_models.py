"""Owner preferences, read receipts and recoverable SMTP deliveries."""
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from .types import PUBLIC_EVENTS


class NotificationPreferences(Base):
    __tablename__ = 'notification_preferences'
    __table_args__ = (
        CheckConstraint("frequency IN ('off','instant','daily')", name='notification_preference_frequency'),
        CheckConstraint("email_enabled OR frequency = 'off'", name='notification_preference_disabled_frequency'),
        CheckConstraint("(email_enabled AND frequency <> 'off' AND email_since IS NOT NULL)"
                        " OR (NOT email_enabled AND email_since IS NULL)", name='notification_preference_email'),
    )
    user_id: Mapped[str] = mapped_column(ForeignKey('account_users.id', ondelete='CASCADE'), primary_key=True)
    in_app: Mapped[bool] = mapped_column(Boolean, default=True)
    event_types: Mapped[list[str]] = mapped_column(JSON, default=lambda: list(PUBLIC_EVENTS))
    email_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    frequency: Mapped[str] = mapped_column(String(12), default='off')
    email_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cleared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class NotificationReadState(Base):
    __tablename__ = 'notification_read_state'
    __table_args__ = (Index('ix_notification_read_state_event_id', 'event_id'),)
    user_id: Mapped[str] = mapped_column(ForeignKey('account_users.id', ondelete='CASCADE'), primary_key=True)
    event_id: Mapped[str] = mapped_column(ForeignKey('notification_events.id', ondelete='CASCADE'), primary_key=True)
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class NotificationMailBatch(Base):
    __tablename__ = 'notification_mail_batches'
    __table_args__ = (
        UniqueConstraint('user_id', 'batch_key', name='uq_notification_mail_batch'),
        UniqueConstraint('id', 'user_id', name='uq_notification_mail_batch_owner'),
        CheckConstraint("frequency IN ('instant','daily')", name='notification_mail_frequency'),
        CheckConstraint('attempts BETWEEN 0 AND 4', name='notification_mail_attempt_count'),
        CheckConstraint('(lease_token IS NULL) = (lease_until IS NULL)', name='notification_mail_lease'),
        Index('ix_notification_mail_due', 'finished_at', 'next_attempt_at', 'lease_until'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey('account_users.id', ondelete='CASCADE'))
    batch_key: Mapped[str] = mapped_column(String(64))
    frequency: Mapped[str] = mapped_column(String(12))
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    lease_token: Mapped[str | None] = mapped_column(String(36))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class NotificationDelivery(Base):
    __tablename__ = 'notification_deliveries'
    __table_args__ = (
        ForeignKeyConstraint(['batch_id','user_id'], ['notification_mail_batches.id','notification_mail_batches.user_id'],
                             ondelete='CASCADE', name='fk_notification_delivery_batch_owner'),
        CheckConstraint("channel = 'email'", name='notification_delivery_channel'),
        CheckConstraint("status IN ('pending','sent','failed','suppressed','skipped')", name='notification_delivery_status'),
        Index('ix_notification_deliveries_batch', 'batch_id', 'status'),
        Index('ix_notification_deliveries_user_id', 'user_id'),
    )
    event_id: Mapped[str] = mapped_column(ForeignKey('notification_events.id', ondelete='CASCADE'), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey('account_users.id', ondelete='CASCADE'), primary_key=True)
    channel: Mapped[str] = mapped_column(String(12), primary_key=True, default='email')
    batch_id: Mapped[str] = mapped_column(String(36))
    status: Mapped[str] = mapped_column(String(12), default='pending')
    reason: Mapped[str | None] = mapped_column(String(40))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class NotificationMailAttempt(Base):
    __tablename__ = 'notification_mail_attempts'
    __table_args__ = (
        Index('ix_notification_attempts_when', 'attempted_at'),
        Index('ix_notification_attempts_user_when', 'user_id', 'attempted_at'),
        Index('ix_notification_attempts_batch', 'batch_id'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey('account_users.id', ondelete='CASCADE'))
    batch_id: Mapped[str] = mapped_column(ForeignKey('notification_mail_batches.id', ondelete='CASCADE'))
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
