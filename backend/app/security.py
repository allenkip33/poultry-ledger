from functools import wraps

from flask import jsonify
from typing import Optional

from flask_jwt_extended import current_user, jwt_required

from app.errors import ApiError
from app.extensions import db, jwt
from app.models.enums import Role
from app.models.user import User

OWNER = Role.OWNER
ATTENDANT = Role.ATTENDANT
ACCOUNTANT = Role.ACCOUNTANT
WRITERS = (OWNER, ATTENDANT)
EVERYONE = (OWNER, ATTENDANT, ACCOUNTANT)
MONEY_READERS = (OWNER, ACCOUNTANT)


@jwt.user_lookup_loader
def _load_user(_header, payload) -> Optional[User]:
    return db.session.get(User, int(payload["sub"]))


def _unauthorized(message: str):
    return jsonify(error=message, code="unauthorized"), 401


@jwt.user_lookup_error_loader
def _user_missing(_header, _payload):
    return _unauthorized("Your account no longer exists. Sign in again.")


@jwt.unauthorized_loader
def _no_token(_reason):
    return _unauthorized("Sign in to continue.")


@jwt.invalid_token_loader
def _bad_token(_reason):
    return _unauthorized("Your session is not valid. Sign in again.")


@jwt.expired_token_loader
def _expired_token(_header, _payload):
    return _unauthorized("Your session has expired. Sign in again.")


def roles(*allowed: Role):
    """Require a signed-in, active user holding one of the given roles."""

    def decorator(fn):
        @wraps(fn)
        @jwt_required()
        def wrapper(*args, **kwargs):
            user = current_user
            if not user.is_active:
                raise ApiError("This account is disabled. Ask the owner.", 403, "forbidden")
            if user.role not in allowed:
                raise ApiError("Your role cannot do this.", 403, "forbidden")
            return fn(*args, **kwargs)

        return wrapper

    return decorator


__all__ = ["roles", "current_user", "OWNER", "ATTENDANT", "ACCOUNTANT", "WRITERS",
           "EVERYONE", "MONEY_READERS"]
