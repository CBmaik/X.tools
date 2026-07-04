from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple

from PyQt6.QtCore import pyqtSignal, QObject

from utils.design_tokens import color


@dataclass
class ThemeTokenSet:
    accent: str
    accent_soft: str
    accent_active: str
    accent_border: str
    popup_bg: str
    popup_border: str
    text_primary: str
    text_secondary: str
    text_muted: str
    text_placeholder: str
    tooltip_bg: str
    tooltip_text: str
    tooltip_border: str
    overlay_scrim_rgb: Tuple[int, int, int]
    success: str
    warning: str
    error: str
    error_text: str
    code_bg: str
    code_border: str
    code_text: str
    link_accent: str


class ThemeTokens:
    LIGHT = "light"
    DARK = "dark"
    
    @classmethod
    def is_valid(cls, theme: str) -> bool:
        return theme in (cls.LIGHT, cls.DARK)
    
    @classmethod
    def for_theme(cls, theme: str) -> ThemeTokenSet:
        dark = theme == cls.DARK
        primary = color("primary", dark=dark)
        primary_hover = color("primary-hover", dark=dark)
        surface = color("surface", dark=dark)
        elevated = color("surface-elevated", dark=dark)
        foreground = color("foreground", dark=dark)
        muted = color("muted", dark=dark)
        border_subtle = color("border-subtle", dark=dark)
        
        if dark:
            return ThemeTokenSet(
                accent=primary,
                accent_soft="rgba(13, 148, 136, 0.15)",
                accent_active=primary_hover,
                accent_border=primary,
                popup_bg=surface,
                popup_border=border_subtle,
                text_primary=foreground,
                text_secondary=muted,
                text_muted="#64748B",
                text_placeholder=muted,
                tooltip_bg=elevated,
                tooltip_text=foreground,
                tooltip_border=border_subtle,
                overlay_scrim_rgb=(0, 0, 0),
                success="#52c41a",
                warning="#faad14",
                error="#dc2626",
                error_text="#ff6b6b",
                code_bg="#1e1e24",
                code_border=border_subtle,
                code_text="#E8F1F4",
                link_accent=primary_hover,
            )
        else:
            return ThemeTokenSet(
                accent=primary,
                accent_soft="rgba(13, 148, 136, 0.15)",
                accent_active=primary_hover,
                accent_border=primary,
                popup_bg=surface,
                popup_border=border_subtle,
                text_primary=foreground,
                text_secondary=muted,
                text_muted="#64748B",
                text_placeholder=muted,
                tooltip_bg="#1C2423",
                tooltip_text="#FFFFFF",
                tooltip_border="#333333",
                overlay_scrim_rgb=(0, 0, 0),
                success="#059669",
                warning="#D97706",
                error="#dc2626",
                error_text="#B91C1C",
                code_bg="#DFE6E5",
                code_border=border_subtle,
                code_text="#1C2423",
                link_accent=primary_hover,
            )


class GlobalThemeManager(QObject):
    theme_changed = pyqtSignal(str)
    
    def __init__(self) -> None:
        super().__init__()
        self._current_theme = ThemeTokens.DARK
        self._tokens = ThemeTokens.for_theme(self._current_theme)
    
    @property
    def current_theme(self) -> str:
        return self._current_theme
    
    @current_theme.setter
    def current_theme(self, theme: str) -> None:
        if ThemeTokens.is_valid(theme) and theme != self._current_theme:
            self._current_theme = theme
            self._tokens = ThemeTokens.for_theme(theme)
            self.theme_changed.emit(theme)
    
    @property
    def tokens(self) -> ThemeTokenSet:
        return self._tokens
    
    @property
    def is_dark(self) -> bool:
        return self._current_theme == ThemeTokens.DARK
    
    @property
    def is_light(self) -> bool:
        return self._current_theme == ThemeTokens.LIGHT
    
    def toggle(self) -> None:
        if self.is_dark:
            self.current_theme = ThemeTokens.LIGHT
        else:
            self.current_theme = ThemeTokens.DARK


global_theme_manager = GlobalThemeManager()
