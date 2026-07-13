import json

from app.db.models import Group, GroupKind, GroupMember, Member, MemberRole, MemberStatus
from app.services.audit import record_audit


def get_member_by_telegram_id(database_session, telegram_id):
    return database_session.query(Member).filter_by(telegram_id=telegram_id).one_or_none()


def start_registration(database_session, telegram_id):
    existing_member = get_member_by_telegram_id(database_session, telegram_id)
    if existing_member is not None:
        return existing_member
    new_member = Member(
        telegram_id=telegram_id,
        full_name="",
        role=MemberRole.MEMBER,
        status=MemberStatus.PENDING,
        pending_action=json.dumps({"kind": "awaiting_full_name"}),
    )
    database_session.add(new_member)
    database_session.flush()
    return new_member


def save_registration_name(database_session, member, full_name):
    member.full_name = full_name
    member.pending_action = json.dumps({"kind": "awaiting_section_choice"})
    database_session.flush()


def assign_registration_section(database_session, member, section_group_id):
    previous_section_group_id = member.section_group_id
    member.section_group_id = section_group_id
    member.pending_action = None
    database_session.flush()
    record_audit(
        database_session,
        actor_id=member.id,
        action="member.register_section",
        entity="member",
        entity_id=member.id,
        before_payload={"section_group_id": previous_section_group_id},
        after_payload={"section_group_id": section_group_id},
    )


def approve_member(database_session, actor, member):
    previous_status = member.status
    member.status = MemberStatus.ACTIVE
    record_audit(
        database_session,
        actor_id=actor.id,
        action="member.approve",
        entity="member",
        entity_id=member.id,
        before_payload={"status": previous_status},
        after_payload={"status": member.status},
    )


def set_member_role(database_session, actor, member, new_role):
    previous_role = member.role
    member.role = new_role
    record_audit(
        database_session,
        actor_id=actor.id,
        action="member.set_role",
        entity="member",
        entity_id=member.id,
        before_payload={"role": previous_role},
        after_payload={"role": new_role},
    )


def set_member_section(database_session, actor, member, section_group_id):
    previous_section_group_id = member.section_group_id
    member.section_group_id = section_group_id
    record_audit(
        database_session,
        actor_id=actor.id,
        action="member.set_section",
        entity="member",
        entity_id=member.id,
        before_payload={"section_group_id": previous_section_group_id},
        after_payload={"section_group_id": section_group_id},
    )


def remove_member(database_session, actor, member):
    previous_status = member.status
    member.status = MemberStatus.REMOVED
    record_audit(
        database_session,
        actor_id=actor.id,
        action="member.remove",
        entity="member",
        entity_id=member.id,
        before_payload={"status": previous_status},
        after_payload={"status": member.status},
    )


def create_group(database_session, actor, name, kind):
    new_group = Group(name=name, kind=kind, active=True)
    database_session.add(new_group)
    database_session.flush()
    record_audit(
        database_session,
        actor_id=actor.id,
        action="group.create",
        entity="group",
        entity_id=new_group.id,
        before_payload=None,
        after_payload={"name": name, "kind": kind},
    )
    return new_group


def set_group_membership(database_session, actor, group, member_ids):
    existing_rows = database_session.query(GroupMember).filter_by(group_id=group.id).all()
    previous_member_ids = [row.member_id for row in existing_rows]
    requested_member_ids = set(member_ids)
    for row in existing_rows:
        if row.member_id not in requested_member_ids:
            database_session.delete(row)
    already_present_member_ids = set(previous_member_ids)
    for member_id in member_ids:
        if member_id not in already_present_member_ids:
            database_session.add(GroupMember(group_id=group.id, member_id=member_id))
    database_session.flush()
    record_audit(
        database_session,
        actor_id=actor.id,
        action="group.set_membership",
        entity="group",
        entity_id=group.id,
        before_payload={"member_ids": previous_member_ids},
        after_payload={"member_ids": list(member_ids)},
    )


def list_sections(database_session):
    return (
        database_session.query(Group)
        .filter_by(kind=GroupKind.SECTION, active=True)
        .order_by(Group.name)
        .all()
    )


def list_admins(database_session):
    return (
        database_session.query(Member)
        .filter_by(role=MemberRole.ADMIN, status=MemberStatus.ACTIVE)
        .all()
    )


def find_section_leader(database_session, section_group_id):
    return (
        database_session.query(Member)
        .filter_by(
            section_group_id=section_group_id,
            role=MemberRole.SECTION_LEADER,
            status=MemberStatus.ACTIVE,
        )
        .order_by(Member.id)
        .first()
    )


def set_pending_action(database_session, member, pending_action_payload):
    if pending_action_payload is None:
        member.pending_action = None
    else:
        member.pending_action = json.dumps(pending_action_payload)
    database_session.flush()


def read_pending_action(member):
    if member.pending_action is None:
        return None
    return json.loads(member.pending_action)
