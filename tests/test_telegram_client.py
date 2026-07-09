import json

import httpx
import pytest

from app.bot.telegram import TelegramApiError, TelegramClient


def test_send_message_posts_to_bot_api():
    captured_requests = []

    def fake_handler(request):
        captured_requests.append(request)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 7}})

    client = TelegramClient("TESTTOKEN", transport=httpx.MockTransport(fake_handler))
    result = client.send_message(chat_id=42, text="hello")
    assert result == {"message_id": 7}
    sent_request = captured_requests[0]
    assert str(sent_request.url) == "https://api.telegram.org/botTESTTOKEN/sendMessage"
    request_payload = json.loads(sent_request.content)
    assert request_payload == {"chat_id": 42, "text": "hello"}


def test_api_error_raises():
    def fake_handler(request):
        return httpx.Response(200, json={"ok": False, "description": "Bad Request: chat not found"})

    client = TelegramClient("TESTTOKEN", transport=httpx.MockTransport(fake_handler))
    with pytest.raises(TelegramApiError):
        client.send_message(chat_id=1, text="x")


def test_recording_client_captures_calls():
    from tests.helpers import RecordingTelegramClient

    recording_client = RecordingTelegramClient()
    recording_client.send_message(chat_id=5, text="hi")
    assert recording_client.sent == [("sendMessage", {"chat_id": 5, "text": "hi"})]


def test_network_error_wrapped_in_telegram_api_error():
    def fake_handler(request):
        raise httpx.ConnectError("connection refused", request=request)

    client = TelegramClient("TESTTOKEN", transport=httpx.MockTransport(fake_handler))
    with pytest.raises(TelegramApiError):
        client.send_message(chat_id=1, text="x")


def test_non_json_response_wrapped_in_telegram_api_error():
    def fake_handler(request):
        return httpx.Response(502, text="<html>Bad Gateway</html>")

    client = TelegramClient("TESTTOKEN", transport=httpx.MockTransport(fake_handler))
    with pytest.raises(TelegramApiError):
        client.send_message(chat_id=1, text="x")
