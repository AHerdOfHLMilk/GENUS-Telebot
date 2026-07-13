import csv
import io

from app.db.models import AttendanceStatus, ReasonStatus, SessionStatus
from app.services.export import semester_csv_bytes
from tests.factories import make_attendance, make_member, make_rehearsal_session, make_section, make_semester


def test_semester_csv_contains_member_rows(database_session):
    section_group = make_section(database_session)
    member = make_member(database_session, section_group, full_name="Tan Ah Kow")
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester, status=SessionStatus.CLOSED)
    make_attendance(
        database_session, rehearsal_session, member,
        status=AttendanceStatus.ABSENT, reason="MC", reason_status=ReasonStatus.APPROVED,
    )
    csv_bytes = semester_csv_bytes(database_session, semester)
    parsed_rows = list(csv.reader(io.StringIO(csv_bytes.decode("utf-8"))))
    header_row = parsed_rows[0]
    assert header_row[0] == "Name"
    assert header_row[1] == "Section"
    data_row = parsed_rows[1]
    assert data_row[0] == "Tan Ah Kow"
    assert data_row[2] == "A(ok)"


def test_semester_csv_tolerates_dangling_section_group_id(database_session):
    section_group = make_section(database_session)
    member = make_member(database_session, section_group, full_name="Dangling Section")
    member.section_group_id = 9999
    database_session.flush()
    semester = make_semester(database_session)
    csv_bytes = semester_csv_bytes(database_session, semester)
    parsed_rows = list(csv.reader(io.StringIO(csv_bytes.decode("utf-8"))))
    data_row = parsed_rows[1]
    assert data_row[0] == "Dangling Section"
    assert data_row[1] == ""


def test_semester_csv_suffix_matrix(database_session):
    section_group = make_section(database_session)
    present_member = make_member(database_session, section_group, full_name="Present Member")
    late_pending_member = make_member(database_session, section_group, full_name="Late Pending Member")
    absent_rejected_member = make_member(database_session, section_group, full_name="Absent Rejected Member")
    no_show_member = make_member(database_session, section_group, full_name="No Show Member")
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester, status=SessionStatus.CLOSED)
    make_attendance(
        database_session, rehearsal_session, present_member,
        status=AttendanceStatus.PRESENT, reason_status=ReasonStatus.NONE,
    )
    make_attendance(
        database_session, rehearsal_session, late_pending_member,
        status=AttendanceStatus.LATE, reason_status=ReasonStatus.PENDING,
    )
    make_attendance(
        database_session, rehearsal_session, absent_rejected_member,
        status=AttendanceStatus.ABSENT, reason_status=ReasonStatus.REJECTED,
    )
    # no_show_member intentionally has no attendance row for the closed session
    csv_bytes = semester_csv_bytes(database_session, semester)
    parsed_rows = list(csv.reader(io.StringIO(csv_bytes.decode("utf-8"))))
    data_rows_by_name = {row[0]: row for row in parsed_rows[1:]}
    assert data_rows_by_name["Present Member"][2] == "P"
    assert data_rows_by_name["Late Pending Member"][2] == "L(p)"
    assert data_rows_by_name["Absent Rejected Member"][2] == "A(x)"
    assert data_rows_by_name["No Show Member"][2] == "A(!)"
