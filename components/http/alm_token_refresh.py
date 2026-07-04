from __future__ import annotations

import base64
import http.client
import json
import ssl
import time
from typing import Any
from urllib.parse import urlencode, urlsplit

from PyQt6.QtCore import QObject, QRunnable, pyqtSignal

from .alm_session_store import (
    ALM_OAUTH_CLIENT_ID,
    apply_oauth_token_response,
    clear_alm_refresh_token,
    load_alm_session,
    mask_token,
)
from .alm_http_inflight import alm_http_request_scope


ALM_OAUTH_TOKEN_URL = "https://alm.chint.com/identity/oauth/token"
REFRESH_SKEW_SEC = 300
REFRESH_HTTP_TIMEOUT_SEC = 30


def is_access_token_expiring_soon(session: dict[str, str] | None = None, *, skew_sec: int = REFRESH_SKEW_SEC) -> bool:
    from .alm_session_store import get_access_expires_at

    data = session if session is not None else load_alm_session()
    expires_at = get_access_expires_at(data)
    if expires_at is None:
        return False
    return expires_at <= int(time.time()) + max(0, int(skew_sec))


def has_alm_refresh_token(session: dict[str, str] | None = None) -> bool:
    data = session if session is not None else load_alm_session()
    return bool(str(data.get("refresh_token", "")).strip())


def refresh_alm_tokens_sync(*, reason: str = "manual") -> dict[str, Any]:
    with alm_http_request_scope("oauth-token"):
        return _refresh_alm_tokens_sync_impl(reason=reason)


def _refresh_alm_tokens_sync_impl(*, reason: str = "manual") -> dict[str, Any]:
    session = load_alm_session()
    refresh_token = str(session.get("refresh_token", "")).strip()
    if not refresh_token:
        return {"ok": False, "reason": reason, "error": "missing_refresh_token"}

    client_id = str(session.get("client_id", "")).strip() or ALM_OAUTH_CLIENT_ID
    body = urlencode(
        {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": client_id,
        }
    ).encode("utf-8")

    parsed = urlsplit(ALM_OAUTH_TOKEN_URL)
    conn: http.client.HTTPSConnection | None = None
    try:
        conn = http.client.HTTPSConnection(
            parsed.hostname or "alm.chint.com",
            parsed.port or 443,
            timeout=REFRESH_HTTP_TIMEOUT_SEC,
            context=ssl.create_default_context(),
        )
        path = parsed.path or "/identity/oauth/token"
        if parsed.query:
            path = f"{path}?{parsed.query}"
        conn.request(
            "POST",
            path,
            body=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        response = conn.getresponse()
        raw = response.read()
        status = int(response.status)
        text = raw.decode("utf-8", errors="replace")
    except Exception as exc:
        return {"ok": False, "reason": reason, "error": str(exc)}
    finally:
        if conn is not None:
            conn.close()

    if status != 200:
        if status in {400, 401, 403}:
            clear_alm_refresh_token()
        preview = text[:240].replace("\n", " ")
        return {
            "ok": False,
            "reason": reason,
            "status": status,
            "error": preview or f"HTTP {status}",
            "refresh_token": mask_token(refresh_token),
        }

    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        return {"ok": False, "reason": reason, "error": f"invalid_json: {exc}"}

    if not isinstance(payload, dict) or not str(payload.get("access_token", "")).strip():
        clear_alm_refresh_token()
        return {"ok": False, "reason": reason, "error": "missing_access_token"}

    saved = apply_oauth_token_response(payload, source=f"oauth-refresh:{reason}")
    return {
        "ok": True,
        "reason": reason,
        "status": status,
        "expires_in": payload.get("expires_in"),
        "refresh_token": mask_token(str(saved.get("refresh_token", ""))),
    }


class AlmTokenRefreshSignals(QObject):
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)


class AlmTokenRefreshTask(QRunnable):
    def __init__(self, *, reason: str = "background"):
        super().__init__()
        self.reason = reason.strip() or "background"
        self.signals = AlmTokenRefreshSignals()

    def run(self) -> None:
        try:
            result = refresh_alm_tokens_sync(reason=self.reason)
            if result.get("ok"):
                self.signals.finished.emit(result)
            else:
                self.signals.error.emit(str(result.get("error", "refresh failed")))
        except Exception as exc:
            self.signals.error.emit(str(exc))
