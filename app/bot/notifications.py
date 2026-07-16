from app.bot.keyboards import main_menu_keyboard, vetting_inline_keyboard
from app.bot.telegram import TelegramApiError
from app.db.models import Group, Member, ReasonStatus
from app.services.members import find_section_leader, list_admins
from app.services.sessions import expected_member_ids
from app.services.vetting import resolve_approvers


def _send_ignoring_delivery_failure(telegram_client, chat_id, text, reply_markup=None):
    try:
        telegram_client.send_message(chat_id=chat_id, text=text, reply_markup=reply_markup)
    except TelegramApiError:
        pass


def notify_admins_of_registration(database_session, telegram_client, new_member):
    for admin in list_admins(database_session):
        _send_ignoring_delivery_failure(
            telegram_client,
            chat_id=admin.telegram_id,
            text=f"New registration: {new_member.full_name} — approve them in the dashboard.",
        )


def notify_approvers_of_reason(database_session, telegram_client, attendance_record):
    from app.db.models import RehearsalSession

    submitting_member = database_session.get(Member, attendance_record.member_id)
    rehearsal_session = database_session.get(RehearsalSession, attendance_record.session_id)
    notification_text = (
        f"{submitting_member.full_name} — {attendance_record.status} for "
        f"{rehearsal_session.title} {rehearsal_session.session_date}: \"{attendance_record.reason}\""
    )
    for approver in resolve_approvers(database_session, submitting_member):
        _send_ignoring_delivery_failure(
            telegram_client,
            chat_id=approver.telegram_id,
            text=notification_text,
            reply_markup=vetting_inline_keyboard(attendance_record.id),
        )


def notify_member_of_decision(database_session, telegram_client, attendance_record, decision_text):
    submitting_member = database_session.get(Member, attendance_record.member_id)
    _send_ignoring_delivery_failure(
        telegram_client,
        chat_id=submitting_member.telegram_id,
        text=decision_text,
    )


def send_session_open_prompt(database_session, telegram_client, settings, rehearsal_session):
    for member_id in expected_member_ids(database_session, rehearsal_session):
        member = database_session.get(Member, member_id)
        _send_ignoring_delivery_failure(
            telegram_client,
            chat_id=member.telegram_id,
            text=(
                f"{rehearsal_session.title} today {rehearsal_session.start_time:%H:%M} @ "
                f"{rehearsal_session.venue_name} — check in when you arrive."
            ),
            reply_markup=main_menu_keyboard(settings.app_base_url),
        )


def send_close_digests(database_session, telegram_client, rehearsal_session):
    from app.db.models import Attendance

    section_ids_seen = set()
    for member_id in expected_member_ids(database_session, rehearsal_session):
        member = database_session.get(Member, member_id)
        if member.section_group_id is not None:
            section_ids_seen.add(member.section_group_id)
    for section_group_id in section_ids_seen:
        section_leader = find_section_leader(database_session, section_group_id)
        if section_leader is None:
            continue
        section_member_rows = (
            database_session.query(Attendance)
            .join(Member, Member.id == Attendance.member_id)
            .filter(
                Attendance.session_id == rehearsal_session.id,
                Member.section_group_id == section_group_id,
            )
            .all()
        )
        num_unexcused = 0
        num_pending = 0
        for attendance_record in section_member_rows:
            if attendance_record.reason_status == ReasonStatus.UNEXCUSED:
                num_unexcused += 1
            if attendance_record.reason_status == ReasonStatus.PENDING:
                num_pending += 1
        section_group = database_session.get(Group, section_group_id)
        _send_ignoring_delivery_failure(
            telegram_client,
            chat_id=section_leader.telegram_id,
            text=(
                f"{rehearsal_session.title} closed — {section_group.name}: "
                f"{num_unexcused} unexcused, {num_pending} pending reasons."
            ),
        )
