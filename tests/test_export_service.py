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
