"""ALM 同步 HTTP：托盘轮询与级联落库共用的阻塞 POST（无 Qt 依赖）。"""
from __future__ import annotations

import json
import ssl
from datetime import datetime
from http.client import HTTPSConnection
from typing import Any
from urllib.parse import urlsplit

from components.alm.http.alm_request_worker import normalize_authorization_header
from components.alm.http.alm_session_store import (
    derive_authorization_from_cookie,
    normalize_cookie_header,
)
from components.alm.http.alm_http_inflight import alm_http_request_scope


def execute_alm_post(url: str, payload: dict[str, Any], session: dict[str, Any]) -> dict[str, str]:
    with alm_http_request_scope("alm-post"):
        return _execute_alm_post_impl(url, payload, session)


def _execute_alm_post_impl(url: str, payload: dict[str, Any], session: dict[str, Any]) -> dict[str, str]:
    request_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cookie = str(session.get("cookie", "") or "")
    authorization = str(session.get("authorization", "") or "")
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError(f"Unsupported URL: {url}")

    conn = HTTPSConnection(
        parsed.hostname,
        parsed.port or 443,
        timeout=30,
        context=ssl.create_default_context(),
    )
    try:
        body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json;charset=UTF-8"}
        cookie_header = normalize_cookie_header(cookie)
        if cookie_header:
            headers["Cookie"] = cookie_header
        auth_header = normalize_authorization_header(authorization)
        if not auth_header and cookie_header:
            auth_header = normalize_authorization_header(
                derive_authorization_from_cookie(cookie_header)
            )
        if auth_header:
            headers["Authorization"] = auth_header
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"
        conn.request("POST", path, body=body_bytes, headers=headers)
        response = conn.getresponse()
        response_body = response.read()
        preview = response_body.decode("utf-8", errors="replace")
        try:
            preview = json.dumps(json.loads(preview), ensure_ascii=False, indent=2)
        except json.JSONDecodeError:
            pass
        return {
            "method": "POST",
            "url": url,
            "request_body": json.dumps(payload, ensure_ascii=False, indent=2),
            "status": str(response.status),
            "request_time": request_time,
            "response_preview": preview,
            "credential_type": "cookie" if cookie else "authorization",
        }
    finally:
        conn.close()


def is_auth_failure_result(result: dict[str, str]) -> bool:
    status = str(result.get("status", "")).strip()
    if status in {"401", "403"}:
        return True
    preview = str(result.get("response_preview", "")).lower()
    return "authfailure" in preview or "accesstokenexpired" in preview
