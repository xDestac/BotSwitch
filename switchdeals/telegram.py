"""Cliente minimo de la Bot API de Telegram (sin dependencias)."""

from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any

API = "https://api.telegram.org/bot{token}/{method}"
MAX_CAPTION = 1024


class TelegramError(RuntimeError):
    pass


def encode_multipart(fields: dict[str, str], files: dict[str, tuple[str, bytes, str]]) -> tuple[bytes, str]:
    """Construye un cuerpo multipart/form-data (testeable sin red)."""
    boundary = "----switchdeals" + uuid.uuid4().hex
    chunks: list[bytes] = []
    for name, value in fields.items():
        if value is None:
            continue
        chunks.append(f"--{boundary}\r\n".encode())
        chunks.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        chunks.append(str(value).encode("utf-8"))
        chunks.append(b"\r\n")
    for name, (filename, payload, content_type) in files.items():
        chunks.append(f"--{boundary}\r\n".encode())
        chunks.append(
            f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'.encode()
        )
        chunks.append(f"Content-Type: {content_type}\r\n\r\n".encode())
        chunks.append(payload)
        chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def buttons_markup(buttons: list[tuple[str, str]] | None) -> str | None:
    if not buttons:
        return None
    keyboard = [[{"text": label, "url": url}] for label, url in buttons if url]
    if not keyboard:
        return None
    return json.dumps({"inline_keyboard": keyboard}, ensure_ascii=False)


class Telegram:
    def __init__(self, token: str, chat_id: str, timeout: int = 40, delay: float = 1.4) -> None:
        self.token = (token or "").strip().lstrip("﻿").strip().strip('"').strip("'")
        self.chat_id = str(chat_id)
        self.timeout = timeout
        self.delay = delay

    def _redact(self, text: str) -> str:
        return text.replace(self.token, "***") if self.token else text

    def _perform(self, request: urllib.request.Request, retry=None) -> dict[str, Any]:
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            try:
                payload = json.loads(raw)
            except ValueError:
                raise TelegramError(self._redact(f"HTTP {exc.code}: {raw[:200] or 'sin cuerpo'}")) from exc
            if exc.code == 429 and retry is not None:
                retry_after = int((payload.get("parameters") or {}).get("retry_after", 3))
                time.sleep(min(retry_after, 30))
                return retry()
            raise TelegramError(self._redact(payload.get("description") or f"HTTP {exc.code}")) from exc
        except (UnicodeError, ValueError, http.client.InvalidURL) as exc:
            raise TelegramError(self._redact(f"Token con caracteres no validos: {exc}")) from exc
        except urllib.error.URLError as exc:
            raise TelegramError(self._redact(f"Sin conexion con Telegram: {exc}")) from exc

        if not payload.get("ok"):
            raise TelegramError(payload.get("description") or "respuesta no ok")
        time.sleep(self.delay)
        return payload.get("result") or {}

    def _post(self, method: str, fields: dict[str, str],
              files: dict[str, tuple[str, bytes, str]] | None = None) -> dict[str, Any]:
        body, content_type = encode_multipart(fields, files or {})
        request = urllib.request.Request(
            API.format(token=self.token, method=method),
            data=body,
            headers={"Content-Type": content_type},
            method="POST",
        )
        return self._perform(request, lambda: self._post(method, fields, files))

    def _get(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        query = urllib.parse.urlencode({k: str(v) for k, v in (params or {}).items() if v is not None})
        url = API.format(token=self.token, method=method) + ("?" + query if query else "")
        request = urllib.request.Request(url, headers={"Accept": "application/json"})
        return self._perform(request, lambda: self._get(method, params))

    # -- metodos de consulta ---------------------------------------------
    def get_me(self) -> dict:
        return self._get("getMe")

    def get_updates(self, offset: int | None = None, timeout: int = 0) -> list[dict]:
        fields = {"timeout": str(timeout)}
        if offset:
            fields["offset"] = str(offset)
        result = self._get("getUpdates", fields)
        return result if isinstance(result, list) else []

    def get_chat(self, chat_id: str) -> dict:
        return self._get("getChat", {"chat_id": str(chat_id)})

    def get_chat_member(self, chat_id: str, user_id: int) -> dict:
        return self._get("getChatMember", {"chat_id": str(chat_id), "user_id": str(user_id)})

    def send_message(self, text: str, buttons: list[tuple[str, str]] | None = None,
                     preview: bool = False) -> dict:
        fields = {
            "chat_id": self.chat_id,
            "text": text[:4096],
            "parse_mode": "HTML",
            "disable_web_page_preview": "false" if preview else "true",
        }
        markup = buttons_markup(buttons)
        if markup:
            fields["reply_markup"] = markup
        return self._post("sendMessage", fields)

    def send_photo(self, image: bytes, caption: str = "",
                   buttons: list[tuple[str, str]] | None = None,
                   filename: str = "oferta.jpg") -> dict:
        fields = {
            "chat_id": self.chat_id,
            "caption": caption[:MAX_CAPTION],
            "parse_mode": "HTML",
        }
        markup = buttons_markup(buttons)
        if markup:
            fields["reply_markup"] = markup
        return self._post("sendPhoto", fields, {"photo": (filename, image, "image/jpeg")})
