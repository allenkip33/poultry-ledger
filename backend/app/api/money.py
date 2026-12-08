from flask import Blueprint, jsonify, request
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api import arg_bool, body, commit
from app.errors import ApiError
from app.extensions import db
from app.models.money import Buyer, Expense, Payment, Sale
from app.schemas import (AllocationsIn, AssignBatchIn, BuyerIn, ExpenseIn, PaymentIn, ReasonIn,
                         SaleIn)
from app.security import EVERYONE, MONEY_READERS, OWNER, WRITERS, current_user, roles
from app.services import money, reports, stock
from app.services.audit import audit
from app.utils import get_batch, get_or_404, lock_batch

bp = Blueprint("money", __name__)


def _batch_ids():
    code = request.args.get("batch")
    return [get_batch(code, current_user).id] if code else None


# ---------------------------------------------------------------- buyers

@bp.get("/buyers")
@roles(*EVERYONE)
def list_buyers():
    q = (request.args.get("q") or "").strip().lower()
    stmt = select(Buyer).order_by(Buyer.name).limit(50)
    if q:
        stmt = stmt.where(func.lower(Buyer.name).like(f"%{q}%"))
    return jsonify([{"id": b.id, "name": b.name, "phone": b.phone}
                    for b in db.session.execute(stmt).scalars()])


@bp.post("/buyers")
@roles(*WRITERS)
def create_buyer():
    data = body(BuyerIn)
    buyer = money.get_or_create_buyer(None, data["name"], data.get("phone"), current_user.id)
    commit()
    return jsonify(id=buyer.id, name=buyer.name, phone=buyer.phone), 201


# ---------------------------------------------------------------- sales

@bp.get("/sales")
@roles(*MONEY_READERS)
def list_sales():
    return jsonify(reports.sale_entries(_batch_ids(), request.args.get("status"),
                                        request.args.get("buyer_id", type=int)))


@bp.post("/sales")
@roles(*WRITERS)
def create_sale():
    data = body(SaleIn)
    batch = get_batch(data["batch"], current_user, lock=True, must_be_open=True)
    sale, warnings, created = money.create_sale(batch, data, current_user.id)
    commit()
    received = money.sale_received([sale.id]).get(sale.id)
    return jsonify(entry=reports.sale_row(sale, batch.code, received), warnings=warnings,
                   alive=stock.alive_count(batch)), (201 if created else 200)


@bp.post("/sales/<int:sale_id>/reverse")
@roles(OWNER)
def reverse_sale(sale_id):
    sale = get_or_404(Sale, sale_id, "Sale")
    lock_batch(sale.batch_id)
    money.reverse_sale(sale, body(ReasonIn)["reason"], current_user.id)
    commit()
    return jsonify(status="reversed")


@bp.get("/sales/calc")
@roles(*WRITERS)
def calc_birds():
    """Live check for the sale form: does amount / price give whole birds?"""
    return jsonify(birds=money.birds_from_amount(request.args["amount"], request.args["price"]))


# ---------------------------------------------------------------- payments

@bp.get("/payments")
@roles(*MONEY_READERS)
def list_payments():
    return jsonify(reports.payment_entries(request.args.get("status"), request.args.get("code")))


@bp.get("/payments/<int:payment_id>")
@roles(*MONEY_READERS, *WRITERS)
def get_payment(payment_id):
    return jsonify(reports.payment_row(get_or_404(Payment, payment_id, "Payment")))


@bp.get("/payments/lookup")
@roles(*EVERYONE)
def lookup_code():
    code = (request.args.get("code") or "").strip()
    if not code:
        raise ApiError("Enter an M-Pesa code to look up.")
    result = money.code_status(code)
    if not current_user.sees_money:
        result.pop("payments")
    return jsonify(result)


@bp.get("/payments/suggest")
@roles(*WRITERS, *MONEY_READERS)
def suggest():
    amount = request.args.get("amount")
    if not amount:
        raise ApiError("Enter the amount first.")
    payment = None
    if request.args.get("payment_id"):
        payment = get_or_404(Payment, int(request.args["payment_id"]), "Payment")
    return jsonify(money.suggest_matches(amount, request.args.get("buyer_id", type=int),
                                         request.args.get("payer"), payment))


@bp.post("/payments")
@roles(*WRITERS)
def create_payment():
    payment, created = money.create_payment(body(PaymentIn), current_user.id)
    commit()
    return jsonify(reports.payment_row(payment)), (201 if created else 200)


@bp.put("/payments/<int:payment_id>/allocations")
@roles(*WRITERS)
def set_allocations(payment_id):
    payment = db.session.execute(select(Payment).options(selectinload(Payment.allocations))
                                 .where(Payment.id == payment_id)).scalar_one_or_none()
    if payment is None:
        raise ApiError(f"Payment {payment_id} not found.", 404, "not_found")
    money.set_allocations(payment, body(AllocationsIn)["allocations"], current_user.id)
    commit()
    return jsonify(reports.payment_row(payment))


@bp.post("/payments/<int:payment_id>/reverse")
@roles(OWNER)
def reverse_payment(payment_id):
    money.reverse_payment(get_or_404(Payment, payment_id, "Payment"), body(ReasonIn)["reason"],
                          current_user.id)
    commit()
    return jsonify(status="reversed")


@bp.post("/payments/<int:payment_id>/confirm")
@roles(OWNER)
def confirm_not_duplicate(payment_id):
    """Owner reviewed a repeated M-Pesa code and both entries are genuine."""
    payment = get_or_404(Payment, payment_id, "Payment")
    payment.duplicate_confirmed = True
    audit("payment", payment.id, "duplicate_reviewed", current_user.id)
    commit()
    return jsonify(status="confirmed")


# ---------------------------------------------------------------- expenses

@bp.get("/expenses")
@roles(*MONEY_READERS)
def list_expenses():
    return jsonify(reports.expense_entries(_batch_ids(), request.args.get("category"),
                                           arg_bool("paid")))


@bp.post("/expenses")
@roles(*WRITERS)
def create_expense():
    data = body(ExpenseIn)
    batch = get_batch(data["batch"], current_user, must_be_open=True) if data.get("batch") else None
    expense, code_check, created = money.create_expense(data, current_user, batch)
    commit()
    row = reports.expense_row(expense, batch.code if batch else None)
    return jsonify(entry=row, mpesa=code_check or None), (201 if created else 200)


@bp.get("/expenses/feed-price")
@roles(*WRITERS)
def feed_price():
    return jsonify(cost_per_bag=money.last_feed_price(request.args.get("feed_type", "starter")))


@bp.post("/expenses/<int:expense_id>/assign")
@roles(OWNER)
def assign_batch(expense_id):
    data = body(AssignBatchIn)
    batch = get_batch(data["batch"]) if data.get("batch") else None
    money.assign_expense_batch(get_or_404(Expense, expense_id, "Expense"), batch,
                               data["general_overhead"], current_user.id)
    commit()
    return jsonify(status="assigned")


@bp.post("/expenses/<int:expense_id>/reverse")
@roles(OWNER)
def reverse_expense(expense_id):
    money.reverse_expense(get_or_404(Expense, expense_id, "Expense"), body(ReasonIn)["reason"],
                          current_user.id)
    commit()
    return jsonify(status="reversed")
