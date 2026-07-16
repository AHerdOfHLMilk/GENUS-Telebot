import json
from datetime import datetime

import pytest

from app.db.models import AttendanceSource, AttendanceStatus, AuditLog, MemberRole, ReasonStatus, SessionStatus
from app.services import attendance as attendance_service
from app.services.attendance import CheckinRejection
from app.services.geo import haversine_distance_meters
from tests.factories import make_attendance, make_member, make_rehearsal_session, make_section, make_semester

UCC_LAT = 1.30684
UCC_LNG = 103.77268
FAR_AWAY_LAT = 1.29639  # ~1.16 km away


def _setup_open_session(database_session):
    section_group = make_section(database_session)
    member = make_member(database_session, section_group)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester, status=SessionStatus.OPEN)
    return member, rehearsal_session


def test_checkin_on_time_is_present(database_session):
    member, rehearsal_session = _setup_open_session(database_session)
    attendance_record = attendance_service.record_checkin(
        database_session, member, rehearsal_session,
        latitude=UCC_LAT, longitude=UCC_LNG, horizontal_accuracy_m=20.0,
        checkin_time=datetime(2026, 8, 14, 19, 10),
    )
    assert attendance_record.status == AttendanceStatus.PRESENT
    assert attendance_record.reason_status == ReasonStatus.NONE


def test_checkin_after_grace_is_late(database_session):
    member, rehearsal_session = _setup_open_session(database_session)
    attendance_record = attendance_service.record_checkin(
        database_session, member, rehearsal_session,
        latitude=UCC_LAT, longitude=UCC_LNG, horizontal_accuracy_m=20.0,
        checkin_time=datetime(2026, 8, 14, 19, 16),
    )
    assert attendance_record.status == AttendanceStatus.LATE
    assert attendance_record.reason_status == ReasonStatus.UNEXCUSED


def test_checkin_out_of_radius_rejected(database_session):
    member, rehearsal_session = _setup_open_session(database_session)
    with pytest.raises(CheckinRejection):
        attendance_service.record_checkin(
            database_session, member, rehearsal_session,
            latitude=FAR_AWAY_LAT, longitude=UCC_LNG, horizontal_accuracy_m=20.0,
            checkin_time=datetime(2026, 8, 14, 19, 0),
        )


def test_checkin_poor_accuracy_rejected(database_session):
    member, rehearsal_session = _setup_open_session(database_session)
    with pytest.raises(CheckinRejection):
        attendance_service.record_checkin(
            database_session, member, rehearsal_session,
            latitude=UCC_LAT, longitude=UCC_LNG, horizontal_accuracy_m=250.0,
            checkin_time=datetime(2026, 8, 14, 19, 0),
        )


def test_declare_absence_before_session(database_session):
    member, rehearsal_session = _setup_open_session(database_session)
    attendance_record = attendance_service.declare_absence(
        database_session, member, rehearsal_session, "Down with flu, MC attached",
        declared_at=datetime(2026, 8, 14, 10, 0),
    )
    assert attendance_record.status == AttendanceStatus.ABSENT
    assert attendance_record.reason_status == ReasonStatus.PENDING


def test_retro_reason_upgrades_unexcused_within_window(database_session):
    member, rehearsal_session = _setup_open_session(database_session)
    rehearsal_session.status = SessionStatus.CLOSED
    make_attendance(database_session, rehearsal_session, member)  # auto absent unexcused
    attendance_record = attendance_service.declare_absence(
        database_session, member, rehearsal_session, "Was hospitalized",
        declared_at=datetime(2026, 8, 15, 12, 0),
    )
    assert attendance_record.reason_status == ReasonStatus.PENDING
    assert attendance_record.source == AttendanceSource.SELF


def test_retro_reason_outside_window_rejected(database_session):
    member, rehearsal_session = _setup_open_session(database_session)
    rehearsal_session.status = SessionStatus.CLOSED
    make_attendance(database_session, rehearsal_session, member)
    with pytest.raises(CheckinRejection):
        attendance_service.declare_absence(
            database_session, member, rehearsal_session, "Too late",
            declared_at=datetime(2026, 8, 15, 22, 1),
        )


def test_edit_attendance_requires_permission(database_session, fixed_now):
    guitar_one = make_section(database_session, name="Guitar 1")
    guitar_two = make_section(database_session, name="Guitar 2")
    other_section_leader = make_member(database_session, guitar_two, role=MemberRole.SECTION_LEADER)
    member = make_member(database_session, guitar_one)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester)
    attendance_record = make_attendance(database_session, rehearsal_session, member)
    with pytest.raises(PermissionError):
        attendance_service.edit_attendance(
            database_session, other_section_leader, attendance_record,
            AttendanceStatus.PRESENT, ReasonStatus.NONE, None,
        )


def test_edit_attendance_by_own_section_leader(database_session, fixed_now):
    guitar_one = make_section(database_session, name="Guitar 1")
    section_leader = make_member(database_session, guitar_one, role=MemberRole.SECTION_LEADER)
    member = make_member(database_session, guitar_one)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester)
    attendance_record = make_attendance(database_session, rehearsal_session, member)
    attendance_service.edit_attendance(
        database_session, section_leader, attendance_record,
        AttendanceStatus.PRESENT, ReasonStatus.NONE, None,
    )
    assert attendance_record.status == AttendanceStatus.PRESENT
    assert attendance_record.edited_by == section_leader.id
    assert attendance_record.source == AttendanceSource.MANUAL_EDIT


# --- Finding 1: section-less section leader must not edit a section-less member ---


def test_edit_attendance_rejects_when_both_actor_and_target_are_sectionless(database_session, fixed_now):
    guitar_one = make_section(database_session, name="Guitar 1")
    section_leader = make_member(database_session, guitar_one, role=MemberRole.SECTION_LEADER)
    section_leader.section_group_id = None
    database_session.flush()
    member = make_member(database_session, guitar_one)
    member.section_group_id = None
    database_session.flush()
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester)
    attendance_record = make_attendance(database_session, rehearsal_session, member)
    with pytest.raises(PermissionError):
        attendance_service.edit_attendance(
            database_session, section_leader, attendance_record,
            AttendanceStatus.PRESENT, ReasonStatus.NONE, None,
        )


# --- Finding 2: declare_absence must not downgrade a LATE row ---


def test_declare_absence_rejects_late_row(database_session):
    member, rehearsal_session = _setup_open_session(database_session)
    late_attendance_record = make_attendance(
        database_session, rehearsal_session, member,
        status=AttendanceStatus.LATE, reason_status=ReasonStatus.UNEXCUSED, source=AttendanceSource.SELF,
    )
    with pytest.raises(CheckinRejection):
        attendance_service.declare_absence(
            database_session, member, rehearsal_session, "Trying to downgrade my late check-in",
            declared_at=datetime(2026, 8, 14, 19, 30),
        )
    assert late_attendance_record.status == AttendanceStatus.LATE


# --- Finding 8: declare_absence must reject an existing PRESENT row ---


def test_declare_absence_rejects_present_row(database_session):
    member, rehearsal_session = _setup_open_session(database_session)
    present_attendance_record = make_attendance(
        database_session, rehearsal_session, member,
        status=AttendanceStatus.PRESENT, reason_status=ReasonStatus.NONE, source=AttendanceSource.SELF,
    )
    with pytest.raises(CheckinRejection):
        attendance_service.declare_absence(
            database_session, member, rehearsal_session, "Trying to downgrade my present check-in",
            declared_at=datetime(2026, 8, 14, 19, 30),
        )
    assert present_attendance_record.status == AttendanceStatus.PRESENT


# --- Finding 3: submit_late_reason coverage ---


def test_submit_late_reason_success(database_session):
    member, rehearsal_session = _setup_open_session(database_session)
    make_attendance(
        database_session, rehearsal_session, member,
        status=AttendanceStatus.LATE, reason_status=ReasonStatus.UNEXCUSED, source=AttendanceSource.SELF,
    )
    attendance_record = attendance_service.submit_late_reason(
        database_session, member, rehearsal_session, "Bus was late",
        submitted_at=datetime(2026, 8, 14, 19, 30),
    )
    assert attendance_record.reason == "Bus was late"
    assert attendance_record.reason_status == ReasonStatus.PENDING


def test_submit_late_reason_outside_window_rejected(database_session):
    member, rehearsal_session = _setup_open_session(database_session)
    rehearsal_session.status = SessionStatus.CLOSED
    make_attendance(
        database_session, rehearsal_session, member,
        status=AttendanceStatus.LATE, reason_status=ReasonStatus.UNEXCUSED, source=AttendanceSource.SELF,
    )
    with pytest.raises(CheckinRejection):
        attendance_service.submit_late_reason(
            database_session, member, rehearsal_session, "Too late",
            submitted_at=datetime(2026, 8, 15, 22, 1),
        )


def test_submit_late_reason_without_late_row_rejected(database_session):
    member, rehearsal_session = _setup_open_session(database_session)
    with pytest.raises(CheckinRejection):
        attendance_service.submit_late_reason(
            database_session, member, rehearsal_session, "No late record exists",
            submitted_at=datetime(2026, 8, 14, 19, 30),
        )


# --- Finding 4: record_checkin duplicate rejection ---


def test_record_checkin_duplicate_rejected(database_session):
    member, rehearsal_session = _setup_open_session(database_session)
    attendance_service.record_checkin(
        database_session, member, rehearsal_session,
        latitude=UCC_LAT, longitude=UCC_LNG, horizontal_accuracy_m=20.0,
        checkin_time=datetime(2026, 8, 14, 19, 10),
    )
    with pytest.raises(CheckinRejection):
        attendance_service.record_checkin(
            database_session, member, rehearsal_session,
            latitude=UCC_LAT, longitude=UCC_LNG, horizontal_accuracy_m=20.0,
            checkin_time=datetime(2026, 8, 14, 19, 12),
        )


# --- Finding 5: missing GPS accuracy must not block check-in ---


def test_checkin_with_none_accuracy_is_present(database_session):
    member, rehearsal_session = _setup_open_session(database_session)
    attendance_record = attendance_service.record_checkin(
        database_session, member, rehearsal_session,
        latitude=UCC_LAT, longitude=UCC_LNG, horizontal_accuracy_m=None,
        checkin_time=datetime(2026, 8, 14, 19, 10),
    )
    assert attendance_record.status == AttendanceStatus.PRESENT


# --- Finding 6: edit_attendance writes an AuditLog entry ---


def test_edit_attendance_writes_audit_log(database_session, fixed_now):
    guitar_one = make_section(database_session, name="Guitar 1")
    section_leader = make_member(database_session, guitar_one, role=MemberRole.SECTION_LEADER)
    member = make_member(database_session, guitar_one)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester)
    attendance_record = make_attendance(
        database_session, rehearsal_session, member,
        status=AttendanceStatus.ABSENT, reason_status=ReasonStatus.UNEXCUSED,
    )
    attendance_service.edit_attendance(
        database_session, section_leader, attendance_record,
        AttendanceStatus.PRESENT, ReasonStatus.NONE, None,
    )
    audit_entry = (
        database_session.query(AuditLog)
        .filter_by(action="attendance.edit", entity_id=attendance_record.id)
        .one()
    )
    before_payload = json.loads(audit_entry.before_json)
    after_payload = json.loads(audit_entry.after_json)
    assert before_payload["status"] == AttendanceStatus.ABSENT
    assert before_payload["reason_status"] == ReasonStatus.UNEXCUSED
    assert after_payload["status"] == AttendanceStatus.PRESENT
    assert after_payload["reason_status"] == ReasonStatus.NONE


# --- Finding 7: exact boundary conditions ---


def test_checkin_at_exact_grace_deadline_is_present(database_session):
    member, rehearsal_session = _setup_open_session(database_session)
    attendance_record = attendance_service.record_checkin(
        database_session, member, rehearsal_session,
        latitude=UCC_LAT, longitude=UCC_LNG, horizontal_accuracy_m=20.0,
        checkin_time=datetime(2026, 8, 14, 19, 15),
    )
    assert attendance_record.status == AttendanceStatus.PRESENT


def test_declare_absence_at_exact_window_deadline_is_accepted(database_session):
    member, rehearsal_session = _setup_open_session(database_session)
    rehearsal_session.status = SessionStatus.CLOSED
    make_attendance(database_session, rehearsal_session, member)
    attendance_record = attendance_service.declare_absence(
        database_session, member, rehearsal_session, "Right at the deadline",
        declared_at=datetime(2026, 8, 15, 22, 0),
    )
    assert attendance_record.reason_status == ReasonStatus.PENDING


# --- Coverage: declare_absence on a SCHEDULED session (advance declaration) ---


def test_declare_absence_on_scheduled_session_is_accepted(database_session):
    section_group = make_section(database_session)
    member = make_member(database_session, section_group)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester, status=SessionStatus.SCHEDULED)
    attendance_record = attendance_service.declare_absence(
        database_session, member, rehearsal_session, "Away on a school trip, declaring in advance",
        declared_at=datetime(2026, 8, 10, 9, 0),
    )
    assert attendance_record.status == AttendanceStatus.ABSENT
    assert attendance_record.reason_status == ReasonStatus.PENDING


# --- Coverage: exact GPS accuracy and radius boundaries ---


def test_checkin_at_exact_accuracy_gate_is_accepted(database_session):
    member, rehearsal_session = _setup_open_session(database_session)
    attendance_record = attendance_service.record_checkin(
        database_session, member, rehearsal_session,
        latitude=UCC_LAT, longitude=UCC_LNG, horizontal_accuracy_m=100.0,
        checkin_time=datetime(2026, 8, 14, 19, 10),
    )
    assert attendance_record.status == AttendanceStatus.PRESENT


def test_checkin_just_inside_radius_boundary_is_accepted(database_session):
    member, rehearsal_session = _setup_open_session(database_session)
    just_inside_lat = 1.30800
    distance_m = haversine_distance_meters(UCC_LAT, UCC_LNG, just_inside_lat, UCC_LNG)
    assert distance_m < rehearsal_session.radius_m
    attendance_record = attendance_service.record_checkin(
        database_session, member, rehearsal_session,
        latitude=just_inside_lat, longitude=UCC_LNG, horizontal_accuracy_m=20.0,
        checkin_time=datetime(2026, 8, 14, 19, 10),
    )
    assert attendance_record.status == AttendanceStatus.PRESENT


# --- Task A / Change 2: edit_attendance normalizes Present to clear reason fields ---


def test_edit_attendance_present_clears_reason_fields(database_session, fixed_now):
    guitar_one = make_section(database_session, name="Guitar 1")
    section_leader = make_member(database_session, guitar_one, role=MemberRole.SECTION_LEADER)
    member = make_member(database_session, guitar_one)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester)
    attendance_record = make_attendance(
        database_session, rehearsal_session, member,
        status=AttendanceStatus.ABSENT, reason_status=ReasonStatus.UNEXCUSED, reason="old reason",
    )
    attendance_service.edit_attendance(
        database_session, section_leader, attendance_record,
        AttendanceStatus.PRESENT, ReasonStatus.APPROVED, "some reason",
    )
    assert attendance_record.status == AttendanceStatus.PRESENT
    assert attendance_record.reason_status == ReasonStatus.NONE
    assert attendance_record.reason is None


# --- Coverage: edit_attendance sets edited_at to the current clock value ---


def test_edit_attendance_sets_edited_at(database_session, fixed_now):
    from tests.conftest import DEFAULT_FIXED_NOW
    guitar_one = make_section(database_session, name="Guitar 1")
    section_leader = make_member(database_session, guitar_one, role=MemberRole.SECTION_LEADER)
    member = make_member(database_session, guitar_one)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester)
    attendance_record = make_attendance(database_session, rehearsal_session, member)
    attendance_service.edit_attendance(
        database_session, section_leader, attendance_record,
        AttendanceStatus.PRESENT, ReasonStatus.NONE, None,
    )
    assert attendance_record.edited_at == DEFAULT_FIXED_NOW
