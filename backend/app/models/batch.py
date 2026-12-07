from datetime import date
from decimal import Decimal
from sqlalchemy import String, Enum, Date, Numeric, CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.extensions import db
from app.models.base import Base, TimestampMixin
from app.models.enums import BatchStatus

class Batch(Base, TimestampMixin):
    __tablename__ = "batches"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, index=True) # "2026-B07"
    placed_on: Mapped[date] = mapped_column(Date)
    
    # CheckConstraints tell Postgres to refuse bad data at the database level
    chicks_received: Mapped[int] = mapped_column(CheckConstraint("chicks_received > 0"))
    
    # Numeric(12, 2) means "12 digits total, 2 after the decimal point" (e.g., 999,999,999.99)
    # NEVER use Float for money.
    cost_per_bird: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("400.00"))
    target_price_per_bird: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    
    status: Mapped[BatchStatus] = mapped_column(
        Enum(BatchStatus, native_enum=False, length=20), default=BatchStatus.OPEN
    )