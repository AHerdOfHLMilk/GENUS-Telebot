from fastapi import APIRouter, Depends, Request

from app.db.models import Group, GroupKind, MemberRole
from app.services.sessions import get_active_semester
from app.services.stats import section_stats
from app.web.deps import get_current_member, get_database_session, require_leader_or_admin

stats_router = APIRouter()


@stats_router.get("/app/stats")
def stats_page(
    request: Request,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_leader_or_admin(current_member)
    active_semester = get_active_semester(database_session)
    section_blocks = []
    if active_semester is not None:
        if current_member.role == MemberRole.ADMIN:
            section_groups = (
                database_session.query(Group).filter_by(kind=GroupKind.SECTION, active=True).order_by(Group.name).all()
            )
        else:
            if current_member.section_group_id is None:
                section_group = None
            else:
                section_group = database_session.get(Group, current_member.section_group_id)
            if section_group is None:
                section_groups = []
            else:
                section_groups = [section_group]
        for section_group in section_groups:
            stats_rows = section_stats(database_session, section_group, active_semester)
            chart_labels = []
            chart_values = []
            for member, member_statistics in stats_rows:
                chart_labels.append(member.full_name)
                chart_values.append(round(member_statistics.attendance_rate * 100, 1))
            section_blocks.append({
                "section_group": section_group,
                "stats_rows": stats_rows,
                "chart_labels": chart_labels,
                "chart_values": chart_values,
            })
    return request.app.state.templates.TemplateResponse(
        request, "stats.html",
        {
            "current_member": current_member,
            "active_semester": active_semester,
            "section_blocks": section_blocks,
        },
    )
