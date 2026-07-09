import httpx

TELEGRAM_API_BASE = "https://api.telegram.org"


class TelegramApiError(Exception):
    pass


class TelegramClient:
    def __init__(self, bot_token, transport=None):
        self.bot_token = bot_token
        if transport is None:
            self.http_client = httpx.Client(timeout=30)
        else:
            self.http_client = httpx.Client(timeout=30, transport=transport)

    def call_method(self, method_name, payload):
        url = f"{TELEGRAM_API_BASE}/bot{self.bot_token}/{method_name}"
        try:
            response = self.http_client.post(url, json=payload)
            response_body = response.json()
        except httpx.HTTPError as http_error:
            raise TelegramApiError(f"telegram request failed: {http_error}") from http_error
        except ValueError as json_error:
            raise TelegramApiError("telegram returned a non-JSON response") from json_error
        if not response_body.get("ok"):
            raise TelegramApiError(response_body.get("description", "unknown telegram error"))
        return response_body["result"]

    def send_message(self, chat_id, text, reply_markup=None):
        payload = {"chat_id": chat_id, "text": text}
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        return self.call_method("sendMessage", payload)

    def answer_callback_query(self, callback_query_id, text=None):
        payload = {"callback_query_id": callback_query_id}
        if text is not None:
            payload["text"] = text
        return self.call_method("answerCallbackQuery", payload)

    def set_webhook(self, webhook_url, secret_token):
        payload = {"url": webhook_url, "secret_token": secret_token}
        return self.call_method("setWebhook", payload)

    def get_updates(self, offset):
        payload = {"offset": offset, "timeout": 25}
        return self.call_method("getUpdates", payload)

    def send_document(self, chat_id, filename, file_bytes):
        url = f"{TELEGRAM_API_BASE}/bot{self.bot_token}/sendDocument"
        files = {"document": (filename, file_bytes)}
        try:
            response = self.http_client.post(url, data={"chat_id": chat_id}, files=files)
            response_body = response.json()
        except httpx.HTTPError as http_error:
            raise TelegramApiError(f"telegram request failed: {http_error}") from http_error
        except ValueError as json_error:
            raise TelegramApiError("telegram returned a non-JSON response") from json_error
        if not response_body.get("ok"):
            raise TelegramApiError(response_body.get("description", "unknown telegram error"))
        return response_body["result"]
