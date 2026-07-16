import hashlib
import hmac
import json
import urllib.parse

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

SESSION_COOKIE_NAME = "genus_session"


class WebAuthError(Exception):
    pass


def _verify_hash_and_age(fields, received_hash, secret_key, current_unix_time, max_age_seconds):
    data_check_string = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    computed_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(computed_hash, received_hash):
        raise WebAuthError("signature mismatch")
    auth_date_text = fields.get("auth_date")
    if auth_date_text is None:
        raise WebAuthError("missing auth_date")
    try:
        auth_date_value = int(auth_date_text)
    except ValueError as parse_error:
        raise WebAuthError("invalid auth_date") from parse_error
    auth_age_seconds = current_unix_time - auth_date_value
    if auth_age_seconds > max_age_seconds:
        raise WebAuthError("auth data too old")
    if auth_age_seconds < 0:
        raise WebAuthError("auth data is from the future")


def verify_init_data(init_data, bot_token, current_unix_time, max_age_seconds=86400):
    parsed_fields = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))
    received_hash = parsed_fields.pop("hash", None)
    if received_hash is None:
        raise WebAuthError("missing hash")
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    _verify_hash_and_age(parsed_fields, received_hash, secret_key, current_unix_time, max_age_seconds)
    if "user" in parsed_fields:
        try:
            parsed_fields["user"] = json.loads(parsed_fields["user"])
        except ValueError as decode_error:
            raise WebAuthError("invalid user payload") from decode_error
    return parsed_fields


def verify_login_widget(params, bot_token, current_unix_time, max_age_seconds=86400):
    remaining_fields = dict(params)
    received_hash = remaining_fields.pop("hash", None)
    if received_hash is None:
        raise WebAuthError("missing hash")
    secret_key = hashlib.sha256(bot_token.encode()).digest()
    _verify_hash_and_age(remaining_fields, received_hash, secret_key, current_unix_time, max_age_seconds)
    return remaining_fields


def create_session_cookie_value(member_id, cookie_secret):
    serializer = URLSafeTimedSerializer(cookie_secret)
    return serializer.dumps({"member_id": member_id})


def read_session_cookie_value(cookie_value, cookie_secret, max_age_seconds=43200):
    serializer = URLSafeTimedSerializer(cookie_secret)
    try:
        cookie_payload = serializer.loads(cookie_value, max_age=max_age_seconds)
    except (BadSignature, SignatureExpired) as signature_error:
        raise WebAuthError("invalid session cookie") from signature_error
    member_id = cookie_payload.get("member_id")
    if member_id is None:
        raise WebAuthError("session cookie missing member_id")
    return member_id
