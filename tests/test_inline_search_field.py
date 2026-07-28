"""统一内联搜索框：左对齐、清除按钮、样式复用。"""
from __future__ import annotations

import sys

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QLineEdit, QWidget

_APP = None


def _qapp() -> QApplication:
    global _APP
    _APP = QApplication.instance() or QApplication(sys.argv)
    return _APP


def test_create_inline_search_field_left_align_and_clear():
    _qapp()
    from components.common.inline_search_field import create_inline_search_field

    host = QWidget()
    host.resize(320, 60)
    edit = create_inline_search_field(host, placeholder="搜索测试")
    host.show()

    assert edit.alignment() & Qt.AlignmentFlag.AlignLeft
    assert edit.placeholderText() == "搜索测试"
    assert getattr(edit, "_inline_clear_btn", None) is not None
    assert getattr(edit, "_search_icon_filter", None) is not None

    btn = edit._inline_clear_btn
    assert btn.isHidden()
    edit.setText("abc")
    assert not btn.isHidden()
    btn.click()
    assert edit.text() == ""
    assert btn.isHidden()

    host.close()
    host.deleteLater()


def test_setup_idempotent_clear_and_icon():
    _qapp()
    from components.common.inline_search_field import setup_inline_search_field

    host = QWidget()
    edit = QLineEdit(host)
    setup_inline_search_field(edit, placeholder="x")
    a = edit._inline_clear_btn
    setup_inline_search_field(edit, placeholder="y")
    assert edit._inline_clear_btn is a
    assert edit.placeholderText() == "y"

    host.close()
    host.deleteLater()


def test_clear_with_block_calls_on_clear():
    _qapp()
    from components.common.inline_search_field import create_inline_search_field

    host = QWidget()
    cleared = []
    edit = create_inline_search_field(
        host,
        placeholder="kw",
        on_clear=lambda: cleared.append(1),
        block_text_changed=True,
    )
    changed = []
    edit.textChanged.connect(lambda t: changed.append(t))
    edit.setText("hello")
    changed.clear()
    edit._inline_clear_btn.click()
    assert edit.text() == ""
    assert cleared == [1]
    assert changed == []

    host.close()
    host.deleteLater()
