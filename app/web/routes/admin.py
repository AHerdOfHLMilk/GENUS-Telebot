from datetime import date, time

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse, Response

from app.config import DEFAULT_CHECKIN_RADIUS_M, DEFAULT_GRACE_MINUTES
from app.db.models import Group, GroupKind, GroupMember, Member, MemberRole, MemberStatus, Semester, SessionStatus
from app.db.models import SavedPlace
from app.services import members as members_service
from app.services import places as places_service
from app.services import sessions as sessions_service
from app.services.export import semester_csv_bytes
from app.web.deps import get_current_member, get_database_session, require_admin

admin_router = APIRouter()

ALLOWED_MEMBER_ROLES = {MemberRole.MEMBER, MemberRole.SECTION_LEADER, MemberRole.ADMIN}
ALLOWED_GROUP_KINDS = {GroupKind.SECTION, GroupKind.CUSTOM}


@admin_router.get("/app/admin/members")
def admin_members_page(
    request: Request,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    pending_members = database_session.query(Member).filter_by(status=MemberStatus.PENDING).order_by(Member.full_name).all()
    active_members = database_session.query(Member).filter_by(status=MemberStatus.ACTIVE).order_by(Member.full_name).all()
    section_groups = members_service.list_sections(database_session)
    section_name_by_group_id = {section_group.id: section_group.name for section_group in section_groups}
    pending_applicants = []
    for pending_member in pending_members:
        if pending_member.section_group_id is None:
            section_name = "(none)"
        else:
            section_name = section_name_by_group_id.get(pending_member.section_group_id, "(none)")
        pending_applicants.append({"member": pending_member, "section_name": section_name})
    return request.app.state.templates.TemplateResponse(
        request, "admin_members.html",
        {
            "current_member": current_member,
            "pending_members": pending_members,
            "pending_applicants": pending_applicants,
            "active_members": active_members,
            "section_groups": section_groups,
        },
    )


@admin_router.post("/app/admin/members/{member_id}/approve")
def admin_approve_member(
    member_id: int,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    target_member = database_session.get(Member, member_id)
    if target_member is None:
        raise HTTPException(status_code=404)
    members_service.approve_member(database_session, current_member, target_member)
    return RedirectResponse("/app/admin/members", status_code=303)


@admin_router.post("/app/admin/members/{member_id}/reject")
def admin_reject_member(
    member_id: int,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    target_member = database_session.get(Member, member_id)
    if target_member is None:
        raise HTTPException(status_code=404)
    members_service.remove_member(database_session, current_member, target_member)
    return RedirectResponse("/app/admin/members", status_code=303)


@admin_router.post("/app/admin/members/{member_id}/role")
def admin_set_role(
    member_id: int,
    role: str = Form(...),
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    if role not in ALLOWED_MEMBER_ROLES:
        raise HTTPException(status_code=400, detail="invalid role")
    target_member = database_session.get(Member, member_id)
    if target_member is None:
        raise HTTPException(status_code=404)
    members_service.set_member_role(database_session, current_member, target_member, role)
    return RedirectResponse("/app/admin/members", status_code=303)


@admin_router.post("/app/admin/members/{member_id}/section")
def admin_set_section(
    member_id: int,
    section_group_id: int = Form(...),
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    target_member = database_session.get(Member, member_id)
    if target_member is None:
        raise HTTPException(status_code=404)
    target_group = database_session.get(Group, section_group_id)
    if target_group is None:
        raise HTTPException(status_code=404)
    if target_group.kind != GroupKind.SECTION:
        raise HTTPException(status_code=400, detail="not a section group")
    members_service.set_member_section(database_session, current_member, target_member, section_group_id)
    return RedirectResponse("/app/admin/members", status_code=303)


@admin_router.get("/app/admin/groups")
def admin_groups_page(
    request: Request,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    all_groups = database_session.query(Group).filter_by(active=True).order_by(Group.kind, Group.name).all()
    return request.app.state.templates.TemplateResponse(
        request, "admin_groups.html",
        {
            "current_member": current_member,
            "all_groups": all_groups,
        },
    )


@admin_router.post("/app/admin/groups")
def admin_create_group(
    name: str = Form(...),
    kind: str = Form(GroupKind.CUSTOM),
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    if kind not in ALLOWED_GROUP_KINDS:
        raise HTTPException(status_code=400, detail="invalid group kind")
    members_service.create_group(database_session, current_member, name, kind)
    return RedirectResponse("/app/admin/groups", status_code=303)


@admin_router.post("/app/admin/groups/{group_id}/membership")
def admin_set_group_membership(
    group_id: int,
    member_ids: list[int] = Form([]),
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    target_group = database_session.get(Group, group_id)
    if target_group is None:
        raise HTTPException(status_code=404)
    members_service.set_group_membership(database_session, current_member, target_group, member_ids)
    return RedirectResponse("/app/admin/groups", status_code=303)


def _group_current_members(database_session, group):
    if group.kind == GroupKind.CUSTOM:
        membership_rows = database_session.query(GroupMember).filter_by(group_id=group.id).all()
        current_member_ids = [row.member_id for row in membership_rows]
        if not current_member_ids:
            return []
        return (
            database_session.query(Member)
            .filter(Member.id.in_(current_member_ids))
            .order_by(Member.full_name)
            .all()
        )
    return (
        database_session.query(Member)
        .filter_by(section_group_id=group.id)
        .order_by(Member.full_name)
        .all()
    )


def _require_custom_group(database_session, group_id):
    target_group = database_session.get(Group, group_id)
    if target_group is None:
        raise HTTPException(status_code=404)
    if target_group.kind != GroupKind.CUSTOM:
        raise HTTPException(status_code=400, detail="not a custom group")
    return target_group


@admin_router.get("/app/admin/groups/{group_id}/panel")
def admin_group_panel(
    group_id: int,
    request: Request,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    target_group = database_session.get(Group, group_id)
    if target_group is None:
        raise HTTPException(status_code=404)
    current_members = _group_current_members(database_session, target_group)
    return request.app.state.templates.TemplateResponse(
        request, "group_panel.html",
        {
            "current_member": current_member,
            "group": target_group,
            "current_members": current_members,
        },
    )


@admin_router.get("/app/admin/groups/{group_id}/add-form")
def admin_group_add_form(
    group_id: int,
    request: Request,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    target_group = _require_custom_group(database_session, group_id)
    current_member_ids = {row.member_id for row in database_session.query(GroupMember).filter_by(group_id=target_group.id).all()}
    addable_members = [
        active_member
        for active_member in database_session.query(Member).filter_by(status=MemberStatus.ACTIVE).order_by(Member.full_name).all()
        if active_member.id not in current_member_ids
    ]
    return request.app.state.templates.TemplateResponse(
        request, "group_add_form.html",
        {
            "current_member": current_member,
            "group": target_group,
            "addable_members": addable_members,
        },
    )


@admin_router.post("/app/admin/groups/{group_id}/add")
def admin_group_add_members(
    group_id: int,
    request: Request,
    member_ids: list[int] = Form([]),
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    target_group = _require_custom_group(database_session, group_id)
    current_member_ids = {row.member_id for row in database_session.query(GroupMember).filter_by(group_id=target_group.id).all()}
    new_member_ids = current_member_ids | set(member_ids)
    members_service.set_group_membership(database_session, current_member, target_group, list(new_member_ids))
    current_members = _group_current_members(database_session, target_group)
    return request.app.state.templates.TemplateResponse(
        request, "group_panel.html",
        {
            "current_member": current_member,
            "group": target_group,
            "current_members": current_members,
        },
    )


@admin_router.get("/app/admin/groups/{group_id}/remove-form")
def admin_group_remove_form(
    group_id: int,
    request: Request,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    target_group = _require_custom_group(database_session, group_id)
    current_members = _group_current_members(database_session, target_group)
    return request.app.state.templates.TemplateResponse(
        request, "group_remove_form.html",
        {
            "current_member": current_member,
            "group": target_group,
            "current_members": current_members,
        },
    )


@admin_router.post("/app/admin/groups/{group_id}/remove")
def admin_group_remove_members(
    group_id: int,
    request: Request,
    member_ids: list[int] = Form([]),
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    target_group = _require_custom_group(database_session, group_id)
    current_member_ids = {row.member_id for row in database_session.query(GroupMember).filter_by(group_id=target_group.id).all()}
    new_member_ids = current_member_ids - set(member_ids)
    members_service.set_group_membership(database_session, current_member, target_group, list(new_member_ids))
    current_members = _group_current_members(database_session, target_group)
    return request.app.state.templates.TemplateResponse(
        request, "group_panel.html",
        {
            "current_member": current_member,
            "group": target_group,
            "current_members": current_members,
        },
    )


@admin_router.get("/app/admin/sessions")
def admin_sessions_page(
    request: Request,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    from app.db.models import RehearsalSession

    active_semester = sessions_service.get_active_semester(database_session)
    session_list = []
    if active_semester is not None:
        session_list = (
            database_session.query(RehearsalSession)
            .filter_by(semester_id=active_semester.id)
            .order_by(RehearsalSession.session_date.desc())
            .all()
        )
    all_groups = database_session.query(Group).filter_by(active=True).order_by(Group.kind, Group.name).all()
    saved_places = places_service.list_saved_places(database_session)
    return request.app.state.templates.TemplateResponse(
        request, "admin_sessions.html",
        {
            "current_member": current_member,
            "active_semester": active_semester,
            "session_list": session_list,
            "all_groups": all_groups,
            "default_radius_m": DEFAULT_CHECKIN_RADIUS_M,
            "default_grace_minutes": DEFAULT_GRACE_MINUTES,
            "saved_places": saved_places,
        },
    )


@admin_router.post("/app/admin/sessions")
def admin_create_session(
    title: str = Form(...),
    session_date: str = Form(...),
    start_time: str = Form(...),
    end_time: str = Form(...),
    group_id: str = Form(""),
    venue_name: str = Form(...),
    venue_lat: float = Form(...),
    venue_lng: float = Form(...),
    radius_m: int = Form(DEFAULT_CHECKIN_RADIUS_M),
    grace_minutes: int = Form(DEFAULT_GRACE_MINUTES),
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    active_semester = sessions_service.get_active_semester(database_session)
    if active_semester is None:
        raise HTTPException(status_code=400, detail="no active semester — create one first")
    if group_id == "":
        target_group_id = None
    else:
        target_group_id = int(group_id)
    sessions_service.create_session(
        database_session,
        current_member,
        active_semester,
        title=title,
        session_date=date.fromisoformat(session_date),
        start_time=time.fromisoformat(start_time),
        end_time=time.fromisoformat(end_time),
        group_id=target_group_id,
        venue_name=venue_name,
        venue_lat=venue_lat,
        venue_lng=venue_lng,
        radius_m=radius_m,
        grace_minutes=grace_minutes,
    )
    return RedirectResponse("/app/admin/sessions", status_code=303)


@admin_router.get("/app/admin/semester")
def admin_semester_page(
    request: Request,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    all_semesters = database_session.query(Semester).order_by(Semester.start_date.desc()).all()
    return request.app.state.templates.TemplateResponse(
        request, "admin_semester.html",
        {"current_member": current_member, "all_semesters": all_semesters},
    )


@admin_router.post("/app/admin/semester")
def admin_create_semester(
    name: str = Form(...),
    start_date: str = Form(...),
    end_date: str = Form(...),
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    try:
        sessions_service.create_semester(
            database_session, current_member, name,
            date.fromisoformat(start_date), date.fromisoformat(end_date),
        )
    except ValueError as creation_error:
        raise HTTPException(status_code=400, detail=str(creation_error))
    return RedirectResponse("/app/admin/semester", status_code=303)


@admin_router.post("/app/admin/semester/{semester_id}/close")
def admin_close_semester(
    semester_id: int,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    from app.db.models import RehearsalSession, SemesterStatus
    from app.services.audit import record_audit

    target_semester = database_session.get(Semester, semester_id)
    if target_semester is None:
        raise HTTPException(status_code=404)
    if target_semester.status != SemesterStatus.ACTIVE:
        raise HTTPException(status_code=400, detail="semester is not active")
    previous_status = target_semester.status
    open_sessions = (
        database_session.query(RehearsalSession)
        .filter_by(semester_id=target_semester.id, status=SessionStatus.OPEN)
        .all()
    )
    for rehearsal_session in open_sessions:
        sessions_service.close_session(database_session, rehearsal_session)
    target_semester.status = SemesterStatus.CLOSED
    record_audit(
        database_session,
        actor_id=current_member.id,
        action="semester.close",
        entity="semester",
        entity_id=target_semester.id,
        before_payload={"status": previous_status},
        after_payload={"status": target_semester.status},
    )
    return RedirectResponse(f"/app/admin/semester/{semester_id}/export.csv", status_code=303)


@admin_router.get("/app/admin/semester/{semester_id}/export.csv")
def admin_export_semester_csv(
    semester_id: int,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    target_semester = database_session.get(Semester, semester_id)
    if target_semester is None:
        raise HTTPException(status_code=404)
    csv_bytes = semester_csv_bytes(database_session, target_semester)
    safe_semester_name = target_semester.name.replace(" ", "_").replace("/", "-")
    return Response(
        content=csv_bytes,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=attendance_{safe_semester_name}.csv"},
    )


@admin_router.get("/app/admin/audit")
def admin_audit_page(
    request: Request,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    from app.db.models import AuditLog

    audit_entries = (
        database_session.query(AuditLog).order_by(AuditLog.at.desc()).limit(200).all()
    )
    actor_names_by_id = {}
    for audit_entry in audit_entries:
        if audit_entry.actor_id is not None and audit_entry.actor_id not in actor_names_by_id:
            actor_member = database_session.get(Member, audit_entry.actor_id)
            if actor_member is None:
                actor_names_by_id[audit_entry.actor_id] = "unknown"
            else:
                actor_names_by_id[audit_entry.actor_id] = actor_member.full_name
    return request.app.state.templates.TemplateResponse(
        request, "admin_audit.html",
        {
            "current_member": current_member,
            "audit_entries": audit_entries,
            "actor_names_by_id": actor_names_by_id,
        },
    )


@admin_router.get("/app/admin/places")
def admin_places_page(
    request: Request,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    saved_places = places_service.list_saved_places(database_session)
    return request.app.state.templates.TemplateResponse(
        request, "admin_places.html",
        {
            "current_member": current_member,
            "saved_places": saved_places,
        },
    )


@admin_router.post("/app/admin/places")
def admin_create_place(
    name: str = Form(...),
    latitude: float = Form(...),
    longitude: float = Form(...),
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    places_service.create_saved_place(database_session, current_member, name=name, latitude=latitude, longitude=longitude)
    return RedirectResponse("/app/admin/places", status_code=303)


@admin_router.post("/app/admin/places/{place_id}/delete")
def admin_delete_place(
    place_id: int,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    target_place = database_session.get(SavedPlace, place_id)
    if target_place is None:
        raise HTTPException(status_code=404)
    places_service.delete_saved_place(database_session, current_member, target_place)
    return RedirectResponse("/app/admin/places", status_code=303)
