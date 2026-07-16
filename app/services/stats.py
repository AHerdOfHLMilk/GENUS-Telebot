from dataclasses import dataclass

from app.db.models import Attendance, AttendanceStatus, Member, MemberStatus, ReasonStatus, RehearsalSession, SessionStatus
from app.services.sessions import expected_member_ids


@dataclass
class MemberStats:
    num_present: int
    num_late: int
    num_absent_excused: int
    num_absent_unexcused: int
    num_expected: int
    attendance_rate: float


def _closed_sessions(database_session, semester):
    return (
        database_session.query(RehearsalSession)
        .filter_by(semester_id=semester.id, status=SessionStatus.CLOSED)
        .order_by(RehearsalSession.session_date, RehearsalSession.start_time)
        .all()
    )


def member_stats(database_session, member, semester):
    num_present = 0
    num_late = 0
    num_absent_excused = 0
    num_absent_unexcused = 0
    num_expected = 0
    for rehearsal_session in _closed_sessions(database_session, semester):
        if member.id not in expected_member_ids(database_session, rehearsal_session):
            continue
        num_expected += 1
        attendance_record = (
            database_session.query(Attendance)
            .filter_by(session_id=rehearsal_session.id, member_id=member.id)
            .one_or_none()
        )
        if attendance_record is None:
            num_absent_unexcused += 1
            continue
        if attendance_record.status == AttendanceStatus.PRESENT:
            num_present += 1
        elif attendance_record.status == AttendanceStatus.LATE:
            num_late += 1
        elif attendance_record.reason_status == ReasonStatus.APPROVED:
            num_absent_excused += 1
        else:
            num_absent_unexcused += 1
    if num_expected == 0:
        attendance_rate = 0.0
    else:
        attendance_rate = (num_present + num_late) / num_expected
    return MemberStats(
        num_present=num_present,
        num_late=num_late,
        num_absent_excused=num_absent_excused,
        num_absent_unexcused=num_absent_unexcused,
        num_expected=num_expected,
        attendance_rate=attendance_rate,
    )


def most_recent_closed_session_record(database_session, member, semester):
    for rehearsal_session in reversed(_closed_sessions(database_session, semester)):
        if member.id not in expected_member_ids(database_session, rehearsal_session):
            continue
        attendance_record = (
            database_session.query(Attendance)
            .filter_by(session_id=rehearsal_session.id, member_id=member.id)
            .one_or_none()
        )
        return rehearsal_session, attendance_record
    return None


def section_stats(database_session, section_group, semester):
    section_members = (
        database_session.query(Member)
        .filter_by(section_group_id=section_group.id, status=MemberStatus.ACTIVE)
        .order_by(Member.full_name)
        .all()
    )
    rows = []
    for member in section_members:
        rows.append((member, member_stats(database_session, member, semester)))
    return rows


def grid_data(database_session, semester, section_group):
    session_list = (
        database_session.query(RehearsalSession)
        .filter(
            RehearsalSession.semester_id == semester.id,
            RehearsalSession.status.in_([SessionStatus.OPEN, SessionStatus.CLOSED]),
        )
        .order_by(RehearsalSession.session_date, RehearsalSession.start_time)
        .all()
    )
    members_query = database_session.query(Member).filter_by(status=MemberStatus.ACTIVE)
    if section_group is not None:
        members_query = members_query.filter_by(section_group_id=section_group.id)
    member_rows = []
    for member in members_query.order_by(Member.full_name).all():
        attendance_by_session_id = {}
        member_attendance_rows = (
            database_session.query(Attendance).filter_by(member_id=member.id).all()
        )
        for attendance_record in member_attendance_rows:
            attendance_by_session_id[attendance_record.session_id] = attendance_record
        member_rows.append((member, attendance_by_session_id))
    return session_list, member_rows
