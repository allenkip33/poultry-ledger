from datetime import timedelta
from decimal import Decimal

import click
from flask import current_app
from sqlalchemy import select

from app.extensions import db
from app.models.batch import Batch
from app.models.enums import ExpenseCategory, PaymentMethod, Role, TaskKind
from app.models.money import Expense
from app.models.user import User
from app.utils import today


def register_cli(app) -> None:
    @app.cli.command("create-user")
    @click.option("--phone", required=True)
    @click.option("--name", required=True)
    @click.option("--role", type=click.Choice([r.value for r in Role]), default="owner")
    @click.password_option()
    def create_user(phone, name, role, password):
        """Create a user who can sign in."""
        if db.session.execute(select(User).where(User.phone == phone)).scalar_one_or_none():
            raise click.ClickException(f"A user with phone {phone} already exists.")
        user = User(phone=phone, full_name=name, role=Role(role))
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        click.echo(f"Created {role} {name} ({phone}).")

    @app.cli.command("seed-demo")
    @click.option("--password", default="changeme123", show_default=True)
    def seed_demo(password):
        """Load batch 2026-B07 with the figures from spec section 8."""
        if current_app.config.get("PRODUCTION"):
            raise click.ClickException("Demo accounts have a public password, so they cannot be loaded in production.")
        if db.session.execute(select(Batch).where(Batch.code == "2026-B07")).scalar_one_or_none():
            raise click.ClickException("Batch 2026-B07 already exists; nothing loaded.")
        seed(password)
        click.echo("Loaded 2026-B07. Sign in with 0700000001 (owner), 0700000002 (attendant) "
                   f"or 0700000003 (accountant), password: {password}")


def _user(phone, name, role, password) -> User:
    user = db.session.execute(select(User).where(User.phone == phone)).scalar_one_or_none()
    if user is None:
        user = User(phone=phone, full_name=name, role=role)
        user.set_password(password)
        db.session.add(user)
        db.session.flush()
    return user


def seed(password: str = "changeme123") -> Batch:
    from app.services import batches, money, stock

    owner = _user("0700000001", "Farm Owner", Role.OWNER, password)
    staff = _user("0700000002", "Farm Attendant", Role.ATTENDANT, password)
    _user("0700000003", "Accountant", Role.ACCOUNTANT, password)

    now = today()
    placed = now - timedelta(days=55)
    batch = batches.create_batch({
        "code": "2026-B07", "placed_on": placed, "chicks_received": 306,
        "cost_per_bird": Decimal("400"), "target_price_per_bird": Decimal("400"),
        "supplier": "Hatchery"}, owner.id)

    def ev(days_ago, kind, count, **kw):
        stock.record_stock_event(batch, {"event_type": kind, "count": count,
                                         "occurred_on": now - timedelta(days=days_ago), **kw}, staff.id)

    # 21 deaths: early chick losses, then a disease spike of 6 in one day.
    for days_ago, n, cause in [(52, 3, "unknown"), (50, 2, "disease"), (47, 2, "accident"),
                               (41, 1, "disease"), (34, 2, "unknown"), (27, 1, "accident"),
                               (20, 2, "disease"), (6, 6, "disease"), (8, 1, "disease"),
                               (0, 1, "disease")]:
        ev(days_ago, "death", n, cause=cause)
    ev(12, "theft", 7, reported_to="not_reported", note="Found the back door forced")
    ev(9, "sick_recovered", 1, note="Limping, recovered after two days")

    # Nine buyers, 170 birds, KES 62,750 (spec section 8).
    sales = [  # days ago, buyer, birds, price, status, method/code
        (16, "Buyer 1", 20, 350, "paid", "cash", None),
        (16, "Buyer 2", 10, 350, "paid", "mpesa", "QWE1A2B3C5"),
        (15, "Buyer 3", 20, 400, "paid", "mpesa", "QWE1A2B3C6"),
        (14, "Buyer 4", 50, 400, "paid", "mpesa", "QWE1A2B3C4"),
        (9, "Buyer 5", 15, 350, "paid", "cash", None),
        (7, "Buyer 6", 15, 350, "paid", "cash", None),
        (5, "Buyer 7", 15, 350, "paid", "cash", None),
        (3, "Buyer 8", 15, 350, "unpaid", None, None),
        (1, "Buyer 9", 10, 325, "paid", "cash", None),
    ]
    for days_ago, buyer, birds, price, status, method, code in sales:
        money.create_sale(batch, {
            "buyer_name": buyer, "birds": birds, "price_per_bird": Decimal(price),
            "sold_on": now - timedelta(days=days_ago), "payment_status": status,
            "payment_method": method, "mpesa_code": code}, staff.id)

    for days_ago, category, amount, extra in [
        (55, "feed", None, {"feed_type": "starter", "bags": 6, "cost_per_bag": Decimal("3900")}),
        (41, "feed", None, {"feed_type": "grower", "bags": 8, "cost_per_bag": Decimal("3700")}),
        (27, "feed", None, {"feed_type": "finisher", "bags": 6, "cost_per_bag": Decimal("3600")}),
        (48, "vaccine", Decimal("1800"), {"supplier": "Agrovet"}),
        (34, "vaccine", Decimal("1800"), {"supplier": "Agrovet"}),
        (20, "medicine", Decimal("2400"), {"supplier": "Agrovet"}),
        (14, "transport", Decimal("1500"), {}),
        (7, "labour", Decimal("6000"), {}),
    ]:
        money.create_expense({"category": category, "amount": amount, "payment_method": "cash",
                              "spent_on": now - timedelta(days=days_ago), **extra}, owner, batch)

    # Rows as they arrive from the old sheet: a feed purchase with no batch.
    db.session.add(Expense(category=ExpenseCategory.FEED, amount=Decimal("3450"),
                           payment_method=PaymentMethod.CASH, spent_on=now - timedelta(days=6),
                           note="Imported from Google Sheet", created_by_id=owner.id))
    # An M-Pesa receipt typed in twice: matched once, the copy still unmatched.
    money.create_payment({"mpesa_code": "QWE1A2B3C6", "amount": Decimal("8000"),
                          "paid_on": now - timedelta(days=15), "payer": "Buyer 3",
                          "confirm_duplicate": True}, staff.id)
    # A receipt nobody has matched yet.
    money.create_payment({"mpesa_code": "RTY7U8I9O0", "amount": Decimal("3500"),
                          "paid_on": now - timedelta(days=2), "payer": "Unknown"}, staff.id)

    stock.record_head_count(batch, {"counted_on": now, "count": 108}, staff.id)
    batches.create_task(batch, {"kind": TaskKind.VACCINE.value, "title": "Gumboro booster",
                                "due_on": now}, owner.id)
    batches.create_task(batch, {"kind": TaskKind.FEED.value, "title": "Finisher feed, 4 bags",
                                "due_on": now}, owner.id)
    db.session.commit()
    return batch
