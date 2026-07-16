import time

from app.bot.dispatcher import handle_update
from app.bot.telegram import TelegramApiError, TelegramClient
from app.config import load_settings
from app.db.session import build_session_factory, create_database_engine


def run_polling_loop():
    settings = load_settings()
    database_engine = create_database_engine(settings.database_url)
    session_factory = build_session_factory(database_engine)
    telegram_client = TelegramClient(settings.bot_token)
    next_offset = 0
    print("dev poller started — Ctrl+C to stop")
    while True:
        try:
            updates = telegram_client.get_updates(next_offset)
        except TelegramApiError as api_error:
            print(f"getUpdates failed: {api_error}")
            time.sleep(5)
            continue
        for update in updates:
            next_offset = update["update_id"] + 1
            database_session = session_factory()
            try:
                handle_update(database_session, telegram_client, settings, update)
                database_session.commit()
            finally:
                database_session.close()


if __name__ == "__main__":
    run_polling_loop()
