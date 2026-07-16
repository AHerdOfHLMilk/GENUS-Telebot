from fastapi.testclient import TestClient

from app.db.models import MemberRole
from tests.factories import make_member, make_section, make_semester
from tests.test_web_home import _build_web_app, _login_as


def test_leader_stats_page_lists_section_members():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    section_leader = make_member(setup_session, section_group, role=MemberRole.SECTION_LEADER)
    make_member(setup_session, section_group, full_name="Lim Bee Hoon")
    make_semester(setup_session)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, section_leader)
        response = test_client.get("/app/stats")
    assert response.status_code == 200
    assert "Lim Bee Hoon" in response.text


def test_stats_chart_payload_escapes_hostile_member_name():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    section_leader = make_member(setup_session, section_group, role=MemberRole.SECTION_LEADER)
    make_member(setup_session, section_group, full_name='</script><script>alert(document.cookie)</script>')
    make_semester(setup_session)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, section_leader)
        response = test_client.get("/app/stats")
    assert response.status_code == 200
    assert "</script><script>alert(document.cookie)</script>" not in response.text


def test_stats_page_handles_sectionless_leader():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    section_leader = make_member(setup_session, section_group, role=MemberRole.SECTION_LEADER)
    section_leader.section_group_id = None
    make_semester(setup_session)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, section_leader)
        response = test_client.get("/app/stats")
    assert response.status_code == 200
