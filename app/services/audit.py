import json

from app.db.models import AuditLog
from app.timeutil import now_singapore


def record_audit(database_session, actor_id, action, entity, entity_id, before_payload, after_payload):
    if before_payload is None:
        before_json = None
    else:
        before_json = json.dumps(before_payload)
    if after_payload is None:
        after_json = None
    else:
        after_json = json.dumps(after_payload)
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
