from __future__ import annotations

import http.client
import json
import ssl
from typing import Any
from urllib.parse import urlsplit

from PyQt6.QtCore import QObject, QRunnable, pyqtSignal

from .alm_request_worker import normalize_authorization_header
from .alm_session_store import derive_authorization_from_cookie, load_alm_session, normalize_cookie_header, save_alm_current_user
from .alm_http_inflight import alm_http_request_scope

ALM_CURRENT_USER_URL = "https://alm.chint.com/project/api/project/users/me"
CURRENT_USER_HTTP_TIMEOUT_SEC = 30


def fetch_alm_current_user_sync() -> dict[str, Any]:
    with alm_http_request_scope("current-user"):
        return _fetch_alm_current_user_sync_impl()


def _fetch_alm_current_user_sync_impl() -> dict[str, Any]:
    session = load_alm_session()
    cookie_header = normalize_cookie_header(session.get("cookie", ""))
    auth_header = normalize_authorization_header(session.get("authorization", ""))
    if not auth_header and cookie_header:
        auth_header = normalize_authorization_header(derive_authorization_from_cookie(cookie_header))
    if not auth_header and not cookie_header:
        return {"ok": False, "error": "missing_credentials"}

    parsed = urlsplit(ALM_CURRENT_USER_URL)
    conn: http.client.HTTPSConnection | None = None
    try:
        conn = http.client.HTTPSConnection(
            parsed.hostname or "alm.chint.com",
            parsed.port or 443,
            timeout=CURRENT_USER_HTTP_TIMEOUT_SEC,
            context=ssl.create_default_context(),
        )
        headers: dict[str, str] = {"Accept": "application/json"}
        if cookie_header:
            headers["Cookie"] = cookie_header
        if auth_header:
            headers["Authorization"] = auth_header
        path = parsed.path or "/project/api/project/users/me"
        if parsed.query:
            path = f"{path}?{parsed.query}"
        conn.request("GET", path, headers=headers)
        response = conn.getresponse()
        raw = response.read()
        status = int(response.status)
        text = raw.decode("utf-8", errors="replace")
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    finally:
        if conn is not None:
            conn.close()

    if status != 200:
        preview = text[:240].replace("\n", " ")
        return {"ok": False, "status": status, "error": preview or f"HTTP {status}"}

    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        return {"ok": False, "error": f"invalid_json: {exc}"}

    if not isinstance(payload, dict):
        return {"ok": False, "error": "invalid_payload"}

    name = str(payload.get("name", "")).strip()
    user_uuid = str(payload.get("uuid", "")).strip()
    if not name:
        return {"ok": False, "error": "missing_name"}

    save_alm_current_user(name=name, uuid=user_uuid or None)
    return {"ok": True, "name": name, "uuid": user_uuid}


class AlmCurrentUserSignals(QObject):
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)


class AlmCurrentUserTask(QRunnable):
    def __init__(self) -> None:
        super().__init__()
        self.signals = AlmCurrentUserSignals()

    def run(self) -> None:
        try:
            result = fetch_alm_current_user_sync()
            if result.get("ok"):
                self.signals.finished.emit(
                    {"name": str(result.get("name", "")), "uuid": str(result.get("uuid", ""))}
                )
            else:
                self.signals.error.emit(str(result.get("error", "fetch failed")))
        except Exception as exc:
            self.signals.error.emit(str(exc))
