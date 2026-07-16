import pytest
from sqlalchemy.exc import IntegrityError

from app.db.models import Attendance, AttendanceStatus, ReasonStatus, AttendanceSource, SavedPlace
from tests.factories import make_section, make_member, make_semester, make_rehearsal_session


def test_attendance_unique_per_session_and_member(database_session):
    section_group = make_section(database_session)
    member = make_member(database_session, section_group)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester)
    first_record = Attendance(
        session_id=rehearsal_session.id,
        member_id=member.id,
        status=AttendanceStatus.PRESENT,
        reason_status=ReasonStatus.NONE,
        source=AttendanceSource.SELF,
    )
    duplicate_record = Attendance(
        session_id=rehearsal_session.id,
        member_id=member.id,
        status=AttendanceStatus.ABSENT,
        reason_status=ReasonStatus.UNEXCUSED,
        source=AttendanceSource.AUTO,
    )
    database_session.add(first_record)
    database_session.flush()
    database_session.add(duplicate_record)
    with pytest.raises(IntegrityError):
        database_session.flush()


def test_member_telegram_id_unique(database_session):
    section_group = make_section(database_session)
    make_member(database_session, section_group, telegram_id=111)
    with pytest.raises(IntegrityError):
        make_member(database_session, section_group, telegram_id=111)


def test_saved_place_round_trips(database_session):
    saved_place = SavedPlace(name="UCC", latitude=1.30684, longitude=103.77268)
    database_session.add(saved_place)
    database_session.flush()
    reloaded_place = database_session.get(SavedPlace, saved_place.id)
    assert reloaded_place.name == "UCC"
    assert reloaded_place.latitude == 1.30684
    assert reloaded_place.longitude == 103.77268
