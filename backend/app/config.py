import os
import secrets
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


# Published in this repository, so anyone could use them to forge a sign-in.
PUBLIC_KEYS = {"dev-secret-change-me", "change-me-to-a-long-random-string"}
MIN_KEY_LENGTH = 32


def require_private_keys(config) -> None:
    """Stop a live system from starting with a missing, short or public key."""
    for name in ("SECRET_KEY", "JWT_SECRET_KEY"):
        key = config[name]
        if not key or key in PUBLIC_KEYS or len(key) < MIN_KEY_LENGTH:
            raise RuntimeError(
                f"Set {name} to a private random value of at least {MIN_KEY_LENGTH} characters. "
                'Make one with: python3 -c "import secrets; print(secrets.token_hex(32))"')


def local_key(path: Path) -> str:
    """A random key for this computer, kept so that sign-ins survive a restart."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            f.write(secrets.token_hex(32))
    except FileExistsError:
        pass
    return path.read_text().strip()


class BaseConfig:
    SECRET_KEY = os.environ.get("SECRET_KEY")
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
    KEY_FILE = BASE_DIR / "instance" / "secret_key"  # used when SECRET_KEY is not set


class TestConfig(BaseConfig):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_ENGINE_OPTIONS = {}
    SECRET_KEY = "test-secret-key-at-least-32-bytes-long!!"
    JWT_SECRET_KEY = "test-secret-key-at-least-32-bytes-long!!"
    PASSWORD_HASH_METHOD = "pbkdf2:sha256:1000"  # fast hashing for tests only


class ProdConfig(BaseConfig):
    DEBUG = False
    PRODUCTION = True
