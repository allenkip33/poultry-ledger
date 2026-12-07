import os
from pathlib import Path
from dotenv import load_dotenv  # <--- ADD THIS

# Load the .env file from the backend folder
load_dotenv(Path(__file__).resolve().parent.parent / ".env") 

BASE_DIR = Path(__file__).resolve().parent.parent


class BaseConfig:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-change-me")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", f"sqlite:///{BASE_DIR / 'instance' / 'poultry.db'}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # Numeric comes back from SQLite as float by default — force Decimal
    SQLALCHEMY_ENGINE_OPTIONS = {}


class DevConfig(BaseConfig):
    DEBUG = True


class TestConfig(BaseConfig):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"


class ProdConfig(BaseConfig):
    DEBUG = False