"""启动页与主窗壳层：主题画布色，避免淡出露白。"""

from __future__ import annotations

import os
import sys

from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication, QWidget


_APP = None


def _qapp() -> QApplication:
    global _APP
    _APP = QApplication.instance() or QApplication(sys.argv)
    return _APP


def test_window_base_shell_fill_matches_background_token():
    _qapp()
    from utils.design_tokens import color
    from utils.style_manager import global_style_manager
    from window_base import WindowBase

    class _Shell(WindowBase):
        pass

    win = _Shell()
    try:
        global_style_manager.set_dark_mode(True)
        assert win._shell_fill_color().name().lower() == QColor(
            color("background", dark=True)
        ).name().lower()

        global_style_manager.set_dark_mode(False)
        assert win._shell_fill_color().name().lower() == QColor(
            color("background", dark=False)
        ).name().lower()
    finally:
        win.close()
        win.deleteLater()


def test_splash_overlay_colors_follow_tokens_and_set_dark():
    _qapp()
    from utils.design_tokens import color
    from utils.splash_overlay import SplashOverlay, _splash_colors

    host = QWidget()
    host.resize(400, 300)
    splash = SplashOverlay(host, dark=True)
    try:
        bg, _fg, accent = _splash_colors(True)
        assert bg.name().lower() == QColor(color("background", dark=True)).name().lower()
        assert accent.name().lower() == QColor(color("primary", dark=True)).name().lower()
        assert splash.is_dark is True

        splash.set_dark(False)
        assert splash.is_dark is False
        bg_light, _, _ = _splash_colors(False)
        assert bg_light.name().lower() == QColor(
            color("background", dark=False)
        ).name().lower()
    finally:
        splash.deleteLater()
        host.close()
        host.deleteLater()


def test_resolve_logo_pixmap_rejects_fully_transparent_png(tmp_path, monkeypatch):
    """全透明 PNG 不得当作有效 logo（会挡住文字回退且启动页空白）。"""
    _qapp()
    from PIL import Image

    creatives = tmp_path / "creatives"
    creatives.mkdir()
    Image.new("RGBA", (64, 64), (0, 0, 0, 0)).save(creatives / "X.tools.png")
    # 有效 ICO/PNG 回退源：带不透明像素的小图另存为 ico 侧 png 路径模拟
    visible = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    for y in range(16, 48):
        for x in range(16, 48):
            visible.putpixel((x, y), (13, 148, 136, 255))
    visible.save(creatives / "X.tools.ico", format="PNG")

    monkeypatch.setattr(
        "utils.path_manager.global_path_manager.get_resource_path",
        lambda rel: str(tmp_path / rel.replace("/", os.sep)),
    )

    import os

    from utils.splash_overlay import _pixmap_has_visible_pixels, _resolve_logo_pixmap
    from PyQt6.QtGui import QPixmap

    empty = QPixmap(str(creatives / "X.tools.png"))
    assert empty.isNull() is False
    assert _pixmap_has_visible_pixels(empty) is False

    logo = _resolve_logo_pixmap()
    assert logo is not None and not logo.isNull()
    assert _pixmap_has_visible_pixels(logo) is True


def test_splash_overlay_loads_visible_logo():
    _qapp()
    from utils.splash_overlay import SplashOverlay, _pixmap_has_visible_pixels

    host = QWidget()
    host.resize(480, 360)
    splash = SplashOverlay(host, dark=True)
    try:
        assert splash._logo_pixmap is not None
        assert _pixmap_has_visible_pixels(splash._logo_pixmap)
    finally:
        splash.deleteLater()
        host.close()
        host.deleteLater()


def test_early_theme_light_installs_light_splash(tmp_path, monkeypatch):
    """early resolve = light 时启动页不得强制 dark。"""
    _qapp()
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "app_preferences.json").write_text(
        '{"theme_preference": "light"}', encoding="utf-8"
    )
    monkeypatch.setattr(
        "utils.path_manager.global_path_manager.get_config_path",
        lambda: str(config_dir),
    )

    from utils.app_theme_manager import AppThemeManager
    from utils.splash_overlay import SplashOverlay
    from utils.theme_palette import is_app_dark

    mgr = AppThemeManager()
    effective = mgr.resolve_preference_early()
    assert effective == "light"
    assert mgr.is_dark is False
    assert is_app_dark() is False

    host = QWidget()
    splash = SplashOverlay(host, dark=is_app_dark())
    try:
        assert splash.is_dark is False
    finally:
        splash.deleteLater()
        host.close()
        host.deleteLater()
