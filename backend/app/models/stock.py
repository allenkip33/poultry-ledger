from datetime import date, datetime
from typing import Optional
from sqlalchemy import Enum, ForeignKey, String, Date, DateTime, CheckConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column
from app.extensions import db
from app.models.base import Base, TimestampMixin
from app.models.enums import StockEventType, DeathCause, ReportedTo

class StockEvent(Base, TimestampMixin):
    __tablename__ = "stock_events"
    __table_args__ = (
        CheckConstraint("count > 0", name="ck_stock_count_positive"),
        Index("ix_stock_batch_date", "batch_id", "occurred_on"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    
    # A unique ID from the phone. If they retry a sync, we don't count the death twice.
    client_uuid: Mapped[str] = mapped_column(String(36), unique=True, index=True)

    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"), index=True)
    
    # Was it a death, a theft, a sale?
    event_type: Mapped[StockEventType] = mapped_column(Enum(StockEventType, native_enum=False, length=20))
    
    # How many birds?
    count: Mapped[int]
    
    # --- THE FIX IS HERE ---
    cause: Mapped[Optional[DeathCause]] = mapped_column(Enum(DeathCause, native_enum=False, length=20))
    
    occurred_on: Mapped[date] = mapped_column(Date, index=True)
    note: Mapped[Optional[str]] = mapped_column(String(500))

    # Theft report details (nullable)
    reported_to: Mapped[Optional[ReportedTo]] = mapped_column(Enum(ReportedTo, native_enum=False, length=20))
    report_reference: Mapped[Optional[str]] = mapped_column(String(60))

    created_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
    
    # If a mistake was made, we mark it reversed, we never delete the row.
    reversed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    reversal_reason: Mapped[Optional[str]] = mapped_column(String(300))