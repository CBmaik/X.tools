from __future__ import annotations

import base64
import json
import os
import time
from datetime import datetime
from typing import Any

from components.alm.http.alm_config_store import (
    SECTION_SESSION,
    alm_config_mtime,
    get_alm_config_path,
    load_alm_config_section,
    save_alm_config_section,
)
from utils.path_manager import global_path_manager


ALM_SESSION_FILE = "alm_config.json"  # legacy alias → unified config
LEGACY_AUTH_FILE = "authorization.json"
SESSION_COOKIE_KEY = "cookie"
SESSION_AUTHORIZATION_KEY = "authorization"
SESSION_REFRESH_TOKEN_KEY = "refresh_token"
SESSION_CLIENT_ID_KEY = "client_id"
SESSION_ACCESS_EXPIRES_AT_KEY = "access_expires_at"
SESSION_UPDATED_AT_KEY = "updated_at"
SESSION_SOURCE_KEY = "source"
SESSION_CURRENT_USER_NAME_KEY = "current_user_name"
SESSION_CURRENT_USER_UUID_KEY = "current_user_uuid"
ONES_LT_COOKIE_KEY = "ones-lt"
ALM_OAUTH_CLIENT_ID = "ones.v1"


def get_alm_session_path() -> str:
    return get_alm_config_path()


def get_legacy_authorization_path() -> str:
    return os.path.join(global_path_manager.get_config_path(), LEGACY_AUTH_FILE)


def mask_token(value: str, *, visible: int = 8) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if len(text) <= visible:
        return text
    return f"{text[:visible]}..."


_OAUTH_REFRESH_REASON_LABELS = {
    "watch-expired": "定时巡检（凭证已过期）",
    "watch-refresh": "定时巡检",
    "watch-proactive": "定时巡检（提前刷新）",
    "stamps-pre-request": "基础数据请求前",
    "list-pre-request": "列表请求前",
    "member-search-pre-request": "成员搜索请求前",
    "stamps-expired": "基础数据（凭证已过期）",
    "list-expired": "列表（凭证已过期）",
    "request-rejected": "接口鉴权失败",
    "member-search-rejected": "成员搜索鉴权失败",
    "member-search-session-missing": "成员搜索（会话缺失）",
    "authorization-expired": "凭证已过期",
    "session-missing": "会话缺失",
}


def format_alm_session_source(source: str | None) -> str:
    normalized = str(source or "").strip()
    if not normalized:
        return "未知"

    if normalized.startswith("browser:"):
        rest = normalized.split(":", 1)[1].strip() or "Default"
        # browser:edge:Default | browser:chrome:Profile 1 | browser:Default (legacy)
        parts = [p for p in rest.split(":") if p]
        if len(parts) >= 2 and parts[0].lower() in {"edge", "chrome"}:
            kind = "Edge" if parts[0].lower() == "edge" else "Chrome"
            profile = ":".join(parts[1:]).strip() or "Default"
            return f"浏览器登录（{kind} · {profile}）"
        return f"浏览器登录（Edge · {rest}）"

    if normalized.startswith("oauth-refresh:"):
        reason = normalized.split(":", 1)[1].strip()
        detail = _OAUTH_REFRESH_REASON_LABELS.get(reason, reason or "后台刷新")
        return f"刷新鉴权（{detail}）"

    if normalized == "authorization-dialog":
        return "手动粘贴 Authorization"

    return normalized


def normalize_cookie_header(value: str | None) -> str | None:
    if value is None:
        return None

    normalized = value.strip()
    if not normalized:
        return None

    if normalized.lower().startswith("cookie:"):
        normalized = normalized.split(":", 1)[1].strip()

    normalized = normalized.replace("\r", "\n")
    parts = [part.strip().rstrip(";") for part in normalized.split("\n")]
    parts = [part for part in parts if part]
    if len(parts) > 1:
        normalized = "; ".join(parts)
    else:
        normalized = parts[0] if parts else normalized

    return normalized or None


def extract_cookie_value(cookie_header: str | None, key: str) -> str | None:
    normalized = normalize_cookie_header(cookie_header)
    if not normalized or not key:
        return None

    target = f"{key}="
    for part in normalized.split(";"):
        piece = part.strip()
        if piece.startswith(target):
            value = piece[len(target) :].strip()
            return value or None
    return None


def update_ones_lt_in_cookie(cookie_header: str | None, access_token: str) -> str | None:
    normalized = normalize_cookie_header(cookie_header)
    token = str(access_token or "").strip()
    if token.lower().startswith("bearer "):
        token = token.split(" ", 1)[1].strip()
    if not token:
        return normalized

    if not normalized:
        return f"{ONES_LT_COOKIE_KEY}={token}"

    parts: list[str] = []
    replaced = False
    for part in normalized.split(";"):
        piece = part.strip()
        if not piece:
            continue
        if piece.startswith(f"{ONES_LT_COOKIE_KEY}="):
            parts.append(f"{ONES_LT_COOKIE_KEY}={token}")
            replaced = True
        else:
            parts.append(piece)
    if not replaced:
        parts.append(f"{ONES_LT_COOKIE_KEY}={token}")
    return "; ".join(parts)


def derive_authorization_from_cookie(cookie_header: str | None) -> str | None:
    token = extract_cookie_value(cookie_header, ONES_LT_COOKIE_KEY)
    if not token:
        return None
    if token.startswith("Bearer "):
        return token
    return f"Bearer {token}"


def decode_jwt_exp(token_or_bearer: str | None) -> int | None:
    normalized = str(token_or_bearer or "").strip()
    if not normalized:
        return None
    if normalized.lower().startswith("bearer "):
        normalized = normalized.split(" ", 1)[1].strip()

    parts = normalized.split(".")
    if len(parts) < 2:
        return None

    payload = parts[1]
    payload += "=" * (-len(payload) % 4)
    try:
        decoded = base64.urlsafe_b64decode(payload.encode("ascii"))
        data = json.loads(decoded.decode("utf-8"))
    except Exception:
        return None

    exp = data.get("exp")
    return int(exp) if isinstance(exp, (int, float)) else None


def get_access_expires_at(session: dict[str, str]) -> int | None:
    stored = str(session.get(SESSION_ACCESS_EXPIRES_AT_KEY, "")).strip()
    if stored.isdigit():
        return int(stored)

    authorization = str(session.get(SESSION_AUTHORIZATION_KEY, "")).strip()
    if authorization:
        jwt_exp = decode_jwt_exp(authorization)
        if jwt_exp is not None:
            return jwt_exp

    cookie = session.get(SESSION_COOKIE_KEY, "")
    return decode_jwt_exp(extract_cookie_value(cookie, ONES_LT_COOKIE_KEY))


def _read_json(path: str) -> dict[str, Any]:
    if not os.path.exists(path):
        return {}

    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, json.JSONDecodeError):
        return {}

    return data if isinstance(data, dict) else {}


def _read_raw_session() -> dict[str, Any]:
    return load_alm_config_section(SECTION_SESSION)


_SESSION_CACHE: dict[str, str] | None = None
_SESSION_CACHE_MTIME: float | None = None
_SESSION_CACHE_PATH: str | None = None


def invalidate_alm_session_cache() -> None:
    global _SESSION_CACHE, _SESSION_CACHE_MTIME, _SESSION_CACHE_PATH
    _SESSION_CACHE = None
    _SESSION_CACHE_MTIME = None
    _SESSION_CACHE_PATH = None


def _load_alm_session_uncached() -> dict[str, str]:
    data = _read_raw_session()
    if not data:
        legacy_authorization = load_legacy_authorization()
        if legacy_authorization:
            return {
                SESSION_AUTHORIZATION_KEY: legacy_authorization,
            }
        return {}

    cookie = normalize_cookie_header(data.get(SESSION_COOKIE_KEY))
    authorization = str(data.get(SESSION_AUTHORIZATION_KEY, "")).strip()
    if not authorization and cookie:
        authorization = derive_authorization_from_cookie(cookie) or ""
    source = str(data.get(SESSION_SOURCE_KEY, "")).strip()
    updated_at = str(data.get(SESSION_UPDATED_AT_KEY, "")).strip()
    refresh_token = str(data.get(SESSION_REFRESH_TOKEN_KEY, "")).strip()
    client_id = str(data.get(SESSION_CLIENT_ID_KEY, "")).strip() or ALM_OAUTH_CLIENT_ID
    access_expires_at = str(data.get(SESSION_ACCESS_EXPIRES_AT_KEY, "")).strip()

    result: dict[str, str] = {}
    if cookie:
        result[SESSION_COOKIE_KEY] = cookie
    if authorization:
        result[SESSION_AUTHORIZATION_KEY] = authorization
    if refresh_token:
        result[SESSION_REFRESH_TOKEN_KEY] = refresh_token
    if client_id:
        result[SESSION_CLIENT_ID_KEY] = client_id
    if access_expires_at:
        result[SESSION_ACCESS_EXPIRES_AT_KEY] = access_expires_at
    if source:
        result[SESSION_SOURCE_KEY] = source
    if updated_at:
        result[SESSION_UPDATED_AT_KEY] = updated_at
    return result


def load_alm_session() -> dict[str, str]:
    global _SESSION_CACHE, _SESSION_CACHE_MTIME, _SESSION_CACHE_PATH
    path = get_alm_session_path()
    mtime = alm_config_mtime()
    if (
        _SESSION_CACHE is not None
        and _SESSION_CACHE_PATH == path
        and _SESSION_CACHE_MTIME == mtime
    ):
        return dict(_SESSION_CACHE)
    result = _load_alm_session_uncached()
    _SESSION_CACHE = dict(result)
    _SESSION_CACHE_MTIME = mtime
    _SESSION_CACHE_PATH = path
    return dict(result)


def load_legacy_authorization() -> str:
    data = _read_json(get_legacy_authorization_path())
    value = data.get("authorization", "")
    return value if isinstance(value, str) else ""


def _write_session(updated: dict[str, str]) -> None:
    updated[SESSION_UPDATED_AT_KEY] = datetime.now().isoformat(timespec="seconds")
    save_alm_config_section(SECTION_SESSION, updated)
    invalidate_alm_session_cache()


def save_alm_session(
    *,
    cookie: str | None = None,
    authorization: str | None = None,
    refresh_token: str | None = None,
    client_id: str | None = None,
    access_expires_at: int | None = None,
    source: str | None = None,
    clear_refresh_token: bool = False,
) -> None:
    current = dict(_read_raw_session())
    updated: dict[str, str] = {
        key: str(value)
        for key, value in current.items()
        if isinstance(value, (str, int, float)) and str(value).strip()
    }

    if cookie is not None:
        normalized_cookie = normalize_cookie_header(cookie)
        if normalized_cookie:
            updated[SESSION_COOKIE_KEY] = normalized_cookie
            if authorization is None:
                derived_authorization = derive_authorization_from_cookie(normalized_cookie)
                if derived_authorization:
                    updated[SESSION_AUTHORIZATION_KEY] = derived_authorization
        else:
            updated.pop(SESSION_COOKIE_KEY, None)

    if authorization is not None:
        normalized_authorization = authorization.strip()
        if normalized_authorization:
            updated[SESSION_AUTHORIZATION_KEY] = normalized_authorization
            jwt_exp = decode_jwt_exp(normalized_authorization)
            if jwt_exp is not None:
                updated[SESSION_ACCESS_EXPIRES_AT_KEY] = str(jwt_exp)
        else:
            updated.pop(SESSION_AUTHORIZATION_KEY, None)
            updated.pop(SESSION_ACCESS_EXPIRES_AT_KEY, None)

    if refresh_token is not None:
        normalized_refresh = refresh_token.strip()
        if normalized_refresh:
            updated[SESSION_REFRESH_TOKEN_KEY] = normalized_refresh
        else:
            updated.pop(SESSION_REFRESH_TOKEN_KEY, None)

    if clear_refresh_token:
        updated.pop(SESSION_REFRESH_TOKEN_KEY, None)

    if client_id is not None:
        normalized_client = client_id.strip() or ALM_OAUTH_CLIENT_ID
        updated[SESSION_CLIENT_ID_KEY] = normalized_client

    if access_expires_at is not None:
        if access_expires_at > 0:
            updated[SESSION_ACCESS_EXPIRES_AT_KEY] = str(int(access_expires_at))
        else:
            updated.pop(SESSION_ACCESS_EXPIRES_AT_KEY, None)

    if source is not None:
        normalized_source = source.strip()
        if normalized_source:
            updated[SESSION_SOURCE_KEY] = normalized_source
        else:
            updated.pop(SESSION_SOURCE_KEY, None)

    _write_session(updated)


def clear_alm_refresh_token() -> None:
    current = dict(_read_raw_session())
    if SESSION_REFRESH_TOKEN_KEY not in current:
        return
    updated = {
        key: str(value)
        for key, value in current.items()
        if isinstance(value, (str, int, float)) and str(value).strip()
    }
    updated.pop(SESSION_REFRESH_TOKEN_KEY, None)
    _write_session(updated)


def apply_oauth_token_response(payload: dict[str, Any], *, source: str = "oauth-refresh") -> dict[str, str]:
    access_token = str(payload.get("access_token", "")).strip()
    refresh_token = str(payload.get("refresh_token", "")).strip()
    expires_in = payload.get("expires_in")

    if not access_token:
        raise ValueError("OAuth response missing access_token")

    authorization = access_token if access_token.startswith("Bearer ") else f"Bearer {access_token}"
    jwt_exp = decode_jwt_exp(access_token)
    expires_at = jwt_exp
    if isinstance(expires_in, (int, float)) and int(expires_in) > 0:
        computed = int(time.time()) + int(expires_in)
        expires_at = min(computed, jwt_exp) if jwt_exp is not None else computed

    current = load_alm_session()
    cookie = update_ones_lt_in_cookie(current.get(SESSION_COOKIE_KEY, ""), access_token)

    save_kwargs: dict[str, Any] = {
        "authorization": authorization,
        "source": source,
        "access_expires_at": expires_at,
    }
    if cookie:
        save_kwargs["cookie"] = cookie
    if refresh_token:
        save_kwargs["refresh_token"] = refresh_token
    client_id = str(payload.get("client_id", "")).strip()
    if client_id:
        save_kwargs["client_id"] = client_id

    save_alm_session(**save_kwargs)
    return load_alm_session()


def load_alm_current_user() -> dict[str, str]:
    # 须读原始 session 文件：load_alm_session() 仅暴露鉴权字段，不含 current_user_name
    data = _read_raw_session()
    name = str(data.get(SESSION_CURRENT_USER_NAME_KEY, "")).strip()
    user_uuid = str(data.get(SESSION_CURRENT_USER_UUID_KEY, "")).strip()
    result: dict[str, str] = {}
    if name:
        result["name"] = name
    if user_uuid:
        result["uuid"] = user_uuid
    return result


def save_alm_current_user(*, name: str | None = None, uuid: str | None = None) -> None:
    current = dict(_read_raw_session())
    updated: dict[str, str] = {
        key: str(value)
        for key, value in current.items()
        if isinstance(value, (str, int, float)) and str(value).strip()
    }
    if name is not None:
        normalized_name = str(name).strip()
        if normalized_name:
            updated[SESSION_CURRENT_USER_NAME_KEY] = normalized_name
        else:
            updated.pop(SESSION_CURRENT_USER_NAME_KEY, None)
    if uuid is not None:
        normalized_uuid = str(uuid).strip()
        if normalized_uuid:
            updated[SESSION_CURRENT_USER_UUID_KEY] = normalized_uuid
        else:
            updated.pop(SESSION_CURRENT_USER_UUID_KEY, None)
    _write_session(updated)


def clear_alm_current_user() -> None:
    save_alm_current_user(name="", uuid="")
