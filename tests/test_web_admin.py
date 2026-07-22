from datetime import date

from fastapi.testclient import TestClient

from app.db.models import (
    Attendance,
    AttendanceStatus,
    AuditLog,
    Group,
    GroupKind,
    GroupMember,
    Member,
    MemberRole,
    MemberStatus,
    RehearsalSession,
    Semester,
    SemesterStatus,
    SessionStatus,
)
from tests.factories import make_member, make_section, make_semester
from tests.test_web_home import _build_web_app, _login_as


def test_member_cannot_open_admin_pages():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    plain_member = make_member(setup_session, section_group)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, plain_member)
        response = test_client.get("/app/admin/members")
    assert response.status_code == 403


def test_admin_approves_pending_member():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    pending_member = make_member(setup_session, section_group, status=MemberStatus.PENDING, full_name="New Kid")
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        page_response = test_client.get("/app/admin/members")
        assert "New Kid" in page_response.text
        approve_response = test_client.post(f"/app/admin/members/{pending_member.id}/approve")
        assert approve_response.status_code in (200, 303)
    check_session = session_factory()
    from app.db.models import Member
    reloaded_member = check_session.get(Member, pending_member.id)
    assert reloaded_member.status == MemberStatus.ACTIVE


def test_admin_creates_session_and_closes_semester_with_csv():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    absent_member = make_member(setup_session, section_group, full_name="No Show")
    semester = make_semester(setup_session)
    setup_session.commit()
    semester_id = semester.id
    absent_member_id = absent_member.id
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        create_response = test_client.post("/app/admin/sessions", data={
            "title": "Weekly Rehearsal",
            "session_date": "2026-08-21",
            "start_time": "19:00",
            "end_time": "22:00",
            "group_id": "",
            "venue_name": "UCC",
            "venue_lat": "1.30684",
            "venue_lng": "103.77268",
            "radius_m": "150",
            "grace_minutes": "15",
        })
        assert create_response.status_code in (200, 303)

        # Force the newly-created session OPEN so admin_close_semester's sweep
        # path (close_session -> auto-absent Attendance rows) actually runs.
        open_session_setup = session_factory()
        created_session = open_session_setup.query(RehearsalSession).filter_by(semester_id=semester_id).one()
        created_session.status = SessionStatus.OPEN
        open_session_setup.commit()
        created_session_id = created_session.id

        export_response = test_client.get(f"/app/admin/semester/{semester_id}/export.csv")
        assert export_response.status_code == 200
        assert export_response.headers["content-type"].startswith("text/csv")
        assert export_response.text.startswith("Name,Section")
        close_response = test_client.post(f"/app/admin/semester/{semester_id}/close")
        assert close_response.status_code in (200, 303)
    check_session = session_factory()
    reloaded_semester = check_session.get(Semester, semester_id)
    assert reloaded_semester.status == SemesterStatus.CLOSED
    reloaded_session = check_session.get(RehearsalSession, created_session_id)
    assert reloaded_session.status == SessionStatus.CLOSED
    auto_absent_record = (
        check_session.query(Attendance)
        .filter_by(session_id=created_session_id, member_id=absent_member_id)
        .one_or_none()
    )
    assert auto_absent_record is not None
    assert auto_absent_record.status == AttendanceStatus.ABSENT


def test_admin_close_semester_rejects_already_closed_semester():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    semester = make_semester(setup_session, status=SemesterStatus.CLOSED)
    setup_session.commit()
    semester_id = semester.id
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        response = test_client.post(f"/app/admin/semester/{semester_id}/close")
    assert response.status_code == 400


def test_admin_set_role_rejects_unknown_role():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    target_member = make_member(setup_session, section_group, full_name="Role Target")
    setup_session.commit()
    target_member_id = target_member.id
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        response = test_client.post(
            f"/app/admin/members/{target_member_id}/role",
            data={"role": "banana"},
        )
    assert response.status_code == 400
    check_session = session_factory()
    reloaded_member = check_session.get(Member, target_member_id)
    assert reloaded_member.role == MemberRole.MEMBER


def test_admin_set_section_rejects_custom_group():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    target_member = make_member(setup_session, section_group, full_name="Section Target")
    custom_group = Group(name="Committee", kind=GroupKind.CUSTOM, active=True)
    setup_session.add(custom_group)
    setup_session.flush()
    setup_session.commit()
    target_member_id = target_member.id
    custom_group_id = custom_group.id
    original_section_group_id = target_member.section_group_id
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        response = test_client.post(
            f"/app/admin/members/{target_member_id}/section",
            data={"section_group_id": str(custom_group_id)},
        )
    assert response.status_code == 400
    check_session = session_factory()
    reloaded_member = check_session.get(Member, target_member_id)
    assert reloaded_member.section_group_id == original_section_group_id


def test_admin_create_group_rejects_unknown_kind():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        response = test_client.post("/app/admin/groups", data={"name": "X", "kind": "banana"})
    assert response.status_code == 400
    check_session = session_factory()
    created_group = check_session.query(Group).filter_by(name="X").one_or_none()
    assert created_group is None


def test_admin_audit_page_shows_recorded_action():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    pending_member = make_member(setup_session, section_group, status=MemberStatus.PENDING, full_name="Audit Kid")
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        approve_response = test_client.post(f"/app/admin/members/{pending_member.id}/approve")
        assert approve_response.status_code in (200, 303)
        response = test_client.get("/app/admin/audit")
    assert response.status_code == 200
    assert "member.approve" in response.text


def test_group_panel_shows_current_custom_group_members():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    member_in_group = make_member(setup_session, section_group, full_name="Alice Tan")
    member_not_in_group = make_member(setup_session, section_group, full_name="Bob Lim")
    custom_group = Group(name="Exco", kind=GroupKind.CUSTOM, active=True)
    setup_session.add(custom_group)
    setup_session.flush()
    setup_session.add(GroupMember(group_id=custom_group.id, member_id=member_in_group.id))
    setup_session.commit()
    custom_group_id = custom_group.id
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        response = test_client.get(f"/app/admin/groups/{custom_group_id}/panel")
    assert response.status_code == 200
    assert "Alice Tan" in response.text
    assert "Bob Lim" not in response.text


def test_section_group_panel_excludes_pending_member():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session, name="Guitar 1")
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    active_member = make_member(setup_session, section_group, full_name="Cara Ong")
    pending_member = make_member(
        setup_session, section_group, status=MemberStatus.PENDING, full_name="Pending Pat",
    )
    setup_session.commit()
    section_group_id = section_group.id
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        response = test_client.get(f"/app/admin/groups/{section_group_id}/panel")
    assert response.status_code == 200
    assert "Cara Ong" in response.text
    assert "Pending Pat" not in response.text


def test_custom_group_panel_excludes_removed_member():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    active_member = make_member(setup_session, section_group, full_name="Alice Tan")
    removed_member = make_member(
        setup_session, section_group, status=MemberStatus.REMOVED, full_name="Removed Rita",
    )
    custom_group = Group(name="Exco", kind=GroupKind.CUSTOM, active=True)
    setup_session.add(custom_group)
    setup_session.flush()
    setup_session.add(GroupMember(group_id=custom_group.id, member_id=active_member.id))
    setup_session.add(GroupMember(group_id=custom_group.id, member_id=removed_member.id))
    setup_session.commit()
    custom_group_id = custom_group.id
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        response = test_client.get(f"/app/admin/groups/{custom_group_id}/panel")
    assert response.status_code == 200
    assert "Alice Tan" in response.text
    assert "Removed Rita" not in response.text


def test_group_panel_returns_404_for_missing_group():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        response = test_client.get("/app/admin/groups/999999/panel")
    assert response.status_code == 404


def test_group_add_form_lists_only_non_members():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    member_in_group = make_member(setup_session, section_group, full_name="Alice Tan")
    member_not_in_group = make_member(setup_session, section_group, full_name="Bob Lim")
    custom_group = Group(name="Exco", kind=GroupKind.CUSTOM, active=True)
    setup_session.add(custom_group)
    setup_session.flush()
    setup_session.add(GroupMember(group_id=custom_group.id, member_id=member_in_group.id))
    setup_session.commit()
    custom_group_id = custom_group.id
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        response = test_client.get(f"/app/admin/groups/{custom_group_id}/add-form")
    assert response.status_code == 200
    assert "Bob Lim" in response.text
    assert "Alice Tan" not in response.text


def test_group_add_adds_checked_member():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    member_in_group = make_member(setup_session, section_group, full_name="Alice Tan")
    member_to_add = make_member(setup_session, section_group, full_name="Bob Lim")
    custom_group = Group(name="Exco", kind=GroupKind.CUSTOM, active=True)
    setup_session.add(custom_group)
    setup_session.flush()
    setup_session.add(GroupMember(group_id=custom_group.id, member_id=member_in_group.id))
    setup_session.commit()
    custom_group_id = custom_group.id
    member_in_group_id = member_in_group.id
    member_to_add_id = member_to_add.id
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        response = test_client.post(
            f"/app/admin/groups/{custom_group_id}/add",
            data={"member_ids": [str(member_to_add_id)]},
        )
    assert response.status_code == 200
    assert "Bob Lim" in response.text
    check_session = session_factory()
    membership_rows = check_session.query(GroupMember).filter_by(group_id=custom_group_id).all()
    member_ids_in_group = {row.member_id for row in membership_rows}
    assert member_ids_in_group == {member_in_group_id, member_to_add_id}


def test_group_remove_removes_checked_member():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    member_to_keep = make_member(setup_session, section_group, full_name="Alice Tan")
    member_to_remove = make_member(setup_session, section_group, full_name="Bob Lim")
    custom_group = Group(name="Exco", kind=GroupKind.CUSTOM, active=True)
    setup_session.add(custom_group)
    setup_session.flush()
    setup_session.add(GroupMember(group_id=custom_group.id, member_id=member_to_keep.id))
    setup_session.add(GroupMember(group_id=custom_group.id, member_id=member_to_remove.id))
    setup_session.commit()
    custom_group_id = custom_group.id
    member_to_keep_id = member_to_keep.id
    member_to_remove_id = member_to_remove.id
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        response = test_client.post(
            f"/app/admin/groups/{custom_group_id}/remove",
            data={"member_ids": [str(member_to_remove_id)]},
        )
    assert response.status_code == 200
    assert "Alice Tan" in response.text
    assert "Bob Lim" not in response.text
    check_session = session_factory()
    membership_rows = check_session.query(GroupMember).filter_by(group_id=custom_group_id).all()
    member_ids_in_group = {row.member_id for row in membership_rows}
    assert member_ids_in_group == {member_to_keep_id}


def test_section_group_panel_is_read_only():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session, name="Guitar 1")
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    section_member = make_member(setup_session, section_group, full_name="Cara Ong")
    setup_session.commit()
    section_group_id = section_group.id
    section_member_id = section_member.id
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        panel_response = test_client.get(f"/app/admin/groups/{section_group_id}/panel")
        assert panel_response.status_code == 200
        assert "Cara Ong" in panel_response.text
        assert "Members tab" in panel_response.text
        add_form_response = test_client.get(f"/app/admin/groups/{section_group_id}/add-form")
        assert add_form_response.status_code == 400
        add_response = test_client.post(
            f"/app/admin/groups/{section_group_id}/add",
            data={"member_ids": [str(section_member_id)]},
        )
        assert add_response.status_code == 400
        remove_form_response = test_client.get(f"/app/admin/groups/{section_group_id}/remove-form")
        assert remove_form_response.status_code == 400
        remove_response = test_client.post(
            f"/app/admin/groups/{section_group_id}/remove",
            data={"member_ids": [str(section_member_id)]},
        )
        assert remove_response.status_code == 400
    check_session = session_factory()
    reloaded_member = check_session.get(Member, section_member_id)
    assert reloaded_member.section_group_id == section_group_id


def test_pending_applicant_card_shows_section_and_telegram_id():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session, name="Vocals")
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    pending_member = make_member(
        setup_session, section_group, status=MemberStatus.PENDING,
        full_name="New Applicant", telegram_id=999999,
    )
    unsectioned_member = Member(
        telegram_id=888888,
        full_name="No Section Kid",
        role=MemberRole.MEMBER,
        status=MemberStatus.PENDING,
        section_group_id=None,
    )
    setup_session.add(unsectioned_member)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        response = test_client.get("/app/admin/members")
    assert response.status_code == 200
    assert "New Applicant" in response.text
    assert "Vocals" in response.text
    assert "999999" in response.text
    assert "No Section Kid" in response.text
    assert "(none)" in response.text
    assert "onsubmit=\"return confirm('Reject this applicant? They will be removed.')\"" in response.text


def test_admin_rejects_pending_member():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    pending_member = make_member(setup_session, section_group, status=MemberStatus.PENDING, full_name="Reject Me")
    setup_session.commit()
    pending_member_id = pending_member.id
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        response = test_client.post(f"/app/admin/members/{pending_member_id}/reject")
    assert response.status_code in (200, 303)
    check_session = session_factory()
    reloaded_member = check_session.get(Member, pending_member_id)
    assert reloaded_member.status == MemberStatus.REMOVED


def test_admin_rejects_returns_404_for_missing_member():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        response = test_client.post("/app/admin/members/999999/reject")
    assert response.status_code == 404


def test_admin_reject_rejects_active_member():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    active_member = make_member(setup_session, section_group, full_name="Already Active")
    setup_session.commit()
    active_member_id = active_member.id
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        response = test_client.post(f"/app/admin/members/{active_member_id}/reject")
    assert response.status_code == 400
    check_session = session_factory()
    reloaded_member = check_session.get(Member, active_member_id)
    assert reloaded_member.status == MemberStatus.ACTIVE
