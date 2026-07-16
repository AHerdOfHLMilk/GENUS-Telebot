from fastapi import APIRouter, Depends, Form, HTTPException, Request

from app.db.models import Attendance, AttendanceStatus, Group, Member, MemberRole, ReasonStatus
from app.services.attendance import edit_attendance
from app.services.sessions import get_active_semester
from app.services.stats import grid_data
from app.web.deps import get_current_member, get_database_session, require_leader_or_admin

grid_router = APIRouter()

CELL_CSS_CLASS_BY_KEY = {
    "present": "cell-present",
    "late": "cell-late",
    "absent_ok": "cell-absent-ok",
    "absent_bad": "cell-absent-bad",
}

ALLOWED_ATTENDANCE_STATUSES = {AttendanceStatus.PRESENT, AttendanceStatus.LATE, AttendanceStatus.ABSENT}
ALLOWED_REASON_STATUSES = {
    ReasonStatus.NONE,
    ReasonStatus.UNEXCUSED,
    ReasonStatus.PENDING,
    ReasonStatus.APPROVED,
    ReasonStatus.REJECTED,
}


def cell_css_class(attendance_record):
    if attendance_record is None:
        return ""
    if attendance_record.status == "present":
        return CELL_CSS_CLASS_BY_KEY["present"]
    if attendance_record.status == "late":
        return CELL_CSS_CLASS_BY_KEY["late"]
    if attendance_record.reason_status == "approved":
        return CELL_CSS_CLASS_BY_KEY["absent_ok"]
    return CELL_CSS_CLASS_BY_KEY["absent_bad"]


def _resolve_grid_scope(database_session, current_member, requested_group_id):
    if current_member.role == MemberRole.ADMIN:
        if requested_group_id is None:
            return None
        return database_session.get(Group, requested_group_id)
    return database_session.get(Group, current_member.section_group_id)


def _actor_may_touch_record(database_session, current_member, attendance_record):
    if current_member.role == MemberRole.ADMIN:
        return True
    target_member = database_session.get(Member, attendance_record.member_id)
    actor_leads_target_section = (
        current_member.role == MemberRole.SECTION_LEADER
        and current_member.section_group_id is not None
        and current_member.section_group_id == target_member.section_group_id
    )
    return actor_leads_target_section


@grid_router.get("/app/grid")
def grid_page(
    request: Request,
    group_id: int | None = None,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_leader_or_admin(current_member)
    active_semester = get_active_semester(database_session)
    if active_semester is None:
        return request.app.state.templates.TemplateResponse(
            request, "grid.html",
            {"current_member": current_member, "session_list": [], "member_rows": [], "cell_css_class": cell_css_class},
        )
    scope_group = _resolve_grid_scope(database_session, current_member, group_id)
    session_list, member_rows = grid_data(database_session, active_semester, scope_group)
    return request.app.state.templates.TemplateResponse(
        request, "grid.html",
        {
            "current_member": current_member,
            "session_list": session_list,
            "member_rows": member_rows,
            "cell_css_class": cell_css_class,
        },
    )


@grid_router.get("/app/grid/cell/{attendance_id}/edit")
def grid_cell_edit_form(
    request: Request,
    attendance_id: int,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_leader_or_admin(current_member)
    attendance_record = database_session.get(Attendance, attendance_id)
    if attendance_record is None:
        raise HTTPException(status_code=404, detail="record not found")
    if not _actor_may_touch_record(database_session, current_member, attendance_record):
        raise HTTPException(status_code=403, detail="not allowed to view this member's attendance")
    return request.app.state.templates.TemplateResponse(
        request, "grid_cell_form.html", {"attendance_record": attendance_record}
    )


@grid_router.post("/app/grid/cell/{attendance_id}")
def grid_cell_update(
    request: Request,
    attendance_id: int,
    status: str = Form(...),
    reason_status: str = Form(...),
    reason: str = Form(""),
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_leader_or_admin(current_member)
    attendance_record = database_session.get(Attendance, attendance_id)
    if attendance_record is None:
        raise HTTPException(status_code=404, detail="record not found")
    if status not in ALLOWED_ATTENDANCE_STATUSES:
        raise HTTPException(status_code=400, detail="invalid status")
    if reason_status not in ALLOWED_REASON_STATUSES:
        raise HTTPException(status_code=400, detail="invalid reason status")
    if reason == "":
        reason_value = None
    else:
        reason_value = reason
    try:
        edit_attendance(database_session, current_member, attendance_record, status, reason_status, reason_value)
    except PermissionError:
        raise HTTPException(status_code=403, detail="not allowed to edit this member's attendance")
    return request.app.state.templates.TemplateResponse(
        request, "grid_cell.html",
        {"attendance_record": attendance_record, "cell_css_class": cell_css_class},
    )
