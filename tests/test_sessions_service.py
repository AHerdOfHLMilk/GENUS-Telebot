from datetime import date, datetime, time

import pytest

from app.db.models import AttendanceStatus, Group, GroupKind, MemberStatus, ReasonStatus, SessionStatus, MemberRole
from app.services import members as members_service
from app.services import sessions as sessions_service
from tests.factories import make_attendance, make_member, make_rehearsal_session, make_section, make_semester


def test_create_semester_rejects_second_active(database_session, fixed_now):
    section_group = make_section(database_session)
    admin = make_member(database_session, section_group, role=MemberRole.ADMIN)
    sessions_service.create_semester(database_session, admin, "Sem 1", date(2026, 8, 1), date(2026, 12, 1))
    with pytest.raises(ValueError):
        sessions_service.create_semester(database_session, admin, "Sem 2", date(2027, 1, 1), date(2027, 5, 1))


def test_expected_members_whole_ensemble(database_session):
    section_group = make_section(database_session)
    member_a = make_member(database_session, section_group)
    member_b = make_member(database_session, section_group)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester, group=None)
    assert sorted(sessions_service.expected_member_ids(database_session, rehearsal_session)) == sorted([member_a.id, member_b.id])


def test_expected_members_section_scoped(database_session):
    guitar_one = make_section(database_session, name="Guitar 1")
    guitar_two = make_section(database_session, name="Guitar 2")
    member_in_scope = make_member(database_session, guitar_one)
    make_member(database_session, guitar_two)
    semester = make_semester(database_session)
    sectional = make_rehearsal_session(database_session, semester, group=guitar_one)
    assert sessions_service.expected_member_ids(database_session, sectional) == [member_in_scope.id]


def test_expected_members_custom_group(database_session, fixed_now):
    section_group = make_section(database_session)
    admin = make_member(database_session, section_group, role=MemberRole.ADMIN)
    chosen_member = make_member(database_session, section_group)
    make_member(database_session, section_group)
    custom_group = members_service.create_group(database_session, admin, "Chamber", GroupKind.CUSTOM)
    members_service.set_group_membership(database_session, admin, custom_group, [chosen_member.id])
    semester = make_semester(database_session)
    chamber_session = make_rehearsal_session(database_session, semester, group=custom_group)
    assert sessions_service.expected_member_ids(database_session, chamber_session) == [chosen_member.id]


def test_close_session_sweeps_no_shows(database_session):
    section_group = make_section(database_session)
    attending_member = make_member(database_session, section_group)
    missing_member = make_member(database_session, section_group)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester, status=SessionStatus.OPEN)
    make_attendance(
        database_session,
        rehearsal_session,
        attending_member,
        status=AttendanceStatus.PRESENT,
        reason_status=ReasonStatus.NONE,
    )
    created_records = sessions_service.close_session(database_session, rehearsal_session)
    assert rehearsal_session.status == SessionStatus.CLOSED
    assert len(created_records) == 1
    assert created_records[0].member_id == missing_member.id
    assert created_records[0].status == AttendanceStatus.ABSENT
    assert created_records[0].reason_status == ReasonStatus.UNEXCUSED


def test_open_and_close_due_lists(database_session):
    semester = make_semester(database_session)
    scheduled_session = make_rehearsal_session(
        database_session, semester, status=SessionStatus.SCHEDULED,
        session_date=date(2026, 8, 14), start_time=time(19, 0), end_time=time(22, 0),
    )
    before_window = datetime(2026, 8, 14, 18, 0)
    inside_window = datetime(2026, 8, 14, 18, 45)
    assert sessions_service.list_sessions_awaiting_open(database_session, before_window) == []
    assert sessions_service.list_sessions_awaiting_open(database_session, inside_window) == [scheduled_session]
    scheduled_session.status = SessionStatus.OPEN
    database_session.flush()
    assert sessions_service.list_sessions_awaiting_close(database_session, datetime(2026, 8, 14, 21, 0)) == []
    assert sessions_service.list_sessions_awaiting_close(database_session, datetime(2026, 8, 14, 22, 1)) == [scheduled_session]


def test_sessions_accepting_absence_includes_retro_window(database_session):
    section_group = make_section(database_session)
    member = make_member(database_session, section_group)
    semester = make_semester(database_session)
    closed_session = make_rehearsal_session(
        database_session, semester, status=SessionStatus.CLOSED,
        session_date=date(2026, 8, 14), end_time=time(22, 0),
    )
    inside_retro_window = datetime(2026, 8, 15, 20, 0)
    outside_retro_window = datetime(2026, 8, 15, 22, 1)
    assert sessions_service.sessions_accepting_absence_for_member(database_session, member, inside_retro_window) == [closed_session]
    assert sessions_service.sessions_accepting_absence_for_member(database_session, member, outside_retro_window) == []


def test_sessions_accepting_absence_at_exact_retro_deadline_is_included(database_session):
    section_group = make_section(database_session)
    member = make_member(database_session, section_group)
    semester = make_semester(database_session)
    closed_session = make_rehearsal_session(
        database_session, semester, status=SessionStatus.CLOSED,
        session_date=date(2026, 8, 14), end_time=time(22, 0),
    )
    exact_retro_deadline = datetime(2026, 8, 15, 22, 0)
    assert sessions_service.sessions_accepting_absence_for_member(database_session, member, exact_retro_deadline) == [closed_session]


def test_open_session_rejects_already_open_session(database_session):
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester, status=SessionStatus.OPEN)
    with pytest.raises(ValueError):
        sessions_service.open_session(database_session, rehearsal_session)


def test_open_session_succeeds_from_scheduled(database_session):
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester, status=SessionStatus.SCHEDULED)
    sessions_service.open_session(database_session, rehearsal_session)
    assert rehearsal_session.status == SessionStatus.OPEN


def test_close_session_rejects_scheduled_session(database_session):
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester, status=SessionStatus.SCHEDULED)
    with pytest.raises(ValueError):
        sessions_service.close_session(database_session, rehearsal_session)


def test_close_session_rejects_second_close(database_session):
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester, status=SessionStatus.OPEN)
    sessions_service.close_session(database_session, rehearsal_session)
    assert rehearsal_session.status == SessionStatus.CLOSED
    with pytest.raises(ValueError):
        sessions_service.close_session(database_session, rehearsal_session)


def test_expected_member_ids_rejects_unknown_group_kind(database_session):
    section_group = make_section(database_session)
    make_member(database_session, section_group)
    semester = make_semester(database_session)
    bogus_group = Group(name="Bogus", kind="bogus", active=True)
    database_session.add(bogus_group)
    database_session.flush()
    bogus_session = make_rehearsal_session(database_session, semester, group=bogus_group)
    with pytest.raises(ValueError):
        sessions_service.expected_member_ids(database_session, bogus_session)


def test_expected_members_whole_ensemble_excludes_pending(database_session):
    section_group = make_section(database_session)
    active_member = make_member(database_session, section_group)
    make_member(database_session, section_group, status=MemberStatus.PENDING)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester, group=None)
    assert sessions_service.expected_member_ids(database_session, rehearsal_session) == [active_member.id]


def test_expected_members_section_scoped_excludes_pending(database_session):
    section_group = make_section(database_session)
    active_member = make_member(database_session, section_group)
    make_member(database_session, section_group, status=MemberStatus.PENDING)
    semester = make_semester(database_session)
    sectional = make_rehearsal_session(database_session, semester, group=section_group)
    assert sessions_service.expected_member_ids(database_session, sectional) == [active_member.id]
