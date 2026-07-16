from datetime import timedelta

from app.config import GPS_ACCURACY_GATE_M, RETRO_REASON_WINDOW_HOURS
from app.db.models import (
    Attendance,
    AttendanceSource,
    AttendanceStatus,
    Member,
    MemberRole,
    ReasonStatus,
    SessionStatus,
)
from app.services.audit import record_audit
from app.services.geo import haversine_distance_meters
from app.timeutil import combine_session_datetime, now_singapore


class CheckinRejection(Exception):
    def __init__(self, user_message):
        super().__init__(user_message)
        self.user_message = user_message


def _find_attendance_row(database_session, rehearsal_session, member):
    return (
        database_session.query(Attendance)
        .filter_by(session_id=rehearsal_session.id, member_id=member.id)
        .one_or_none()
    )


def record_checkin(database_session, member, rehearsal_session, latitude, longitude, horizontal_accuracy_m, checkin_time):
    if rehearsal_session.status != SessionStatus.OPEN:
        raise CheckinRejection("This session is not open for check-in.")
    if horizontal_accuracy_m is not None and horizontal_accuracy_m > GPS_ACCURACY_GATE_M:
        raise CheckinRejection(
            f"Your GPS accuracy is too low (±{horizontal_accuracy_m:.0f} m). Move to open sky and try again."
        )
    distance_m = haversine_distance_meters(latitude, longitude, rehearsal_session.venue_lat, rehearsal_session.venue_lng)
    if distance_m > rehearsal_session.radius_m:
        raise CheckinRejection(
            f"You appear to be {distance_m:.0f} m from {rehearsal_session.venue_name} — check-in requires being at the venue."
        )
    existing_row = _find_attendance_row(database_session, rehearsal_session, member)
    if existing_row is not None:
        raise CheckinRejection("You already have an attendance record for this session.")
    session_start = combine_session_datetime(rehearsal_session.session_date, rehearsal_session.start_time)
    grace_deadline = session_start + timedelta(minutes=rehearsal_session.grace_minutes)
    if checkin_time <= grace_deadline:
        attendance_status = AttendanceStatus.PRESENT
        reason_status = ReasonStatus.NONE
    else:
        attendance_status = AttendanceStatus.LATE
        reason_status = ReasonStatus.UNEXCUSED
    attendance_record = Attendance(
        session_id=rehearsal_session.id,
        member_id=member.id,
        status=attendance_status,
        reason_status=reason_status,
        checkin_lat=latitude,
        checkin_lng=longitude,
        checkin_accuracy_m=horizontal_accuracy_m,
        checkin_at=checkin_time,
        source=AttendanceSource.SELF,
    )
    database_session.add(attendance_record)
    database_session.flush()
    return attendance_record


def _ensure_within_reason_window(rehearsal_session, event_time):
    if rehearsal_session.status != SessionStatus.CLOSED:
        return
    session_end = combine_session_datetime(rehearsal_session.session_date, rehearsal_session.end_time)
    retro_deadline = session_end + timedelta(hours=RETRO_REASON_WINDOW_HOURS)
    if event_time > retro_deadline:
        raise CheckinRejection(
            "The 24h window to submit a reason for this session has passed — contact your section leader."
        )


def declare_absence(database_session, member, rehearsal_session, reason_text, declared_at):
    _ensure_within_reason_window(rehearsal_session, declared_at)
    existing_row = _find_attendance_row(database_session, rehearsal_session, member)
    if existing_row is not None:
        if existing_row.status == AttendanceStatus.PRESENT:
            raise CheckinRejection("You are already marked present for this session.")
        if existing_row.status == AttendanceStatus.LATE:
            raise CheckinRejection(
                "You're already marked late for this session — reply with your late reason instead."
            )
        existing_row.status = AttendanceStatus.ABSENT
        existing_row.reason = reason_text
        existing_row.reason_status = ReasonStatus.PENDING
        existing_row.source = AttendanceSource.SELF
        database_session.flush()
        return existing_row
    attendance_record = Attendance(
        session_id=rehearsal_session.id,
        member_id=member.id,
        status=AttendanceStatus.ABSENT,
        reason=reason_text,
        reason_status=ReasonStatus.PENDING,
        source=AttendanceSource.SELF,
    )
    database_session.add(attendance_record)
    database_session.flush()
    return attendance_record


def submit_late_reason(database_session, member, rehearsal_session, reason_text, submitted_at):
    _ensure_within_reason_window(rehearsal_session, submitted_at)
    existing_row = _find_attendance_row(database_session, rehearsal_session, member)
    if existing_row is None or existing_row.status != AttendanceStatus.LATE:
        raise CheckinRejection("No late record found for this session.")
    existing_row.reason = reason_text
    existing_row.reason_status = ReasonStatus.PENDING
    database_session.flush()
    return existing_row


def edit_attendance(database_session, actor, attendance_record, new_status, new_reason_status, new_reason):
    if new_status == AttendanceStatus.PRESENT:
        new_reason_status = ReasonStatus.NONE
        new_reason = None
    target_member = database_session.get(Member, attendance_record.member_id)
    actor_is_admin = actor.role == MemberRole.ADMIN
    actor_leads_target_section = (
        actor.role == MemberRole.SECTION_LEADER
        and actor.section_group_id is not None
        and actor.section_group_id == target_member.section_group_id
    )
    if not actor_is_admin and not actor_leads_target_section:
        raise PermissionError("not allowed to edit this member's attendance")
    before_payload = {
        "status": attendance_record.status,
        "reason_status": attendance_record.reason_status,
        "reason": attendance_record.reason,
    }
    attendance_record.status = new_status
    attendance_record.reason_status = new_reason_status
    attendance_record.reason = new_reason
    attendance_record.edited_by = actor.id
    attendance_record.edited_at = now_singapore()
    attendance_record.source = AttendanceSource.MANUAL_EDIT
    database_session.flush()
    record_audit(
        database_session,
        actor_id=actor.id,
        action="attendance.edit",
        entity="attendance",
        entity_id=attendance_record.id,
        before_payload=before_payload,
        after_payload={"status": new_status, "reason_status": new_reason_status, "reason": new_reason},
    )
