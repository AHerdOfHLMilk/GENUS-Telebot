import hashlib
import hmac
import json
import urllib.parse

import pytest

from app.web.auth import WebAuthError, create_session_cookie_value, read_session_cookie_value, verify_init_data

TEST_BOT_TOKEN = "12345:TESTTOKEN"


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


def test_valid_init_data_verifies_and_decodes_user():
    init_data = _build_signed_init_data({"id": 42, "first_name": "T"}, auth_date=1000000, bot_token=TEST_BOT_TOKEN)
    verified_fields = verify_init_data(init_data, TEST_BOT_TOKEN, current_unix_time=1000100)
    assert verified_fields["user"]["id"] == 42


def test_tampered_init_data_rejected():
    init_data = _build_signed_init_data({"id": 42, "first_name": "T"}, auth_date=1000000, bot_token=TEST_BOT_TOKEN)
    tampered_init_data = init_data.replace("42", "43")
    with pytest.raises(WebAuthError):
        verify_init_data(tampered_init_data, TEST_BOT_TOKEN, current_unix_time=1000100)


def test_stale_init_data_rejected():
    init_data = _build_signed_init_data({"id": 42, "first_name": "T"}, auth_date=1000000, bot_token=TEST_BOT_TOKEN)
    with pytest.raises(WebAuthError):
        verify_init_data(init_data, TEST_BOT_TOKEN, current_unix_time=1000000 + 90000)


def test_session_cookie_roundtrip():
    cookie_value = create_session_cookie_value(7, "cookiesecret")
    assert read_session_cookie_value(cookie_value, "cookiesecret") == 7


def test_session_cookie_wrong_secret_rejected():
    cookie_value = create_session_cookie_value(7, "cookiesecret")
    with pytest.raises(WebAuthError):
        read_session_cookie_value(cookie_value, "differentsecret")


def test_malformed_auth_date_rejected():
    init_data = _build_signed_init_data({"id": 42, "first_name": "T"}, auth_date="abc", bot_token=TEST_BOT_TOKEN)
    with pytest.raises(WebAuthError):
        verify_init_data(init_data, TEST_BOT_TOKEN, current_unix_time=1000100)


def test_future_auth_date_rejected():
    init_data = _build_signed_init_data({"id": 42, "first_name": "T"}, auth_date=2000000, bot_token=TEST_BOT_TOKEN)
    with pytest.raises(WebAuthError):
        verify_init_data(init_data, TEST_BOT_TOKEN, current_unix_time=1000100)


def test_invalid_user_json_rejected():
    import hashlib as hashlib_module
    import hmac as hmac_module
    fields = {"auth_date": "1000000", "user": "{not json"}
    data_check_string = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    secret_key = hmac_module.new(b"WebAppData", TEST_BOT_TOKEN.encode(), hashlib_module.sha256).digest()
    fields["hash"] = hmac_module.new(secret_key, data_check_string.encode(), hashlib_module.sha256).hexdigest()
    init_data = urllib.parse.urlencode(fields)
    with pytest.raises(WebAuthError):
        verify_init_data(init_data, TEST_BOT_TOKEN, current_unix_time=1000100)


def test_cookie_without_member_id_rejected():
    from itsdangerous import URLSafeTimedSerializer
    foreign_cookie_value = URLSafeTimedSerializer("cookiesecret").dumps({"unexpected": 1})
    with pytest.raises(WebAuthError):
        read_session_cookie_value(foreign_cookie_value, "cookiesecret")
