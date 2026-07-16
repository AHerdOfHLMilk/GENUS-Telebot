from datetime import datetime

from app.bot.dispatcher import handle_update
from app.db.models import Attendance, AttendanceStatus, MemberRole, ReasonStatus, SessionStatus
from tests.factories import make_member, make_rehearsal_session, make_section, make_semester
from tests.helpers import RecordingTelegramClient
from tests.test_bot_registration import TEST_SETTINGS

UCC_LAT = 1.30684
UCC_LNG = 103.77268


def _location_update(telegram_user_id, latitude, longitude, horizontal_accuracy=20.0):
    location_payload = {"latitude": latitude, "longitude": longitude}
    if horizontal_accuracy is not None:
        location_payload["horizontal_accuracy"] = horizontal_accuracy
    return {
        "update_id": 3,
        "message": {
            "message_id": 12,
            "from": {"id": telegram_user_id, "first_name": "Test"},
            "chat": {"id": telegram_user_id, "type": "private"},
            "location": location_payload,
        },
    }


def _text_update(telegram_user_id, text):
    return {
        "update_id": 4,
        "message": {
            "message_id": 13,
            "from": {"id": telegram_user_id, "first_name": "Test"},
            "chat": {"id": telegram_user_id, "type": "private"},
            "text": text,
        },
    }


def test_on_time_checkin_marks_present(database_session, fixed_now):
    fixed_now(datetime(2026, 8, 14, 19, 5))
    section_group = make_section(database_session)
    member = make_member(database_session, section_group, telegram_id=700)
    semester = make_semester(database_session)
    make_rehearsal_session(database_session, semester, status=SessionStatus.OPEN)
    recording_client = RecordingTelegramClient()
    handle_update(database_session, recording_client, TEST_SETTINGS, _location_update(700, UCC_LAT, UCC_LNG))
    attendance_record = database_session.query(Attendance).one()
    assert attendance_record.status == AttendanceStatus.PRESENT
    last_method, last_payload = recording_client.sent[-1]
    assert "present" in last_payload["text"].lower()


def test_late_checkin_asks_for_reason_then_routes_it(database_session, fixed_now):
    fixed_now(datetime(2026, 8, 14, 19, 45))
    section_group = make_section(database_session)
    section_leader = make_member(database_session, section_group, role=MemberRole.SECTION_LEADER, telegram_id=701)
    member = make_member(database_session, section_group, telegram_id=702)
    semester = make_semester(database_session)
    make_rehearsal_session(database_session, semester, status=SessionStatus.OPEN)
    recording_client = RecordingTelegramClient()
    handle_update(database_session, recording_client, TEST_SETTINGS, _location_update(702, UCC_LAT, UCC_LNG))
    attendance_record = database_session.query(Attendance).one()
    assert attendance_record.status == AttendanceStatus.LATE
    handle_update(database_session, recording_client, TEST_SETTINGS, _text_update(702, "MRT breakdown"))
    database_session.refresh(attendance_record)
    assert attendance_record.reason_status == ReasonStatus.PENDING
    leader_messages = [payload for method, payload in recording_client.sent if method == "sendMessage" and payload.get("chat_id") == 701]
    assert len(leader_messages) == 1


def test_out_of_radius_rejected_no_record(database_session, fixed_now):
    fixed_now(datetime(2026, 8, 14, 19, 5))
    section_group = make_section(database_session)
    make_member(database_session, section_group, telegram_id=703)
    semester = make_semester(database_session)
    make_rehearsal_session(database_session, semester, status=SessionStatus.OPEN)
    recording_client = RecordingTelegramClient()
    handle_update(database_session, recording_client, TEST_SETTINGS, _location_update(703, 1.29639, UCC_LNG))
    assert database_session.query(Attendance).count() == 0
    last_method, last_payload = recording_client.sent[-1]
    assert "venue" in last_payload["text"].lower()


def test_checkin_session_choice_missing_session_answers_not_found(database_session, fixed_now):
    fixed_now(datetime(2026, 8, 14, 19, 5))
    section_group = make_section(database_session)
    member = make_member(database_session, section_group, telegram_id=705)
    from tests.test_bot_registration import _callback_update
    from app.services import members as members_service
    members_service.set_pending_action(database_session, member, {
        "kind": "choose_checkin_session",
        "latitude": UCC_LAT,
        "longitude": UCC_LNG,
        "horizontal_accuracy_m": 20.0,
    })
    recording_client = RecordingTelegramClient()
    handle_update(database_session, recording_client, TEST_SETTINGS, _callback_update(705, "checkinsession:999999"))
    assert database_session.query(Attendance).count() == 0
    answer_calls = [payload for method, payload in recording_client.sent if method == "answerCallbackQuery"]
    assert any("session not found" in payload.get("text", "").lower() for payload in answer_calls)


def test_two_open_sessions_asks_which(database_session, fixed_now):
    fixed_now(datetime(2026, 8, 14, 19, 5))
    section_group = make_section(database_session)
    make_member(database_session, section_group, telegram_id=704)
    semester = make_semester(database_session)
    make_rehearsal_session(database_session, semester, status=SessionStatus.OPEN, title="Full Rehearsal")
    make_rehearsal_session(database_session, semester, status=SessionStatus.OPEN, title="Sectional")
    recording_client = RecordingTelegramClient()
    handle_update(database_session, recording_client, TEST_SETTINGS, _location_update(704, UCC_LAT, UCC_LNG))
    assert database_session.query(Attendance).count() == 0
    last_method, last_payload = recording_client.sent[-1]
    assert "inline_keyboard" in last_payload["reply_markup"]
