from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from flask import Flask, jsonify, send_from_directory
from flask.json.provider import DefaultJSONProvider

from app.config import DevConfig, ProdConfig, TestConfig, local_key, require_private_keys
from app.extensions import db, jwt, ma, migrate

CONFIGS = {"dev": DevConfig, "test": TestConfig, "prod": ProdConfig}


class LedgerJSON(DefaultJSONProvider):
    """ISO dates instead of Flask's HTTP-date format; money as exact strings."""

    @staticmethod
    def default(o):
        if isinstance(o, datetime):
            return o.isoformat()
        if isinstance(o, date):
            return o.isoformat()
        if isinstance(o, Decimal):
            return str(o)
        return DefaultJSONProvider.default(o)


def create_app(config_name: str = "dev") -> Flask:
    app = Flask(__name__, static_folder=None)
    app.config.from_object(CONFIGS[config_name])
    if config_name == "prod":
        require_private_keys(app.config)
    elif not app.config["SECRET_KEY"]:
        app.config["SECRET_KEY"] = local_key(app.config["KEY_FILE"])
    app.config["JWT_SECRET_KEY"] = app.config["JWT_SECRET_KEY"] or app.config["SECRET_KEY"]
    app.json = LedgerJSON(app)

    db.init_app(app)
    migrate.init_app(app, db)
    ma.init_app(app)
    jwt.init_app(app)

    from app import models, security  # noqa: F401  (models for Alembic; JWT loaders)
    from app.errors import register_error_handlers
    register_error_handlers(app)

    from app.api.auth import bp as auth_bp
    from app.api.batches import bp as batches_bp
    from app.api.insights import bp as insights_bp
    from app.api.money import bp as money_bp
    for bp in (auth_bp, batches_bp, money_bp, insights_bp):
        app.register_blueprint(bp, url_prefix="/api")

    @app.get("/api/health")
    def health():
        return jsonify(status="ok", service="poultry-ledger")

    _serve_frontend(app)

    from app.cli import register_cli
    register_cli(app)
    return app


def _serve_frontend(app: Flask) -> None:
    """Serve the mobile web app from the same origin as the API (no CORS)."""
    root = Path(app.config["FRONTEND_DIR"])
    if not root.is_dir():
        return

    @app.get("/")
    def index():
        response = send_from_directory(root, "index.html")
        response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/<path:filename>")
    def frontend_file(filename):
        response = send_from_directory(root, filename)
        if filename in ("sw.js", "manifest.webmanifest"):
            response.headers["Cache-Control"] = "no-cache"
        return response
