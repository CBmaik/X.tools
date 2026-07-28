"""CloseXButton：几何叉号居中绘制，样式无非对称 padding。"""

from __future__ import annotations

from PyQt6.QtCore import QSize
from PyQt6.QtWidgets import QApplication

from components.common.close_x_button import CLOSE_X_GLYPH, CloseXButton, close_x_centering_qss
from utils.theme_styles import inline_search_clear_stylesheet, tab_close_button_stylesheet

_APP = None


def _qapp() -> QApplication:
    global _APP
    _APP = QApplication.instance() or QApplication([])
    return _APP


def test_close_x_button_keeps_glyph_text() -> None:
    _qapp()
    btn = CloseXButton()
    assert btn.text() == CLOSE_X_GLYPH
    btn.setFixedSize(QSize(30, 30))
    assert btn.size() == QSize(30, 30)


def test_close_x_centering_qss_has_no_asymmetric_padding() -> None:
    qss = close_x_centering_qss()
    assert "padding: 0" in qss
    assert "text-align: center" in qss


def test_inline_search_clear_stylesheet_centers_x() -> None:
    sheet = inline_search_clear_stylesheet()
    assert "padding: 0" in sheet
    assert "0 6px" not in sheet
    assert "text-align: center" in sheet
    assert "transparent" in sheet
    assert "border-radius: 2px" in sheet


def test_tab_close_button_stylesheet_centers_x() -> None:
    sheet = tab_close_button_stylesheet()
    assert "padding: 0" in sheet
    assert "margin: 0" in sheet
    assert "text-align: center" in sheet
    # 20×20 按钮：半径=10 为圆形
    assert "border-radius: 10px" in sheet
