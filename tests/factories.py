from datetime import date, time

from app.db.models import (
    Attendance,
    AttendanceSource,
    AttendanceStatus,
    Group,
    GroupKind,
    Member,
    MemberRole,
    MemberStatus,
    ReasonStatus,
    RehearsalSession,
    Semester,
    SemesterStatus,
    SessionStatus,
)

_next_telegram_id = [1000]


def make_section(database_session, name="Guitar 1"):
    section_group = Group(name=name, kind=GroupKind.SECTION, active=True)
    database_session.add(section_group)
    database_session.flush()
    return section_group


def make_member(
    database_session,
    section_group,
    telegram_id=None,
    full_name="Test Member",
    role=MemberRole.MEMBER,
    status=MemberStatus.ACTIVE,
):
    if telegram_id is None:
        _next_telegram_id[0] += 1
        telegram_id = _next_telegram_id[0]
    member = Member(
        telegram_id=telegram_id,
        full_name=full_name,
        role=role,
        section_group_id=section_group.id,
        status=status,
    )
    database_session.add(member)
    database_session.flush()
    return member


def make_semester(database_session, name="AY26/27 Sem 1", status=SemesterStatus.ACTIVE):
    semester = Semester(
        name=name,
        start_date=date(2026, 8, 1),
        end_date=date(2026, 12, 1),
        status=status,
    )
    database_session.add(semester)
    database_session.flush()
    return semester


def make_rehearsal_session(
    database_session,
    semester,
    group=None,
    title="Weekly Rehearsal",
    session_date=date(2026, 8, 14),
    start_time=time(19, 0),
    end_time=time(22, 0),
    status=SessionStatus.OPEN,
    venue_lat=1.30684,
    venue_lng=103.77268,
    radius_m=150,
    grace_minutes=15,
):
    if group is None:
        group_id = None
    else:
        group_id = group.id
    rehearsal_session = RehearsalSession(
        semester_id=semester.id,
        title=title,
        session_date=session_date,
        start_time=start_time,
        end_time=end_time,
        group_id=group_id,
        venue_name="UCC Rehearsal Room",
        venue_lat=venue_lat,
        venue_lng=venue_lng,
        radius_m=radius_m,
        grace_minutes=grace_minutes,
        status=status,
    )
    database_session.add(rehearsal_session)
    database_session.flush()
    return rehearsal_session


def make_attendance(
    database_session,
    rehearsal_session,
    member,
    status=AttendanceStatus.ABSENT,
    reason=None,
    reason_status=ReasonStatus.UNEXCUSED,
    source=AttendanceSource.AUTO,
):
    attendance_record = Attendance(
        session_id=rehearsal_session.id,
        member_id=member.id,
        status=status,
        reason=reason,
        reason_status=reason_status,
        source=source,
    )
    database_session.add(attendance_record)
    database_session.flush()
    return attendance_record
