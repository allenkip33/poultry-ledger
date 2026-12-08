import os

from app import create_app

# APP_CONFIG=prod for production (gunicorn wsgi:app); dev by default.
app = create_app(os.environ.get("APP_CONFIG", "dev"))
