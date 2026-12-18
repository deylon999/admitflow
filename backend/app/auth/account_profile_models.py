"""Owner-bound personal profile, EGE scores, preferences and consent state."""
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base

EXAM_SUBJECT_CODES = (
    'russian', 'math', 'informatics', 'physics', 'chemistry', 'biology',
    'history', 'geography', 'social', 'literature', 'foreign',
)
EXAM_SUBJECT_SQL = ', '.join(f"'{subject}'" for subject in EXAM_SUBJECT_CODES)


class AccountProfile(Base):
    __tablename__ = 'account_profiles'
    __table_args__ = (
        CheckConstraint("display_name IS NULL OR length(display_name) BETWEEN 1 AND 80", name='account_profile_display_name'),
        CheckConstraint("city IS NULL OR length(city) BETWEEN 1 AND 120", name='account_profile_city'),
        CheckConstraint('target_year IS NULL OR target_year BETWEEN 2020 AND 2100', name='account_profile_target_year'),
        CheckConstraint("theme IN ('system', 'light', 'dark')", name='account_profile_theme'),
    )
    user_id: Mapped[str] = mapped_column(ForeignKey('account_users.id', ondelete='CASCADE'), primary_key=True)
    display_name: Mapped[str | None] = mapped_column(String(80))
    city: Mapped[str | None] = mapped_column(String(120))
    target_year: Mapped[int | None] = mapped_column(Integer)
    theme: Mapped[str] = mapped_column(String(16), default='system')
    notify_changes: Mapped[bool] = mapped_column(Boolean, default=False)
    notification_refresh: Mapped[str] = mapped_column(String(16), default='manual', server_default='manual')
    personal_data_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    notifications_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AccountExamScore(Base):
    __tablename__ = 'account_exam_scores'
    __table_args__ = (
        CheckConstraint('score >= 0 AND score <= 100', name='account_exam_score_range'),
        CheckConstraint(f'subject IN ({EXAM_SUBJECT_SQL})', name='account_exam_subject'),
    )
    user_id: Mapped[str] = mapped_column(ForeignKey('account_users.id', ondelete='CASCADE'), primary_key=True)
    subject: Mapped[str] = mapped_column(String(24), primary_key=True)
    score: Mapped[int] = mapped_column(Integer)
