"""QFont pointSize=-1 警告防护。"""

from __future__ import annotations

import sys

from PyQt6.QtCore import qInstallMessageHandler
from PyQt6.QtGui import QFont, QFontMetrics
from PyQt6.QtWidgets import QApplication, QLabel


_APP = None


def _qapp() -> QApplication:
    global _APP
    _APP = QApplication.instance() or QApplication(sys.argv)
    return _APP


def _capture_qt_messages(fn):
    msgs: list[str] = []

    def _handler(_mode, _ctx, message):
        msgs.append(str(message))

    prev = qInstallMessageHandler(_handler)
    try:
        fn()
    finally:
        qInstallMessageHandler(prev)
    return msgs


def test_ensure_positive_point_size_from_pixel_only():
    _qapp()
    from utils.qt_font_utils import ensure_positive_point_size

    bad = QFont()
    bad.setPixelSize(12)
    assert bad.pointSize() <= 0

    # 直接 setPointSize(pointSize()) 会触发 Qt 警告
    def _naive_copy():
        f2 = QFont(bad)
        f2.setPointSize(bad.pointSize())

    naive_msgs = _capture_qt_messages(_naive_copy)
    assert any("Point size" in m for m in naive_msgs)

    fixed = ensure_positive_point_size(bad, default_pt=10)
    assert fixed.pointSize() > 0

    def _safe():
        QFontMetrics(fixed)
        copy = QFont(fixed)
        copy.setPointSize(fixed.pointSize())
        copy.setBold(True)

    safe_msgs = _capture_qt_messages(_safe)
    assert not any("Point size" in m for m in safe_msgs)


def test_create_dots_font_no_point_size_warning():
    _qapp()
    from components.card_edit_menu import CardEditMenu

    def _run():
        font = CardEditMenu.create_dots_font()
        assert font.pointSize() > 0
        QFontMetrics(font)

    msgs = _capture_qt_messages(_run)
    assert not any("Point size" in m or "setPointSize" in m for m in msgs)


def test_bold_header_font_no_warning():
    _qapp()
    from utils.qt_font_utils import bold_header_font_for_widget

    lbl = QLabel("x")
    bad = QFont()
    bad.setPixelSize(12)
    lbl.setFont(bad)

    def _run():
        font = bold_header_font_for_widget(lbl)
        assert font.pointSize() > 0
        assert font.bold()

    msgs = _capture_qt_messages(_run)
    assert not any("Point size" in m or "setPointSize" in m for m in msgs)


def test_make_ui_font_chinese_first():
    _qapp()
    from utils.design_tokens import font_families, font_stack
    from utils.qt_font_utils import make_ui_font

    families = font_families("ui")
    assert families[0] == "Microsoft YaHei UI"
    assert "Segoe UI" in families
    assert "Microsoft YaHei UI" in font_stack("ui")
    font = make_ui_font(point_size=10.5)
    assert font.pointSizeF() > 0
    assert QFontMetrics(font).height() > 0


def test_normalize_stylesheet_fonts_decimal_px():
    from utils.qt_font_utils import normalize_stylesheet_fonts

    out = normalize_stylesheet_fonts("body { font-size: 14px; }")
    assert "pt" in out
    assert "px" not in out
