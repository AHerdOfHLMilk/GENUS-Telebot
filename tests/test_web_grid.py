from fastapi.testclient import TestClient

from app.db.models import Attendance, AttendanceStatus, MemberRole, ReasonStatus, SessionStatus
from tests.factories import make_attendance, make_member, make_rehearsal_session, make_section, make_semester
from tests.test_web_home import _build_web_app, _login_as


def test_leader_grid_shows_own_section_and_edits_cell():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    section_leader = make_member(setup_session, section_group, role=MemberRole.SECTION_LEADER)
    member = make_member(setup_session, section_group, full_name="Lim Bee Hoon")
    semester = make_semester(setup_session)
    rehearsal_session = make_rehearsal_session(setup_session, semester, status=SessionStatus.CLOSED)
    attendance_record = make_attendance(setup_session, rehearsal_session, member)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, section_leader)
        grid_response = test_client.get("/app/grid")
        assert "Lim Bee Hoon" in grid_response.text
        edit_response = test_client.post(
            f"/app/grid/cell/{attendance_record.id}",
            data={"status": "present", "reason_status": "none", "reason": ""},
        )
        assert edit_response.status_code == 200
    check_session = session_factory()
    reloaded_record = check_session.get(Attendance, attendance_record.id)
    assert reloaded_record.status == AttendanceStatus.PRESENT


def test_leader_cannot_edit_other_section():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    guitar_one = make_section(setup_session, name="Guitar 1")
    guitar_two = make_section(setup_session, name="Guitar 2")
    other_leader = make_member(setup_session, guitar_two, role=MemberRole.SECTION_LEADER)
    member = make_member(setup_session, guitar_one)
    semester = make_semester(setup_session)
    rehearsal_session = make_rehearsal_session(setup_session, semester, status=SessionStatus.CLOSED)
    attendance_record = make_attendance(setup_session, rehearsal_session, member)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, other_leader)
        edit_response = test_client.post(
            f"/app/grid/cell/{attendance_record.id}",
            data={"status": "present", "reason_status": "none", "reason": ""},
        )
    assert edit_response.status_code == 403


def test_leader_cannot_open_other_sections_edit_form():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    guitar_one = make_section(setup_session, name="Guitar 1")
    guitar_two = make_section(setup_session, name="Guitar 2")
    other_leader = make_member(setup_session, guitar_two, role=MemberRole.SECTION_LEADER)
    member = make_member(setup_session, guitar_one)
    semester = make_semester(setup_session)
    rehearsal_session = make_rehearsal_session(setup_session, semester, status=SessionStatus.CLOSED)
    attendance_record = make_attendance(setup_session, rehearsal_session, member, reason="private medical reason")
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, other_leader)
        form_response = test_client.get(f"/app/grid/cell/{attendance_record.id}/edit")
    assert form_response.status_code == 403
    assert "private medical reason" not in form_response.text


def test_cell_update_present_clears_reason_fields():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    section_leader = make_member(setup_session, section_group, role=MemberRole.SECTION_LEADER)
    member = make_member(setup_session, section_group)
    semester = make_semester(setup_session)
    rehearsal_session = make_rehearsal_session(setup_session, semester, status=SessionStatus.CLOSED)
    attendance_record = make_attendance(
        setup_session, rehearsal_session, member,
        status=AttendanceStatus.ABSENT, reason_status=ReasonStatus.UNEXCUSED, reason="old reason",
    )
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, section_leader)
        update_response = test_client.post(
            f"/app/grid/cell/{attendance_record.id}",
            data={"status": "present", "reason_status": "approved", "reason": "late note"},
        )
    assert update_response.status_code == 200
    check_session = session_factory()
    reloaded_record = check_session.get(Attendance, attendance_record.id)
    assert reloaded_record.status == AttendanceStatus.PRESENT
    assert reloaded_record.reason_status == ReasonStatus.NONE
    assert reloaded_record.reason is None


def test_cell_edit_form_caches_reason_for_restore_after_present_toggle():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    section_leader = make_member(setup_session, section_group, role=MemberRole.SECTION_LEADER)
    member = make_member(setup_session, section_group)
    semester = make_semester(setup_session)
    rehearsal_session = make_rehearsal_session(setup_session, semester, status=SessionStatus.CLOSED)
    attendance_record = make_attendance(
        setup_session, rehearsal_session, member,
        status=AttendanceStatus.ABSENT, reason_status=ReasonStatus.UNEXCUSED, reason="old reason",
    )
    setup_session.commit()
    attendance_record_id = attendance_record.id
    with TestClient(application) as test_client:
        _login_as(test_client, section_leader)
        form_response = test_client.get(f"/app/grid/cell/{attendance_record_id}/edit")
    assert form_response.status_code == 200
    assert f'var cachedReasonStatus{attendance_record_id} = "unexcused";' in form_response.text
    assert f'var cachedReason{attendance_record_id} = "old reason";' in form_response.text
    assert f"reasonStatusSelect.value = cachedReasonStatus{attendance_record_id};" in form_response.text
    assert f"reasonInput.value = cachedReason{attendance_record_id};" in form_response.text
    assert "disabled" not in form_response.text


def test_cell_update_rejects_unknown_status():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    section_leader = make_member(setup_session, section_group, role=MemberRole.SECTION_LEADER)
    member = make_member(setup_session, section_group)
    semester = make_semester(setup_session)
    rehearsal_session = make_rehearsal_session(setup_session, semester, status=SessionStatus.CLOSED)
    attendance_record = make_attendance(setup_session, rehearsal_session, member)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, section_leader)
        update_response = test_client.post(
            f"/app/grid/cell/{attendance_record.id}",
            data={"status": "banana", "reason_status": "none", "reason": ""},
        )
    assert update_response.status_code == 400
    check_session = session_factory()
    reloaded_record = check_session.get(Attendance, attendance_record.id)
    assert reloaded_record.status != "banana"
