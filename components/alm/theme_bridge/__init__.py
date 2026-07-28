"""ALM theme bridge: ThemeTokens + manager wired to X.tools app theme."""
from __future__ import annotations

from PyQt6.QtCore import QObject, pyqtSignal

from components.alm.alm_tokens import (
    THEME_DARK,
    THEME_LIGHT,
    THEME_SYSTEM,
    ThemeTokens,
    tokens_for_theme,
)
from utils.app_theme_manager import global_app_theme_manager
from utils.style_manager import global_style_manager

__all__ = [
    "THEME_DARK",
    "THEME_LIGHT",
    "THEME_SYSTEM",
    "ThemeTokens",
    "global_theme_manager",
    "global_style_manager",
    "tokens_for_theme",
]


class _AlmThemeManager(QObject):
    theme_changed = pyqtSignal(str)

    def __init__(self) -> None:
        super().__init__()
        self._tokens = tokens_for_theme(THEME_DARK)
        self._sync_from_app()
        try:
            global_app_theme_manager.effective_theme_changed.connect(self._on_app_theme)
        except Exception:
            pass

    def _on_app_theme(self, theme: str) -> None:
        self._apply(theme)

    def _sync_from_app(self) -> None:
        theme = getattr(global_app_theme_manager, "effective_theme", THEME_DARK)
        self._apply(str(theme or THEME_DARK))

    def _apply(self, theme: str) -> None:
        resolved = THEME_LIGHT if theme == THEME_LIGHT else THEME_DARK
        self._tokens = tokens_for_theme(resolved)
        self.theme_changed.emit(resolved)

    @property
    def tokens(self) -> ThemeTokens:
        return self._tokens

    @property
    def effective_theme(self) -> str:
        return THEME_LIGHT if not self.is_dark else THEME_DARK

    @property
    def is_dark(self) -> bool:
        try:
            return bool(global_app_theme_manager.is_dark)
        except Exception:
            return True


global_theme_manager = _AlmThemeManager()
