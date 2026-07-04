from __future__ import annotations

import sys

from utils.theme_tokens import THEME_DARK, THEME_LIGHT, THEME_SYSTEM


def _windows_apps_use_light_theme() -> bool | None:
    if sys.platform != "win32":
        return None
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        return bool(value)
    except OSError:
        return None


def detect_system_theme() -> str:
    """解析 OS / Qt 当前外观，返回 dark 或 light。"""
    try:
        from PyQt6.QtCore import Qt
        from PyQt6.QtGui import QGuiApplication

        app = QGuiApplication.instance()
        if app is not None:
            scheme = app.styleHints().colorScheme()
            if scheme == Qt.ColorScheme.Dark:
                return THEME_DARK
            if scheme == Qt.ColorScheme.Light:
                return THEME_LIGHT
    except Exception:
        pass

    light = _windows_apps_use_light_theme()
    if light is not None:
        return THEME_LIGHT if light else THEME_DARK
    return THEME_DARK


def resolve_theme_preference(preference: str) -> str:
    normalized = str(preference or THEME_DARK).strip().lower()
    if normalized == THEME_LIGHT:
        return THEME_LIGHT
    if normalized == THEME_SYSTEM:
        return detect_system_theme()
    return THEME_DARK
