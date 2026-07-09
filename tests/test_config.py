from app.config import rewrite_database_url, load_settings


def test_rewrite_database_url_converts_heroku_scheme():
    raw_database_url = "postgres://user:pass@host:5432/dbname"
    assert rewrite_database_url(raw_database_url) == "postgresql+psycopg://user:pass@host:5432/dbname"


def test_rewrite_database_url_leaves_sqlite_alone():
    assert rewrite_database_url("sqlite:///genus_dev.db") == "sqlite:///genus_dev.db"


def test_load_settings_reads_environment(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "tok")
    monkeypatch.setenv("WEBHOOK_SECRET", "hook")
    monkeypatch.setenv("APP_BASE_URL", "https://example.com")
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@h/db")
    monkeypatch.setenv("SESSION_COOKIE_SECRET", "cookie")
    monkeypatch.setenv("SCHEDULER_ENABLED", "false")
    settings = load_settings()
    assert settings.bot_token == "tok"
    assert settings.database_url == "postgresql+psycopg://u:p@h/db"
    assert settings.scheduler_enabled is False
