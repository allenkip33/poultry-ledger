from datetime import date, timedelta

import pytest

from app import create_app
from app.extensions import db as _db
from app.models.enums import Role
from app.models.user import User

PASSWORD = "secret123"


@pytest.fixture()
def app():
    app = create_app("test")
    with app.app_context():
        _db.create_all()
        for phone, name, role in [("0711000001", "Owner", Role.OWNER),
                                  ("0711000002", "Attendant", Role.ATTENDANT),
                                  ("0711000003", "Accountant", Role.ACCOUNTANT)]:
            u = User(phone=phone, full_name=name, role=role)
            u.set_password(PASSWORD)
            _db.session.add(u)
        _db.session.commit()
        yield app
        _db.session.remove()
        _db.drop_all()


class Api:
    """Thin JSON client signed in as one role."""

    def __init__(self, client, phone):
        self.client = client
        r = client.post("/api/auth/login", json={"phone": phone, "password": PASSWORD})
        assert r.status_code == 200, r.json
        self.headers = {"Authorization": f"Bearer {r.json['access_token']}"}

    def get(self, url, **kw):
        return self.client.get(url, headers=self.headers, **kw)

    def post(self, url, json=None):
        return self.client.post(url, json=json or {}, headers=self.headers)

    def put(self, url, json=None):
        return self.client.put(url, json=json or {}, headers=self.headers)

    def patch(self, url, json=None):
        return self.client.patch(url, json=json or {}, headers=self.headers)


@pytest.fixture()
def owner(app):
    return Api(app.test_client(), "0711000001")


@pytest.fixture()
def attendant(app):
    return Api(app.test_client(), "0711000002")


@pytest.fixture()
def accountant(app):
    return Api(app.test_client(), "0711000003")


TODAY = date.today()


def days_ago(n):
    return (TODAY - timedelta(days=n)).isoformat()


@pytest.fixture()
def batch(owner):
    r = owner.post("/api/batches", {"code": "2026-B07", "placed_on": days_ago(50),
                                    "chicks_received": 306, "cost_per_bird": 400,
                                    "target_price_per_bird": 400})
    assert r.status_code == 201, r.json
    return "2026-B07"


def stock_event(api, code, kind, count, when=None, **kw):
    return api.post(f"/api/batches/{code}/stock",
                    {"event_type": kind, "count": count, "occurred_on": when or days_ago(0), **kw})


def sale(api, code, buyer, birds, price, status="paid", **kw):
    return api.post("/api/sales", {"batch": code, "buyer_name": buyer, "birds": birds,
                                   "price_per_bird": price, "sold_on": kw.pop("when", days_ago(0)),
                                   "payment_status": status, **kw})
