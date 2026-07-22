from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import AttendanceStatus, Base, ReasonStatus, SessionStatus
from app.main import create_app
from app.web.auth import SESSION_COOKIE_NAME, create_session_cookie_value
from tests.factories import make_attendance, make_member, make_rehearsal_session, make_section, make_semester
from tests.helpers import RecordingTelegramClient
from tests.test_bot_registration import TEST_SETTINGS


def _build_web_app():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    application = create_app(
        settings=TEST_SETTINGS,
        session_factory=session_factory,
        telegram_client=RecordingTelegramClient(),
    )
    return application, session_factory


def _login_as(test_client, member):
    cookie_value = create_session_cookie_value(member.id, TEST_SETTINGS.session_cookie_secret)
    test_client.cookies.set(SESSION_COOKIE_NAME, cookie_value)


def test_home_unauthenticated_shows_login_page():
    application, session_factory = _build_web_app()
    with TestClient(application) as test_client:
        response = test_client.get("/app")
    assert response.status_code == 200
    assert "initData" in response.text


def test_home_authenticated_shows_member_name():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    member = make_member(setup_session, section_group, full_name="Tan Ah Kow")
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, member)
        response = test_client.get("/app")
    assert response.status_code == 200
    assert "Tan Ah Kow" in response.text


def test_member_nav_hides_admin_links():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    member = make_member(setup_session, section_group)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, member)
        response = test_client.get("/app")
    assert "/app/vetting" not in response.text
    assert "/app/admin" not in response.text


# --- Task A / Change 3: home page labels + most recent rehearsal ---


def test_home_shows_completed_rehearsal_count_and_most_recent_status():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    member = make_member(setup_session, section_group)
    semester = make_semester(setup_session)
    make_rehearsal_session(setup_session, semester, status=SessionStatus.CLOSED, session_date=date(2026, 8, 7))
    later_session = make_rehearsal_session(setup_session, semester, status=SessionStatus.CLOSED, session_date=date(2026, 8, 14))
    make_attendance(
        setup_session, later_session, member,
        status=AttendanceStatus.LATE, reason_status=ReasonStatus.UNEXCUSED,
    )
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, member)
        response = test_client.get("/app")
    assert response.status_code == 200
    assert "completed rehearsal" in response.text
    assert "2026-08-14" in response.text
    assert "Late" in response.text


def test_home_shows_emoji_for_absent_no_record():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    member = make_member(setup_session, section_group)
    semester = make_semester(setup_session)
    make_rehearsal_session(setup_session, semester, status=SessionStatus.CLOSED, session_date=date(2026, 8, 7))
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, member)
        response = test_client.get("/app")
    assert response.status_code == 200
    assert "❌ Absent (no record)" in response.text


def test_home_shows_none_completed_yet_when_no_closed_sessions():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    member = make_member(setup_session, section_group)
    make_semester(setup_session)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, member)
        response = test_client.get("/app")
    assert response.status_code == 200
    assert "none completed yet" in response.text
