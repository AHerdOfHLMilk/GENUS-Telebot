from app.bot.notifications import notify_member_of_decision
from app.db.models import Attendance, RehearsalSession
from app.services.vetting import approve_reason, reject_reason


def handle_vet_callback(database_session, telegram_client, actor, attendance_id, decision, callback_query_id):
    attendance_record = database_session.get(Attendance, attendance_id)
    if attendance_record is None:
        telegram_client.answer_callback_query(callback_query_id, text="Record not found.")
        return
    try:
        if decision == "approve":
            approve_reason(database_session, actor, attendance_record)
        else:
            reject_reason(database_session, actor, attendance_record)
    except PermissionError:
        telegram_client.answer_callback_query(callback_query_id, text="Not allowed.")
        return
    except ValueError:
        telegram_client.answer_callback_query(callback_query_id, text="Already vetted.")
        return
    telegram_client.answer_callback_query(callback_query_id, text="Done.")
    rehearsal_session = database_session.get(RehearsalSession, attendance_record.session_id)
    if decision == "approve":
        decision_text = f"Your reason for {rehearsal_session.title} was approved ✅"
    else:
        decision_text = f"Your reason for {rehearsal_session.title} was rejected — your section leader will follow up ❌"
    notify_member_of_decision(database_session, telegram_client, attendance_record, decision_text)
