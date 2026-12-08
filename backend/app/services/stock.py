"""Bird counts. One rule holds everywhere:

    alive = received - dead - stolen - sold - culled - transferred out

Every function works on many batches at once, so a batch list costs a fixed
number of queries however many batches there are.
"""
from collections import defaultdict
from datetime import date, timedelta
from typing import Dict, Iterable, List, Optional

from flask import current_app
from sqlalchemy import and_, func, select

from app.errors import ApiError
from app.extensions import db
from app.models.batch import Batch
from app.models.enums import REMOVAL_TYPES, DeathCause, ReportedTo, StockEventType
from app.models.stock import HeadCount, StockEvent
from app.services.audit import audit
from app.utils import get_or_404, utcnow, week_start

T = StockEventType


def _counted():
    """Events that count toward the totals: not reversed, not an unresolved conflict."""
    return and_(StockEvent.reversed_at.is_(None), StockEvent.is_conflict.is_(False))


def totals_by_type(batch_ids: Iterable[int], before: Optional[date] = None,
                   on_or_after: Optional[date] = None) -> Dict[int, Dict[StockEventType, int]]:
    ids = list(batch_ids)
    out: Dict[int, Dict[StockEventType, int]] = defaultdict(dict)
    if not ids:
        return out
    stmt = (select(StockEvent.batch_id, StockEvent.event_type, func.sum(StockEvent.count))
            .where(StockEvent.batch_id.in_(ids), _counted())
            .group_by(StockEvent.batch_id, StockEvent.event_type))
    if before is not None:
        stmt = stmt.where(StockEvent.occurred_on < before)
    if on_or_after is not None:
        stmt = stmt.where(StockEvent.occurred_on >= on_or_after)
    for batch_id, event_type, total in db.session.execute(stmt):
        out[batch_id][event_type] = int(total)
    return out


def removed_count(by_type: Dict[StockEventType, int]) -> int:
    return sum(by_type.get(t, 0) for t in REMOVAL_TYPES)


def _latest_head_counts(batch_ids: List[int]) -> Dict[int, dict]:
    """Latest physical count per batch, with the ledger's expected alive count
    on that day, in two queries."""
    if not batch_ids:
        return {}
    ranked = (select(HeadCount.id, HeadCount.batch_id, HeadCount.counted_on, HeadCount.count,
                     func.row_number().over(partition_by=HeadCount.batch_id,
                                            order_by=(HeadCount.counted_on.desc(),
                                                      HeadCount.id.desc())).label("rn"))
              .where(HeadCount.batch_id.in_(batch_ids), HeadCount.reversed_at.is_(None))
              .subquery())
    latest = {row.batch_id: {"id": row.id, "counted_on": row.counted_on, "count": row.count}
              for row in db.session.execute(select(ranked).where(ranked.c.rn == 1))}
    if not latest:
        return {}

    # The count is taken at the end of its day: every entry dated that day or
    # earlier is before it. Recording the missing theft afterwards clears the gap.
    hc = (select(ranked.c.batch_id, ranked.c.counted_on).where(ranked.c.rn == 1)).subquery()
    removed_stmt = (select(StockEvent.batch_id, func.sum(StockEvent.count))
                    .join(hc, and_(hc.c.batch_id == StockEvent.batch_id,
                                   StockEvent.occurred_on <= hc.c.counted_on))
                    .where(_counted(), StockEvent.event_type.in_(REMOVAL_TYPES))
                    .group_by(StockEvent.batch_id))
    removed = dict(db.session.execute(removed_stmt).all())
    for batch_id, info in latest.items():
        info["removed_by_then"] = int(removed.get(batch_id) or 0)
    return latest


def _gap_text(gap: int, counted_on: date) -> str:
    when = counted_on.strftime("%d %b")
    if gap > 0:
        birds = "bird" if gap == 1 else "birds"
        return (f"{gap} {birds} not accounted for at the {when} count: "
                f"no death, theft or sale recorded for them")
    return (f"{-gap} more birds counted on {when} than the ledger expects: "
            f"check for a double entry")


def summaries(batches: Iterable[Batch]) -> Dict[int, dict]:
    batches = list(batches)
    ids = [b.id for b in batches]
    totals = totals_by_type(ids)
    counts = _latest_head_counts(ids)
    out = {}
    for b in batches:
        by_type = totals.get(b.id, {})
        dead = by_type.get(T.DEATH, 0)
        removed = removed_count(by_type)
        alive = b.chicks_received - removed
        gap, gap_text, last_count = 0, None, counts.get(b.id)
        if last_count:
            expected = b.chicks_received - last_count["removed_by_then"]
            gap = expected - last_count["count"]
            if gap:
                gap_text = _gap_text(gap, last_count["counted_on"])
        if alive < 0:  # cannot happen through the API; guard imported data
            gap, gap_text = alive, f"The ledger removes {-alive} more birds than were received"
        out[b.id] = {
            "received": b.chicks_received,
            "alive": alive,
            "dead": dead,
            "stolen": by_type.get(T.THEFT, 0),
            "sold": by_type.get(T.SALE, 0),
            "culled": by_type.get(T.CULL, 0),
            "transferred_out": by_type.get(T.TRANSFER_OUT, 0),
            "sick_recovered": by_type.get(T.SICK_RECOVERED, 0),
            "removed": removed,
            "survival_pct": round(100 * (b.chicks_received - dead) / b.chicks_received, 1),
            "gap": gap,
            "gap_text": gap_text,
            "balanced": gap == 0,
            "last_head_count": last_count and {k: last_count[k] for k in ("id", "counted_on", "count")},
        }
    return out


def stock_summary(batch: Batch) -> dict:
    return summaries([batch])[batch.id]


def alive_count(batch: Batch) -> int:
    return batch.chicks_received - removed_count(totals_by_type([batch.id]).get(batch.id, {}))


def week_mortality(batches: Iterable[Batch], day: date) -> Dict[int, dict]:
    """Deaths in the ISO week containing day, as a % of birds alive at the
    start of that week."""
    batches = list(batches)
    ids = [b.id for b in batches]
    start = week_start(day)
    before = totals_by_type(ids, before=start)
    during = totals_by_type(ids, on_or_after=start, before=start + timedelta(days=7))
    out = {}
    for b in batches:
        alive_at_start = b.chicks_received - removed_count(before.get(b.id, {}))
        deaths = during.get(b.id, {}).get(T.DEATH, 0)
        pct = round(100 * deaths / alive_at_start, 1) if alive_at_start > 0 else 0.0
        out[b.id] = {"deaths": deaths, "pct": pct, "alive_at_start": alive_at_start}
    return out


def mortality_warning(batch: Batch, day: date) -> Optional[str]:
    info = week_mortality([batch], day)[batch.id]
    if info["pct"] > current_app.config["MORTALITY_ALERT_PCT"]:
        return f"Batch {batch.code} has lost {info['pct']}% this week. Review the causes."
    return None


def check_can_remove(batch: Batch, count: int) -> int:
    alive = alive_count(batch)
    if count > alive:
        raise ApiError(f"Only {alive} birds are alive in {batch.code}. Enter {alive} or fewer.",
                       code="exceeds_alive", extra={"alive": alive})
    return alive


def find_by_uuid(model, client_uuid: Optional[str]):
    if not client_uuid:
        return None
    return db.session.execute(select(model).where(model.client_uuid == client_uuid)).scalar_one_or_none()


def record_stock_event(batch: Batch, data: dict, user_id: Optional[int] = None,
                       offline: bool = False):
    """Validate and save one stock event. Returns (event, warnings, created).

    The caller must have loaded batch with lock=True so the alive check and
    the insert happen without another request slipping in between."""
    existing = find_by_uuid(StockEvent, data.get("client_uuid"))
    if existing:  # a retried sync: already saved, do not count twice
        return existing, [], False

    event_type = T(data["event_type"])
    if event_type == T.SALE and not data.get("_from_sale"):
        raise ApiError("Record sales on the Sale form so the money is tracked too.", code="use_sale_form")
    cause = DeathCause(data["cause"]) if data.get("cause") else None
    if event_type == T.DEATH and cause == DeathCause.SICK:
        raise ApiError('"Sick (recovered)" is not a death. Choose it as a health event; '
                       "it does not change the alive count.", code="sick_not_death")

    conflict = False
    if event_type in REMOVAL_TYPES:
        try:
            check_can_remove(batch, data["count"])
        except ApiError:
            if not offline:
                raise
            conflict = True  # spec 7: keep it, flag it, let the owner decide

    event = StockEvent(
        batch_id=batch.id,
        event_type=event_type,
        count=data["count"],
        occurred_on=data["occurred_on"],
        note=data.get("note"),
        cause=cause,
        reported_to=ReportedTo(data["reported_to"]) if data.get("reported_to") else None,
        report_reference=data.get("report_reference") or None,
        created_by_id=user_id,
        sale_id=data.get("_sale_id"),
        is_conflict=conflict,
    )
    if data.get("client_uuid"):
        event.client_uuid = data["client_uuid"]
    db.session.add(event)
    db.session.flush()
    audit("stock_event", event.id, "conflict" if conflict else "create", user_id,
          batch=batch.code, type=event_type.value, count=event.count)

    warnings: List[str] = []
    if conflict:
        warnings.append("Saved offline, but it takes more birds than are alive. "
                        "It is waiting for the owner in Needs attention.")
    if event_type == T.THEFT and not event.report_reference:
        warnings.append("Saved. Add the police or chief reference to clear this item.")
    if event_type == T.DEATH and not conflict:
        msg = mortality_warning(batch, event.occurred_on)
        if msg:
            warnings.append(msg)
    return event, warnings, True


def add_theft_reference(event: StockEvent, reported_to: str, reference: str, user_id: int) -> None:
    if event.event_type != T.THEFT:
        raise ApiError("Only thefts carry a report reference.")
    event.reported_to = ReportedTo(reported_to)
    event.report_reference = reference
    audit("stock_event", event.id, "report_reference", user_id, reported_to=reported_to,
          reference=reference)


def reverse_stock_event(event: StockEvent, reason: str, user_id: int) -> None:
    if event.reversed_at:
        raise ApiError("This entry is already reversed.", 409, "already_reversed")
    if event.sale_id:
        raise ApiError("This birds-sold entry belongs to a sale. Reverse the sale instead.")
    event.reversed_at = utcnow()
    event.reversal_reason = reason
    audit("stock_event", event.id, "reverse", user_id, reason=reason)


def resolve_conflict(event: StockEvent, keep: bool, reason: str, user_id: int, batch: Batch) -> None:
    if not event.is_conflict or event.reversed_at:
        raise ApiError("This entry has no open conflict.", 409, "no_conflict")
    if keep:
        check_can_remove(batch, event.count)
        event.is_conflict = False
        audit("stock_event", event.id, "conflict_kept", user_id, reason=reason)
    else:
        event.reversed_at = utcnow()
        event.reversal_reason = f"Conflict discarded: {reason}"
        audit("stock_event", event.id, "conflict_discarded", user_id, reason=reason)


def record_head_count(batch: Batch, data: dict, user_id: int) -> HeadCount:
    existing = find_by_uuid(HeadCount, data.get("client_uuid"))
    if existing:
        return existing
    hc = HeadCount(batch_id=batch.id, counted_on=data["counted_on"], count=data["count"],
                   note=data.get("note"), created_by_id=user_id)
    if data.get("client_uuid"):
        hc.client_uuid = data["client_uuid"]
    db.session.add(hc)
    db.session.flush()
    audit("head_count", hc.id, "create", user_id, batch=batch.code, count=hc.count)
    return hc


def get_event(event_id: int) -> StockEvent:
    return get_or_404(StockEvent, event_id, "Entry")
