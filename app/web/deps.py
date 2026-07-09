from fastapi import Depends, HTTPException, Request

from app.db.models import Member, MemberRole, MemberStatus
from app.web.auth import SESSION_COOKIE_NAME, WebAuthError, read_session_cookie_value


def get_database_session(request: Request):
    database_session = request.app.state.session_factory()
    try:
        yield database_session
        database_session.commit()
    except Exception:
        database_session.rollback()
        raise
    finally:
        database_session.close()


def get_current_member(request: Request, database_session=Depends(get_database_session)) -> Member:
    cookie_value = request.cookies.get(SESSION_COOKIE_NAME)
    if cookie_value is None:
        raise HTTPException(status_code=401, detail="not logged in")
    try:
        member_id = read_session_cookie_value(cookie_value, request.app.state.settings.session_cookie_secret)
    except WebAuthError:
        raise HTTPException(status_code=401, detail="invalid session")
    member = database_session.get(Member, member_id)
    if member is None or member.status != MemberStatus.ACTIVE:
        raise HTTPException(status_code=403, detail="not an active member")
    return member


def require_leader_or_admin(member: Member) -> None:
    if member.role not in (MemberRole.SECTION_LEADER, MemberRole.ADMIN):
        raise HTTPException(status_code=403, detail="requires section leader or admin")


def require_admin(member: Member) -> None:
    if member.role != MemberRole.ADMIN:
        raise HTTPException(status_code=403, detail="requires admin")
