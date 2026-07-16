import os
from dataclasses import dataclass
from zoneinfo import ZoneInfo

SINGAPORE_TZ = ZoneInfo("Asia/Singapore")

GPS_ACCURACY_GATE_M = 100.0
DEFAULT_CHECKIN_RADIUS_M = 150
DEFAULT_GRACE_MINUTES = 15
SESSION_AUTO_OPEN_MINUTES_BEFORE = 30
RETRO_REASON_WINDOW_HOURS = 24


@dataclass
class Settings:
    bot_token: str
    webhook_secret: str
    app_base_url: str
    database_url: str
    session_cookie_secret: str
    scheduler_enabled: bool


def rewrite_database_url(raw_database_url: str) -> str:
    if raw_database_url.startswith("postgres://"):
        return raw_database_url.replace("postgres://", "postgresql+psycopg://", 1)
    if raw_database_url.startswith("postgresql://"):
        return raw_database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    return raw_database_url


def load_settings() -> Settings:
    scheduler_enabled_text = os.environ.get("SCHEDULER_ENABLED", "true").lower()
    if scheduler_enabled_text == "false":
        scheduler_enabled = False
    else:
        scheduler_enabled = True
    return Settings(
        bot_token=os.environ.get("BOT_TOKEN", ""),
        webhook_secret=os.environ.get("WEBHOOK_SECRET", ""),
        app_base_url=os.environ.get("APP_BASE_URL", ""),
        database_url=rewrite_database_url(os.environ.get("DATABASE_URL", "sqlite:///genus_dev.db")),
        session_cookie_secret=os.environ.get("SESSION_COOKIE_SECRET", ""),
        scheduler_enabled=scheduler_enabled,
    )
