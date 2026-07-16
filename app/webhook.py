import logging

from fastapi import APIRouter, HTTPException, Request

from app.bot.dispatcher import handle_update

logger = logging.getLogger(__name__)

webhook_router = APIRouter()


@webhook_router.post("/webhook")
def receive_webhook(request: Request, update: dict):
    expected_secret = request.app.state.settings.webhook_secret
    received_secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if received_secret != expected_secret:
        raise HTTPException(status_code=403, detail="bad secret token")
    database_session = request.app.state.session_factory()
    try:
        handle_update(
            database_session,
            request.app.state.telegram_client,
            request.app.state.settings,
            update,
        )
        database_session.commit()
    except Exception:
        database_session.rollback()
        logger.exception("webhook update handling failed")
    finally:
        database_session.close()
    return {"ok": True}
