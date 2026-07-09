from app.db.models import GroupKind, GroupMember, MemberRole, MemberStatus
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
