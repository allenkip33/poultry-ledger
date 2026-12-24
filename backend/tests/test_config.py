"""Signing keys and demo accounts must never be guessable on a live system."""
import pytest

from app import create_app
from app.config import DevConfig, ProdConfig

GOOD_KEY = "k" * 48


@pytest.fixture
def prod(monkeypatch):
    monkeypatch.setattr(ProdConfig, "SQLALCHEMY_DATABASE_URI", "sqlite:///:memory:")
    monkeypatch.setattr(ProdConfig, "SQLALCHEMY_ENGINE_OPTIONS", {})

    def build(secret=GOOD_KEY, jwt_secret=GOOD_KEY):
        monkeypatch.setattr(ProdConfig, "SECRET_KEY", secret)
        monkeypatch.setattr(ProdConfig, "JWT_SECRET_KEY", jwt_secret)
        return create_app("prod")
    return build


@pytest.mark.parametrize("key", [None, "", "dev-secret-change-me", "change-me-to-a-long-random-string", "short"])
def test_production_refuses_missing_or_public_keys(prod, key):
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        prod(secret=key)
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        prod(jwt_secret=key)


def test_production_starts_with_a_strong_key(prod):
    assert prod().test_client().get("/api/health").status_code == 200


def test_development_makes_its_own_private_key(monkeypatch, tmp_path):
    monkeypatch.setattr(DevConfig, "SECRET_KEY", None)
    monkeypatch.setattr(DevConfig, "JWT_SECRET_KEY", None)
    monkeypatch.setattr(DevConfig, "KEY_FILE", tmp_path / "instance" / "secret_key", raising=False)
    first = create_app("dev").config
    assert len(first["SECRET_KEY"]) >= 32
    assert first["JWT_SECRET_KEY"] == first["SECRET_KEY"]
    assert create_app("dev").config["SECRET_KEY"] == first["SECRET_KEY"], "sign-ins survive a restart"


def test_demo_accounts_cannot_be_loaded_in_production(prod):
    result = prod().test_cli_runner().invoke(args=["seed-demo"])
    assert result.exit_code != 0
    assert "production" in result.output
