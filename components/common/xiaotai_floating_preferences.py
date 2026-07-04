"""小泰悬浮模式与位置偏好持久化。"""

from __future__ import annotations

import json
import os
from typing import Any

from utils.path_manager import global_path_manager

_MODE_IN_WINDOW = "in_window"
_MODE_DESKTOP = "desktop"
_PREFS_FILE = "xiaotai_floating.json"


def _prefs_path() -> str:
    return os.path.join(global_path_manager.get_config_path(), _PREFS_FILE)


def load_floating_preferences() -> dict[str, Any]:
    path = _prefs_path()
    if not os.path.exists(path):
        return {"mode": _MODE_IN_WINDOW, "desktop_global_x": 0, "desktop_global_y": 0}
    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, json.JSONDecodeError):
        return {"mode": _MODE_IN_WINDOW, "desktop_global_x": 0, "desktop_global_y": 0}
    if not isinstance(data, dict):
        return {"mode": _MODE_IN_WINDOW, "desktop_global_x": 0, "desktop_global_y": 0}
    mode = str(data.get("mode", _MODE_IN_WINDOW)).strip()
    if mode not in {_MODE_IN_WINDOW, _MODE_DESKTOP}:
        mode = _MODE_IN_WINDOW
    return {
        "mode": mode,
        "desktop_global_x": int(data.get("desktop_global_x", 0) or 0),
        "desktop_global_y": int(data.get("desktop_global_y", 0) or 0),
    }


def save_floating_preferences(
    *,
    mode: str,
    desktop_global_x: int | None = None,
    desktop_global_y: int | None = None,
) -> None:
    current = load_floating_preferences()
    payload = {
        "mode": mode if mode in {_MODE_IN_WINDOW, _MODE_DESKTOP} else _MODE_IN_WINDOW,
        "desktop_global_x": current["desktop_global_x"],
        "desktop_global_y": current["desktop_global_y"],
    }
    if desktop_global_x is not None:
        payload["desktop_global_x"] = int(desktop_global_x)
    if desktop_global_y is not None:
        payload["desktop_global_y"] = int(desktop_global_y)
    path = _prefs_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as file:
            json.dump(payload, file, ensure_ascii=False, indent=2)
    except OSError:
        pass


def is_desktop_mode(mode: str) -> bool:
    return str(mode or "").strip() == _MODE_DESKTOP


FLOATING_MODE_IN_WINDOW = _MODE_IN_WINDOW
FLOATING_MODE_DESKTOP = _MODE_DESKTOP
