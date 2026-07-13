from fastapi import APIRouter, Depends, HTTPException, Request

from app.bot.notifications import notify_member_of_decision
from app.db.models import Attendance, Member, RehearsalSession
from app.services.vetting import approve_reason, list_pending_for_approver, reject_reason
from app.web.deps import get_current_member, get_database_session, require_leader_or_admin

vetting_router = APIRouter()


def _pending_view_rows(database_session, approver):
    view_rows = []
    for attendance_record in list_pending_for_approver(database_session, approver):
        target_member = database_session.get(Member, attendance_record.member_id)
        rehearsal_session = database_session.get(RehearsalSession, attendance_record.session_id)
        view_rows.append({
            "attendance_record": attendance_record,
            "target_member": target_member,
            "rehearsal_session": rehearsal_session,
        })
    return view_rows


@vetting_router.get("/app/vetting")
def vetting_queue_page(
    request: Request,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_leader_or_admin(current_member)
    return request.app.state.templates.TemplateResponse(
        request,
        "vetting.html",
        {
            "current_member": current_member,
            "pending_rows": _pending_view_rows(database_session, current_member),
        },
    )


def _apply_web_vet_decision(request, database_session, current_member, attendance_id, decision):
    require_leader_or_admin(current_member)
    attendance_record = database_session.get(Attendance, attendance_id)
    if attendance_record is None:
        raise HTTPException(status_code=404, detail="record not found")
    try:
        if decision == "approve":
            approve_reason(database_session, current_member, attendance_record)
            decision_text_for_member = "Your reason was approved ✅"
        else:
            reject_reason(database_session, current_member, attendance_record)
            decision_text_for_member = "Your reason was rejected — your section leader will follow up ❌"
    except PermissionError:
        raise HTTPException(status_code=403, detail="not allowed to vet this reason")
    except ValueError:
        raise HTTPException(status_code=409, detail="reason is not pending")
    notify_member_of_decision(database_session, request.app.state.telegram_client, attendance_record, decision_text_for_member)
    target_member = database_session.get(Member, attendance_record.member_id)
    rehearsal_session = database_session.get(RehearsalSession, attendance_record.session_id)
    return request.app.state.templates.TemplateResponse(
        request,
        "vetting_row.html",
        {
            "row": {
                "attendance_record": attendance_record,
                "target_member": target_member,
                "rehearsal_session": rehearsal_session,
            },
            "decided": True,
        },
    )


@vetting_router.post("/app/vetting/{attendance_id}/approve")
def approve_from_web(
    request: Request,
    attendance_id: int,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    return _apply_web_vet_decision(request, database_session, current_member, attendance_id, "approve")


@vetting_router.post("/app/vetting/{attendance_id}/reject")
def reject_from_web(
    request: Request,
    attendance_id: int,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    return _apply_web_vet_decision(request, database_session, current_member, attendance_id, "reject")
