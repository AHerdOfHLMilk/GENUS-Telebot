import csv
import io

from app.db.models import Attendance, AttendanceStatus, Group, Member, MemberStatus, ReasonStatus
from app.services.sessions import expected_member_ids
from app.services.stats import _closed_sessions, member_stats

STATUS_CODE_BY_VALUE = {
    AttendanceStatus.PRESENT: "P",
    AttendanceStatus.LATE: "L",
    AttendanceStatus.ABSENT: "A",
}

REASON_SUFFIX_BY_VALUE = {
    ReasonStatus.NONE: "",
    ReasonStatus.APPROVED: "(ok)",
    ReasonStatus.PENDING: "(p)",
    ReasonStatus.REJECTED: "(x)",
    ReasonStatus.UNEXCUSED: "(!)",
}


def semester_csv_bytes(database_session, semester):
    session_list = _closed_sessions(database_session, semester)
    output_buffer = io.StringIO()
    csv_writer = csv.writer(output_buffer)
    header_row = ["Name", "Section"]
    for rehearsal_session in session_list:
        header_row.append(f"{rehearsal_session.session_date} {rehearsal_session.title}")
    header_row.extend(["Present", "Late", "Absent", "Attendance %"])
    csv_writer.writerow(header_row)
    active_members = (
        database_session.query(Member)
        .filter_by(status=MemberStatus.ACTIVE)
        .order_by(Member.full_name)
        .all()
    )
    for member in active_members:
        if member.section_group_id is None:
            section_name = ""
        else:
            section_group = database_session.get(Group, member.section_group_id)
            if section_group is None:
                section_name = ""
            else:
                section_name = section_group.name
        data_row = [member.full_name, section_name]
        for rehearsal_session in session_list:
            if member.id not in expected_member_ids(database_session, rehearsal_session):
                data_row.append("")
                continue
            attendance_record = (
                database_session.query(Attendance)
                .filter_by(session_id=rehearsal_session.id, member_id=member.id)
                .one_or_none()
            )
            if attendance_record is None:
                data_row.append("A(!)")
                continue
            status_code = STATUS_CODE_BY_VALUE[attendance_record.status]
            reason_suffix = REASON_SUFFIX_BY_VALUE[attendance_record.reason_status]
            data_row.append(f"{status_code}{reason_suffix}")
        member_statistics = member_stats(database_session, member, semester)
        num_absent_total = member_statistics.num_absent_excused + member_statistics.num_absent_unexcused
        data_row.extend([
            member_statistics.num_present,
            member_statistics.num_late,
            num_absent_total,
            f"{member_statistics.attendance_rate * 100:.1f}",
        ])
        csv_writer.writerow(data_row)
    return output_buffer.getvalue().encode("utf-8")
