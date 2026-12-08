from typing import Any, Dict, Optional

from flask import jsonify
from marshmallow import ValidationError
from werkzeug.exceptions import HTTPException


class ApiError(Exception):
    """An error with a message written for the person using the app:
    it states the problem and the fix (spec section 6)."""

    def __init__(self, message: str, status: int = 400, code: str = "invalid",
                 extra: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
        self.extra = extra or {}


def _first_message(messages) -> str:
    if isinstance(messages, dict):
        for value in messages.values():
            return _first_message(value)
    if isinstance(messages, list) and messages:
        return _first_message(messages[0])
    return str(messages)


def register_error_handlers(app) -> None:
    from app.extensions import db

    @app.errorhandler(ApiError)
    def api_error(err: ApiError):
        db.session.rollback()
        return jsonify(error=err.message, code=err.code, **err.extra), err.status

    @app.errorhandler(ValidationError)
    def validation_error(err: ValidationError):
        db.session.rollback()
        return jsonify(error=_first_message(err.messages), code="invalid", errors=err.messages), 400

    @app.errorhandler(HTTPException)
    def http_error(err: HTTPException):
        return jsonify(error=err.description, code=err.name.lower().replace(" ", "_")), err.code
