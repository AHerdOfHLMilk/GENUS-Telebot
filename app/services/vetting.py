from app.db.models import Attendance, Member, MemberRole, MemberStatus, ReasonStatus
from app.services.audit import record_audit
from app.services.members import find_section_leader, list_admins


def resolve_approvers(database_session, submitting_member):
    if submitting_member.role == MemberRole.SECTION_LEADER:
        return list_admins(database_session)
    section_leader = None
    if submitting_member.section_group_id is not None:
        section_leader = find_section_leader(database_session, submitting_member.section_group_id)
    if section_leader is None or section_leader.id == submitting_member.id:
        return list_admins(database_session)
    return [section_leader]


def can_vet(database_session, actor, attendance_record):
    if actor.status != MemberStatus.ACTIVE:
        return False
    if attendance_record.member_id == actor.id:
        return False
    if actor.role == MemberRole.ADMIN:
        return True
    target_member = database_session.get(Member, attendance_record.member_id)
    approvers = resolve_approvers(database_session, target_member)
    approver_ids = [approver.id for approver in approvers]
    return actor.id in approver_ids


def _apply_vet_decision(database_session, actor, attendance_record, new_reason_status, audit_action):
    if not can_vet(database_session, actor, attendance_record):
        raise PermissionError("not allowed to vet this reason")
    if attendance_record.reason_status != ReasonStatus.PENDING:
        raise ValueError("reason is not pending")
    previous_reason_status = attendance_record.reason_status
    attendance_record.reason_status = new_reason_status
    database_session.flush()
    record_audit(
        database_session,
        actor_id=actor.id,
        action=audit_action,
        entity="attendance",
        entity_id=attendance_record.id,
        before_payload={"reason_status": previous_reason_status},
        after_payload={"reason_status": new_reason_status},
    )


def approve_reason(database_session, actor, attendance_record):
    _apply_vet_decision(database_session, actor, attendance_record, ReasonStatus.APPROVED, "vetting.approve")


def reject_reason(database_session, actor, attendance_record):
    _apply_vet_decision(database_session, actor, attendance_record, ReasonStatus.REJECTED, "vetting.reject")


def list_pending_for_approver(database_session, approver):
    pending_rows = database_session.query(Attendance).filter_by(reason_status=ReasonStatus.PENDING).all()
    rows_for_approver = []
    for attendance_record in pending_rows:
        if attendance_record.member_id == approver.id:
            continue
        if approver.role == MemberRole.ADMIN:
            rows_for_approver.append(attendance_record)
            continue
        target_member = database_session.get(Member, attendance_record.member_id)
        if (
            approver.role == MemberRole.SECTION_LEADER
            and approver.section_group_id == target_member.section_group_id
        ):
            rows_for_approver.append(attendance_record)
    return rows_for_approver
