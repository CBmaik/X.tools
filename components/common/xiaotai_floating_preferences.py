"""小泰悬浮模式与位置偏好持久化。"""

from __future__ import annotations

from typing import Any

from components.ai.xiaotai_config_store import (
    SECTION_FLOATING,
    get_xiaotai_config_path,
    load_xiaotai_config_section,
    save_xiaotai_config_section,
)

_MODE_IN_WINDOW = "in_window"
_MODE_DESKTOP = "desktop"
_PREFS_FILE = "xiaotai_config.json"  # legacy alias → unified config
_DEFAULT_ENABLED = False


def _prefs_path() -> str:
    return get_xiaotai_config_path()


def _default_prefs() -> dict[str, Any]:
    return {
        "enabled": _DEFAULT_ENABLED,
        "mode": _MODE_IN_WINDOW,
        "desktop_global_x": 0,
        "desktop_global_y": 0,
    }


def load_floating_preferences() -> dict[str, Any]:
    defaults = _default_prefs()
    data = load_xiaotai_config_section(SECTION_FLOATING)
    if not data:
        return dict(defaults)
    mode = str(data.get("mode", _MODE_IN_WINDOW)).strip()
    if mode not in {_MODE_IN_WINDOW, _MODE_DESKTOP}:
        mode = _MODE_IN_WINDOW
    enabled = data.get("enabled", _DEFAULT_ENABLED)
    return {
        "enabled": bool(enabled),
        "mode": mode,
        "desktop_global_x": int(data.get("desktop_global_x", 0) or 0),
        "desktop_global_y": int(data.get("desktop_global_y", 0) or 0),
    }


def save_floating_preferences(
    *,
    mode: str | None = None,
    desktop_global_x: int | None = None,
    desktop_global_y: int | None = None,
    enabled: bool | None = None,
) -> None:
    current = load_floating_preferences()
    payload = {
        "enabled": current["enabled"],
        "mode": current["mode"],
        "desktop_global_x": current["desktop_global_x"],
        "desktop_global_y": current["desktop_global_y"],
    }
    if mode is not None:
        payload["mode"] = mode if mode in {_MODE_IN_WINDOW, _MODE_DESKTOP} else _MODE_IN_WINDOW
    if desktop_global_x is not None:
        payload["desktop_global_x"] = int(desktop_global_x)
    if desktop_global_y is not None:
        payload["desktop_global_y"] = int(desktop_global_y)
    if enabled is not None:
        payload["enabled"] = bool(enabled)
    try:
        save_xiaotai_config_section(SECTION_FLOATING, payload)
    except OSError:
        pass


def is_xiaotai_enabled() -> bool:
    return bool(load_floating_preferences().get("enabled", _DEFAULT_ENABLED))


def set_xiaotai_enabled(enabled: bool) -> None:
    save_floating_preferences(enabled=bool(enabled))


def is_desktop_mode(mode: str) -> bool:
    return str(mode or "").strip() == _MODE_DESKTOP


FLOATING_MODE_IN_WINDOW = _MODE_IN_WINDOW
FLOATING_MODE_DESKTOP = _MODE_DESKTOP
