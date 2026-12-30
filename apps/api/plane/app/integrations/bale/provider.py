"""The documented subset of the Bale API used by the integration."""
import json
import logging
from typing import Any

import requests

from .config import Config


class BaleError(Exception):
    def __init__(self, code: int = 0, retry_after: int = 0):
        super().__init__("Bale API request failed")
        self.code = code
        self.retry_after = retry_after

    @property
    def permanent(self) -> bool:
        return self.code in {400, 401, 403, 404}


class BaleClient:
    def __init__(self, config: Config, session: requests.Session | None = None):
        self.config = config
        self.session = session or requests.Session()
        self.session.trust_env = False
        # The provider puts its token in the request path. Keep HTTP wire logging off.
        logging.getLogger("urllib3.connectionpool").setLevel(logging.WARNING)

    def _call(self, method: str, payload: dict[str, Any] | None = None, *, wait: int = 0) -> Any:
        try:
            with self.session.post(
                f"{self.config.api_origin}/bot{self.config.token}/{method}",
                json=payload or {}, timeout=(5, wait + 10), allow_redirects=False, stream=True,
            ) as response:
                chunks = bytearray()
                for chunk in response.iter_content(8192):
                    chunks.extend(chunk)
                    if len(chunks) > 1_048_576:
                        raise BaleError()
                result = json.loads(chunks)
                if not isinstance(result, dict):
                    raise BaleError()
                if response.status_code != 200 or result.get("ok") is not True:
                    params = result.get("parameters")
                    seconds = params.get("retry_after") if isinstance(params, dict) else None
                    code = result.get("error_code")
                    raise BaleError(
                        code if type(code) is int else response.status_code,
                        max(0, min(seconds, 86400)) if type(seconds) is int else 0,
                    )
                return result.get("result")
        except (requests.RequestException, ValueError, UnicodeError):
            raise BaleError() from None

    def identity(self) -> dict:
        bot = self._call("getMe")
        if not isinstance(bot, dict) or type(bot.get("id")) is not int:
            raise BaleError()
        if self.config.username and str(bot.get("username", "")).lower() != self.config.username.lower():
            raise BaleError(401)
        return bot

    def webhook_active(self) -> bool:
        result = self._call("getWebhookInfo")
        if not isinstance(result, dict) or not isinstance(result.get("url"), str):
            raise BaleError()
        return bool(result["url"])

    def updates(self, offset: int, wait: int) -> list[dict]:
        result = self._call("getUpdates", {"offset": offset, "timeout": wait, "limit": 50}, wait=wait)
        if not isinstance(result, list) or any(not isinstance(row, dict) for row in result):
            raise BaleError()
        return result

    def send(self, chat_id: int, text: str, buttons: list[list[dict]] | None = None) -> int | None:
        payload = {"chat_id": chat_id, "text": text[:3900]}
        buttons = [row for row in buttons or [] if row]
        if buttons:
            payload["reply_markup"] = {"inline_keyboard": buttons}
        try:
            result = self._call("sendMessage", payload)
        except BaleError as error:
            if not buttons or error.code != 400:
                raise
            result = self._send_fallback(payload, buttons)
        if not isinstance(result, dict) or type(result.get("message_id")) is not int:
            raise BaleError()
        return result["message_id"]

    def _send_fallback(self, payload, buttons):
        links = [button["url"] for row in buttons for button in row if button.get("url")]
        if links:
            callbacks = [[button for button in row if button.get("callback_data")] for row in buttons]
            callbacks = [row for row in callbacks if row]
            if links[0] not in payload["text"]:
                payload["text"] = (payload["text"][:3500] + "\n" + links[0])[:3900]
            if callbacks:
                payload["reply_markup"] = {"inline_keyboard": callbacks}
                try:
                    return self._call("sendMessage", payload)
                except BaleError as error:
                    if error.code != 400:
                        raise
        payload.pop("reply_markup", None)
        confirmation = next(
            (button["callback_data"][2:] for row in buttons for button in row
             if button.get("callback_data", "").startswith("c:")), "",
        )
        fallback = f"تأیید /confirm {confirmation}\nلغو /cancel" if confirmation else "برای باز کردن منو /menu را بفرستید."
        payload["text"] = payload["text"][:3800] + "\n\n" + fallback
        return self._call("sendMessage", payload)

    def answer(self, callback_id: str) -> None:
        self._call("answerCallbackQuery", {"callback_query_id": callback_id})

    def close(self) -> None:
        self.session.close()
