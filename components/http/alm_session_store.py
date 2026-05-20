from __future__ import annotations

import json
import os
from datetime import datetime
from typing import Any

from utils.path_manager import global_path_manager


ALM_SESSION_FILE = "alm_session.json"
LEGACY_AUTH_FILE = "authorization.json"
SESSION_COOKIE_KEY = "cookie"
SESSION_AUTHORIZATION_KEY = "authorization"
SESSION_UPDATED_AT_KEY = "updated_at"
SESSION_SOURCE_KEY = "source"
ONES_LT_COOKIE_KEY = "ones-lt"


def get_alm_session_path() -> str:
    return os.path.join(global_path_manager.get_config_path(), ALM_SESSION_FILE)


def get_legacy_authorization_path() -> str:
    return os.path.join(global_path_manager.get_config_path(), LEGACY_AUTH_FILE)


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
            value = piece[len(target):].strip()
            return value or None
    return None


def derive_authorization_from_cookie(cookie_header: str | None) -> str | None:
    token = extract_cookie_value(cookie_header, ONES_LT_COOKIE_KEY)
    if not token:
        return None
    if token.startswith("Bearer "):
        return token
    return f"Bearer {token}"


def _read_json(path: str) -> dict[str, Any]:
    if not os.path.exists(path):
        return {}

    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, json.JSONDecodeError):
        return {}

    return data if isinstance(data, dict) else {}


def load_alm_session() -> dict[str, str]:
    data = _read_json(get_alm_session_path())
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

    result: dict[str, str] = {}
    if cookie:
        result[SESSION_COOKIE_KEY] = cookie
    if authorization:
        result[SESSION_AUTHORIZATION_KEY] = authorization
    if source:
        result[SESSION_SOURCE_KEY] = source
    if updated_at:
        result[SESSION_UPDATED_AT_KEY] = updated_at
    return result


def load_alm_cookie() -> str:
    return load_alm_session().get(SESSION_COOKIE_KEY, "")


def load_alm_authorization() -> str:
    return load_alm_session().get(SESSION_AUTHORIZATION_KEY, "")


def load_legacy_authorization() -> str:
    data = _read_json(get_legacy_authorization_path())
    value = data.get("authorization", "")
    return value if isinstance(value, str) else ""


def save_alm_session(
    *,
    cookie: str | None = None,
    authorization: str | None = None,
    source: str | None = None,
) -> None:
    current = load_alm_session()
    updated: dict[str, str] = dict(current)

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
        else:
            updated.pop(SESSION_AUTHORIZATION_KEY, None)

    if source is not None:
        normalized_source = source.strip()
        if normalized_source:
            updated[SESSION_SOURCE_KEY] = normalized_source
        else:
            updated.pop(SESSION_SOURCE_KEY, None)

    updated[SESSION_UPDATED_AT_KEY] = datetime.now().isoformat(timespec="seconds")

    path = get_alm_session_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp_path = f"{path}.tmp"
    with open(temp_path, "w", encoding="utf-8") as file:
        json.dump(updated, file, ensure_ascii=False, indent=2)
        file.write("\n")
    os.replace(temp_path, path)


def clear_alm_session() -> None:
    for path in (get_alm_session_path(), get_legacy_authorization_path()):
        if os.path.exists(path):
            os.remove(path)
