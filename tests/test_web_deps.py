from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.db.models import MemberRole, MemberStatus
from app.web.auth import SESSION_COOKIE_NAME, create_session_cookie_value
from app.web.deps import get_current_member, require_admin, require_leader_or_admin
from tests.factories import make_member, make_section

COOKIE_SECRET = "depstestsecret"


def _fake_request(cookies):
    fake_settings = SimpleNamespace(session_cookie_secret=COOKIE_SECRET)
    fake_state = SimpleNamespace(settings=fake_settings)
    fake_app = SimpleNamespace(state=fake_state)
    return SimpleNamespace(cookies=cookies, app=fake_app)


def test_get_current_member_requires_cookie(database_session):
    with pytest.raises(HTTPException) as exception_info:
        get_current_member(_fake_request({}), database_session)
    assert exception_info.value.status_code == 401


def test_get_current_member_returns_active_member(database_session):
    section_group = make_section(database_session)
    member = make_member(database_session, section_group)
    cookie_value = create_session_cookie_value(member.id, COOKIE_SECRET)
    resolved_member = get_current_member(_fake_request({SESSION_COOKIE_NAME: cookie_value}), database_session)
    assert resolved_member.id == member.id


def test_get_current_member_rejects_pending_member(database_session):
    section_group = make_section(database_session)
    pending_member = make_member(database_session, section_group, status=MemberStatus.PENDING)
    cookie_value = create_session_cookie_value(pending_member.id, COOKIE_SECRET)
    with pytest.raises(HTTPException) as exception_info:
        get_current_member(_fake_request({SESSION_COOKIE_NAME: cookie_value}), database_session)
    assert exception_info.value.status_code == 403


def test_role_gates(database_session):
    section_group = make_section(database_session)
    plain_member = make_member(database_session, section_group)
    section_leader = make_member(database_session, section_group, role=MemberRole.SECTION_LEADER)
    admin = make_member(database_session, section_group, role=MemberRole.ADMIN)
    with pytest.raises(HTTPException):
        require_leader_or_admin(plain_member)
    require_leader_or_admin(section_leader)
    require_leader_or_admin(admin)
    with pytest.raises(HTTPException):
        require_admin(section_leader)
    require_admin(admin)
