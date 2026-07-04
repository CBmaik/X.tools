from __future__ import annotations

import json
import os
from datetime import datetime

from utils.path_manager import global_path_manager


ALM_CREDENTIALS_FILE = "alm_credentials.json"
CREDENTIALS_USERNAME_KEY = "username"
CREDENTIALS_PASSWORD_KEY = "password"
CREDENTIALS_REMEMBER_KEY = "remember"
CREDENTIALS_BROWSER_HEADED_KEY = "browser_headed"
CREDENTIALS_UPDATED_AT_KEY = "updated_at"


def get_alm_credentials_path() -> str:
    return os.path.join(global_path_manager.get_config_path(), ALM_CREDENTIALS_FILE)


def _read_json(path: str) -> dict[str, object]:
    if not os.path.exists(path):
        return {}

    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, json.JSONDecodeError):
        return {}

    return data if isinstance(data, dict) else {}


def load_alm_browser_headed() -> bool:
    data = _read_json(get_alm_credentials_path())
    return bool(data.get(CREDENTIALS_BROWSER_HEADED_KEY, False))


def load_alm_credentials() -> dict[str, str]:
    data = _read_json(get_alm_credentials_path())
    username = str(data.get(CREDENTIALS_USERNAME_KEY, "")).strip()
    password = str(data.get(CREDENTIALS_PASSWORD_KEY, ""))
    remember = bool(data.get(CREDENTIALS_REMEMBER_KEY, True))
    browser_headed = bool(data.get(CREDENTIALS_BROWSER_HEADED_KEY, False))
    result: dict[str, str] = {}
    if username:
        result[CREDENTIALS_USERNAME_KEY] = username
    if password:
        result[CREDENTIALS_PASSWORD_KEY] = password
    result[CREDENTIALS_REMEMBER_KEY] = "1" if remember else "0"
    result[CREDENTIALS_BROWSER_HEADED_KEY] = "1" if browser_headed else "0"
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
) -> None:
    path = get_alm_credentials_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    existing = _read_json(path)
    headed = load_alm_browser_headed() if browser_headed is None else bool(browser_headed)
    temp_path = f"{path}.tmp"
    payload = {
        CREDENTIALS_USERNAME_KEY: username.strip(),
        CREDENTIALS_PASSWORD_KEY: password,
        CREDENTIALS_REMEMBER_KEY: bool(remember),
        CREDENTIALS_BROWSER_HEADED_KEY: headed,
        CREDENTIALS_UPDATED_AT_KEY: datetime.now().isoformat(timespec="seconds"),
    }
    with open(temp_path, "w", encoding="utf-8") as file:
        json.dump(payload, file, ensure_ascii=False, indent=2)
        file.write("\n")
    os.replace(temp_path, path)


def save_alm_browser_headed(headed: bool) -> None:
    path = get_alm_credentials_path()
    data = _read_json(path)
    data[CREDENTIALS_BROWSER_HEADED_KEY] = bool(headed)
    if CREDENTIALS_UPDATED_AT_KEY not in data:
        data[CREDENTIALS_UPDATED_AT_KEY] = datetime.now().isoformat(timespec="seconds")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp_path = f"{path}.tmp"
    with open(temp_path, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        file.write("\n")
    os.replace(temp_path, path)


def clear_alm_credentials() -> None:
    path = get_alm_credentials_path()
    if os.path.exists(path):
        os.remove(path)
