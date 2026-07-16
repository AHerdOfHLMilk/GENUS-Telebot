from app.bot.handlers import absence, checkin, menu, registration, vetting
from app.services import members as members_service


def handle_update(database_session, telegram_client, settings, update):
    if "message" in update:
        _handle_message(database_session, telegram_client, settings, update["message"])
    elif "callback_query" in update:
        _handle_callback(database_session, telegram_client, settings, update["callback_query"])


def _handle_message(database_session, telegram_client, settings, message):
    telegram_user_id = message["from"]["id"]
    message_text = message.get("text", "")
    if message_text.startswith("/start"):
        registration.handle_start(database_session, telegram_client, settings, telegram_user_id)
        return
    member = members_service.get_member_by_telegram_id(database_session, telegram_user_id)
    if member is None:
        telegram_client.send_message(chat_id=telegram_user_id, text="Send /start to register.")
        return
    if "location" in message:
        checkin.handle_location(database_session, telegram_client, member, message["location"])
        return
    pending_action = members_service.read_pending_action(member)
    if pending_action is not None:
        pending_kind = pending_action["kind"]
        if pending_kind == "awaiting_full_name":
            registration.handle_full_name(database_session, telegram_client, member, message_text)
            return
        if pending_kind == "awaiting_absence_reason":
            absence.handle_absence_reason(database_session, telegram_client, member, message_text)
            return
        if pending_kind == "awaiting_late_reason":
            checkin.handle_late_reason(database_session, telegram_client, member, message_text)
            return
    if message_text == "❌ Can't attend":
        absence.handle_cant_attend(database_session, telegram_client, member)
        return
    if message_text == "📈 My stats":
        menu.handle_my_stats(database_session, telegram_client, member)
        return
    menu.handle_unknown(database_session, telegram_client, settings, member)


def _handle_callback(database_session, telegram_client, settings, callback_query):
    telegram_user_id = callback_query["from"]["id"]
    callback_data = callback_query.get("data", "")
    callback_query_id = callback_query["id"]
    member = members_service.get_member_by_telegram_id(database_session, telegram_user_id)
    if member is None:
        telegram_client.answer_callback_query(callback_query_id, text="Send /start to register.")
        return
    if callback_data.startswith("regsection:"):
        section_group_id = int(callback_data.split(":", 1)[1])
        registration.handle_section_choice(database_session, telegram_client, member, section_group_id, callback_query_id)
        return
    if callback_data.startswith("checkinsession:"):
        session_id = int(callback_data.split(":", 1)[1])
        checkin.handle_checkin_session_choice(database_session, telegram_client, member, session_id, callback_query_id)
        return
    if callback_data.startswith("absencesession:"):
        session_id = int(callback_data.split(":", 1)[1])
        absence.handle_absence_session_choice(database_session, telegram_client, member, session_id, callback_query_id)
        return
    if callback_data.startswith("vetapprove:"):
        attendance_id = int(callback_data.split(":", 1)[1])
        vetting.handle_vet_callback(database_session, telegram_client, member, attendance_id, "approve", callback_query_id)
        return
    if callback_data.startswith("vetreject:"):
        attendance_id = int(callback_data.split(":", 1)[1])
        vetting.handle_vet_callback(database_session, telegram_client, member, attendance_id, "reject", callback_query_id)
        return
    telegram_client.answer_callback_query(callback_query_id)
