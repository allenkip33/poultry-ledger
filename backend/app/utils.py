from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional

from sqlalchemy import select

from app.errors import ApiError
from app.extensions import db
from app.models.batch import Batch
from app.models.enums import BatchStatus, Role

CENT = Decimal("0.01")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def today() -> date:
    return date.today()


def week_start(day: date) -> date:
    """Monday of the ISO week containing day."""
    return day - timedelta(days=day.weekday())


def week_label(day: date) -> str:
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


def money(value) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def kes(value) -> str:
    """KES 62,750 or KES 62,750.50, as shown to people."""
    value = money(value)
    text = f"{value:,.2f}"
    if text.endswith(".00"):
        text = text[:-3]
    return f"KES {text}"


def ddmm(day: date) -> str:
    return day.strftime("%d/%m")


def get_batch(code: str, user=None, lock: bool = False, must_be_open: bool = False) -> Batch:
    """Load a batch by code. Attendants cannot see closed batches (spec 2).
    lock=True takes a row lock so two phones cannot oversell the same birds."""
    stmt = select(Batch).where(Batch.code == code)
    if lock:
        stmt = stmt.with_for_update()
    batch: Optional[Batch] = db.session.execute(stmt).scalar_one_or_none()
    if batch is None or (user is not None and user.role == Role.ATTENDANT
                         and batch.status == BatchStatus.CLOSED):
        raise ApiError(f"Batch {code} not found.", 404, "not_found")
    if must_be_open and not batch.is_open:
        raise ApiError(f"Batch {code} is closed. Ask the owner to reopen it.", 409, "batch_closed")
    return batch


def get_or_404(model, ident, label: str):
    obj = db.session.get(model, ident)
    if obj is None:
        raise ApiError(f"{label} {ident} not found.", 404, "not_found")
    return obj


def lock_batch(batch_id: int) -> Batch:
    return db.session.execute(
        select(Batch).where(Batch.id == batch_id).with_for_update()).scalar_one()
