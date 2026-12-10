import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.models import AuditLog


def record(
    db: Session,
    action: str,
    entity: str,
    entity_id: uuid.UUID | str | None = None,
    user_id: uuid.UUID | None = None,
    ip: str | None = None,
    data: dict[str, Any] | None = None,
) -> None:
    """Acrescenta um evento ao audit_log; o commit fica a cargo de quem chama."""
    db.add(
        AuditLog(
            user_id=user_id,
            action=action,
            entity=entity,
            entity_id=str(entity_id) if entity_id else None,
            data=data,
            ip=ip,
        )
    )
