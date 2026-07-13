from app.bot.dispatcher import handle_update
from app.db.models import MemberRole, ReasonStatus
from tests.factories import make_attendance, make_member, make_rehearsal_session, make_section, make_semester
from tests.helpers import RecordingTelegramClient
from tests.test_bot_registration import TEST_SETTINGS, _callback_update


def test_approve_callback_approves_and_notifies(database_session, fixed_now):
    section_group = make_section(database_session)
    section_leader = make_member(database_session, section_group, role=MemberRole.SECTION_LEADER, telegram_id=901)
    member = make_member(database_session, section_group, telegram_id=902)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester)
    attendance_record = make_attendance(
        database_session, rehearsal_session, member,
        reason="MC", reason_status=ReasonStatus.PENDING,
    )
    recording_client = RecordingTelegramClient()
    handle_update(
        database_session, recording_client, TEST_SETTINGS,
        _callback_update(901, f"vetapprove:{attendance_record.id}"),
    )
    assert attendance_record.reason_status == ReasonStatus.APPROVED
    member_messages = [payload for method, payload in recording_client.sent if method == "sendMessage" and payload.get("chat_id") == 902]
    assert "approved" in member_messages[0]["text"].lower()


def test_unauthorized_vet_callback_denied(database_session, fixed_now):
    section_group = make_section(database_session)
    member = make_member(database_session, section_group, telegram_id=903)
    bystander = make_member(database_session, section_group, telegram_id=904)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester)
    attendance_record = make_attendance(
        database_session, rehearsal_session, member,
        reason="MC", reason_status=ReasonStatus.PENDING,
    )
    recording_client = RecordingTelegramClient()
    handle_update(
        database_session, recording_client, TEST_SETTINGS,
        _callback_update(904, f"vetapprove:{attendance_record.id}"),
    )
    assert attendance_record.reason_status == ReasonStatus.PENDING
