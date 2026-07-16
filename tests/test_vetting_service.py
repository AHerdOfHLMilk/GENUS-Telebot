import pytest

from app.db.models import AuditLog, MemberRole, MemberStatus, ReasonStatus
from app.services import vetting as vetting_service
from tests.factories import make_attendance, make_member, make_rehearsal_session, make_section, make_semester


def _setup(database_session):
    section_group = make_section(database_session)
    section_leader = make_member(database_session, section_group, role=MemberRole.SECTION_LEADER)
    admin = make_member(database_session, section_group, role=MemberRole.ADMIN)
    member = make_member(database_session, section_group)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester)
    return section_group, section_leader, admin, member, rehearsal_session


def test_member_reason_routes_to_section_leader(database_session):
    section_group, section_leader, admin, member, rehearsal_session = _setup(database_session)
    approvers = vetting_service.resolve_approvers(database_session, member)
    assert [approver.id for approver in approvers] == [section_leader.id]


def test_section_leader_reason_routes_to_admins(database_session):
    section_group, section_leader, admin, member, rehearsal_session = _setup(database_session)
    approvers = vetting_service.resolve_approvers(database_session, section_leader)
    assert [approver.id for approver in approvers] == [admin.id]


def test_admin_reason_routes_to_their_section_leader(database_session):
    section_group, section_leader, admin, member, rehearsal_session = _setup(database_session)
    approvers = vetting_service.resolve_approvers(database_session, admin)
    assert [approver.id for approver in approvers] == [section_leader.id]


def test_vacant_section_falls_back_to_admins(database_session):
    section_group = make_section(database_session)
    other_section = make_section(database_session, name="Bass")
    admin = make_member(database_session, other_section, role=MemberRole.ADMIN)
    member = make_member(database_session, section_group)
    approvers = vetting_service.resolve_approvers(database_session, member)
    assert [approver.id for approver in approvers] == [admin.id]


def test_approve_flow_and_permissions(database_session, fixed_now):
    section_group, section_leader, admin, member, rehearsal_session = _setup(database_session)
    attendance_record = make_attendance(
        database_session, rehearsal_session, member,
        reason="MC", reason_status=ReasonStatus.PENDING,
    )
    unrelated_member = make_member(database_session, section_group)
    with pytest.raises(PermissionError):
        vetting_service.approve_reason(database_session, unrelated_member, attendance_record)
    vetting_service.approve_reason(database_session, section_leader, attendance_record)
    assert attendance_record.reason_status == ReasonStatus.APPROVED


def test_approve_requires_pending(database_session, fixed_now):
    section_group, section_leader, admin, member, rehearsal_session = _setup(database_session)
    attendance_record = make_attendance(
        database_session, rehearsal_session, member,
        reason_status=ReasonStatus.APPROVED,
    )
    with pytest.raises(ValueError):
        vetting_service.approve_reason(database_session, section_leader, attendance_record)


def test_list_pending_for_section_leader_excludes_own(database_session):
    section_group, section_leader, admin, member, rehearsal_session = _setup(database_session)
    member_row = make_attendance(
        database_session, rehearsal_session, member,
        reason="sick", reason_status=ReasonStatus.PENDING,
    )
    make_attendance(
        database_session, rehearsal_session, section_leader,
        reason="own reason", reason_status=ReasonStatus.PENDING,
    )
    pending_rows = vetting_service.list_pending_for_approver(database_session, section_leader)
    assert [row.id for row in pending_rows] == [member_row.id]


def test_admin_cannot_vet_own_reason(database_session, fixed_now):
    section_group = make_section(database_session)
    admin = make_member(database_session, section_group, role=MemberRole.ADMIN)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester)
    own_record = make_attendance(
        database_session, rehearsal_session, admin,
        reason="own MC", reason_status=ReasonStatus.PENDING,
    )
    with pytest.raises(PermissionError):
        vetting_service.approve_reason(database_session, admin, own_record)


def test_reject_flow_writes_audit(database_session, fixed_now):
    section_group = make_section(database_session)
    section_leader = make_member(database_session, section_group, role=MemberRole.SECTION_LEADER)
    member = make_member(database_session, section_group)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester)
    attendance_record = make_attendance(
        database_session, rehearsal_session, member,
        reason="weak excuse", reason_status=ReasonStatus.PENDING,
    )
    vetting_service.reject_reason(database_session, section_leader, attendance_record)
    assert attendance_record.reason_status == ReasonStatus.REJECTED
    audit_entry = database_session.query(AuditLog).filter_by(action="vetting.reject").one()
    assert audit_entry.actor_id == section_leader.id
    assert '"pending"' in audit_entry.before_json
    assert '"rejected"' in audit_entry.after_json


def test_approve_writes_audit(database_session, fixed_now):
    section_group = make_section(database_session)
    section_leader = make_member(database_session, section_group, role=MemberRole.SECTION_LEADER)
    member = make_member(database_session, section_group)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester)
    attendance_record = make_attendance(
        database_session, rehearsal_session, member,
        reason="MC", reason_status=ReasonStatus.PENDING,
    )
    vetting_service.approve_reason(database_session, section_leader, attendance_record)
    audit_entry = database_session.query(AuditLog).filter_by(action="vetting.approve").one()
    assert audit_entry.entity == "attendance"
    assert audit_entry.entity_id == attendance_record.id


def test_list_pending_for_admin_sees_all_sections(database_session):
    guitar_one = make_section(database_session, name="Guitar 1")
    guitar_two = make_section(database_session, name="Guitar 2")
    admin = make_member(database_session, guitar_one, role=MemberRole.ADMIN)
    member_one = make_member(database_session, guitar_one)
    member_two = make_member(database_session, guitar_two)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester)
    row_one = make_attendance(database_session, rehearsal_session, member_one, reason="a", reason_status=ReasonStatus.PENDING)
    row_two = make_attendance(database_session, rehearsal_session, member_two, reason="b", reason_status=ReasonStatus.PENDING)
    make_attendance(database_session, rehearsal_session, admin, reason="own", reason_status=ReasonStatus.PENDING)
    pending_rows = vetting_service.list_pending_for_approver(database_session, admin)
    assert sorted(row.id for row in pending_rows) == sorted([row_one.id, row_two.id])


def test_removed_admin_cannot_vet(database_session, fixed_now):
    section_group = make_section(database_session)
    removed_admin = make_member(database_session, section_group, role=MemberRole.ADMIN, status=MemberStatus.REMOVED)
    member = make_member(database_session, section_group)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester)
    attendance_record = make_attendance(
        database_session, rehearsal_session, member,
        reason="MC", reason_status=ReasonStatus.PENDING,
    )
    with pytest.raises(PermissionError):
        vetting_service.approve_reason(database_session, removed_admin, attendance_record)


def test_member_cannot_vet_own_reason(database_session):
    section_group = make_section(database_session)
    member = make_member(database_session, section_group)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester)
    own_record = make_attendance(
        database_session, rehearsal_session, member,
        reason="own", reason_status=ReasonStatus.PENDING,
    )
    with pytest.raises(PermissionError):
        vetting_service.approve_reason(database_session, member, own_record)
