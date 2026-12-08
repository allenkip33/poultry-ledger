from flask import request

from app.extensions import db


def body(schema_cls, partial: bool = False) -> dict:
    """Validate the JSON body; a ValidationError becomes a 400 with a message."""
    return schema_cls().load(request.get_json(silent=True) or {}, partial=partial)


def commit():
    db.session.commit()


def arg_bool(name: str):
    value = request.args.get(name)
    if value is None:
        return None
    return value.lower() in ("1", "true", "yes")
