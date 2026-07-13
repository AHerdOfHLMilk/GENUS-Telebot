from fastapi import APIRouter, Depends, Request

from app.services.sessions import get_active_semester
from app.services.stats import member_stats
from app.web.deps import get_current_member, get_database_session
from fastapi import HTTPException

home_router = APIRouter()


@home_router.get("/app")
def home_page(request: Request, database_session=Depends(get_database_session)):
    templates = request.app.state.templates
    try:
        current_member = get_current_member(request, database_session)
    except HTTPException:
        return templates.TemplateResponse(request, "login.html", {})
    active_semester = get_active_semester(database_session)
    member_statistics = None
    if active_semester is not None:
        member_statistics = member_stats(database_session, current_member, active_semester)
    return templates.TemplateResponse(
        request,
        "home.html",
        {
            "current_member": current_member,
            "active_semester": active_semester,
            "member_statistics": member_statistics,
        },
    )
