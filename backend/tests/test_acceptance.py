"""Spec section 8: acceptance test using the current farm data."""
from decimal import Decimal

from conftest import days_ago, sale, stock_event

SALES = [("Buyer 1", 20, 350), ("Buyer 2", 10, 350), ("Buyer 3", 20, 400), ("Buyer 4", 50, 400),
         ("Buyer 5", 15, 350), ("Buyer 6", 15, 350), ("Buyer 7", 15, 350), ("Buyer 8", 15, 350),
         ("Buyer 9", 10, 325)]


def load_farm(api, code):
    assert stock_event(api, code, "death", 21, days_ago(30), cause="disease").status_code == 201
    assert stock_event(api, code, "theft", 7, days_ago(20), reported_to="police",
                       report_reference="OB 12/2026").status_code == 201
    for buyer, birds, price in SALES:
        r = sale(api, code, buyer, birds, price, when=days_ago(10))
        assert r.status_code == 201, r.json


def test_stock_balance(owner, batch):
    load_farm(owner, batch)
    s = owner.get(f"/api/batches/{batch}/stock").json
    assert (s["received"], s["dead"], s["stolen"], s["sold"]) == (306, 21, 7, 170)
    assert s["alive"] == 108 and s["gap"] == 0 and s["balanced"] is True


def test_sales_total_and_realized_profit(owner, batch):
    load_farm(owner, batch)
    card = owner.get(f"/api/batches/{batch}").json
    m = card["money"]
    assert Decimal(m["sales_total"]) == Decimal("62750")
    assert Decimal(m["sales_received"]) == Decimal("62750")
    assert m["buyers"] == 9 and m["birds_sold"] == 170
    # Costs paid: the chick purchase recorded with the batch.
    assert Decimal(m["costs_paid"]) == Decimal("122400")
    # Realized profit excludes the 108 live birds, shown separately at cost.
    assert Decimal(m["realized_profit"]) == Decimal("62750") - Decimal("122400")
    assert Decimal(m["live_birds_at_cost"]) == Decimal("43200")


def test_mpesa_receipts_matched_or_listed_unmatched(owner, batch):
    for buyer, birds, price in [("Buyer 4", 50, 400), ("Buyer 2", 10, 350), ("Buyer 3", 20, 400)]:
        assert sale(owner, batch, buyer, birds, price, status="unpaid").status_code == 201
    for code, amount in [("QWE1A2B3C4", 20000), ("QWE1A2B3C5", 3500), ("QWE1A2B3C6", 8000)]:
        sug = owner.get(f"/api/payments/suggest?amount={amount}").json
        assert sug[0]["exact"] is True
        r = owner.post("/api/payments", {"mpesa_code": code, "amount": amount,
                                         "paid_on": days_ago(0),
                                         "allocations": [{"sale_id": sug[0]["sale_id"],
                                                          "amount": amount}]})
        assert r.status_code == 201 and r.json["status"] == "matched"
    r = owner.post("/api/payments", {"mpesa_code": "ZZZ9Y8X7W6", "amount": 1234,
                                     "paid_on": days_ago(0)})
    assert r.json["status"] == "unmatched"
    assert [p["mpesa_code"] for p in owner.get("/api/payments?status=unmatched").json] == ["ZZZ9Y8X7W6"]


def test_fractional_count_blocked(owner, batch):
    r = owner.post("/api/sales", {"batch": batch, "buyer_name": "Buyer 4", "total_amount": 20000,
                                  "price_per_bird": 350, "sold_on": days_ago(0)})
    assert r.status_code == 400
    assert r.json["error"] == "This calculation gives 57.14 birds. Check the amount or the price per bird."


def test_sick_recovered_leaves_alive_unchanged(owner, batch):
    r = stock_event(owner, batch, "sick_recovered", 1)
    assert r.status_code == 201 and r.json["alive"] == 306
