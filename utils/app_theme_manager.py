"""应用主题偏好：深色 / 浅色 / 跟随系统。"""

from __future__ import annotations

import json
import os
from typing import Optional

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtGui import QGuiApplication

THEME_DARK = "dark"
THEME_LIGHT = "light"
THEME_SYSTEM = "system"

_PREFERENCE_CYCLE = (THEME_SYSTEM, THEME_DARK, THEME_LIGHT)

_PREFERENCE_FILE = "app_preferences.json"
_PREFERENCE_KEY = "theme_preference"


def _config_path() -> str:
    from utils.path_manager import global_path_manager

    return os.path.join(global_path_manager.get_config_path(), _PREFERENCE_FILE)


def _detect_system_is_dark() -> bool:
    hints = QGuiApplication.styleHints()
    return hints.colorScheme() == Qt.ColorScheme.Dark


class AppThemeManager(QObject):
    preference_changed = pyqtSignal(str)
    effective_theme_changed = pyqtSignal(str)

    def __init__(self) -> None:
        super().__init__()
        self._preference = THEME_SYSTEM
        self._effective_theme = THEME_DARK
        self._system_listener_installed = False

    @property
    def preference(self) -> str:
        return self._preference

    @property
    def effective_theme(self) -> str:
        return self._effective_theme

    @property
    def is_dark(self) -> bool:
        return self._effective_theme != THEME_LIGHT

    def load_saved_preference(self) -> str:
        path = _config_path()
        if not os.path.exists(path):
            return THEME_SYSTEM
        try:
            with open(path, "r", encoding="utf-8") as file:
                data = json.load(file)
        except (OSError, json.JSONDecodeError):
            return THEME_SYSTEM
        if not isinstance(data, dict):
            return THEME_SYSTEM
        value = str(data.get(_PREFERENCE_KEY, THEME_SYSTEM)).strip().lower()
        if value in (THEME_DARK, THEME_LIGHT, THEME_SYSTEM):
            return value
        return THEME_SYSTEM

    def save_preference(self) -> None:
        path = _config_path()
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            data: dict = {}
            if os.path.exists(path):
                try:
                    with open(path, "r", encoding="utf-8") as file:
                        loaded = json.load(file)
                    if isinstance(loaded, dict):
                        data = loaded
                except (OSError, json.JSONDecodeError):
                    data = {}
            data[_PREFERENCE_KEY] = self._preference
            with open(path, "w", encoding="utf-8") as file:
                json.dump(data, file, ensure_ascii=False, indent=2)
        except OSError:
            pass

    def install_system_listener(self) -> None:
        if self._system_listener_installed:
            return
        hints = QGuiApplication.styleHints()
        hints.colorSchemeChanged.connect(self._on_system_scheme_changed)
        self._system_listener_installed = True

    def resolve_preference_early(self) -> str:
        """在创建主窗/启动页之前解析偏好并应用到 StyleManager（不装系统监听）。"""
        pref = self.load_saved_preference()
        self._preference = self._normalize_preference(pref)
        self._apply_effective_theme(emit=False)
        return self._effective_theme

    def initialize(self, preference: Optional[str] = None) -> None:
        pref = preference or self.load_saved_preference()
        self.install_system_listener()
        self._preference = self._normalize_preference(pref)
        self._apply_effective_theme(emit=False)
        self.preference_changed.emit(self._preference)
        self.effective_theme_changed.emit(self._effective_theme)

    def set_preference(self, preference: str) -> None:
        normalized = self._normalize_preference(preference)
        if normalized == self._preference:
            self._apply_effective_theme()
            return
        self._preference = normalized
        self.save_preference()
        self.preference_changed.emit(self._preference)
        self._apply_effective_theme()

    def cycle_preference(self) -> str:
        """侧栏单图标切换：跟随系统 → 深色 → 浅色 → 跟随系统。"""
        try:
            idx = _PREFERENCE_CYCLE.index(self._preference)
        except ValueError:
            idx = 0
        next_pref = _PREFERENCE_CYCLE[(idx + 1) % len(_PREFERENCE_CYCLE)]
        self.set_preference(next_pref)
        return next_pref

    def _normalize_preference(self, preference: str) -> str:
        value = str(preference or THEME_SYSTEM).strip().lower()
        if value in (THEME_DARK, THEME_LIGHT, THEME_SYSTEM):
            return value
        return THEME_SYSTEM

    def _resolve_effective_theme(self) -> str:
        if self._preference == THEME_SYSTEM:
            return THEME_DARK if _detect_system_is_dark() else THEME_LIGHT
        return self._preference

    def _on_system_scheme_changed(self, _scheme: Qt.ColorScheme) -> None:
        if self._preference != THEME_SYSTEM:
            return
        self._apply_effective_theme()

    def _apply_effective_theme(self, *, emit: bool = True) -> None:
        effective = self._resolve_effective_theme()
        if effective == self._effective_theme and emit:
            return

        changed = effective != self._effective_theme
        self._effective_theme = effective

        from utils.style_manager import global_style_manager

        global_style_manager.set_dark_mode(self.is_dark)

        if emit and changed:
            self.effective_theme_changed.emit(self._effective_theme)


global_app_theme_manager = AppThemeManager()
