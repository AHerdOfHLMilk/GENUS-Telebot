import dataclasses

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base
from app.main import create_app
from tests.helpers import RecordingTelegramClient
from tests.test_bot_registration import TEST_SETTINGS


def _build_test_session_factory():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


def test_create_app_raises_when_webhook_secret_missing_in_production():
    production_settings_missing_webhook_secret = dataclasses.replace(TEST_SETTINGS, webhook_secret="")
    with pytest.raises(RuntimeError):
        create_app(
            settings=production_settings_missing_webhook_secret,
            session_factory=_build_test_session_factory(),
            telegram_client=RecordingTelegramClient(),
        )


def test_create_app_raises_when_session_cookie_secret_missing_in_production():
    production_settings_missing_cookie_secret = dataclasses.replace(TEST_SETTINGS, session_cookie_secret="")
    with pytest.raises(RuntimeError):
        create_app(
            settings=production_settings_missing_cookie_secret,
            session_factory=_build_test_session_factory(),
            telegram_client=RecordingTelegramClient(),
        )


def test_create_app_allows_empty_secrets_when_not_production():
    non_production_settings = dataclasses.replace(
        TEST_SETTINGS, app_base_url="", webhook_secret="", session_cookie_secret=""
    )
    application = create_app(
        settings=non_production_settings,
        session_factory=_build_test_session_factory(),
        telegram_client=RecordingTelegramClient(),
    )
    assert application is not None
