"""主窗圆角内容区：蒙版 / 启动页裁剪。"""

from __future__ import annotations

import sys

from PyQt6.QtCore import QRect
from PyQt6.QtWidgets import QApplication, QWidget

from utils.chrome_shape import (
    chrome_content_path,
    chrome_content_rect,
    chrome_corner_radius,
    chrome_shadow_pad,
)

_APP = None


def _qapp() -> QApplication:
    global _APP
    _APP = QApplication.instance() or QApplication(sys.argv)
    return _APP


def test_chrome_content_rect_respects_pad():
    _qapp()
    host = QWidget()
    host.resize(400, 300)
    host._chrome_shadow_pad = lambda: 8  # type: ignore[attr-defined]
    host._window_corner_radius = lambda: 10  # type: ignore[attr-defined]
    assert chrome_shadow_pad(host) == 8
    assert chrome_corner_radius(host) == 10
    assert chrome_content_rect(host) == QRect(8, 8, 384, 284)


def test_chrome_content_path_rounded_not_empty():
    _qapp()
    host = QWidget()
    host.resize(200, 160)
    host._chrome_shadow_pad = lambda: 8  # type: ignore[attr-defined]
    host._window_corner_radius = lambda: 10  # type: ignore[attr-defined]
    path = chrome_content_path(host)
    assert not path.isEmpty()
    br = path.boundingRect()
    assert br.x() >= 7.5
    assert br.width() <= 185


def test_dialog_overlay_mask_follows_chrome():
    _qapp()
    from components.dialogs.dialog_overlay import DialogOverlay

    host = QWidget()
    host.resize(320, 240)
    host._chrome_shadow_pad = lambda: 8  # type: ignore[attr-defined]
    host._window_corner_radius = lambda: 10  # type: ignore[attr-defined]
    host.show()

    overlay = DialogOverlay(host, target_opacity=0.5)
    try:
        overlay.prepare_for_show()
        overlay.setOverlayOpacity(0.5)
        mask = overlay.mask()
        assert not mask.isEmpty()
        br = mask.boundingRect()
        assert br.width() < host.width()
        assert br.height() < host.height()
        assert br.x() >= 0
        assert br.y() >= 0
    finally:
        overlay.deleteLater()
        host.deleteLater()


def test_splash_overlay_applies_chrome_mask():
    _qapp()
    from utils.splash_overlay import SplashOverlay

    host = QWidget()
    host.resize(400, 300)
    host._chrome_shadow_pad = lambda: 8  # type: ignore[attr-defined]
    host._window_corner_radius = lambda: 10  # type: ignore[attr-defined]
    host.show()

    splash = SplashOverlay(host, dark=True)
    try:
        mask = splash.mask()
        assert not mask.isEmpty()
        br = mask.boundingRect()
        assert br.width() < host.width()
        assert br.height() < host.height()
    finally:
        splash.deleteLater()
        host.deleteLater()
