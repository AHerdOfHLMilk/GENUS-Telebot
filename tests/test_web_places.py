from fastapi.testclient import TestClient

from app.db.models import MemberRole, SavedPlace
from tests.factories import make_member, make_section, make_semester
from tests.test_web_home import _build_web_app, _login_as


def test_member_cannot_open_admin_places_page():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    plain_member = make_member(setup_session, section_group)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, plain_member)
        response = test_client.get("/app/admin/places")
    assert response.status_code == 403


def test_admin_creates_saved_place_and_it_appears_on_places_page_and_sessions_dropdown():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    make_semester(setup_session)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        create_response = test_client.post("/app/admin/places", data={
            "name": "UCC",
            "latitude": "1.30684",
            "longitude": "103.77268",
        })
        assert create_response.status_code in (200, 303)

        places_page_response = test_client.get("/app/admin/places")
        assert places_page_response.status_code == 200
        assert "UCC" in places_page_response.text
        assert "onsubmit=\"return confirm('Delete this saved place?')\"" in places_page_response.text

        sessions_page_response = test_client.get("/app/admin/sessions")
        assert sessions_page_response.status_code == 200
        assert "UCC" in sessions_page_response.text
    check_session = session_factory()
    created_place = check_session.query(SavedPlace).filter_by(name="UCC").one_or_none()
    assert created_place is not None
    assert created_place.latitude == 1.30684
    assert created_place.longitude == 103.77268


def test_admin_deletes_saved_place():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    saved_place = SavedPlace(name="UCC", latitude=1.30684, longitude=103.77268)
    setup_session.add(saved_place)
    setup_session.flush()
    setup_session.commit()
    saved_place_id = saved_place.id
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        delete_response = test_client.post(f"/app/admin/places/{saved_place_id}/delete")
        assert delete_response.status_code in (200, 303)
    check_session = session_factory()
    reloaded_place = check_session.get(SavedPlace, saved_place_id)
    assert reloaded_place is None


def test_admin_delete_unknown_saved_place_returns_404():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        response = test_client.post("/app/admin/places/999/delete")
    assert response.status_code == 404


def test_admin_create_place_rejects_blank_name():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        response = test_client.post("/app/admin/places", data={
            "name": "   ",
            "latitude": "1.30684",
            "longitude": "103.77268",
        })
    assert response.status_code == 400
    check_session = session_factory()
    assert check_session.query(SavedPlace).count() == 0


def test_admin_places_page_shows_empty_state_when_none_saved():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        response = test_client.get("/app/admin/places")
    assert response.status_code == 200
    assert "No saved places yet." in response.text
