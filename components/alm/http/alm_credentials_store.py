from __future__ import annotations

from datetime import datetime

from components.alm.http.alm_config_store import (
    SECTION_CREDENTIALS,
    clear_alm_config_section,
    load_alm_config_section,
    save_alm_config_section,
    update_alm_config_section,
)


ALM_CREDENTIALS_FILE = "alm_config.json"  # legacy alias → unified config
CREDENTIALS_USERNAME_KEY = "username"
CREDENTIALS_PASSWORD_KEY = "password"
CREDENTIALS_REMEMBER_KEY = "remember"
CREDENTIALS_BROWSER_HEADED_KEY = "browser_headed"
CREDENTIALS_BROWSER_KIND_KEY = "browser_kind"
CREDENTIALS_UPDATED_AT_KEY = "updated_at"

BROWSER_KIND_EDGE = "edge"
BROWSER_KIND_CHROME = "chrome"
DEFAULT_BROWSER_KIND = BROWSER_KIND_EDGE
ALLOWED_BROWSER_KINDS = frozenset({BROWSER_KIND_EDGE, BROWSER_KIND_CHROME})


def normalize_alm_browser_kind(value: object) -> str:
    kind = str(value or "").strip().lower()
    if kind in ALLOWED_BROWSER_KINDS:
        return kind
    return DEFAULT_BROWSER_KIND


def load_alm_browser_headed() -> bool:
    data = load_alm_config_section(SECTION_CREDENTIALS)
    return bool(data.get(CREDENTIALS_BROWSER_HEADED_KEY, False))


def load_alm_browser_kind() -> str:
    data = load_alm_config_section(SECTION_CREDENTIALS)
    return normalize_alm_browser_kind(data.get(CREDENTIALS_BROWSER_KIND_KEY))


def load_alm_credentials() -> dict[str, str]:
    data = load_alm_config_section(SECTION_CREDENTIALS)
    username = str(data.get(CREDENTIALS_USERNAME_KEY, "")).strip()
    password = str(data.get(CREDENTIALS_PASSWORD_KEY, ""))
    remember = bool(data.get(CREDENTIALS_REMEMBER_KEY, True))
    browser_headed = bool(data.get(CREDENTIALS_BROWSER_HEADED_KEY, False))
    browser_kind = normalize_alm_browser_kind(data.get(CREDENTIALS_BROWSER_KIND_KEY))
    result: dict[str, str] = {}
    if username:
        result[CREDENTIALS_USERNAME_KEY] = username
    if password:
        result[CREDENTIALS_PASSWORD_KEY] = password
    result[CREDENTIALS_REMEMBER_KEY] = "1" if remember else "0"
    result[CREDENTIALS_BROWSER_HEADED_KEY] = "1" if browser_headed else "0"
    result[CREDENTIALS_BROWSER_KIND_KEY] = browser_kind
    updated_at = str(data.get(CREDENTIALS_UPDATED_AT_KEY, "")).strip()
    if updated_at:
        result[CREDENTIALS_UPDATED_AT_KEY] = updated_at
    return result


def save_alm_credentials(
    username: str,
    password: str,
    remember: bool = True,
    *,
    browser_headed: bool | None = None,
    browser_kind: str | None = None,
) -> None:
    headed = load_alm_browser_headed() if browser_headed is None else bool(browser_headed)
    kind = (
        load_alm_browser_kind()
        if browser_kind is None
        else normalize_alm_browser_kind(browser_kind)
    )
    payload = {
        CREDENTIALS_USERNAME_KEY: username.strip(),
        CREDENTIALS_PASSWORD_KEY: password,
        CREDENTIALS_REMEMBER_KEY: bool(remember),
        CREDENTIALS_BROWSER_HEADED_KEY: headed,
        CREDENTIALS_BROWSER_KIND_KEY: kind,
        CREDENTIALS_UPDATED_AT_KEY: datetime.now().isoformat(timespec="seconds"),
    }
    save_alm_config_section(SECTION_CREDENTIALS, payload)


def save_alm_browser_headed(headed: bool) -> None:
    def _mutate(data: dict) -> dict:
        data[CREDENTIALS_BROWSER_HEADED_KEY] = bool(headed)
        if CREDENTIALS_UPDATED_AT_KEY not in data:
            data[CREDENTIALS_UPDATED_AT_KEY] = datetime.now().isoformat(timespec="seconds")
        return data

    update_alm_config_section(SECTION_CREDENTIALS, _mutate)


def save_alm_browser_kind(kind: str) -> None:
    normalized = normalize_alm_browser_kind(kind)

    def _mutate(data: dict) -> dict:
        data[CREDENTIALS_BROWSER_KIND_KEY] = normalized
        if CREDENTIALS_UPDATED_AT_KEY not in data:
            data[CREDENTIALS_UPDATED_AT_KEY] = datetime.now().isoformat(timespec="seconds")
        return data

    update_alm_config_section(SECTION_CREDENTIALS, _mutate)


def clear_alm_credentials() -> None:
    clear_alm_config_section(SECTION_CREDENTIALS)
