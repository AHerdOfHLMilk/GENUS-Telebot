import hashlib
import hmac
import json
import time
import urllib.parse

from fastapi.testclient import TestClient

from tests.factories import make_member, make_section
from tests.test_web_home import _build_web_app


def _build_signed_init_data(user_payload, auth_date, bot_token):
    fields = {
        "auth_date": str(auth_date),
        "query_id": "AAE1",
        "user": json.dumps(user_payload),
    }
    data_check_string = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    computed_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    fields["hash"] = computed_hash
    return urllib.parse.urlencode(fields)


def test_successful_initdata_login_sets_secure_cookie():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    member = make_member(setup_session, section_group, telegram_id=950)
    setup_session.commit()
    init_data = _build_signed_init_data(
        {"id": 950, "first_name": "Test"}, auth_date=int(time.time()), bot_token="x"
    )
    with TestClient(application) as test_client:
        response = test_client.post(
            "/app/auth/initdata",
            data={"init_data": init_data},
            follow_redirects=False,
        )
    assert response.status_code == 303
    set_cookie_header = response.headers.get("set-cookie", "")
    assert "Secure" in set_cookie_header
