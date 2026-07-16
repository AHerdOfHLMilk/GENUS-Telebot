from app.bot.keyboards import session_choice_inline_keyboard
from app.bot.notifications import notify_approvers_of_reason
from app.db.models import AttendanceStatus, RehearsalSession
from app.services import members as members_service
from app.services.attendance import CheckinRejection, record_checkin, submit_late_reason
from app.services.sessions import list_open_sessions_for_member
from app.timeutil import now_singapore


def handle_location(database_session, telegram_client, member, location_payload):
    open_sessions = list_open_sessions_for_member(database_session, member)
    if len(open_sessions) == 0:
        telegram_client.send_message(
            chat_id=member.telegram_id,
            text="There's no session open for check-in right now.",
        )
        return
    latitude = location_payload["latitude"]
    longitude = location_payload["longitude"]
    horizontal_accuracy_m = location_payload.get("horizontal_accuracy")
    if len(open_sessions) == 1:
        _complete_checkin(database_session, telegram_client, member, open_sessions[0], latitude, longitude, horizontal_accuracy_m)
        return
    members_service.set_pending_action(database_session, member, {
        "kind": "choose_checkin_session",
        "latitude": latitude,
        "longitude": longitude,
        "horizontal_accuracy_m": horizontal_accuracy_m,
    })
    telegram_client.send_message(
        chat_id=member.telegram_id,
        text="Which session are you checking in for?",
        reply_markup=session_choice_inline_keyboard(open_sessions, "checkinsession"),
    )


def handle_checkin_session_choice(database_session, telegram_client, member, session_id, callback_query_id):
    pending_action = members_service.read_pending_action(member)
    telegram_client.answer_callback_query(callback_query_id)
    if pending_action is None or pending_action.get("kind") != "choose_checkin_session":
        return
    rehearsal_session = database_session.get(RehearsalSession, session_id)
    if rehearsal_session is None:
        telegram_client.answer_callback_query(callback_query_id, text="Session not found.")
        return
    members_service.set_pending_action(database_session, member, None)
    _complete_checkin(
        database_session,
        telegram_client,
        member,
        rehearsal_session,
        pending_action["latitude"],
        pending_action["longitude"],
        pending_action["horizontal_accuracy_m"],
    )


def _complete_checkin(database_session, telegram_client, member, rehearsal_session, latitude, longitude, horizontal_accuracy_m):
    try:
        attendance_record = record_checkin(
            database_session,
            member,
            rehearsal_session,
            latitude=latitude,
            longitude=longitude,
            horizontal_accuracy_m=horizontal_accuracy_m,
            checkin_time=now_singapore(),
        )
    except CheckinRejection as rejection:
        telegram_client.send_message(chat_id=member.telegram_id, text=rejection.user_message)
        return
    if attendance_record.status == AttendanceStatus.PRESENT:
        telegram_client.send_message(chat_id=member.telegram_id, text="✅ Marked present — see you inside!")
        return
    members_service.set_pending_action(database_session, member, {
        "kind": "awaiting_late_reason",
        "session_id": rehearsal_session.id,
    })
    telegram_client.send_message(
        chat_id=member.telegram_id,
        text="🕐 Marked late. Please reply with your reason.",
    )


def handle_late_reason(database_session, telegram_client, member, message_text):
    pending_action = members_service.read_pending_action(member)
    if pending_action is None or pending_action.get("kind") != "awaiting_late_reason":
        telegram_client.send_message(chat_id=member.telegram_id, text="Use the menu below.")
        return
    rehearsal_session = database_session.get(RehearsalSession, pending_action["session_id"])
    members_service.set_pending_action(database_session, member, None)
    try:
        attendance_record = submit_late_reason(
            database_session, member, rehearsal_session, message_text.strip(), now_singapore()
        )
    except CheckinRejection as rejection:
        telegram_client.send_message(chat_id=member.telegram_id, text=rejection.user_message)
        return
    notify_approvers_of_reason(database_session, telegram_client, attendance_record)
    telegram_client.send_message(
        chat_id=member.telegram_id,
        text="Reason recorded — it has been sent for vetting.",
    )
