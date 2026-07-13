from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base
from app.main import create_app
from tests.helpers import RecordingTelegramClient
from tests.test_bot_registration import TEST_SETTINGS


def _build_test_app():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    recording_client = RecordingTelegramClient()
    application = create_app(
        settings=TEST_SETTINGS,
        session_factory=session_factory,
        telegram_client=recording_client,
    )
    return application, recording_client


def test_webhook_rejects_bad_secret():
    application, recording_client = _build_test_app()
    with TestClient(application) as test_client:
        response = test_client.post(
            "/webhook",
            json={"update_id": 1},
            headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
        )
    assert response.status_code == 403


def test_webhook_dispatches_start(database_session):
    application, recording_client = _build_test_app()
    start_update = {
        "update_id": 1,
        "message": {
            "message_id": 1,
            "from": {"id": 42, "first_name": "T"},
            "chat": {"id": 42, "type": "private"},
            "text": "/start",
        },
    }
    with TestClient(application) as test_client:
        response = test_client.post(
            "/webhook",
            json=start_update,
            headers={"X-Telegram-Bot-Api-Secret-Token": "hook"},
        )
    assert response.status_code == 200
    assert len(recording_client.sent) >= 1
