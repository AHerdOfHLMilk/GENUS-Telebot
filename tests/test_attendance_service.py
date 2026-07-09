from datetime import datetime

import pytest

from app.db.models import AttendanceSource, AttendanceStatus, MemberRole, ReasonStatus, SessionStatus
from app.services import attendance as attendance_service
from app.services.attendance import CheckinRejection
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
