from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.bot.telegram import TelegramClient
from app.config import load_settings
from app.db.session import build_session_factory, create_database_engine
from app.webhook import webhook_router


def create_app(settings=None, session_factory=None, telegram_client=None):
    if settings is None:
        settings = load_settings()
    if session_factory is None:
        database_engine = create_database_engine(settings.database_url)
        session_factory = build_session_factory(database_engine)
    if telegram_client is None:
        telegram_client = TelegramClient(settings.bot_token)

    @asynccontextmanager
    async def lifespan(application):
        if settings.app_base_url != "" and settings.bot_token != "":
            telegram_client.set_webhook(f"{settings.app_base_url}/webhook", settings.webhook_secret)
        started_scheduler = None
        if settings.scheduler_enabled:
            from app.scheduler import start_scheduler
            started_scheduler = start_scheduler(session_factory, telegram_client, settings)
        yield
        if started_scheduler is not None:
            started_scheduler.shutdown(wait=False)

    application = FastAPI(lifespan=lifespan)
    application.state.settings = settings
    application.state.session_factory = session_factory
    application.state.telegram_client = telegram_client
    application.include_router(webhook_router)
    return application


app = create_app()
