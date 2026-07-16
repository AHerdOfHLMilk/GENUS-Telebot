from apscheduler.schedulers.background import BackgroundScheduler

from app.bot.notifications import send_close_digests, send_session_open_prompt
from app.services.sessions import (
    close_session,
    list_sessions_awaiting_close,
    list_sessions_awaiting_open,
    open_session,
)
from app.timeutil import now_singapore


def run_session_transitions(session_factory, telegram_client, settings):
    database_session = session_factory()
    try:
        current_time = now_singapore()
        for rehearsal_session in list_sessions_awaiting_open(database_session, current_time):
            open_session(database_session, rehearsal_session)
            database_session.commit()
            send_session_open_prompt(database_session, telegram_client, settings, rehearsal_session)
        for rehearsal_session in list_sessions_awaiting_close(database_session, current_time):
            close_session(database_session, rehearsal_session)
            database_session.commit()
            send_close_digests(database_session, telegram_client, rehearsal_session)
    finally:
        database_session.close()


def start_scheduler(session_factory, telegram_client, settings):
    background_scheduler = BackgroundScheduler(timezone="Asia/Singapore")
    background_scheduler.add_job(
        run_session_transitions,
        trigger="interval",
        seconds=60,
        args=[session_factory, telegram_client, settings],
    )
    background_scheduler.start()
    return background_scheduler
