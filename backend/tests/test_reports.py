from app.cli import seed


def test_seed_dashboard_and_reports(app, owner):
    seed("x")  # the demo farm from spec section 8
    stock = owner.get("/api/batches/2026-B07/stock").json
    assert (stock["alive"], stock["dead"], stock["stolen"], stock["sold"]) == (108, 21, 7, 170)
    assert stock["gap"] == 0

    dash = owner.get("/api/dashboard").json
    assert dash["batch"]["code"] == "2026-B07"
    assert dash["money"]["sales_total"] == "62750.00"
    assert len(dash["mortality_grid"]["weeks"]) == 8 and len(dash["sales_by_week"]) == 8
    kinds = {i["kind"] for i in owner.get("/api/attention").json}
    assert {"theft_report", "unpaid", "no_batch", "duplicate", "mortality"} <= kinds
    assert len(dash["today"]) == 2

    for name in ("weekly", "pnl", "losses", "cashflow"):
        r = owner.get(f"/api/reports/{name}?batch=2026-B07")
        assert r.status_code == 200, name
        csv = owner.get(f"/api/reports/{name}?batch=2026-B07&format=csv")
        lines = csv.get_data(as_text=True).splitlines()
        assert lines[0].startswith("Poultry Ledger:") and "by Owner (owner)" in lines[1]
        assert lines[2] == "Filter: batch=2026-B07"
    pnl = owner.get("/api/reports/pnl?batch=2026-B07").json
    assert pnl["categories"][0]["category"] == "chicks"
    losses = owner.get("/api/reports/losses").json
    assert losses["by_cause"]["theft"] == 7 and sum(losses["by_cause"].values()) == 28

    results = owner.get("/api/search?q=QWE1A2").json
    assert any(r["type"] == "payment" for r in results)


def test_assign_batch_clears_no_batch_item(app, owner):
    seed("x")
    item = next(i for i in owner.get("/api/attention").json if i["kind"] == "no_batch")
    r = owner.post(f"/api/expenses/{item['fix']['expense_id']}/assign", {"batch": "2026-B07"})
    assert r.status_code == 200
    assert not [i for i in owner.get("/api/attention").json if i["kind"] == "no_batch"]
