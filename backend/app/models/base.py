import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db


class Base(db.Model):
    __abstract__ = True  # no table for Base itself


def _now() -> datetime:
    return datetime.now(timezone.utc)


class TimestampMixin:
    # Set in Python (microseconds) so entries saved in the same second still order.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


def new_uuid() -> str:
    return str(uuid.uuid4())


class LedgerEntryMixin(TimestampMixin):
    """Columns shared by every money or stock entry.

    * client_uuid: generated on the phone, so a retried offline sync is
      recognised and never counted twice.
    * Entries are never deleted. A mistake is reversed: reversed_at and
      reversal_reason are filled in and the row drops out of every total.
    """

    client_uuid: Mapped[str] = mapped_column(
        String(36), unique=True, index=True, default=new_uuid
    )
    created_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
    reversed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    reversal_reason: Mapped[Optional[str]] = mapped_column(String(300))

    @property
    def is_reversed(self) -> bool:
        return self.reversed_at is not None
