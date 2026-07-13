from datetime import timedelta

from app.config import RETRO_REASON_WINDOW_HOURS, SESSION_AUTO_OPEN_MINUTES_BEFORE
from app.db.models import (
    Attendance,
    AttendanceSource,
    AttendanceStatus,
    Group,
    GroupKind,
    GroupMember,
    Member,
    MemberStatus,
    ReasonStatus,
    RehearsalSession,
    Semester,
    SemesterStatus,
    SessionStatus,
)
from app.services.audit import record_audit
from app.timeutil import combine_session_datetime


def create_semester(database_session, actor, name, start_date, end_date):
    active_semester = get_active_semester(database_session)
    if active_semester is not None:
        raise ValueError("an active semester already exists; close it first")
    new_semester = Semester(name=name, start_date=start_date, end_date=end_date, status=SemesterStatus.ACTIVE)
    database_session.add(new_semester)
    database_session.flush()
    record_audit(
        database_session,
        actor_id=actor.id,
        action="semester.create",
        entity="semester",
        entity_id=new_semester.id,
        before_payload=None,
        after_payload={"name": name},
    )
    return new_semester


def get_active_semester(database_session):
    return database_session.query(Semester).filter_by(status=SemesterStatus.ACTIVE).one_or_none()


def create_session(
    database_session,
    actor,
    semester,
    title,
    session_date,
    start_time,
    end_time,
    group_id,
    venue_name,
    venue_lat,
    venue_lng,
    radius_m,
    grace_minutes,
):
    new_session = RehearsalSession(
        semester_id=semester.id,
        title=title,
        session_date=session_date,
        start_time=start_time,
        end_time=end_time,
        group_id=group_id,
        venue_name=venue_name,
        venue_lat=venue_lat,
        venue_lng=venue_lng,
        radius_m=radius_m,
        grace_minutes=grace_minutes,
        status=SessionStatus.SCHEDULED,
    )
    database_session.add(new_session)
    database_session.flush()
    record_audit(
        database_session,
        actor_id=actor.id,
        action="session.create",
        entity="session",
        entity_id=new_session.id,
        before_payload=None,
        after_payload={"title": title, "date": str(session_date)},
    )
    return new_session


def expected_member_ids(database_session, rehearsal_session):
    active_members_query = database_session.query(Member).filter_by(status=MemberStatus.ACTIVE)
    if rehearsal_session.group_id is None:
        return [member.id for member in active_members_query.all()]
    target_group = database_session.get(Group, rehearsal_session.group_id)
    if target_group.kind == GroupKind.SECTION:
        section_members = active_members_query.filter_by(section_group_id=target_group.id).all()
        return [member.id for member in section_members]
    elif target_group.kind == GroupKind.CUSTOM:
        membership_rows = database_session.query(GroupMember).filter_by(group_id=target_group.id).all()
        member_ids_in_group = [row.member_id for row in membership_rows]
        group_members = active_members_query.filter(Member.id.in_(member_ids_in_group)).all()
        return [member.id for member in group_members]
    else:
        raise ValueError(f"unknown group kind: {target_group.kind}")


def open_session(database_session, rehearsal_session):
    if rehearsal_session.status != SessionStatus.SCHEDULED:
        raise ValueError("session is not scheduled")
    rehearsal_session.status = SessionStatus.OPEN
    database_session.flush()


def close_session(database_session, rehearsal_session):
    if rehearsal_session.status != SessionStatus.OPEN:
        raise ValueError("session is not open")
    rehearsal_session.status = SessionStatus.CLOSED
    existing_rows = database_session.query(Attendance).filter_by(session_id=rehearsal_session.id).all()
    member_ids_with_records = {row.member_id for row in existing_rows}
    created_records = []
    for member_id in expected_member_ids(database_session, rehearsal_session):
        if member_id in member_ids_with_records:
            continue
        auto_absent_record = Attendance(
            session_id=rehearsal_session.id,
            member_id=member_id,
            status=AttendanceStatus.ABSENT,
            reason_status=ReasonStatus.UNEXCUSED,
            source=AttendanceSource.AUTO,
        )
        database_session.add(auto_absent_record)
        created_records.append(auto_absent_record)
    database_session.flush()
    return created_records


def _session_start_datetime(rehearsal_session):
    return combine_session_datetime(rehearsal_session.session_date, rehearsal_session.start_time)


def _session_end_datetime(rehearsal_session):
    return combine_session_datetime(rehearsal_session.session_date, rehearsal_session.end_time)


def list_sessions_awaiting_open(database_session, current_time):
    scheduled_sessions = database_session.query(RehearsalSession).filter_by(status=SessionStatus.SCHEDULED).all()
    due_sessions = []
    for rehearsal_session in scheduled_sessions:
        auto_open_time = _session_start_datetime(rehearsal_session) - timedelta(minutes=SESSION_AUTO_OPEN_MINUTES_BEFORE)
        if auto_open_time <= current_time:
            due_sessions.append(rehearsal_session)
    return due_sessions


def list_sessions_awaiting_close(database_session, current_time):
    open_sessions = database_session.query(RehearsalSession).filter_by(status=SessionStatus.OPEN).all()
    due_sessions = []
    for rehearsal_session in open_sessions:
        if _session_end_datetime(rehearsal_session) <= current_time:
            due_sessions.append(rehearsal_session)
    return due_sessions


def list_open_sessions_for_member(database_session, member):
    open_sessions = database_session.query(RehearsalSession).filter_by(status=SessionStatus.OPEN).all()
    sessions_for_member = []
    for rehearsal_session in open_sessions:
        if member.id in expected_member_ids(database_session, rehearsal_session):
            sessions_for_member.append(rehearsal_session)
    return sessions_for_member


def sessions_accepting_absence_for_member(database_session, member, current_time):
    candidate_sessions = (
        database_session.query(RehearsalSession)
        .filter(RehearsalSession.status.in_([SessionStatus.SCHEDULED, SessionStatus.OPEN, SessionStatus.CLOSED]))
        .all()
    )
    accepting_sessions = []
    for rehearsal_session in candidate_sessions:
        if member.id not in expected_member_ids(database_session, rehearsal_session):
            continue
        if rehearsal_session.status == SessionStatus.CLOSED:
            retro_deadline = _session_end_datetime(rehearsal_session) + timedelta(hours=RETRO_REASON_WINDOW_HOURS)
            if current_time <= retro_deadline:
                accepting_sessions.append(rehearsal_session)
        else:
            accepting_sessions.append(rehearsal_session)
    return accepting_sessions
