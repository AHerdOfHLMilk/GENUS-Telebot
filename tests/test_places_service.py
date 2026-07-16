from app.db.models import AuditLog, SavedPlace
from app.services import places as places_service
from tests.factories import make_member, make_section


def test_create_saved_place_returns_place_and_records_audit(database_session, fixed_now):
    section_group = make_section(database_session)
    admin = make_member(database_session, section_group)
    created_place = places_service.create_saved_place(
        database_session, admin, name="UCC", latitude=1.30684, longitude=103.77268,
    )
    assert created_place.id is not None
    assert created_place.name == "UCC"
    assert created_place.latitude == 1.30684
    assert created_place.longitude == 103.77268
    audit_entry = database_session.query(AuditLog).filter_by(action="place.create").one()
    assert audit_entry.entity == "place"
    assert audit_entry.entity_id == created_place.id


def test_list_saved_places_returns_created_place_ordered_by_name(database_session, fixed_now):
    section_group = make_section(database_session)
    admin = make_member(database_session, section_group)
    places_service.create_saved_place(database_session, admin, name="Zeta Hall", latitude=1.0, longitude=103.0)
    places_service.create_saved_place(database_session, admin, name="Alpha Room", latitude=1.1, longitude=103.1)
    saved_places = places_service.list_saved_places(database_session)
    assert [saved_place.name for saved_place in saved_places] == ["Alpha Room", "Zeta Hall"]


def test_delete_saved_place_removes_it_and_records_audit(database_session, fixed_now):
    section_group = make_section(database_session)
    admin = make_member(database_session, section_group)
    created_place = places_service.create_saved_place(
        database_session, admin, name="UCC", latitude=1.30684, longitude=103.77268,
    )
    created_place_id = created_place.id
    places_service.delete_saved_place(database_session, admin, created_place)
    remaining_place = database_session.get(SavedPlace, created_place_id)
    assert remaining_place is None
    audit_entry = database_session.query(AuditLog).filter_by(action="place.delete").one()
    assert audit_entry.entity == "place"
    assert audit_entry.entity_id == created_place_id
