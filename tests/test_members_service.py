import json

from app.db.models import AuditLog, GroupKind, GroupMember, MemberRole, MemberStatus
from app.services import members as members_service
from tests.factories import make_member, make_section


def test_start_registration_creates_pending_member(database_session):
    member = members_service.start_registration(database_session, telegram_id=555)
    assert member.status == MemberStatus.PENDING
    assert members_service.read_pending_action(member) == {"kind": "awaiting_full_name"}


def test_start_registration_is_idempotent_for_known_member(database_session):
    first_call_member = members_service.start_registration(database_session, telegram_id=556)
    second_call_member = members_service.start_registration(database_session, telegram_id=556)
    assert first_call_member.id == second_call_member.id


def test_registration_name_and_section_flow(database_session):
    section_group = make_section(database_session)
    member = members_service.start_registration(database_session, telegram_id=557)
    members_service.save_registration_name(database_session, member, "Tan Ah Kow")
    assert members_service.read_pending_action(member) == {"kind": "awaiting_section_choice"}
    members_service.assign_registration_section(database_session, member, section_group.id)
    assert member.section_group_id == section_group.id
    assert member.pending_action is None
    assert member.status == MemberStatus.PENDING


def test_approve_member_activates_and_audits(database_session, fixed_now):
    section_group = make_section(database_session)
    admin = make_member(database_session, section_group, role=MemberRole.ADMIN)
    pending_member = make_member(database_session, section_group, status=MemberStatus.PENDING)
    members_service.approve_member(database_session, admin, pending_member)
    assert pending_member.status == MemberStatus.ACTIVE
    audit_entry = (
        database_session.query(AuditLog)
        .filter_by(action="member.approve", entity_id=pending_member.id)
        .one()
    )
    assert audit_entry.actor_id == admin.id
    assert json.loads(audit_entry.before_json) == {"status": MemberStatus.PENDING}
    assert json.loads(audit_entry.after_json) == {"status": MemberStatus.ACTIVE}


def test_find_section_leader(database_session):
    section_group = make_section(database_session)
    make_member(database_session, section_group, role=MemberRole.MEMBER)
    leader = make_member(database_session, section_group, role=MemberRole.SECTION_LEADER)
    assert members_service.find_section_leader(database_session, section_group.id).id == leader.id


def test_find_section_leader_returns_none_when_vacant(database_session):
    section_group = make_section(database_session)
    assert members_service.find_section_leader(database_session, section_group.id) is None


def test_find_section_leader_tolerates_two_leaders(database_session):
    section_group = make_section(database_session)
    first_leader = make_member(database_session, section_group, role=MemberRole.SECTION_LEADER)
    make_member(database_session, section_group, role=MemberRole.SECTION_LEADER)
    resolved_leader = members_service.find_section_leader(database_session, section_group.id)
    assert resolved_leader.id == first_leader.id


def test_set_group_membership_replaces_rows(database_session, fixed_now):
    section_group = make_section(database_session)
    admin = make_member(database_session, section_group, role=MemberRole.ADMIN)
    member_a = make_member(database_session, section_group)
    member_b = make_member(database_session, section_group)
    custom_group = members_service.create_group(database_session, admin, "Chamber", GroupKind.CUSTOM)
    members_service.set_group_membership(database_session, admin, custom_group, [member_a.id])
    members_service.set_group_membership(database_session, admin, custom_group, [member_b.id])
    remaining_rows = database_session.query(GroupMember).filter_by(group_id=custom_group.id).all()
    assert [row.member_id for row in remaining_rows] == [member_b.id]


def test_set_group_membership_handles_overlap(database_session, fixed_now):
    section_group = make_section(database_session)
    admin = make_member(database_session, section_group, role=MemberRole.ADMIN)
    member_a = make_member(database_session, section_group)
    member_b = make_member(database_session, section_group)
    custom_group = members_service.create_group(database_session, admin, "Overlap", GroupKind.CUSTOM)
    members_service.set_group_membership(database_session, admin, custom_group, [member_a.id])
    members_service.set_group_membership(database_session, admin, custom_group, [member_a.id, member_b.id])
    remaining_rows = database_session.query(GroupMember).filter_by(group_id=custom_group.id).all()
    assert sorted(row.member_id for row in remaining_rows) == sorted([member_a.id, member_b.id])


def test_assign_registration_section_writes_audit(database_session, fixed_now):
    from app.db.models import AuditLog
    section_group = make_section(database_session)
    member = members_service.start_registration(database_session, telegram_id=558)
    members_service.save_registration_name(database_session, member, "Audit Test")
    members_service.assign_registration_section(database_session, member, section_group.id)
    audit_entry = database_session.query(AuditLog).filter_by(action="member.register_section").one()
    assert audit_entry.actor_id == member.id


def test_assign_registration_section_audit_captures_real_previous_value(database_session, fixed_now):
    import json
    from app.db.models import AuditLog
    first_section_group = make_section(database_session, name="Guitar 1")
    second_section_group = make_section(database_session, name="Guitar 2")
    member = members_service.start_registration(database_session, telegram_id=559)
    members_service.save_registration_name(database_session, member, "Re-section Test")
    members_service.assign_registration_section(database_session, member, first_section_group.id)
    members_service.assign_registration_section(database_session, member, second_section_group.id)
    audit_entries = (
        database_session.query(AuditLog)
        .filter_by(action="member.register_section")
        .order_by(AuditLog.id)
        .all()
    )
    second_audit_entry = audit_entries[1]
    before_payload = json.loads(second_audit_entry.before_json)
    assert before_payload["section_group_id"] == first_section_group.id


def test_set_member_role_changes_role_and_audits(database_session, fixed_now):
    section_group = make_section(database_session)
    admin = make_member(database_session, section_group, role=MemberRole.ADMIN)
    member = make_member(database_session, section_group, role=MemberRole.MEMBER)
    members_service.set_member_role(database_session, admin, member, MemberRole.SECTION_LEADER)
    assert member.role == MemberRole.SECTION_LEADER
    audit_entry = (
        database_session.query(AuditLog)
        .filter_by(action="member.set_role", entity_id=member.id)
        .one()
    )
    assert audit_entry.actor_id == admin.id
    assert json.loads(audit_entry.before_json) == {"role": MemberRole.MEMBER}
    assert json.loads(audit_entry.after_json) == {"role": MemberRole.SECTION_LEADER}


def test_set_member_section_changes_section_and_audits(database_session, fixed_now):
    first_section_group = make_section(database_session, name="Guitar 1")
    second_section_group = make_section(database_session, name="Guitar 2")
    admin = make_member(database_session, first_section_group, role=MemberRole.ADMIN)
    member = make_member(database_session, first_section_group)
    members_service.set_member_section(database_session, admin, member, second_section_group.id)
    assert member.section_group_id == second_section_group.id
    audit_entry = (
        database_session.query(AuditLog)
        .filter_by(action="member.set_section", entity_id=member.id)
        .one()
    )
    assert audit_entry.actor_id == admin.id
    assert json.loads(audit_entry.before_json) == {"section_group_id": first_section_group.id}
    assert json.loads(audit_entry.after_json) == {"section_group_id": second_section_group.id}


def test_remove_member_sets_status_removed_and_audits(database_session, fixed_now):
    section_group = make_section(database_session)
    admin = make_member(database_session, section_group, role=MemberRole.ADMIN)
    member = make_member(database_session, section_group)
    members_service.remove_member(database_session, admin, member)
    assert member.status == MemberStatus.REMOVED
    audit_entry = (
        database_session.query(AuditLog)
        .filter_by(action="member.remove", entity_id=member.id)
        .one()
    )
    assert audit_entry.actor_id == admin.id
    assert json.loads(audit_entry.before_json) == {"status": MemberStatus.ACTIVE}
    assert json.loads(audit_entry.after_json) == {"status": MemberStatus.REMOVED}


def test_list_sections_returns_only_active_sections_ordered_by_name(database_session):
    charlie_section = make_section(database_session, name="Charlie")
    alpha_section = make_section(database_session, name="Alpha")
    bravo_section = make_section(database_session, name="Bravo")
    inactive_section = make_section(database_session, name="Zulu")
    inactive_section.active = False
    custom_group = members_service.create_group(
        database_session,
        make_member(database_session, alpha_section, role=MemberRole.ADMIN),
        "Chamber",
        GroupKind.CUSTOM,
    )
    database_session.flush()
    section_names = [section.name for section in members_service.list_sections(database_session)]
    assert section_names == ["Alpha", "Bravo", "Charlie"]
    assert custom_group.name not in section_names


def test_list_admins_returns_only_active_admins(database_session):
    section_group = make_section(database_session)
    active_admin = make_member(database_session, section_group, role=MemberRole.ADMIN, status=MemberStatus.ACTIVE)
    make_member(database_session, section_group, role=MemberRole.ADMIN, status=MemberStatus.REMOVED)
    make_member(database_session, section_group, role=MemberRole.MEMBER, status=MemberStatus.ACTIVE)
    admins = members_service.list_admins(database_session)
    assert [admin.id for admin in admins] == [active_admin.id]


def test_get_member_by_telegram_id_found(database_session):
    section_group = make_section(database_session)
    member = make_member(database_session, section_group, telegram_id=987654)
    resolved_member = members_service.get_member_by_telegram_id(database_session, 987654)
    assert resolved_member.id == member.id


def test_get_member_by_telegram_id_not_found(database_session):
    resolved_member = members_service.get_member_by_telegram_id(database_session, 424242)
    assert resolved_member is None
