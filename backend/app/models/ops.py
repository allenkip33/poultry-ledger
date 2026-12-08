from datetime import date, datetime
from typing import Optional

from sqlalchemy import JSON, Date, DateTime, Enum, ForeignKey, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin
from app.models.enums import TaskKind


class Task(Base, TimestampMixin):
    """Scheduled work for the Home screen's Today list (vaccines, feed due)."""

    __tablename__ = "tasks"
    __table_args__ = (Index("ix_tasks_due", "due_on", "done_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"), index=True)
    kind: Mapped[TaskKind] = mapped_column(Enum(TaskKind, native_enum=False, length=20))
    title: Mapped[str] = mapped_column(String(120))
    due_on: Mapped[date] = mapped_column(Date)
    done_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    done_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))


class AuditLog(Base):
    """Append-only history: who created, changed or reversed what, and why."""

    __tablename__ = "audit_log"
    __table_args__ = (Index("ix_audit_entity", "entity", "entity_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
    entity: Mapped[str] = mapped_column(String(30))
    entity_id: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(30))
    details: Mapped[Optional[dict]] = mapped_column(JSON)


class AttentionDismissal(Base, TimestampMixin):
    """A Needs-attention item closed by hand. Never without a reason."""

    __tablename__ = "attention_dismissals"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    reason: Mapped[str] = mapped_column(String(300))
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
