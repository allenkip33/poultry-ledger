from flask import Blueprint, jsonify
from flask_jwt_extended import create_access_token
from sqlalchemy import select

from app.api import body, commit
from app.errors import ApiError
from app.extensions import db
from app.models.enums import Role
from app.models.user import User
from app.schemas import LoginIn, UserIn, UserPatch
from app.security import EVERYONE, OWNER, current_user, roles
from app.services.audit import audit
from app.utils import get_or_404

bp = Blueprint("auth", __name__)


def user_json(user: User) -> dict:
    return {"id": user.id, "name": user.full_name, "phone": user.phone, "role": user.role.value,
            "is_active": user.is_active, "sees_money": user.sees_money, "can_write": user.can_write}


@bp.post("/auth/login")
def login():
    data = body(LoginIn)
    user = db.session.execute(
        select(User).where(User.phone == data["phone"].strip())).scalar_one_or_none()
    if not user or not user.check_password(data["password"]):
        raise ApiError("That phone number and password do not match. Try again.", 401, "bad_login")
    if not user.is_active:
        raise ApiError("This account is disabled. Ask the owner.", 403, "forbidden")
    token = create_access_token(identity=str(user.id), additional_claims={"role": user.role.value})
    return jsonify(access_token=token, user=user_json(user))


@bp.get("/auth/me")
@roles(*EVERYONE)
def me():
    return jsonify(user_json(current_user))


@bp.get("/users")
@roles(OWNER)
def list_users():
    users = db.session.execute(select(User).order_by(User.full_name)).scalars()
    return jsonify([user_json(u) for u in users])


@bp.post("/users")
@roles(OWNER)
def create_user():
    data = body(UserIn)
    if db.session.execute(select(User.id).where(User.phone == data["phone"])).first():
        raise ApiError("A user with this phone number already exists.", 409, "duplicate_phone")
    user = User(phone=data["phone"], full_name=data["full_name"], role=Role(data["role"]))
    user.set_password(data["password"])
    db.session.add(user)
    db.session.flush()
    audit("user", user.id, "create", current_user.id, role=user.role.value)
    commit()
    return jsonify(user_json(user)), 201


@bp.patch("/users/<int:user_id>")
@roles(OWNER)
def update_user(user_id):
    user = get_or_404(User, user_id, "User")
    data = body(UserPatch, partial=True)
    if user.id == current_user.id and (data.get("is_active") is False or
                                       data.get("role", "owner") != "owner"):
        raise ApiError("You cannot disable your own account or remove your own owner role.")
    if "full_name" in data:
        user.full_name = data["full_name"]
    if "role" in data:
        user.role = Role(data["role"])
    if "is_active" in data:
        user.is_active = data["is_active"]
    if data.get("password"):
        user.set_password(data["password"])
    audit("user", user.id, "update", current_user.id,
          fields=[k for k in data if k != "password"] + (["password"] if "password" in data else []))
    commit()
    return jsonify(user_json(user))
