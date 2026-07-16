from fastapi.testclient import TestClient

from app.db.models import MemberRole, ReasonStatus
from tests.factories import make_attendance, make_member, make_rehearsal_session, make_section, make_semester
from tests.test_web_home import _build_web_app, _login_as


def _setup_pending(session_factory):
    setup_session = session_factory()
    section_group = make_section(setup_session)
    section_leader = make_member(setup_session, section_group, role=MemberRole.SECTION_LEADER)
    member = make_member(setup_session, section_group, full_name="Lim Bee Hoon")
    semester = make_semester(setup_session)
    rehearsal_session = make_rehearsal_session(setup_session, semester)
    attendance_record = make_attendance(
        setup_session, rehearsal_session, member,
        reason="MC", reason_status=ReasonStatus.PENDING,
    )
    setup_session.commit()
    return section_leader, member, attendance_record


def test_member_cannot_open_vetting_queue():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    plain_member = make_member(setup_session, section_group)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, plain_member)
        response = test_client.get("/app/vetting")
    assert response.status_code == 403


def test_leader_sees_and_approves_pending_reason():
    application, session_factory = _build_web_app()
    section_leader, member, attendance_record = _setup_pending(session_factory)
    with TestClient(application) as test_client:
        _login_as(test_client, section_leader)
        queue_response = test_client.get("/app/vetting")
        assert "Lim Bee Hoon" in queue_response.text
        approve_response = test_client.post(f"/app/vetting/{attendance_record.id}/approve")
        assert approve_response.status_code == 200
    check_session = session_factory()
    from app.db.models import Attendance
    reloaded_record = check_session.get(Attendance, attendance_record.id)
    assert reloaded_record.reason_status == ReasonStatus.APPROVED
