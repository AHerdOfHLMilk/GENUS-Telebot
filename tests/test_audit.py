from app.db.models import AuditLog
from app.services.audit import record_audit
from tests.factories import make_section, make_member


def test_record_audit_serializes_payloads(database_session, fixed_now):
    section_group = make_section(database_session)
    actor = make_member(database_session, section_group)
    audit_entry = record_audit(
        database_session,
        actor_id=actor.id,
        action="attendance.edit",
        entity="attendance",
        entity_id=42,
        before_payload={"status": "absent"},
        after_payload={"status": "present"},
    )
    database_session.flush()
    stored_entry = database_session.get(AuditLog, audit_entry.id)
    assert stored_entry.before_json == '{"status": "absent"}'
    assert stored_entry.after_json == '{"status": "present"}'
    assert stored_entry.at.year == 2026


def test_record_audit_stores_null_when_both_payloads_none(database_session, fixed_now):
    section_group = make_section(database_session)
    actor = make_member(database_session, section_group)
    audit_entry = record_audit(
        database_session,
        actor_id=actor.id,
        action="semester.create",
        entity="semester",
        entity_id=None,
        before_payload=None,
        after_payload=None,
    )
    stored_entry = database_session.get(AuditLog, audit_entry.id)
    assert stored_entry.before_json is None
    assert stored_entry.after_json is None
