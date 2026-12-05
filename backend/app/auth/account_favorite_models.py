"""Store the owner's selected publication for a canonical programme."""
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class AccountFavoriteProgram(Base):
    __tablename__ = 'account_favorite_programs'

    user_id: Mapped[str] = mapped_column(ForeignKey('account_users.id', ondelete='CASCADE'), primary_key=True)
    program_id: Mapped[str] = mapped_column(ForeignKey('programs.id', ondelete='CASCADE'), primary_key=True, index=True)
    public_id: Mapped[str] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
