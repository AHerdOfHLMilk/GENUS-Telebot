from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base

DEFAULT_FIXED_NOW = datetime(2026, 8, 14, 19, 0)

# Modules that do `from app.timeutil import now_singapore` get their own
# reference; patch every known importer so the frozen clock is universal.
MODULES_USING_NOW = [
    "app.timeutil",
    "app.services.audit",
    "app.services.attendance",
    "app.bot.handlers.checkin",
    "app.bot.handlers.absence",
    "app.scheduler",
]


@pytest.fixture
def database_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    active_session = session_factory()
    yield active_session
    active_session.close()
    engine.dispose()


@pytest.fixture
def fixed_now(monkeypatch):
    state = {"value": DEFAULT_FIXED_NOW}

    def frozen_now_singapore():
        return state["value"]

    import importlib

    for module_name in MODULES_USING_NOW:
        module = importlib.import_module(module_name)
        if hasattr(module, "now_singapore"):
            monkeypatch.setattr(module, "now_singapore", frozen_now_singapore)

    def set_fixed_now(new_datetime):
        state["value"] = new_datetime

    return set_fixed_now
