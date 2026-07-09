from app.bot.telegram import TelegramClient


class RecordingTelegramClient(TelegramClient):
    def __init__(self):
        super().__init__(bot_token="RECORDING")
        self.sent = []

    def call_method(self, method_name, payload):
        self.sent.append((method_name, payload))
        return {}

    def send_document(self, chat_id, filename, file_bytes):
        self.sent.append(("sendDocument", {"chat_id": chat_id, "filename": filename}))
        return {}
