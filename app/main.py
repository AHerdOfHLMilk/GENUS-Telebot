from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.bot.telegram import TelegramClient
from app.config import load_settings
from app.db.session import build_session_factory, create_database_engine
from app.web.routes.admin import admin_router
from app.web.routes.auth_routes import auth_router
from app.web.routes.grid import grid_router
from app.web.routes.home import home_router
from app.web.routes.stats_page import stats_router
from app.web.routes.vetting_page import vetting_router
from app.webhook import webhook_router


def create_app(settings=None, session_factory=None, telegram_client=None):
    if settings is None:
        settings = load_settings()
    if settings.app_base_url != "":
        if settings.webhook_secret == "":
            raise RuntimeError("WEBHOOK_SECRET must be set when APP_BASE_URL is configured")
        if settings.session_cookie_secret == "":
            raise RuntimeError("SESSION_COOKIE_SECRET must be set when APP_BASE_URL is configured")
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
    application.state.templates = Jinja2Templates(directory="app/web/templates")
    application.mount("/static", StaticFiles(directory="app/web/static"), name="static")
    application.include_router(auth_router)
    application.include_router(home_router)
    application.include_router(vetting_router)
    application.include_router(grid_router)
    application.include_router(stats_router)
    application.include_router(admin_router)
    return application


app = create_app()
