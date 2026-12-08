from typing import Any, Dict, List, Optional

from sqlalchemy import select

from app.extensions import db
from app.models.ops import AuditLog
from app.models.user import User


def audit(entity: str, entity_id: int, action: str, user_id: Optional[int] = None,
          **details: Any) -> None:
    """Add a history row to the current transaction (committed with the change)."""
    clean = {k: (str(v) if v is not None and not isinstance(v, (int, bool, str, list, dict)) else v)
             for k, v in details.items()}
    db.session.add(AuditLog(entity=entity, entity_id=entity_id, action=action,
                            user_id=user_id, details=clean or None))


def history(entity: Optional[str] = None, entity_id: Optional[int] = None,
            limit: int = 200) -> List[Dict[str, Any]]:
    stmt = (select(AuditLog, User.full_name)
            .outerjoin(User, User.id == AuditLog.user_id)
            .order_by(AuditLog.at.desc(), AuditLog.id.desc())
            .limit(limit))
    if entity:
        stmt = stmt.where(AuditLog.entity == entity)
    if entity_id is not None:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    return [
        {"id": row.id, "at": row.at, "user": name, "entity": row.entity,
         "entity_id": row.entity_id, "action": row.action, "details": row.details or {}}
        for row, name in db.session.execute(stmt).all()
    ]
