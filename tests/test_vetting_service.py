import pytest

from app.db.models import MemberRole, ReasonStatus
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
