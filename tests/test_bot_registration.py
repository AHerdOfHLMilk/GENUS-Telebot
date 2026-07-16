from app.bot.dispatcher import handle_update
from app.config import Settings
from app.db.models import MemberStatus
from app.services import members as members_service
from tests.factories import make_member, make_section
from tests.helpers import RecordingTelegramClient

TEST_SETTINGS = Settings(
    bot_token="x",
    webhook_secret="hook",
    app_base_url="https://app.example",
    database_url="sqlite://",
    session_cookie_secret="cookiesecret",
    scheduler_enabled=False,
)


def _message_update(telegram_user_id, text):
    return {
        "update_id": 1,
        "message": {
            "message_id": 10,
            "from": {"id": telegram_user_id, "first_name": "Test"},
            "chat": {"id": telegram_user_id, "type": "private"},
            "text": text,
        },
    }


def _callback_update(telegram_user_id, callback_data):
    return {
        "update_id": 2,
        "callback_query": {
            "id": "cb1",
            "from": {"id": telegram_user_id, "first_name": "Test"},
            "message": {"message_id": 11, "chat": {"id": telegram_user_id, "type": "private"}},
            "data": callback_data,
        },
    }


def test_start_begins_registration(database_session):
    make_section(database_session)
    recording_client = RecordingTelegramClient()
    handle_update(database_session, recording_client, TEST_SETTINGS, _message_update(900, "/start"))
    created_member = members_service.get_member_by_telegram_id(database_session, 900)
    assert created_member is not None
    assert created_member.status == MemberStatus.PENDING
    first_method, first_payload = recording_client.sent[0]
    assert first_method == "sendMessage"
    assert "name" in first_payload["text"].lower()


def test_full_registration_flow_notifies_admins(database_session):
    section_group = make_section(database_session)
    from app.db.models import MemberRole
    admin = make_member(database_session, section_group, role=MemberRole.ADMIN, telegram_id=1)
    recording_client = RecordingTelegramClient()
    handle_update(database_session, recording_client, TEST_SETTINGS, _message_update(901, "/start"))
    handle_update(database_session, recording_client, TEST_SETTINGS, _message_update(901, "Tan Ah Kow"))
    handle_update(database_session, recording_client, TEST_SETTINGS, _callback_update(901, f"regsection:{section_group.id}"))
    registered_member = members_service.get_member_by_telegram_id(database_session, 901)
    assert registered_member.full_name == "Tan Ah Kow"
    assert registered_member.section_group_id == section_group.id
    admin_messages = [payload for method, payload in recording_client.sent if method == "sendMessage" and payload.get("chat_id") == 1]
    assert len(admin_messages) == 1


def test_unknown_user_prompted_to_start(database_session):
    recording_client = RecordingTelegramClient()
    handle_update(database_session, recording_client, TEST_SETTINGS, _message_update(902, "hello"))
    first_method, first_payload = recording_client.sent[0]
    assert "/start" in first_payload["text"]


def test_active_member_stale_section_callback_rejected(database_session):
    section_group = make_section(database_session)
    other_section_group = make_section(database_session, name="Guitar 2")
    active_member = make_member(database_session, section_group, telegram_id=903)
    recording_client = RecordingTelegramClient()
    handle_update(
        database_session,
        recording_client,
        TEST_SETTINGS,
        _callback_update(903, f"regsection:{other_section_group.id}"),
    )
    database_session.refresh(active_member)
    assert active_member.section_group_id == section_group.id
    last_method, last_payload = recording_client.sent[-1]
    assert last_method == "answerCallbackQuery"
    assert "already registered" in last_payload["text"].lower()


def test_pending_member_invalid_section_callback_rejected(database_session):
    section_group = make_section(database_session)
    recording_client = RecordingTelegramClient()
    handle_update(database_session, recording_client, TEST_SETTINGS, _message_update(906, "/start"))
    handle_update(database_session, recording_client, TEST_SETTINGS, _message_update(906, "Lim Ah Seng"))
    handle_update(database_session, recording_client, TEST_SETTINGS, _callback_update(906, "regsection:999999"))
    pending_member = members_service.get_member_by_telegram_id(database_session, 906)
    assert pending_member.section_group_id is None
    last_method, last_payload = recording_client.sent[-1]
    assert last_method == "answerCallbackQuery"
    assert "no longer available" in last_payload["text"].lower()
