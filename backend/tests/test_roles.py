from conftest import days_ago, stock_event


def test_attendant_never_sees_money(attendant, batch):
    cards = attendant.get("/api/batches").json
    assert cards and "money" not in cards[0]
    for url in ("/api/sales", "/api/payments", "/api/expenses", "/api/reports/pnl", "/api/audit"):
        assert attendant.get(url).status_code == 403, url
    dash = attendant.get("/api/dashboard").json
    assert "money" not in dash and "sales_by_week" not in dash


def test_attendant_cannot_reverse_or_see_closed(owner, attendant, batch):
    r = stock_event(attendant, batch, "death", 1, cause="disease")
    assert attendant.post(f"/api/stock-events/{r.json['entry']['id']}/reverse",
                          {"reason": "oops"}).status_code == 403
    assert owner.post(f"/api/batches/{batch}/close", {"reason": "Batch ended early"}).status_code == 200
    assert attendant.get(f"/api/batches/{batch}").status_code == 404
    assert stock_event(owner, batch, "death", 1, cause="disease").json["code"] == "batch_closed"
    assert owner.post(f"/api/batches/{batch}/reopen", {}).status_code == 400
    assert owner.post(f"/api/batches/{batch}/reopen", {"reason": "Closed by mistake"}).status_code == 200


def test_accountant_reads_but_never_writes(accountant, batch):
    assert accountant.get("/api/reports/weekly").status_code == 200
    assert accountant.get("/api/audit").status_code == 200
    assert stock_event(accountant, batch, "death", 1, cause="disease").status_code == 403
    assert accountant.post("/api/payments", {"amount": 5, "paid_on": days_ago(0)}).status_code == 403


def test_owner_manages_users(owner, attendant):
    r = owner.post("/api/users", {"phone": "0722000000", "full_name": "New Staff",
                                  "role": "attendant", "password": "abcdef"})
    assert r.status_code == 201
    assert attendant.get("/api/users").status_code == 403
    assert owner.patch(f"/api/users/{r.json['id']}", {"is_active": False}).json["is_active"] is False


def test_unauthenticated_is_rejected(app):
    r = app.test_client().get("/api/batches")
    assert r.status_code == 401 and r.json["error"] == "Sign in to continue."
