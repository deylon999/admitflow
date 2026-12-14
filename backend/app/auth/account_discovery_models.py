"""One owner-bound set of public discovery filters per consenting profile."""
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class AccountDiscoveryPreference(Base):
    __tablename__ = 'account_discovery_preferences'

    user_id: Mapped[str] = mapped_column(ForeignKey('account_profiles.user_id', ondelete='CASCADE'), primary_key=True)
    filters: Mapped[dict] = mapped_column(JSON(none_as_null=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
