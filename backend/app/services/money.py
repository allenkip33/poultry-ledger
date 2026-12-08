"""Sales, payments, expenses and profit.

Profit is only ever money actually received minus money actually paid.
Live birds are shown at cost, separately, and never counted as profit.
"""
from collections import defaultdict
from decimal import Decimal
from typing import Dict, Iterable, List, Optional, Tuple

from sqlalchemy import case, func, select

from app.errors import ApiError
from app.extensions import db
from app.models.batch import Batch
from app.models.enums import (ExpenseCategory, FeedType, PaymentDirection, PaymentMethod,
                              StockEventType)
from app.models.money import Buyer, Expense, Payment, PaymentAllocation, Sale
from app.models.ops import Task
from app.models.stock import StockEvent
from app.services import stock
from app.services.audit import audit
from app.utils import ddmm, get_or_404, kes, money, utcnow

ZERO = Decimal("0.00")


# ---------------------------------------------------------------- buyers

def get_or_create_buyer(buyer_id: Optional[int], name: Optional[str], phone: Optional[str] = None,
                        user_id: Optional[int] = None) -> Buyer:
    if buyer_id:
        return get_or_404(Buyer, buyer_id, "Buyer")
    name = (name or "").strip()
    if not name:
        raise ApiError("Choose a buyer, or add a new one.", code="buyer_required")
    buyer = db.session.execute(
        select(Buyer).where(func.lower(Buyer.name) == name.lower())).scalar_one_or_none()
    if buyer is None:
        buyer = Buyer(name=name, phone=phone)
        db.session.add(buyer)
        db.session.flush()
        audit("buyer", buyer.id, "create", user_id, name=name)
    return buyer


# ---------------------------------------------------------------- balances

def sale_received(sale_ids: Iterable[int]) -> Dict[int, Decimal]:
    ids = list(sale_ids)
    if not ids:
        return {}
    rows = db.session.execute(
        select(PaymentAllocation.sale_id, func.sum(PaymentAllocation.amount))
        .where(PaymentAllocation.sale_id.in_(ids))
        .group_by(PaymentAllocation.sale_id))
    return {sid: money(total) for sid, total in rows}


def open_sales_query():
    """Live sales with their balance, as a subquery-friendly select."""
    received = (select(PaymentAllocation.sale_id,
                       func.sum(PaymentAllocation.amount).label("received"))
                .group_by(PaymentAllocation.sale_id).subquery())
    balance = (Sale.total - func.coalesce(received.c.received, 0)).label("balance")
    return (select(Sale, balance, func.coalesce(received.c.received, 0).label("received"))
            .outerjoin(received, received.c.sale_id == Sale.id)
            .where(Sale.reversed_at.is_(None))), balance


def sale_status(total: Decimal, received: Decimal) -> str:
    if received <= 0:
        return "unpaid"
    return "paid" if received >= total else "part_paid"


# ---------------------------------------------------------------- payments

def find_payments_by_code(code: str) -> List[Payment]:
    return list(db.session.execute(
        select(Payment).where(func.upper(Payment.mpesa_code) == code.upper(),
                              Payment.reversed_at.is_(None))
        .order_by(Payment.paid_on)).scalars())


def check_duplicate_code(code: Optional[str], confirmed: bool) -> bool:
    """Spec 6: a repeated M-Pesa code saves only after confirmation."""
    if not code:
        return False
    previous = find_payments_by_code(code)
    if not previous:
        return False
    if not confirmed:
        first = previous[0]
        raise ApiError(f"This code is already recorded for {kes(first.amount)} on "
                       f"{ddmm(first.paid_on)}. Is this a second entry?",
                       409, "duplicate_mpesa", {"existing_payment_id": first.id})
    return True


def _alloc_inputs(allocations) -> Dict[int, Decimal]:
    out: Dict[int, Decimal] = defaultdict(lambda: ZERO)
    for a in allocations or []:
        out[int(a["sale_id"])] += money(a["amount"])
    return out


def set_allocations(payment: Payment, allocations, user_id: Optional[int]) -> None:
    """Replace how a payment is split across sales. Each slice must fit the
    sale's open balance; together they cannot exceed the payment."""
    if payment.reversed_at:
        raise ApiError("This payment is reversed and cannot be matched.", 409)
    if payment.direction != PaymentDirection.IN:
        raise ApiError("Only money received can be matched to sales.")
    wanted = _alloc_inputs(allocations)
    if any(v <= 0 for v in wanted.values()):
        raise ApiError("Each matched amount must be above 0.")
    total = sum(wanted.values(), ZERO)
    if total > payment.amount:
        raise ApiError(f"The split adds up to {kes(total)}, more than the {kes(payment.amount)} "
                       f"received. Reduce the amounts.", code="over_allocated")

    current = {a.sale_id: a for a in payment.allocations}
    if wanted:
        sales = {s.id: s for s in db.session.execute(
            select(Sale).where(Sale.id.in_(list(wanted)))).scalars()}
        received = sale_received(wanted)
        for sale_id, amount in wanted.items():
            sale = sales.get(sale_id)
            if sale is None or sale.reversed_at:
                raise ApiError(f"Sale {sale_id} is not open for payment.", 404, "not_found")
            already = received.get(sale_id, ZERO) - (current[sale_id].amount if sale_id in current else ZERO)
            open_balance = sale.total - already
            if amount > open_balance:
                raise ApiError(f"Sale to {sale.buyer.name} has only {kes(open_balance)} left to pay. "
                               f"Enter {kes(open_balance)} or less.", code="over_sale_balance")

    for sale_id, alloc in current.items():
        if sale_id not in wanted:
            payment.allocations.remove(alloc)
    for sale_id, amount in wanted.items():
        if sale_id in current:
            current[sale_id].amount = amount
        else:
            payment.allocations.append(PaymentAllocation(sale_id=sale_id, amount=amount))
    db.session.flush()
    audit("payment", payment.id, "match", user_id,
          allocations=[{"sale_id": k, "amount": str(v)} for k, v in wanted.items()],
          status=payment.match_status)


def create_payment(data: dict, user_id: Optional[int]) -> Tuple[Payment, bool]:
    existing = stock.find_by_uuid(Payment, data.get("client_uuid"))
    if existing:
        return existing, False
    code = (data.get("mpesa_code") or "").strip().upper() or None
    method = PaymentMethod(data.get("method") or ("mpesa" if code else "cash"))
    if method == PaymentMethod.MPESA and not code:
        raise ApiError("Enter the M-Pesa transaction code.", code="code_required")
    duplicate = check_duplicate_code(code, data.get("confirm_duplicate", False))
    amount = money(data["amount"])
    if amount <= 0:
        raise ApiError("Enter an amount above 0. To undo a payment, use Reverse entry.")
    buyer = None
    if data.get("buyer_id") or data.get("payer"):
        buyer = (get_or_404(Buyer, data["buyer_id"], "Buyer") if data.get("buyer_id") else
                 db.session.execute(select(Buyer).where(
                     func.lower(Buyer.name) == data["payer"].strip().lower())).scalar_one_or_none())
    payment = Payment(
        direction=PaymentDirection(data.get("direction") or "in"),
        method=method, mpesa_code=code, amount=amount, paid_on=data["paid_on"],
        payer=(data.get("payer") or (buyer.name if buyer else None)),
        buyer_id=buyer.id if buyer else None, note=data.get("note"),
        duplicate_confirmed=duplicate, created_by_id=user_id)
    if data.get("client_uuid"):
        payment.client_uuid = data["client_uuid"]
    db.session.add(payment)
    db.session.flush()
    audit("payment", payment.id, "create", user_id, amount=str(amount), code=code,
          duplicate_confirmed=duplicate)
    if data.get("allocations"):
        set_allocations(payment, data["allocations"], user_id)
    return payment, True


def suggest_matches(amount: Decimal, buyer_id: Optional[int] = None, payer: Optional[str] = None,
                    exclude_payment: Optional[Payment] = None, limit: int = 10) -> List[dict]:
    """Spec 4.6: open sales whose balance equals the amount first, then sales
    to the same buyer, each ranked by how close the balance is."""
    amount = money(amount)
    if not buyer_id and payer:
        buyer_id = db.session.execute(select(Buyer.id).where(
            func.lower(Buyer.name) == payer.strip().lower())).scalar_one_or_none()
    stmt, balance = open_sales_query()
    stmt = stmt.add_columns(Batch.code).join(Batch, Batch.id == Sale.batch_id)
    order = [case((balance == amount, 0), else_=1)]
    if buyer_id:
        order.append(case((Sale.buyer_id == buyer_id, 0), else_=1))
    stmt = (stmt.where(balance > 0)
            .order_by(*order, func.abs(balance - amount), Sale.sold_on)
            .limit(limit))
    own = {a.sale_id: a.amount for a in exclude_payment.allocations} if exclude_payment else {}
    out = []
    for sale, bal, _received, batch_code in db.session.execute(stmt):
        bal = money(bal)
        out.append({
            "sale_id": sale.id, "batch": batch_code, "buyer": sale.buyer.name,
            "buyer_id": sale.buyer_id, "sold_on": sale.sold_on, "birds": sale.birds,
            "total": sale.total, "balance": bal + own.get(sale.id, ZERO),
            "exact": bal == amount, "same_buyer": bool(buyer_id and sale.buyer_id == buyer_id),
        })
    return out


def reverse_payment(payment: Payment, reason: str, user_id: int) -> None:
    if payment.reversed_at:
        raise ApiError("This entry is already reversed.", 409, "already_reversed")
    released = [{"sale_id": a.sale_id, "amount": str(a.amount)} for a in payment.allocations]
    payment.allocations.clear()
    payment.reversed_at = utcnow()
    payment.reversal_reason = reason
    audit("payment", payment.id, "reverse", user_id, reason=reason, released=released)


def code_status(code: str) -> dict:
    """For the expense form: is there a matching M-Pesa payment in Cash yet?"""
    found = find_payments_by_code(code)
    return {"code": code.upper(), "matched": bool(found),
            "label": "Matched" if found else "No payment found yet",
            "payments": [{"id": p.id, "amount": p.amount, "paid_on": p.paid_on,
                          "direction": p.direction.value} for p in found]}


# ---------------------------------------------------------------- sales

def birds_from_amount(amount, price) -> int:
    """Spec 6: a calculated bird count must be whole."""
    amount, price = money(amount), money(price)
    birds = amount / price
    if birds != birds.to_integral_value():
        raise ApiError(f"This calculation gives {birds.quantize(Decimal('0.01'))} birds. "
                       f"Check the amount or the price per bird.", code="fractional_birds")
    return int(birds)


def create_sale(batch: Batch, data: dict, user_id: Optional[int]) -> Tuple[Sale, List[str], bool]:
    existing = stock.find_by_uuid(Sale, data.get("client_uuid"))
    if existing:
        return existing, [], False

    price = money(data.get("price_per_bird") or batch.target_price_per_bird)
    if price <= 0:
        raise ApiError("Enter a price per bird above 0.")
    birds = data.get("birds")
    if not birds:
        if not data.get("total_amount"):
            raise ApiError("Enter the number of birds sold.", code="birds_required")
        birds = birds_from_amount(data["total_amount"], price)
    # The alive check runs inside record_stock_event below; any failure rolls
    # back the whole request, the buyer and sale rows included.

    buyer = get_or_create_buyer(data.get("buyer_id"), data.get("buyer_name"),
                                data.get("buyer_phone"), user_id)
    total = money(price * birds)
    sale = Sale(batch_id=batch.id, buyer_id=buyer.id, sold_on=data["sold_on"], birds=birds,
                price_per_bird=price, total=total, note=data.get("note"), created_by_id=user_id)
    if data.get("client_uuid"):
        sale.client_uuid = data["client_uuid"]
    db.session.add(sale)
    db.session.flush()
    audit("sale", sale.id, "create", user_id, batch=batch.code, buyer=buyer.name,
          birds=birds, total=str(total))

    stock.record_stock_event(batch, {
        "event_type": StockEventType.SALE.value, "count": birds, "occurred_on": sale.sold_on,
        "note": f"Sale to {buyer.name}", "_from_sale": True, "_sale_id": sale.id,
    }, user_id)

    warnings: List[str] = []
    status = data.get("payment_status", "unpaid")
    if status in ("paid", "part_paid"):
        received = total if status == "paid" else money(data.get("amount_received") or 0)
        if received <= 0 or received > total:
            raise ApiError(f"Enter the amount received now, between 1 and {kes(total)}.",
                           code="amount_received")
        if status == "part_paid" and received == total:
            status = "paid"
        _settle_at_sale(sale, buyer, received, data, user_id)
    if status != "paid":
        warnings.append(f"{kes(total - sale_received([sale.id]).get(sale.id, ZERO))} is still "
                        f"owed. It is listed under Cash as a receivable.")
    return sale, warnings, True


def _settle_at_sale(sale: Sale, buyer: Buyer, amount: Decimal, data: dict, user_id) -> None:
    """Paying at the point of sale. If the buyer's M-Pesa receipt is already in
    Cash with enough unmatched money, use it instead of recording it twice."""
    code = (data.get("mpesa_code") or "").strip().upper() or None
    if code:
        for p in find_payments_by_code(code):
            if p.direction == PaymentDirection.IN and p.amount - p.allocated >= amount:
                set_allocations(p, [{"sale_id": a.sale_id, "amount": a.amount} for a in p.allocations]
                                + [{"sale_id": sale.id, "amount": amount}], user_id)
                return
    create_payment({
        "method": data.get("payment_method") or ("mpesa" if code else "cash"),
        "mpesa_code": code, "amount": amount, "paid_on": sale.sold_on, "buyer_id": buyer.id,
        "confirm_duplicate": data.get("confirm_duplicate", False),
        "allocations": [{"sale_id": sale.id, "amount": amount}],
    }, user_id)


def reverse_sale(sale: Sale, reason: str, user_id: int) -> None:
    if sale.reversed_at:
        raise ApiError("This entry is already reversed.", 409, "already_reversed")
    now = utcnow()
    sale.reversed_at, sale.reversal_reason = now, reason
    event = db.session.execute(select(StockEvent).where(StockEvent.sale_id == sale.id)).scalar_one_or_none()
    if event and not event.reversed_at:
        event.reversed_at, event.reversal_reason = now, f"Sale reversed: {reason}"
    released = [{"payment_id": a.payment_id, "amount": str(a.amount)} for a in sale.allocations]
    for alloc in list(sale.allocations):
        db.session.delete(alloc)
    audit("sale", sale.id, "reverse", user_id, reason=reason, released=released)


# ---------------------------------------------------------------- expenses

def last_feed_price(feed_type: str) -> Optional[Decimal]:
    return db.session.execute(
        select(Expense.cost_per_bag)
        .where(Expense.category == ExpenseCategory.FEED, Expense.feed_type == FeedType(feed_type),
               Expense.reversed_at.is_(None), Expense.cost_per_bag.isnot(None))
        .order_by(Expense.spent_on.desc(), Expense.id.desc()).limit(1)).scalar_one_or_none()


def create_expense(data: dict, user, batch: Optional[Batch]) -> Tuple[Expense, dict, bool]:
    existing = stock.find_by_uuid(Expense, data.get("client_uuid"))
    if existing:
        return existing, {}, False
    overhead = bool(data.get("general_overhead"))
    if batch is None and not overhead:
        raise ApiError("Choose a batch, or select General overhead.", code="batch_required")
    if batch is not None and overhead:
        raise ApiError("Choose a batch or General overhead, not both.")

    category = ExpenseCategory(data["category"])
    feed_type = bags = cost_per_bag = None
    if category == ExpenseCategory.FEED:
        if not data.get("feed_type"):
            raise ApiError("Choose the feed type: starter, grower or finisher.")
        feed_type = FeedType(data["feed_type"])
        if data.get("bags") is not None and data.get("cost_per_bag") is not None:
            bags, cost_per_bag = Decimal(str(data["bags"])), money(data["cost_per_bag"])
            if bags <= 0 or cost_per_bag <= 0:
                raise ApiError("Enter the number of bags and the cost per bag, both above 0.")
            if data.get("amount") is None:
                data["amount"] = bags * cost_per_bag
    if data.get("amount") is None or money(data["amount"]) <= 0:
        raise ApiError("Enter an amount above 0. To undo an expense, use Reverse entry.",
                       code="amount_positive")
    code = (data.get("mpesa_code") or "").strip().upper() or None
    method = PaymentMethod(data.get("payment_method") or ("mpesa" if code else "cash"))

    expense = Expense(
        batch_id=batch.id if batch else None, is_overhead=overhead, category=category,
        feed_type=feed_type, bags=bags, cost_per_bag=cost_per_bag, amount=money(data["amount"]),
        supplier=data.get("supplier"), payment_method=method, mpesa_code=code,
        spent_on=data["spent_on"], note=data.get("note"), created_by_id=user.id,
        task_id=data.get("task_id"))
    if data.get("client_uuid"):
        expense.client_uuid = data["client_uuid"]
    db.session.add(expense)
    db.session.flush()
    audit("expense", expense.id, "create", user.id, batch=batch.code if batch else "overhead",
          category=category.value, amount=str(expense.amount))
    if expense.task_id:
        task = db.session.get(Task, expense.task_id)
        if task and not task.done_at:
            task.done_at, task.done_by_id = utcnow(), user.id
    return expense, (code_status(code) if code else {}), True


def assign_expense_batch(expense: Expense, batch: Optional[Batch], overhead: bool, user_id: int) -> None:
    if batch is None and not overhead:
        raise ApiError("Choose a batch, or select General overhead.", code="batch_required")
    old = expense.batch_id
    expense.batch_id = batch.id if batch else None
    expense.is_overhead = batch is None
    audit("expense", expense.id, "assign_batch", user_id, old_batch_id=old,
          batch=batch.code if batch else "overhead")


def reverse_expense(expense: Expense, reason: str, user_id: int) -> None:
    if expense.reversed_at:
        raise ApiError("This entry is already reversed.", 409, "already_reversed")
    expense.reversed_at, expense.reversal_reason = utcnow(), reason
    audit("expense", expense.id, "reverse", user_id, reason=reason)


# ---------------------------------------------------------------- profit

def batch_money(batches: Iterable[Batch], alive: Dict[int, int]) -> Dict[int, dict]:
    """Money block for many batches in three grouped queries (spec 4.7)."""
    batches = list(batches)
    ids = [b.id for b in batches]
    if not ids:
        return {}
    live_sale = (Sale.batch_id.in_(ids), Sale.reversed_at.is_(None))
    sales = {r.batch_id: r for r in db.session.execute(
        select(Sale.batch_id, func.sum(Sale.total).label("total"),
               func.sum(Sale.birds).label("birds"),
               func.count(func.distinct(Sale.buyer_id)).label("buyers"))
        .where(*live_sale).group_by(Sale.batch_id))}
    received = {r.batch_id: r for r in db.session.execute(
        select(Sale.batch_id, func.sum(PaymentAllocation.amount).label("amount"),
               func.count(func.distinct(Sale.buyer_id)).label("buyers"))
        .join(PaymentAllocation, PaymentAllocation.sale_id == Sale.id)
        .where(*live_sale).group_by(Sale.batch_id))}
    unpaid = Expense.payment_method == PaymentMethod.CREDIT
    costs = {r.batch_id: r for r in db.session.execute(
        select(Expense.batch_id,
               func.sum(case((unpaid, 0), else_=Expense.amount)).label("paid"),
               func.sum(case((unpaid, Expense.amount), else_=0)).label("owed"))
        .where(Expense.batch_id.in_(ids), Expense.reversed_at.is_(None))
        .group_by(Expense.batch_id))}

    out = {}
    for b in batches:
        s = sales.get(b.id)
        c = costs.get(b.id)
        sales_total = money(s.total if s else 0)
        r = received.get(b.id)
        got = money(r.amount if r else 0)
        paid = money(c.paid if c else 0)
        owed = money(c.owed if c else 0)
        live = alive.get(b.id, 0)
        realized = got - paid
        receivable = sales_total - got
        at_price = money(live * b.target_price_per_bird)
        out[b.id] = {
            "sales_total": sales_total,
            "sales_received": got,
            "receivable": receivable,
            "buyers": s.buyers if s else 0,
            "paying_buyers": r.buyers if r else 0,
            "birds_sold": int(s.birds) if s else 0,
            "costs_paid": paid,
            "costs_owed": owed,
            "realized_profit": realized,
            "live_birds_at_cost": money(live * b.cost_per_bird),
            "live_birds_at_price": at_price,
            "projected_profit": realized + receivable + at_price - owed,
        }
    return out
