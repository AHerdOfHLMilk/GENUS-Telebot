from app.bot.keyboards import session_choice_inline_keyboard
from app.bot.notifications import notify_approvers_of_reason
from app.db.models import RehearsalSession
from app.services import members as members_service
from app.services.attendance import CheckinRejection, declare_absence
from app.services.sessions import sessions_accepting_absence_for_member
from app.timeutil import now_singapore


def handle_cant_attend(database_session, telegram_client, member):
    accepting_sessions = sessions_accepting_absence_for_member(database_session, member, now_singapore())
    if len(accepting_sessions) == 0:
        telegram_client.send_message(
            chat_id=member.telegram_id,
            text="No upcoming sessions to declare absence for.",
        )
        return
    if len(accepting_sessions) == 1:
        members_service.set_pending_action(database_session, member, {
            "kind": "awaiting_absence_reason",
            "session_id": accepting_sessions[0].id,
        })
        telegram_client.send_message(
            chat_id=member.telegram_id,
            text=f"Declaring absence for {accepting_sessions[0].title} {accepting_sessions[0].session_date}. What's your reason?",
        )
        return
    telegram_client.send_message(
        chat_id=member.telegram_id,
        text="Which session can't you attend?",
        reply_markup=session_choice_inline_keyboard(accepting_sessions, "absencesession"),
    )


def handle_absence_session_choice(database_session, telegram_client, member, session_id, callback_query_id):
    telegram_client.answer_callback_query(callback_query_id)
    rehearsal_session = database_session.get(RehearsalSession, session_id)
    if rehearsal_session is None:
        telegram_client.answer_callback_query(callback_query_id, text="Session not found.")
        return
    members_service.set_pending_action(database_session, member, {
        "kind": "awaiting_absence_reason",
        "session_id": session_id,
    })
    telegram_client.send_message(
        chat_id=member.telegram_id,
        text=f"Declaring absence for {rehearsal_session.title} {rehearsal_session.session_date}. What's your reason?",
    )


def handle_absence_reason(database_session, telegram_client, member, message_text):
    pending_action = members_service.read_pending_action(member)
    if pending_action is None or pending_action.get("kind") != "awaiting_absence_reason":
        telegram_client.send_message(chat_id=member.telegram_id, text="Use the menu below.")
        return
    rehearsal_session = database_session.get(RehearsalSession, pending_action["session_id"])
    members_service.set_pending_action(database_session, member, None)
    try:
        attendance_record = declare_absence(
            database_session, member, rehearsal_session, message_text.strip(), now_singapore()
        )
    except CheckinRejection as rejection:
        telegram_client.send_message(chat_id=member.telegram_id, text=rejection.user_message)
        return
    notify_approvers_of_reason(database_session, telegram_client, attendance_record)
    telegram_client.send_message(
        chat_id=member.telegram_id,
        text="Recorded — your reason has been sent for vetting.",
    )
