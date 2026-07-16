from datetime import date

from app.db.models import AttendanceStatus, MemberStatus, ReasonStatus, SessionStatus
from app.services import stats as stats_service
from tests.factories import make_attendance, make_member, make_rehearsal_session, make_section, make_semester


def test_member_stats_counts_and_rate(database_session):
    section_group = make_section(database_session)
    member = make_member(database_session, section_group)
    semester = make_semester(database_session)
    first_session = make_rehearsal_session(database_session, semester, status=SessionStatus.CLOSED)
    second_session = make_rehearsal_session(database_session, semester, status=SessionStatus.CLOSED)
    third_session = make_rehearsal_session(database_session, semester, status=SessionStatus.CLOSED)
    make_attendance(database_session, first_session, member, status=AttendanceStatus.PRESENT, reason_status=ReasonStatus.NONE)
    make_attendance(database_session, second_session, member, status=AttendanceStatus.LATE, reason_status=ReasonStatus.APPROVED)
    make_attendance(database_session, third_session, member, status=AttendanceStatus.ABSENT, reason_status=ReasonStatus.UNEXCUSED)
    member_statistics = stats_service.member_stats(database_session, member, semester)
    assert member_statistics.num_present == 1
    assert member_statistics.num_late == 1
    assert member_statistics.num_absent_unexcused == 1
    assert member_statistics.num_expected == 3
    assert abs(member_statistics.attendance_rate - 2 / 3) < 0.001


def test_grid_data_shape(database_session):
    section_group = make_section(database_session)
    member = make_member(database_session, section_group)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester, status=SessionStatus.CLOSED)
    attendance_record = make_attendance(database_session, rehearsal_session, member, status=AttendanceStatus.PRESENT, reason_status=ReasonStatus.NONE)
    session_list, member_rows = stats_service.grid_data(database_session, semester, None)
    assert session_list == [rehearsal_session]
    grid_member, attendance_by_session_id = member_rows[0]
    assert grid_member.id == member.id
    assert attendance_by_session_id[rehearsal_session.id].id == attendance_record.id


def test_section_stats_returns_only_active_section_members_ordered_by_name(database_session):
    guitar_one = make_section(database_session, name="Guitar 1")
    guitar_two = make_section(database_session, name="Guitar 2")
    charlie_member = make_member(database_session, guitar_one, full_name="Charlie")
    alpha_member = make_member(database_session, guitar_one, full_name="Alpha")
    make_member(database_session, guitar_one, full_name="Removed Member", status=MemberStatus.REMOVED)
    make_member(database_session, guitar_two, full_name="Other Section Member")
    semester = make_semester(database_session)
    rows = stats_service.section_stats(database_session, guitar_one, semester)
    member_names_in_order = [member.full_name for member, member_statistics in rows]
    assert member_names_in_order == ["Alpha", "Charlie"]
    for member, member_statistics in rows:
        assert member.id in (alpha_member.id, charlie_member.id)
        assert isinstance(member_statistics, stats_service.MemberStats)


def test_grid_data_filters_by_section_group_and_includes_open_session(database_session):
    guitar_one = make_section(database_session, name="Guitar 1")
    guitar_two = make_section(database_session, name="Guitar 2")
    in_section_member = make_member(database_session, guitar_one, full_name="In Section")
    make_member(database_session, guitar_two, full_name="Other Section")
    semester = make_semester(database_session)
    open_session = make_rehearsal_session(database_session, semester, status=SessionStatus.OPEN)
    session_list, member_rows = stats_service.grid_data(database_session, semester, guitar_one)
    assert open_session in session_list
    member_ids_in_rows = [member.id for member, attendance_by_session_id in member_rows]
    assert member_ids_in_rows == [in_section_member.id]


# --- Task A / Change 3: most_recent_closed_session_record ---


def test_most_recent_closed_session_record_with_no_closed_sessions_returns_none(database_session):
    section_group = make_section(database_session)
    member = make_member(database_session, section_group)
    semester = make_semester(database_session)
    result = stats_service.most_recent_closed_session_record(database_session, member, semester)
    assert result is None


def test_most_recent_closed_session_record_returns_most_recent_session_and_record(database_session):
    section_group = make_section(database_session)
    member = make_member(database_session, section_group)
    semester = make_semester(database_session)
    earlier_session = make_rehearsal_session(
        database_session, semester, status=SessionStatus.CLOSED,
        session_date=date(2026, 8, 7),
    )
    later_session = make_rehearsal_session(
        database_session, semester, status=SessionStatus.CLOSED,
        session_date=date(2026, 8, 14),
    )
    make_attendance(database_session, earlier_session, member, status=AttendanceStatus.PRESENT, reason_status=ReasonStatus.NONE)
    later_attendance_record = make_attendance(
        database_session, later_session, member, status=AttendanceStatus.LATE, reason_status=ReasonStatus.UNEXCUSED,
    )
    result = stats_service.most_recent_closed_session_record(database_session, member, semester)
    assert result is not None
    rehearsal_session, attendance_record = result
    assert rehearsal_session.id == later_session.id
    assert attendance_record.id == later_attendance_record.id


def test_most_recent_closed_session_record_skips_sessions_member_not_expected_at(database_session):
    guitar_one = make_section(database_session, name="Guitar 1")
    guitar_two = make_section(database_session, name="Guitar 2")
    member = make_member(database_session, guitar_one)
    semester = make_semester(database_session)
    other_section_session = make_rehearsal_session(
        database_session, semester, group=guitar_two, status=SessionStatus.CLOSED,
        session_date=date(2026, 8, 14),
    )
    expected_session = make_rehearsal_session(
        database_session, semester, group=guitar_one, status=SessionStatus.CLOSED,
        session_date=date(2026, 8, 7),
    )
    expected_attendance_record = make_attendance(
        database_session, expected_session, member, status=AttendanceStatus.PRESENT, reason_status=ReasonStatus.NONE,
    )
    result = stats_service.most_recent_closed_session_record(database_session, member, semester)
    assert result is not None
    rehearsal_session, attendance_record = result
    assert rehearsal_session.id == expected_session.id
    assert attendance_record.id == expected_attendance_record.id
    assert other_section_session.id != rehearsal_session.id
