"""Dashboard, drill-down lists and reports (spec 4.7, 4.9)."""
import csv
import io
from collections import defaultdict
from datetime import date, timedelta
from typing import Dict, List, Optional

from flask import current_app
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models.batch import Batch
from app.models.enums import ExpenseCategory, PaymentDirection, PaymentMethod, StockEventType
from app.models.money import Buyer, Expense, Payment, PaymentAllocation, Sale
from app.models.stock import StockEvent
from app.models.user import User
from app.services import attention, money, stock
from app.utils import money as to_money, today, utcnow, week_label, week_start

T = StockEventType
ZERO = to_money(0)


# ---------------------------------------------------------------- serializers

def stock_event_row(ev: StockEvent, code: str, user_name: Optional[str]) -> dict:
    return {"kind": "stock", "id": ev.id, "batch": code, "type": ev.event_type.value,
            "count": ev.count, "cause": ev.cause.value if ev.cause else None,
            "date": ev.occurred_on, "note": ev.note,
            "reported_to": ev.reported_to.value if ev.reported_to else None,
            "report_reference": ev.report_reference, "sale_id": ev.sale_id,
            "conflict": ev.is_conflict, "reversed": ev.reversed_at is not None,
            "reversal_reason": ev.reversal_reason, "recorded_by": user_name,
            "created_at": ev.created_at}


def sale_row(sale: Sale, code: str, received: Optional[money.Decimal] = None) -> dict:
    received = ZERO if received is None else received
    return {"kind": "sale", "id": sale.id, "batch": code, "buyer": sale.buyer.name,
            "buyer_id": sale.buyer_id, "date": sale.sold_on, "birds": sale.birds,
            "price_per_bird": sale.price_per_bird, "total": sale.total, "received": received,
            "balance": sale.total - received,
            "status": money.sale_status(sale.total, received),
            "reversed": sale.reversed_at is not None, "reversal_reason": sale.reversal_reason,
            "created_at": sale.created_at}


def expense_row(ex: Expense, code: Optional[str]) -> dict:
    return {"kind": "expense", "id": ex.id, "batch": code,
            "overhead": ex.is_overhead, "category": ex.category.value,
            "feed_type": ex.feed_type.value if ex.feed_type else None,
            "bags": ex.bags, "cost_per_bag": ex.cost_per_bag, "amount": ex.amount,
            "supplier": ex.supplier, "payment_method": ex.payment_method.value,
            "mpesa_code": ex.mpesa_code, "date": ex.spent_on, "note": ex.note,
            "paid": ex.is_paid, "reversed": ex.reversed_at is not None,
            "reversal_reason": ex.reversal_reason, "created_at": ex.created_at}


def payment_row(p: Payment) -> dict:
    return {"kind": "payment", "id": p.id, "direction": p.direction.value,
            "method": p.method.value, "mpesa_code": p.mpesa_code, "amount": p.amount,
            "date": p.paid_on, "payer": p.payer, "buyer_id": p.buyer_id, "note": p.note,
            "allocated": p.allocated, "unallocated": p.amount - p.allocated,
            "status": p.match_status, "duplicate_confirmed": p.duplicate_confirmed,
            "allocations": [{"sale_id": a.sale_id, "amount": a.amount} for a in p.allocations],
            "reversed": p.reversed_at is not None, "reversal_reason": p.reversal_reason,
            "created_at": p.created_at}


# ---------------------------------------------------------------- drill-down

STOCK_KIND_TYPES = {"dead": [T.DEATH], "stolen": [T.THEFT], "sold": [T.SALE],
                    "culled": [T.CULL], "transferred": [T.TRANSFER_OUT],
                    "health": [T.SICK_RECOVERED], "stock": list(T)}


def batch_codes() -> Dict[int, str]:
    return dict(db.session.execute(select(Batch.id, Batch.code)).all())


def stock_entries(batch_ids: Optional[List[int]], kind: str = "stock",
                  include_reversed: bool = True, limit: int = 500) -> List[dict]:
    stmt = (select(StockEvent, User.full_name).outerjoin(User, User.id == StockEvent.created_by_id)
            .where(StockEvent.event_type.in_(STOCK_KIND_TYPES[kind]))
            .order_by(StockEvent.occurred_on.desc(), StockEvent.id.desc()).limit(limit))
    if batch_ids is not None:
        stmt = stmt.where(StockEvent.batch_id.in_(batch_ids))
    if not include_reversed:
        stmt = stmt.where(StockEvent.reversed_at.is_(None))
    codes = batch_codes()
    return [stock_event_row(ev, codes[ev.batch_id], name) for ev, name in db.session.execute(stmt)]


def sale_entries(batch_ids: Optional[List[int]] = None, status: Optional[str] = None,
                 buyer_id: Optional[int] = None, limit: int = 500) -> List[dict]:
    stmt = select(Sale).order_by(Sale.sold_on.desc(), Sale.id.desc()).limit(limit)
    if batch_ids is not None:
        stmt = stmt.where(Sale.batch_id.in_(batch_ids))
    if buyer_id:
        stmt = stmt.where(Sale.buyer_id == buyer_id)
    sales = list(db.session.execute(stmt).scalars())
    received = money.sale_received(s.id for s in sales)
    codes = batch_codes()
    rows = [sale_row(s, codes[s.batch_id], received.get(s.id)) for s in sales]
    if status == "open":
        rows = [r for r in rows if not r["reversed"] and r["balance"] > 0]
    elif status == "received":
        rows = [r for r in rows if not r["reversed"] and r["received"] > 0]
    return rows


def expense_entries(batch_ids: Optional[List[int]] = None, category: Optional[str] = None,
                    paid: Optional[bool] = None, limit: int = 500) -> List[dict]:
    stmt = select(Expense).order_by(Expense.spent_on.desc(), Expense.id.desc()).limit(limit)
    if batch_ids is not None:
        stmt = stmt.where(Expense.batch_id.in_(batch_ids))
    if category:
        stmt = stmt.where(Expense.category == ExpenseCategory(category))
    if paid is True:
        stmt = stmt.where(Expense.payment_method != PaymentMethod.CREDIT)
    elif paid is False:
        stmt = stmt.where(Expense.payment_method == PaymentMethod.CREDIT)
    codes = batch_codes()
    return [expense_row(e, codes.get(e.batch_id)) for e in db.session.execute(stmt).scalars()]


def payment_entries(status: Optional[str] = None, code: Optional[str] = None,
                    limit: int = 500) -> List[dict]:
    stmt = (select(Payment).options(selectinload(Payment.allocations))
            .order_by(Payment.paid_on.desc(), Payment.id.desc()).limit(limit))
    if code:
        stmt = stmt.where(func.upper(Payment.mpesa_code) == code.upper())
    rows = [payment_row(p) for p in db.session.execute(stmt).scalars()]
    if status:
        rows = [r for r in rows if r["status"] == status and not r["reversed"]]
    return rows


# ---------------------------------------------------------------- dashboard

def recent_entries(user, batch_id: Optional[int], limit: int = 8) -> List[dict]:
    codes = batch_codes()
    rows: List[dict] = []
    ev_stmt = (select(StockEvent, User.full_name).outerjoin(User, User.id == StockEvent.created_by_id)
               .where(StockEvent.sale_id.is_(None))
               .order_by(StockEvent.created_at.desc(), StockEvent.id.desc()).limit(limit))
    if batch_id:
        ev_stmt = ev_stmt.where(StockEvent.batch_id == batch_id)
    rows += [stock_event_row(ev, codes[ev.batch_id], n) for ev, n in db.session.execute(ev_stmt)]
    if user.sees_money:
        s_stmt = select(Sale).order_by(Sale.created_at.desc(), Sale.id.desc()).limit(limit)
        if batch_id:
            s_stmt = s_stmt.where(Sale.batch_id == batch_id)
        sales = list(db.session.execute(s_stmt).scalars())
        got = money.sale_received(s.id for s in sales)
        rows += [sale_row(s, codes[s.batch_id], got.get(s.id)) for s in sales]
        rows += payment_entries(limit=limit)
        e_stmt = select(Expense).order_by(Expense.created_at.desc(), Expense.id.desc()).limit(limit)
        if batch_id:
            e_stmt = e_stmt.where(Expense.batch_id == batch_id)
        rows += [expense_row(e, codes.get(e.batch_id)) for e in db.session.execute(e_stmt).scalars()]
    rows.sort(key=lambda r: (r["created_at"] or utcnow(), r["id"]), reverse=True)
    return rows[:limit]


def daily_deaths(batch_id: int, start: date, end: date) -> Dict[date, int]:
    return {d: int(n) for d, n in db.session.execute(
        select(StockEvent.occurred_on, func.sum(StockEvent.count))
        .where(StockEvent.batch_id == batch_id, StockEvent.event_type == T.DEATH,
               StockEvent.reversed_at.is_(None), StockEvent.is_conflict.is_(False),
               StockEvent.occurred_on >= start, StockEvent.occurred_on <= end)
        .group_by(StockEvent.occurred_on))}


def mortality_grid(batch: Batch, weeks: int = 8) -> dict:
    """Deaths per day for the last N ISO weeks, with weeks over the alert line
    and days with a theft marked (the mockup's heat grid)."""
    end = week_start(today()) + timedelta(days=6)
    start = end - timedelta(days=7 * weeks - 1)
    deaths = daily_deaths(batch.id, start, end)
    thefts = set(db.session.execute(
        select(StockEvent.occurred_on).where(
            StockEvent.batch_id == batch.id, StockEvent.event_type == T.THEFT,
            StockEvent.reversed_at.is_(None), StockEvent.occurred_on >= start,
            StockEvent.occurred_on <= end)).scalars())
    before = stock.totals_by_type([batch.id], before=start).get(batch.id, {})
    removed_by_day = defaultdict(int)
    for d, n in db.session.execute(
            select(StockEvent.occurred_on, func.sum(StockEvent.count))
            .where(StockEvent.batch_id == batch.id, StockEvent.event_type.in_(stock.REMOVAL_TYPES),
                   StockEvent.reversed_at.is_(None), StockEvent.is_conflict.is_(False),
                   StockEvent.occurred_on >= start, StockEvent.occurred_on <= end)
            .group_by(StockEvent.occurred_on)):
        removed_by_day[d] = int(n)
    alive = batch.chicks_received - stock.removed_count(before)
    threshold = current_app.config["MORTALITY_ALERT_PCT"]
    out_weeks = []
    for w in range(weeks):
        ws = start + timedelta(days=7 * w)
        days = [ws + timedelta(days=i) for i in range(7)]
        wk_deaths = sum(deaths.get(d, 0) for d in days)
        pct = round(100 * wk_deaths / alive, 1) if alive > 0 else 0.0
        out_weeks.append({
            "week": week_label(ws), "start": ws, "deaths": wk_deaths, "pct": pct,
            "over": pct > threshold,
            "days": [{"date": d, "deaths": deaths.get(d, 0), "theft": d in thefts,
                      "future": d > today(), "before_placement": d < batch.placed_on}
                     for d in days],
        })
        alive -= sum(removed_by_day.get(d, 0) for d in days)
    return {"threshold": threshold, "weeks": out_weeks}


def sales_by_week(batch_id: Optional[int], weeks: int = 8) -> List[dict]:
    end = week_start(today())
    start = end - timedelta(days=7 * (weeks - 1))
    stmt = (select(Sale.sold_on, Sale.total, Sale.birds)
            .where(Sale.reversed_at.is_(None), Sale.sold_on >= start))
    if batch_id:
        stmt = stmt.where(Sale.batch_id == batch_id)
    totals: Dict[date, money.Decimal] = defaultdict(lambda: ZERO)
    birds: Dict[date, int] = defaultdict(int)
    for d, total, n in db.session.execute(stmt):
        totals[week_start(d)] += total
        birds[week_start(d)] += n
    starts = [start + timedelta(days=7 * i) for i in range(weeks)]
    return [{"week": week_label(ws), "start": ws, "total": totals[ws], "birds": birds[ws]}
            for ws in starts]


def dashboard(user, batch: Optional[Batch]) -> dict:
    items = attention.collect(user)
    out = {"attention": {"count": len(items), "items": items[:5]}, "batch": None}
    if batch is None:
        return out
    s = stock.stock_summary(batch)
    out["batch"] = {"code": batch.code, "status": batch.status.value, "placed_on": batch.placed_on,
                    "age_days": (today() - batch.placed_on).days, "stock": s,
                    "mortality_week": stock.week_mortality([batch], today())[batch.id]}
    out["mortality_grid"] = mortality_grid(batch)
    out["recent"] = recent_entries(user, batch.id)
    if user.sees_money:
        out["money"] = money.batch_money([batch], {batch.id: s["alive"]})[batch.id]
        out["sales_by_week"] = sales_by_week(batch.id)
    return out


# ---------------------------------------------------------------- reports

def _batch_filter(batch: Optional[Batch]):
    return [batch.id] if batch else None


def weekly_summary(batch: Optional[Batch]) -> List[dict]:
    ids = _batch_filter(batch)
    rows: Dict[date, dict] = defaultdict(lambda: {
        "feed_bags": to_money(0), "feed_cost": ZERO, "costs": ZERO, "deaths": 0,
        "birds_sold": 0, "sales": ZERO, "received": ZERO})

    def scoped(stmt, col):
        return stmt.where(col.in_(ids)) if ids else stmt

    for d, cat, bags, amount in db.session.execute(scoped(
            select(Expense.spent_on, Expense.category, Expense.bags, Expense.amount)
            .where(Expense.reversed_at.is_(None)), Expense.batch_id)):
        r = rows[week_start(d)]
        r["costs"] += amount
        if cat == ExpenseCategory.FEED:
            r["feed_cost"] += amount
            r["feed_bags"] += bags or 0
    for d, t, n in db.session.execute(scoped(
            select(StockEvent.occurred_on, StockEvent.event_type, StockEvent.count)
            .where(StockEvent.reversed_at.is_(None), StockEvent.is_conflict.is_(False),
                   StockEvent.event_type.in_([T.DEATH, T.SALE])), StockEvent.batch_id)):
        rows[week_start(d)]["deaths" if t == T.DEATH else "birds_sold"] += n
    for d, total in db.session.execute(scoped(
            select(Sale.sold_on, Sale.total).where(Sale.reversed_at.is_(None)), Sale.batch_id)):
        rows[week_start(d)]["sales"] += total
    for d, amount in db.session.execute(scoped(
            select(Sale.sold_on, PaymentAllocation.amount)
            .join(PaymentAllocation, PaymentAllocation.sale_id == Sale.id)
            .where(Sale.reversed_at.is_(None)), Sale.batch_id)):
        rows[week_start(d)]["received"] += amount

    # Alive at the start of each week, for the mortality rate
    batches = [batch] if batch else list(db.session.execute(select(Batch)).scalars())
    received_total = sum(b.chicks_received for b in batches)
    placed = sorted((week_start(b.placed_on), b.chicks_received) for b in batches)
    removal_by_week: Dict[date, int] = defaultdict(int)
    for d, n in db.session.execute(scoped(
            select(StockEvent.occurred_on, StockEvent.count)
            .where(StockEvent.reversed_at.is_(None), StockEvent.is_conflict.is_(False),
                   StockEvent.event_type.in_(stock.REMOVAL_TYPES)), StockEvent.batch_id)):
        removal_by_week[week_start(d)] += n

    out, removed_before = [], 0
    for ws in sorted(rows):
        r = rows[ws]
        received_by_then = sum(n for w, n in placed if w <= ws) if not batch else received_total
        alive_start = received_by_then - removed_before
        removed_before += removal_by_week.get(ws, 0)
        sold = r["birds_sold"]
        out.append({
            "week": week_label(ws), "week_start": ws, "feed_bags": r["feed_bags"],
            "feed_cost": r["feed_cost"], "deaths": r["deaths"],
            "mortality_pct": round(100 * r["deaths"] / alive_start, 2) if alive_start > 0 else 0,
            "birds_sold": sold, "sales": r["sales"], "received": r["received"], "costs": r["costs"],
            "cost_per_bird_sold": to_money(r["costs"] / sold) if sold else None,
            "margin": r["received"] - r["costs"],
        })
    return out


def batch_pnl(batch: Optional[Batch]) -> dict:
    batches = [batch] if batch else list(db.session.execute(select(Batch)).scalars())
    ids = [b.id for b in batches]
    sums = stock.summaries(batches)
    alive = {i: s["alive"] for i, s in sums.items()}
    per_batch = money.batch_money(batches, alive)
    by_cat = defaultdict(lambda: {"paid": ZERO, "owed": ZERO})
    for cat, method, amount in db.session.execute(
            select(Expense.category, Expense.payment_method, func.sum(Expense.amount))
            .where(Expense.batch_id.in_(ids), Expense.reversed_at.is_(None))
            .group_by(Expense.category, Expense.payment_method)):
        by_cat[cat.value]["owed" if method == PaymentMethod.CREDIT else "paid"] += to_money(amount)
    overhead = to_money(db.session.execute(
        select(func.coalesce(func.sum(Expense.amount), 0))
        .where(Expense.is_overhead.is_(True), Expense.reversed_at.is_(None))).scalar())

    def total(key):
        return sum((m[key] for m in per_batch.values()), ZERO)

    received = sum(s["received"] for s in sums.values())
    sold = sum(s["sold"] for s in sums.values())
    costs_paid, costs_owed = total("costs_paid"), total("costs_owed")
    all_costs = costs_paid + costs_owed
    return {
        "batch": batch.code if batch else "All batches",
        "categories": [{"category": c, "paid": v["paid"], "owed": v["owed"],
                        "total": v["paid"] + v["owed"]}
                       for c, v in sorted(by_cat.items(), key=lambda kv: -(kv[1]["paid"] + kv[1]["owed"]))],
        "costs_paid": costs_paid, "costs_owed": costs_owed, "costs_total": all_costs,
        "cost_per_bird_received": to_money(all_costs / received) if received else None,
        "cost_per_bird_sold": to_money(all_costs / sold) if sold else None,
        "sales_total": total("sales_total"), "sales_received": total("sales_received"),
        "receivable": total("receivable"), "realized_profit": total("realized_profit"),
        "live_birds": sum(alive.values()), "live_birds_at_cost": total("live_birds_at_cost"),
        "projected_profit": total("projected_profit"),
        "general_overhead": overhead if not batch else None,
        "birds_received": received, "birds_sold": sold,
    }


def loss_report(batch: Optional[Batch]) -> dict:
    ids = _batch_filter(batch)
    rows = [r for r in stock_entries(ids, "stock", include_reversed=False)
            if r["type"] in ("death", "theft", "cull") and not r["conflict"]]
    by_cause: Dict[str, int] = defaultdict(int)
    by_week: Dict[str, int] = defaultdict(int)
    by_user: Dict[str, int] = defaultdict(int)
    for r in rows:
        label = "theft" if r["type"] == "theft" else (
            "cull" if r["type"] == "cull" else (r["cause"] or "unknown"))
        by_cause[label] += r["count"]
        by_week[week_label(r["date"])] += r["count"]
        by_user[r["recorded_by"] or "Unknown"] += r["count"]
    return {"rows": rows, "by_cause": dict(by_cause), "by_week": dict(sorted(by_week.items())),
            "by_recorded_by": dict(by_user)}


def cash_flow() -> List[dict]:
    weeks: Dict[date, dict] = defaultdict(lambda: {"money_in": ZERO, "money_out": ZERO,
                                                   "unmatched": 0, "partial": 0, "matched": 0})
    for p in db.session.execute(select(Payment).options(selectinload(Payment.allocations))
                                .where(Payment.reversed_at.is_(None))).scalars():
        w = weeks[week_start(p.paid_on)]
        if p.direction == PaymentDirection.IN:
            w["money_in"] += p.amount
            w[p.match_status] += 1
    for d, amount in db.session.execute(
            select(Expense.spent_on, Expense.amount)
            .where(Expense.reversed_at.is_(None), Expense.payment_method != PaymentMethod.CREDIT)):
        weeks[week_start(d)]["money_out"] += amount
    out = []
    for ws in sorted(weeks):
        w = weeks[ws]
        status = ("unmatched" if w["unmatched"] else "partial" if w["partial"]
                  else "matched" if w["matched"] else "none")
        out.append({"week": week_label(ws), "week_start": ws, "money_in": w["money_in"],
                    "money_out": w["money_out"], "net": w["money_in"] - w["money_out"],
                    "receipts_matched": w["matched"], "receipts_partial": w["partial"],
                    "receipts_unmatched": w["unmatched"], "match_status": status})
    return out


def to_csv(title: str, rows: List[dict], user, filters: str,
           columns: Optional[List[str]] = None) -> str:
    """CSV with a header stating when, by whom and with which filter (spec 4.9)."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([f"Poultry Ledger: {title}"])
    w.writerow([f"Generated {utcnow():%Y-%m-%d %H:%M} UTC by {user.full_name} ({user.role.value})"])
    w.writerow([f"Filter: {filters}"])
    w.writerow([])
    if rows:
        columns = columns or [k for k, v in rows[0].items() if not isinstance(v, (list, dict))]
        w.writerow(columns)
        for r in rows:
            w.writerow(["" if r.get(c) is None else r.get(c) for c in columns])
    return buf.getvalue()


def search(user, q: str, limit: int = 8) -> List[dict]:
    q = q.strip()
    if not q:
        return []
    like = f"%{q.lower()}%"
    results = [{"type": "batch", "label": f"Batch {code}", "code": code}
               for code in db.session.execute(
                   select(Batch.code).where(func.lower(Batch.code).like(like)).limit(limit)).scalars()]
    if user.sees_money:
        results += [{"type": "buyer", "label": name, "id": bid}
                    for bid, name in db.session.execute(
                        select(Buyer.id, Buyer.name).where(func.lower(Buyer.name).like(like)).limit(limit))]
        results += [{"type": "payment", "label": f"M-Pesa {p.mpesa_code}", "id": p.id,
                     "code": p.mpesa_code, "amount": p.amount, "date": p.paid_on}
                    for p in db.session.execute(
                        select(Payment).where(func.lower(Payment.mpesa_code).like(like)).limit(limit)).scalars()]
    return results
