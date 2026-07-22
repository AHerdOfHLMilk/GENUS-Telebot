from fastapi import APIRouter, Depends, Request

from app.db.models import AttendanceStatus, ReasonStatus
from app.services.sessions import get_active_semester
from app.services.stats import member_stats, most_recent_closed_session_record
from app.web.deps import get_current_member, get_database_session
from fastapi import HTTPException

home_router = APIRouter()


def _most_recent_status_text(most_recent):
    rehearsal_session, attendance_record = most_recent
    if attendance_record is None:
        status_text = "❌ Absent (no record)"
    elif attendance_record.status == AttendanceStatus.PRESENT:
        status_text = "✅ Present"
    elif attendance_record.status == AttendanceStatus.LATE:
        status_text = "🕐 Late"
    elif attendance_record.reason_status == ReasonStatus.APPROVED:
        status_text = "❌ Absent (excused)"
    else:
        status_text = "❌ Absent (unexcused)"
    return f"Most recent ({rehearsal_session.session_date}): {status_text}"


@home_router.get("/app")
def home_page(request: Request, database_session=Depends(get_database_session)):
    templates = request.app.state.templates
    try:
        current_member = get_current_member(request, database_session)
    except HTTPException:
        return templates.TemplateResponse(request, "login.html", {})
    active_semester = get_active_semester(database_session)
    member_statistics = None
    most_recent_status_text = None
    if active_semester is not None:
        member_statistics = member_stats(database_session, current_member, active_semester)
        most_recent = most_recent_closed_session_record(database_session, current_member, active_semester)
        if most_recent is None:
            most_recent_status_text = "Most recent rehearsal: none completed yet."
        else:
            most_recent_status_text = _most_recent_status_text(most_recent)
    return templates.TemplateResponse(
        request,
        "home.html",
        {
            "current_member": current_member,
            "active_semester": active_semester,
            "member_statistics": member_statistics,
            "most_recent_status_text": most_recent_status_text,
        },
    )
