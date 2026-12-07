from flask import Flask, jsonify
from app.config import DevConfig, TestConfig, ProdConfig
from app.extensions import db, migrate, ma

CONFIGS = {"dev": DevConfig, "test": TestConfig, "prod": ProdConfig}


def create_app(config_name: str = "dev") -> Flask:
    app = Flask(__name__)
    app.config.from_object(CONFIGS[config_name])

    # --- extensions ---
    db.init_app(app)
    migrate.init_app(app, db)
    ma.init_app(app)

    # --- models must be imported before Alembic runs ---
    from app import models  # noqa: F401

    # --- blueprints (routes) ---
    from app.api.batches import bp as batches_bp
    app.register_blueprint(batches_bp, url_prefix="/api")

    # --- health check: proves the app boots ---
    @app.get("/api/health")
    def health():
        return jsonify(status="ok", service="poultry-ledger")

    return app