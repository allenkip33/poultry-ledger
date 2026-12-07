from datetime import datetime
from sqlalchemy import DateTime, func
from sqlalchemy.orm import Mapped, mapped_column
from app.extensions import db  # <--- Import our db object

# Make Base inherit from db.Model, not DeclarativeBase
class Base(db.Model):
    __abstract__ = True  # This tells SQLAlchemy "don't create a table for Base itself"

class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )