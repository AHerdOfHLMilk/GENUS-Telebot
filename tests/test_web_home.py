from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base
from app.main import create_app
from app.web.auth import SESSION_COOKIE_NAME, create_session_cookie_value
from tests.factories import make_member, make_section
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
