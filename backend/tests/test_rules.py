import uuid
from decimal import Decimal

from conftest import days_ago, sale, stock_event


def test_death_over_alive_is_blocked_with_message(attendant, batch):
    r = stock_event(attendant, batch, "death", 307, cause="disease")
    assert r.status_code == 400
    assert r.json["error"] == "Only 306 birds are alive in 2026-B07. Enter 306 or fewer."


def test_death_needs_cause_and_sick_is_not_death(attendant, batch):
    assert stock_event(attendant, batch, "death", 1).json["error"] == "Choose a cause for the death."
    r = stock_event(attendant, batch, "death", 1, cause="sick")
    assert r.status_code == 400 and "not a death" in r.json["error"]


def test_sale_only_through_sale_form(attendant, batch):
    r = stock_event(attendant, batch, "sale", 5)
    assert r.status_code == 400 and r.json["code"] == "use_sale_form"


def test_theft_without_reference_flags_then_clears(owner, attendant, batch):
    r = stock_event(attendant, batch, "theft", 7, reported_to="not_reported")
    assert r.status_code == 201
    assert "Saved. Add the police or chief reference to clear this item." in r.json["warnings"]
    items = attendant.get("/api/attention").json
    theft = [i for i in items if i["kind"] == "theft_report"]
    assert theft and theft[0]["title"] == "Confirm 7 stolen birds have a report"
    ev_id = r.json["entry"]["id"]
    assert attendant.post(f"/api/stock-events/{ev_id}/report",
                          {"reported_to": "chief", "report_reference": "CH-88"}).status_code == 200
    assert not [i for i in attendant.get("/api/attention").json if i["kind"] == "theft_report"]


def test_retried_sync_is_not_counted_twice(attendant, batch):
    cid = str(uuid.uuid4())
    first = stock_event(attendant, batch, "death", 2, cause="unknown", client_uuid=cid)
    again = stock_event(attendant, batch, "death", 2, cause="unknown", client_uuid=cid)
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json["alive"] == 304


def test_offline_conflict_kept_and_resolved(owner, attendant, batch):
    sale(owner, batch, "Big buyer", 300, 400)
    r = stock_event(attendant, batch, "death", 10, cause="disease", offline=True)
    assert r.status_code == 201 and r.json["status"] == "conflict" and r.json["alive"] == 6
    conflict = [i for i in owner.get("/api/attention").json if i["kind"] == "conflict"]
    assert conflict and conflict[0]["dismissible"] is False
    ev_id = r.json["entry"]["id"]
    assert owner.post(f"/api/stock-events/{ev_id}/resolve", {"keep": True, "reason": "check"}
                      ).status_code == 400  # still more than alive
    assert owner.post(f"/api/stock-events/{ev_id}/resolve",
                      {"keep": False, "reason": "Entered twice on two phones"}).status_code == 200
    assert not [i for i in owner.get("/api/attention").json if i["kind"] == "conflict"]


def test_head_count_gap(owner, attendant, batch):
    stock_event(attendant, batch, "death", 6, cause="disease")
    r = attendant.post(f"/api/batches/{batch}/headcounts", {"counted_on": days_ago(0), "count": 293})
    s = r.json["stock"]
    assert s["gap"] == 7 and not s["balanced"]
    assert s["gap_text"].startswith("7 birds not accounted for")
    gap = [i for i in owner.get("/api/attention").json if i["kind"] == "gap"]
    assert gap and gap[0]["title"] == "Batch 2026-B07, 7 birds unaccounted"
    stock_event(attendant, batch, "theft", 7, reported_to="police", report_reference="OB1")
    assert owner.get(f"/api/batches/{batch}/stock").json["gap"] == 0


def test_mortality_alert(attendant, batch):
    r = stock_event(attendant, batch, "death", 10, cause="disease")
    assert any("has lost 3.3% this week" in w for w in r.json["warnings"])
    assert [i for i in attendant.get("/api/attention").json if i["kind"] == "mortality"]


def test_duplicate_mpesa_needs_confirmation(owner, batch):
    body = {"mpesa_code": "QWE1A2B3C4", "amount": 20000, "paid_on": days_ago(1)}
    assert owner.post("/api/payments", body).status_code == 201
    r = owner.post("/api/payments", dict(body, paid_on=days_ago(0)))
    assert r.status_code == 409 and r.json["code"] == "duplicate_mpesa"
    day = (__import__("datetime").date.today() - __import__("datetime").timedelta(days=1)).strftime("%d/%m")
    assert r.json["error"] == f"This code is already recorded for KES 20,000 on {day}. Is this a second entry?"
    assert owner.post("/api/payments", dict(body, confirm_duplicate=True)).status_code == 201
    dup = [i for i in owner.get("/api/attention").json if i["kind"] == "duplicate"]
    assert dup and dup[0]["title"] == "M-Pesa code QWE1A2B3C4 appears twice"
    assert owner.post("/api/attention/dismiss", {"key": dup[0]["key"]}).status_code == 400
    assert owner.post("/api/attention/dismiss", {"key": dup[0]["key"],
                                                 "reason": "Buyer paid twice"}).status_code == 200
    assert not [i for i in owner.get("/api/attention").json if i["kind"] == "duplicate"]


def test_split_receipt_across_sales(owner, batch):
    a = sale(owner, batch, "Mama Njeri", 10, 500, status="unpaid").json["entry"]
    b = sale(owner, batch, "Mama Njeri", 5, 400, status="unpaid").json["entry"]
    p = owner.post("/api/payments", {"mpesa_code": "ABC1234567", "amount": 7000,
                                     "paid_on": days_ago(0), "payer": "Mama Njeri"}).json
    sug = owner.get("/api/payments/suggest?amount=7000&payer=Mama Njeri").json
    assert {s["sale_id"] for s in sug} == {a["id"], b["id"]} and all(s["same_buyer"] for s in sug)
    r = owner.put(f"/api/payments/{p['id']}/allocations",
                  {"allocations": [{"sale_id": a["id"], "amount": 4000},
                                   {"sale_id": b["id"], "amount": 2000}]})
    assert r.json.get("status") == "partial", r.json
    r = owner.put(f"/api/payments/{p['id']}/allocations",
                  {"allocations": [{"sale_id": a["id"], "amount": 4000},
                                   {"sale_id": b["id"], "amount": 3000}]})
    assert r.status_code == 400 and r.json["code"] == "over_sale_balance"
    r = owner.put(f"/api/payments/{p['id']}/allocations",
                  {"allocations": [{"sale_id": a["id"], "amount": 5000},
                                   {"sale_id": b["id"], "amount": 2000}]})
    assert r.json["status"] == "matched"


def test_part_paid_sale_is_receivable_and_flagged_after_48h(owner, batch):
    r = sale(owner, batch, "Buyer 3", 20, 350, status="part_paid", amount_received=3000,
             when=days_ago(3))
    assert r.json["entry"]["status"] == "part_paid"
    assert Decimal(r.json["entry"]["balance"]) == Decimal("4000")
    unpaid = [i for i in owner.get("/api/attention").json if i["kind"] == "unpaid"]
    assert unpaid and unpaid[0]["title"] == "Sale to Buyer 3, batch 2026-B07, KES 4,000"
    assert [s["id"] for s in owner.get("/api/sales?status=open").json] == [r.json["entry"]["id"]]


def test_expense_rules(owner, attendant, batch):
    base = {"category": "vaccine", "amount": 1500, "spent_on": days_ago(0)}
    r = attendant.post("/api/expenses", base)
    assert r.json["error"] == "Choose a batch, or select General overhead."
    r = attendant.post("/api/expenses", dict(base, batch=batch, amount=0))
    assert r.json["error"] == "Enter an amount above 0. To undo an expense, use Reverse entry."
    assert attendant.post("/api/expenses", dict(base, general_overhead=True)).status_code == 201
    r = attendant.post("/api/expenses", {"batch": batch, "category": "feed", "feed_type": "starter",
                                         "bags": 5, "cost_per_bag": 3900, "spent_on": days_ago(0),
                                         "mpesa_code": "NOPE123456"})
    assert Decimal(r.json["entry"]["amount"]) == Decimal("19500")
    assert r.json["mpesa"]["label"] == "No payment found yet"
    assert Decimal(attendant.get("/api/expenses/feed-price?feed_type=starter").json["cost_per_bag"]) == 3900


def test_reverse_sale_restores_birds_and_releases_money(owner, batch):
    s = sale(owner, batch, "Buyer 1", 20, 350).json["entry"]
    assert owner.post(f"/api/sales/{s['id']}/reverse", {"reason": "Wrong batch"}).status_code == 200
    assert owner.get(f"/api/batches/{batch}/stock").json["alive"] == 306
    assert owner.get("/api/payments?status=unmatched").json[0]["amount"] == "7000.00"
    history = owner.get(f"/api/history/sale/{s['id']}").json
    assert [h["action"] for h in history] == ["reverse", "create"]

