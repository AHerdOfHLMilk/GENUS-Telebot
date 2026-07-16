import time

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import PlainTextResponse, RedirectResponse

from app.db.models import MemberStatus
from app.services.members import get_member_by_telegram_id
from app.web.auth import SESSION_COOKIE_NAME, WebAuthError, create_session_cookie_value, verify_init_data
from app.web.deps import get_database_session

auth_router = APIRouter()


@auth_router.post("/app/auth/initdata")
def login_with_init_data(
    request: Request,
    init_data: str = Form(...),
    database_session=Depends(get_database_session),
):
    settings = request.app.state.settings
    try:
        verified_fields = verify_init_data(init_data, settings.bot_token, current_unix_time=int(time.time()))
    except WebAuthError:
        return PlainTextResponse("Telegram authentication failed.", status_code=403)
    telegram_user_id = verified_fields["user"]["id"]
    member = get_member_by_telegram_id(database_session, telegram_user_id)
    if member is None or member.status != MemberStatus.ACTIVE:
        return PlainTextResponse("Ask an admin to approve your registration.", status_code=403)
    redirect_response = RedirectResponse("/app", status_code=303)
    cookie_value = create_session_cookie_value(member.id, settings.session_cookie_secret)
    cookie_is_secure = settings.app_base_url.startswith("https")
    redirect_response.set_cookie(SESSION_COOKIE_NAME, cookie_value, httponly=True, samesite="lax", secure=cookie_is_secure)
    return redirect_response
