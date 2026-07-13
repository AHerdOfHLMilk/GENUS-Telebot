from app.db.models import AttendanceStatus, ReasonStatus, SessionStatus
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
