from app.db.models import SavedPlace
from app.services.audit import record_audit


def create_saved_place(database_session, actor, name, latitude, longitude):
    new_saved_place = SavedPlace(name=name, latitude=latitude, longitude=longitude)
    database_session.add(new_saved_place)
    database_session.flush()
    record_audit(
        database_session,
        actor_id=actor.id,
        action="place.create",
        entity="place",
        entity_id=new_saved_place.id,
        before_payload=None,
        after_payload={"name": name, "latitude": latitude, "longitude": longitude},
    )
    return new_saved_place


def list_saved_places(database_session):
    return database_session.query(SavedPlace).order_by(SavedPlace.name).all()


def delete_saved_place(database_session, actor, saved_place):
    deleted_place_id = saved_place.id
    record_audit(
        database_session,
        actor_id=actor.id,
        action="place.delete",
        entity="place",
        entity_id=deleted_place_id,
        before_payload={"name": saved_place.name},
        after_payload=None,
    )
    database_session.delete(saved_place)
    database_session.flush()
