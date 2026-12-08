import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


class BaseConfig:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-change-me")
    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY", SECRET_KEY)
    # Farm phones go offline for days; a short token would strand queued entries.
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(days=int(os.environ.get("TOKEN_DAYS", "7")))
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", f"sqlite:///{BASE_DIR / 'instance' / 'poultry.db'}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}
    JSON_SORT_KEYS = False

    # Business rules the owner may tune (spec section 9 open questions)
    MORTALITY_ALERT_PCT = float(os.environ.get("MORTALITY_ALERT_PCT", "2.0"))
    UNPAID_ALERT_DAYS = int(os.environ.get("UNPAID_ALERT_DAYS", "2"))

    # The React build (cd frontend && npm run build). In development use the
    # Vite dev server instead: npm run dev, which proxies /api here.
    FRONTEND_DIR = os.environ.get("FRONTEND_DIR", str(BASE_DIR.parent / "frontend" / "dist"))


class DevConfig(BaseConfig):
    DEBUG = True


class TestConfig(BaseConfig):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_ENGINE_OPTIONS = {}
    JWT_SECRET_KEY = "test-secret-key-at-least-32-bytes-long!!"
    PASSWORD_HASH_METHOD = "pbkdf2:sha256:1000"  # fast hashing for tests only


class ProdConfig(BaseConfig):
    DEBUG = False
