from datetime import datetime

from app.bot.dispatcher import handle_update
from app.db.models import Attendance, AttendanceStatus, MemberRole, ReasonStatus, SessionStatus
from app.services import members as members_service
from tests.factories import make_member, make_rehearsal_session, make_section, make_semester
from tests.helpers import RecordingTelegramClient
from tests.test_bot_registration import TEST_SETTINGS, _callback_update
from tests.test_bot_checkin import _text_update


def test_cant_attend_flow_records_absence(database_session, fixed_now):
    fixed_now(datetime(2026, 8, 14, 10, 0))
    section_group = make_section(database_session)
    section_leader = make_member(database_session, section_group, role=MemberRole.SECTION_LEADER, telegram_id=801)
    member = make_member(database_session, section_group, telegram_id=800)
    semester = make_semester(database_session)
    make_rehearsal_session(database_session, semester, status=SessionStatus.SCHEDULED)
    recording_client = RecordingTelegramClient()
    handle_update(database_session, recording_client, TEST_SETTINGS, _text_update(800, "❌ Can't attend"))
    handle_update(database_session, recording_client, TEST_SETTINGS, _text_update(800, "Fever, MC from UHC"))
    attendance_record = database_session.query(Attendance).one()
    assert attendance_record.status == AttendanceStatus.ABSENT
    assert attendance_record.reason_status == ReasonStatus.PENDING
    leader_messages = [payload for method, payload in recording_client.sent if method == "sendMessage" and payload.get("chat_id") == 801]
    assert len(leader_messages) == 1


def test_absence_session_choice_missing_session_answers_not_found(database_session, fixed_now):
    fixed_now(datetime(2026, 8, 14, 10, 0))
    section_group = make_section(database_session)
    member = make_member(database_session, section_group, telegram_id=803)
    recording_client = RecordingTelegramClient()
    handle_update(database_session, recording_client, TEST_SETTINGS, _callback_update(803, "absencesession:999999"))
    assert database_session.query(Attendance).count() == 0
    reloaded_member = members_service.get_member_by_telegram_id(database_session, 803)
    assert members_service.read_pending_action(reloaded_member) is None
    answer_calls = [payload for method, payload in recording_client.sent if method == "answerCallbackQuery"]
    assert any("session not found" in payload.get("text", "").lower() for payload in answer_calls)


def test_cant_attend_with_no_sessions(database_session, fixed_now):
    fixed_now(datetime(2026, 8, 14, 10, 0))
    section_group = make_section(database_session)
    make_member(database_session, section_group, telegram_id=802)
    recording_client = RecordingTelegramClient()
    handle_update(database_session, recording_client, TEST_SETTINGS, _text_update(802, "❌ Can't attend"))
    last_method, last_payload = recording_client.sent[-1]
    assert "no upcoming" in last_payload["text"].lower()
