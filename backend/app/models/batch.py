from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import CheckConstraint, Date, DateTime, Enum, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin
from app.models.enums import BatchStatus


class Batch(Base, TimestampMixin):
    __tablename__ = "batches"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, index=True)  # "2026-B07"
    placed_on: Mapped[date] = mapped_column(Date)
    chicks_received: Mapped[int] = mapped_column(CheckConstraint("chicks_received > 0"))
    # Money is always Numeric, never Float.
    cost_per_bird: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("400.00"))
    target_price_per_bird: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    status: Mapped[BatchStatus] = mapped_column(
        Enum(BatchStatus, native_enum=False, length=20), default=BatchStatus.OPEN
    )
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    @property
    def is_open(self) -> bool:
        return self.status == BatchStatus.OPEN
