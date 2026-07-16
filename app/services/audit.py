import json

from app.db.models import AuditLog
from app.timeutil import now_singapore


def _serialize_payload(payload: dict | None) -> str | None:
    if payload is None:
        return None
    return json.dumps(payload)


def record_audit(
    database_session,
    actor_id: int | None,
    action: str,
    entity: str,
    entity_id: int | None,
    before_payload: dict | None,
    after_payload: dict | None,
) -> AuditLog:
    before_json = _serialize_payload(before_payload)
    after_json = _serialize_payload(after_payload)
    audit_entry = AuditLog(
        actor_id=actor_id,
        action=action,
        entity=entity,
        entity_id=entity_id,
        before_json=before_json,
        after_json=after_json,
        at=now_singapore(),
    )
    database_session.add(audit_entry)
    database_session.flush()
    return audit_entry
