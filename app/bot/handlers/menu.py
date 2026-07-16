from app.bot.keyboards import main_menu_keyboard
from app.services.sessions import get_active_semester
from app.services.stats import member_stats


def handle_my_stats(database_session, telegram_client, member):
    active_semester = get_active_semester(database_session)
    if active_semester is None:
        telegram_client.send_message(chat_id=member.telegram_id, text="No active semester.")
        return
    member_statistics = member_stats(database_session, member, active_semester)
    stats_text = (
        f"{active_semester.name}\n"
        f"Present: {member_statistics.num_present}\n"
        f"Late: {member_statistics.num_late}\n"
        f"Absent (excused): {member_statistics.num_absent_excused}\n"
        f"Absent (unexcused/rejected): {member_statistics.num_absent_unexcused}\n"
        f"Attendance rate: {member_statistics.attendance_rate * 100:.0f}%"
    )
    telegram_client.send_message(chat_id=member.telegram_id, text=stats_text)


def handle_unknown(database_session, telegram_client, settings, member):
    telegram_client.send_message(
        chat_id=member.telegram_id,
        text="Use the menu below.",
        reply_markup=main_menu_keyboard(settings.app_base_url),
    )
