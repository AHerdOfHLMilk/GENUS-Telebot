from datetime import date

from fastapi.testclient import TestClient

from app.db.models import MemberRole, MemberStatus, SemesterStatus
from tests.factories import make_member, make_section, make_semester
from tests.test_web_home import _build_web_app, _login_as


def test_member_cannot_open_admin_pages():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    plain_member = make_member(setup_session, section_group)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, plain_member)
        response = test_client.get("/app/admin/members")
    assert response.status_code == 403


def test_admin_approves_pending_member():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    pending_member = make_member(setup_session, section_group, status=MemberStatus.PENDING, full_name="New Kid")
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        page_response = test_client.get("/app/admin/members")
        assert "New Kid" in page_response.text
        approve_response = test_client.post(f"/app/admin/members/{pending_member.id}/approve")
        assert approve_response.status_code in (200, 303)
    check_session = session_factory()
    from app.db.models import Member
    reloaded_member = check_session.get(Member, pending_member.id)
    assert reloaded_member.status == MemberStatus.ACTIVE


def test_admin_creates_session_and_closes_semester_with_csv():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    semester = make_semester(setup_session)
    setup_session.commit()
    semester_id = semester.id
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        create_response = test_client.post("/app/admin/sessions", data={
            "title": "Weekly Rehearsal",
            "session_date": "2026-08-21",
            "start_time": "19:00",
            "end_time": "22:00",
            "group_id": "",
            "venue_name": "UCC",
            "venue_lat": "1.30684",
            "venue_lng": "103.77268",
            "radius_m": "150",
            "grace_minutes": "15",
        })
        assert create_response.status_code in (200, 303)
        export_response = test_client.get(f"/app/admin/semester/{semester_id}/export.csv")
        assert export_response.status_code == 200
        assert export_response.headers["content-type"].startswith("text/csv")
        assert export_response.text.startswith("Name,Section")
        close_response = test_client.post(f"/app/admin/semester/{semester_id}/close")
        assert close_response.status_code in (200, 303)
    check_session = session_factory()
    from app.db.models import Semester
    reloaded_semester = check_session.get(Semester, semester_id)
    assert reloaded_semester.status == SemesterStatus.CLOSED
