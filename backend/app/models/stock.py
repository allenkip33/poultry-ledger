from datetime import date
from typing import Optional

from sqlalchemy import Boolean, CheckConstraint, Date, Enum, ForeignKey, Index, String, false
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, LedgerEntryMixin
from app.models.enums import DeathCause, ReportedTo, StockEventType


class StockEvent(Base, LedgerEntryMixin):
    __tablename__ = "stock_events"
    __table_args__ = (
        CheckConstraint("count > 0", name="ck_stock_count_positive"),
        Index("ix_stock_batch_date", "batch_id", "occurred_on"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"), index=True)
    event_type: Mapped[StockEventType] = mapped_column(
        Enum(StockEventType, native_enum=False, length=20)
    )
    count: Mapped[int]
    cause: Mapped[Optional[DeathCause]] = mapped_column(Enum(DeathCause, native_enum=False, length=20))
    occurred_on: Mapped[date] = mapped_column(Date, index=True)
    note: Mapped[Optional[str]] = mapped_column(String(500))

    # Theft report (spec 4.3a)
    reported_to: Mapped[Optional[ReportedTo]] = mapped_column(Enum(ReportedTo, native_enum=False, length=20))
    report_reference: Mapped[Optional[str]] = mapped_column(String(60))

    # A sale's bird movement lives here; the money lives on the Sale row.
    sale_id: Mapped[Optional[int]] = mapped_column(ForeignKey("sales.id"), unique=True)

    # Recorded offline and, when synced, it took more birds than were alive.
    # Kept (never dropped) but left out of the counts until the owner decides.
    is_conflict: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())


class HeadCount(Base, LedgerEntryMixin):
    """A physical count of the birds in the house. Compared against the ledger
    to find the gap: birds that left without any entry."""

    __tablename__ = "head_counts"
    __table_args__ = (CheckConstraint("count >= 0", name="ck_headcount_nonnegative"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"), index=True)
    counted_on: Mapped[date] = mapped_column(Date)
    count: Mapped[int]
    note: Mapped[Optional[str]] = mapped_column(String(500))
