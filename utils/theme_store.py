from __future__ import annotations

import json
import os
from typing import Any

from utils.path_manager import global_path_manager
from utils.theme_tokens import THEME_SYSTEM, VALID_THEME_PREFERENCES

UI_THEME_FILE = "ui_theme.json"
THEME_KEY = "theme"


def _theme_path() -> str:
    return os.path.join(global_path_manager.get_config_path(), UI_THEME_FILE)


def load_ui_theme() -> str:
    path = _theme_path()
    if not os.path.isfile(path):
        return THEME_SYSTEM
    try:
        with open(path, encoding="utf-8") as handle:
            data: dict[str, Any] = json.load(handle)
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return THEME_SYSTEM
    theme = str(data.get(THEME_KEY, THEME_SYSTEM)).strip().lower()
    if theme not in VALID_THEME_PREFERENCES:
        return THEME_SYSTEM
    return theme


def save_ui_theme(theme: str) -> None:
    normalized = str(theme or THEME_SYSTEM).strip().lower()
    if normalized not in VALID_THEME_PREFERENCES:
        normalized = THEME_SYSTEM
    path = _theme_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({THEME_KEY: normalized}, handle, ensure_ascii=False, indent=2)
