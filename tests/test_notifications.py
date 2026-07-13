from app.bot.notifications import notify_admins_of_registration
from app.bot.telegram import TelegramApiError
from app.db.models import MemberRole
from tests.factories import make_member, make_section
from tests.helpers import RecordingTelegramClient


class BlockingRecordingClient(RecordingTelegramClient):
    def __init__(self, blocked_chat_id):
        super().__init__()
        self.blocked_chat_id = blocked_chat_id

    def send_message(self, chat_id, text, reply_markup=None):
        if chat_id == self.blocked_chat_id:
            raise TelegramApiError("Forbidden: bot was blocked by the user")
        return super().send_message(chat_id, text, reply_markup=reply_markup)


def test_one_blocked_admin_does_not_starve_the_rest(database_session):
    section_group = make_section(database_session)
    blocked_admin = make_member(database_session, section_group, role=MemberRole.ADMIN, telegram_id=71)
    reachable_admin = make_member(database_session, section_group, role=MemberRole.ADMIN, telegram_id=72)
    new_member = make_member(database_session, section_group, full_name="New Kid")
    blocking_client = BlockingRecordingClient(blocked_chat_id=71)
    notify_admins_of_registration(database_session, blocking_client, new_member)
    delivered_chat_ids = [payload["chat_id"] for method, payload in blocking_client.sent if method == "sendMessage"]
    assert delivered_chat_ids == [72]
