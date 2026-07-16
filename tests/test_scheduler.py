from datetime import datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Attendance, Base, RehearsalSession, SessionStatus
from app.scheduler import run_session_transitions
from tests.factories import make_member, make_rehearsal_session, make_section, make_semester
from tests.helpers import RecordingTelegramClient
from tests.test_bot_registration import TEST_SETTINGS


def _build_shared_factory():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


def test_transitions_open_then_close(fixed_now):
    session_factory = _build_shared_factory()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    member = make_member(setup_session, section_group, telegram_id=600)
    semester = make_semester(setup_session)
    rehearsal_session = make_rehearsal_session(setup_session, semester, status=SessionStatus.SCHEDULED)
    setup_session.commit()
    rehearsal_session_id = rehearsal_session.id
    setup_session.close()
    recording_client = RecordingTelegramClient()

    fixed_now(datetime(2026, 8, 14, 18, 45))
    run_session_transitions(session_factory, recording_client, TEST_SETTINGS)
    check_session = session_factory()
    from app.db.models import RehearsalSession
    reloaded_session = check_session.get(RehearsalSession, rehearsal_session_id)
    assert reloaded_session.status == SessionStatus.OPEN
    check_session.close()
    prompt_messages = [payload for method, payload in recording_client.sent if method == "sendMessage" and payload.get("chat_id") == 600]
    assert len(prompt_messages) == 1

    fixed_now(datetime(2026, 8, 14, 22, 5))
    run_session_transitions(session_factory, recording_client, TEST_SETTINGS)
    check_session = session_factory()
    reloaded_session = check_session.get(RehearsalSession, rehearsal_session_id)
    assert reloaded_session.status == SessionStatus.CLOSED
    auto_absent_count = check_session.query(Attendance).count()
    assert auto_absent_count == 1
    check_session.close()


def test_partial_sweep_failure_keeps_committed_transitions(fixed_now, monkeypatch):
    import app.scheduler as scheduler_module

    session_factory = _build_shared_factory()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    make_member(setup_session, section_group, telegram_id=601)
    semester = make_semester(setup_session)
    rehearsal_session = make_rehearsal_session(setup_session, semester, status=SessionStatus.SCHEDULED)
    setup_session.commit()
    rehearsal_session_id = rehearsal_session.id
    setup_session.close()

    def exploding_prompt(database_session, telegram_client, settings, prompted_session):
        raise RuntimeError("prompt delivery blew up")

    monkeypatch.setattr(scheduler_module, "send_session_open_prompt", exploding_prompt)
    fixed_now(datetime(2026, 8, 14, 18, 45))
    try:
        scheduler_module.run_session_transitions(session_factory, RecordingTelegramClient(), TEST_SETTINGS)
    except RuntimeError:
        pass
    check_session = session_factory()
    reloaded_session = check_session.get(RehearsalSession, rehearsal_session_id)
    assert reloaded_session.status == SessionStatus.OPEN
    check_session.close()
