"""Tests for card avatar pixmap trim + contain fit."""

from __future__ import annotations

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPixmap
from PyQt6.QtWidgets import QApplication


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    return app


def test_trim_transparent_margins_crops_padding(qapp):
    from utils.card_avatar_pixmap import _trim_transparent_margins

    canvas = QPixmap(100, 100)
    canvas.fill(Qt.GlobalColor.transparent)
    painter = QPainter(canvas)
    painter.fillRect(30, 20, 40, 50, QColor(13, 148, 136, 255))
    painter.end()

    trimmed = _trim_transparent_margins(canvas)
    assert trimmed.width() <= 42  # 40 + 1px pad each side
    assert trimmed.height() <= 52
    assert trimmed.width() >= 40
    assert trimmed.height() >= 50


def test_load_avatar_contain_does_not_crop_tall_device(qapp, tmp_path):
    """Tall device must remain fully visible (contain), filling height of square."""
    from utils.card_avatar_pixmap import _opaque_bounding_rect, load_avatar_pixmap

    # 20×60 opaque device on 80×80 transparent canvas (lots of padding)
    canvas = QImage(80, 80, QImage.Format.Format_ARGB32)
    canvas.fill(Qt.GlobalColor.transparent)
    for y in range(10, 70):
        for x in range(30, 50):
            canvas.setPixelColor(x, y, QColor(20, 20, 20, 255))
    path = tmp_path / "tall_device.png"
    canvas.save(str(path))

    pm = load_avatar_pixmap(str(path), size=64, radius=0)
    assert pm.width() == 64 and pm.height() == 64

    rect = _opaque_bounding_rect(pm.toImage())
    assert not rect.isEmpty()
    content_h = rect.height()
    content_w = rect.width()
    # After trim + contain into ~62px: height dominates → ~62 tall, ~20 wide
    assert content_h >= 58
    assert content_w < content_h
    # Must not stretch to full width (would crop / distort)
    assert content_w <= 28


def test_builtin_module_fills_better_than_raw_canvas_ratio(qapp):
    """Real module.png had ~12% canvas fill; loaded tile content should be much fuller."""
    import os
    from utils.card_avatar_pixmap import _opaque_bounding_rect, load_avatar_pixmap
    from utils.card_avatar_store import builtin_path

    path = builtin_path("module")
    if not path.endswith("module.png") or not os.path.isfile(path):
        return
    pm = load_avatar_pixmap(path, size=60, radius=0)
    rect = _opaque_bounding_rect(pm.toImage())
    assert not rect.isEmpty()
    fill = (rect.width() * rect.height()) / (pm.width() * pm.height())
    assert fill > 0.35
