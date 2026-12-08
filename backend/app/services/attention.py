"""Needs attention (spec 4.8).

Items are derived from the ledger every time, so they clear automatically
the moment the underlying problem is fixed. Closing one by hand needs a
reason and is stored as an AttentionDismissal.
"""
from collections import defaultdict
from datetime import timedelta
from typing import List

from flask import current_app
from sqlalchemy import func, select

from app.errors import ApiError
from app.extensions import db
from app.models.batch import Batch
from app.models.enums import BatchStatus, StockEventType
from app.models.money import Expense, Payment
from app.models.ops import AttentionDismissal
from app.models.stock import StockEvent
from app.services import money, stock
from app.services.audit import audit
from app.utils import kes, today, week_label, week_start

# Attendants see bird problems, never money (spec section 2).
ATTENDANT_KINDS = {"gap", "theft_report", "mortality", "conflict", "no_batch"}
NOT_DISMISSIBLE = {"conflict", "gap"}  # these need a real fix


def _item(key, kind, chip, title, detail, when, fix, batch=None, **extra):
    return {"key": key, "kind": kind, "chip": chip, "title": title, "detail": detail,
            "date": when, "batch": batch, "fix": fix, **extra}


def collect(user) -> List[dict]:
    items: List[dict] = []
    open_batches = list(db.session.execute(
        select(Batch).where(Batch.status == BatchStatus.OPEN)).scalars())
    codes = {b.id: b.code for b in db.session.execute(select(Batch)).scalars()}
    now = today()

    # Gap between the ledger and the latest head count
    for b_id, s in stock.summaries(open_batches).items():
        if s["gap"]:
            hc = s["last_head_count"] or {}
            items.append(_item(f"gap:{b_id}:{hc.get('id')}", "gap", "Gap",
                               f"Batch {codes[b_id]}, {abs(s['gap'])} birds unaccounted",
                               s["gap_text"], hc.get("counted_on") or now,
                               {"label": "Record theft", "action": "record_stock",
                                "batch": codes[b_id], "type": "theft"},
                               batch=codes[b_id], count=s["gap"]))

    # Thefts with no police or chief reference
    for ev in db.session.execute(
            select(StockEvent).where(StockEvent.event_type == StockEventType.THEFT,
                                     StockEvent.reversed_at.is_(None),
                                     func.coalesce(StockEvent.report_reference, "") == "")).scalars():
        items.append(_item(f"theft:{ev.id}", "theft_report", "Theft report",
                           f"Confirm {ev.count} stolen birds have a report",
                           f"Batch {codes[ev.batch_id]}, theft on {ev.occurred_on:%d %b}",
                           ev.occurred_on,
                           {"label": "Add reference", "action": "theft_reference", "event_id": ev.id},
                           batch=codes[ev.batch_id], count=ev.count))

    # Offline entries that took more birds than were alive
    for ev in db.session.execute(select(StockEvent).where(
            StockEvent.is_conflict.is_(True), StockEvent.reversed_at.is_(None))).scalars():
        items.append(_item(f"conflict:{ev.id}", "conflict", "Conflict",
                           f"Batch {codes[ev.batch_id]}, {ev.event_type.value.replace('_', ' ')} "
                           f"of {ev.count} recorded offline",
                           "It takes more birds than the ledger shows alive. Keep it or discard it.",
                           ev.occurred_on,
                           {"label": "Resolve", "action": "resolve_conflict", "event_id": ev.id},
                           batch=codes[ev.batch_id], count=ev.count))

    # Weekly mortality over the alert threshold, this week and last
    threshold = current_app.config["MORTALITY_ALERT_PCT"]
    for day in (now, now - timedelta(days=7)):
        start = week_start(day)
        for b_id, m in stock.week_mortality(open_batches, day).items():
            if m["pct"] <= threshold:
                continue
            peak = db.session.execute(
                select(StockEvent.occurred_on, func.sum(StockEvent.count).label("n"))
                .where(StockEvent.batch_id == b_id, StockEvent.event_type == StockEventType.DEATH,
                       StockEvent.reversed_at.is_(None), StockEvent.is_conflict.is_(False),
                       StockEvent.occurred_on >= start,
                       StockEvent.occurred_on < start + timedelta(days=7))
                .group_by(StockEvent.occurred_on).order_by(func.sum(StockEvent.count).desc())
                .limit(1)).first()
            items.append(_item(f"mortality:{b_id}:{week_label(start)}", "mortality",
                               f"Mortality over {threshold:g}%",
                               f"Batch {codes[b_id]}, {peak.n} deaths on {peak.occurred_on:%d %b}",
                               f"Batch {codes[b_id]} lost {m['pct']}% in the week of {start:%d %b}. "
                               f"Review the causes.", peak.occurred_on,
                               {"label": "View causes", "action": "view_entries",
                                "batch": codes[b_id], "kind": "dead"},
                               batch=codes[b_id], pct=m["pct"]))

    # Feed or expense saved with no batch (imported from the old sheet)
    for ex in db.session.execute(select(Expense).where(
            Expense.batch_id.is_(None), Expense.is_overhead.is_(False),
            Expense.reversed_at.is_(None))).scalars():
        title = f"{ex.category.value.title()} entry"
        if user.sees_money:
            title += f", {kes(ex.amount)}"
        items.append(_item(f"nobatch:{ex.id}", "no_batch", "No batch", title,
                           "Every cost belongs to a batch or to General overhead.", ex.spent_on,
                           {"label": "Assign batch", "action": "assign_batch", "expense_id": ex.id}))

    if user.sees_money:
        # Sales still unpaid after the grace period
        cutoff = now - timedelta(days=current_app.config["UNPAID_ALERT_DAYS"])
        stmt, balance = money.open_sales_query()
        for sale, bal, _ in db.session.execute(stmt.where(balance > 0, money.Sale.sold_on <= cutoff)):
            hours = current_app.config["UNPAID_ALERT_DAYS"] * 24
            items.append(_item(f"unpaid:{sale.id}", "unpaid", f"Unpaid {hours}h+",
                               f"Sale to {sale.buyer.name}, batch {codes[sale.batch_id]}, {kes(bal)}",
                               f"{sale.birds} birds sold on {sale.sold_on:%d %b}", sale.sold_on,
                               {"label": "Record payment", "action": "record_payment",
                                "sale_id": sale.id, "amount": str(bal), "buyer": sale.buyer.name},
                               batch=codes[sale.batch_id], amount=bal))

        # The same M-Pesa code on more than one payment
        dupes = defaultdict(list)
        for p in db.session.execute(
                select(Payment).where(Payment.reversed_at.is_(None), Payment.mpesa_code.in_(
                    select(Payment.mpesa_code).where(Payment.reversed_at.is_(None),
                                                     Payment.mpesa_code.isnot(None))
                    .group_by(Payment.mpesa_code).having(func.count() > 1)))).scalars():
            dupes[p.mpesa_code].append(p)
        for code, payments in dupes.items():
            n = len(payments)
            times = "twice" if n == 2 else f"{n} times"
            ids = "-".join(str(p.id) for p in payments)
            items.append(_item(f"dup:{code}:{ids}", "duplicate", "Possible duplicate",
                               f"M-Pesa code {code} appears {times}",
                               ", ".join(f"{kes(p.amount)} on {p.paid_on:%d/%m}" for p in payments),
                               max(p.paid_on for p in payments),
                               {"label": "Review", "action": "review_payments", "code": code}))

    if not user.sees_money:
        items = [i for i in items if i["kind"] in ATTENDANT_KINDS]

    dismissed = set(db.session.execute(select(AttentionDismissal.key).where(
        AttentionDismissal.key.in_([i["key"] for i in items]))).scalars()) if items else set()
    items = [i for i in items if i["key"] not in dismissed]
    for i in items:
        i["dismissible"] = i["kind"] not in NOT_DISMISSIBLE
    items.sort(key=lambda i: i["date"], reverse=True)
    return items


def dismiss(user, key: str, reason: str) -> None:
    kind = key.split(":", 1)[0]
    if kind in NOT_DISMISSIBLE:
        raise ApiError("This item clears only when it is fixed: resolve the conflict or record "
                       "the missing birds.", 409, "not_dismissible")
    if not reason or len(reason.strip()) < 3:
        raise ApiError("Give a reason for closing this item.", code="reason_required")
    if db.session.execute(select(AttentionDismissal.id).where(AttentionDismissal.key == key)).first():
        return
    d = AttentionDismissal(key=key, reason=reason.strip(), user_id=user.id)
    db.session.add(d)
    db.session.flush()
    audit("attention", d.id, "dismiss", user.id, key=key, reason=reason)
