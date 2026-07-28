"""内联搜索清除：框内右侧、有字显示、清空逻辑、小手光标。"""
from __future__ import annotations

import sys

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QLineEdit, QWidget

_APP = None


def _qapp() -> QApplication:
    global _APP
    _APP = QApplication.instance() or QApplication(sys.argv)
    return _APP


def test_inline_clear_hidden_when_empty_shown_when_text():
    _qapp()
    from components.common.inline_search_clear import attach_inline_clear

    host = QWidget()
    edit = QLineEdit(host)
    btn = attach_inline_clear(edit)
    assert btn.isHidden()

    edit.setText("abc")
    assert not btn.isHidden()

    edit.setText("   ")
    assert btn.isHidden()

    edit.setText("x")
    assert not btn.isHidden()

    host.close()
    host.deleteLater()


def test_inline_clear_click_clears_text():
    _qapp()
    from components.common.inline_search_clear import attach_inline_clear

    host = QWidget()
    edit = QLineEdit(host)
    host.resize(240, 40)
    edit.setGeometry(0, 0, 220, 30)
    btn = attach_inline_clear(edit)
    edit.setText("hello")
    host.show()
    assert not btn.isHidden()
    assert btn.cursor().shape() == Qt.CursorShape.PointingHandCursor
    btn.click()
    assert edit.text() == ""
    assert btn.isHidden()

    host.close()
    host.deleteLater()


def test_inline_clear_block_text_changed_calls_on_clear_once():
    _qapp()
    from components.common.inline_search_clear import attach_inline_clear

    host = QWidget()
    edit = QLineEdit(host)
    changed = []
    cleared = []

    edit.textChanged.connect(lambda t: changed.append(t))
    btn = attach_inline_clear(
        edit,
        on_clear=lambda: cleared.append(1),
        block_text_changed=True,
    )
    edit.setText("kw")
    changed.clear()
    btn.click()

    assert edit.text() == ""
    assert cleared == [1]
    assert changed == []

    host.close()
    host.deleteLater()


def test_attach_inline_clear_idempotent():
    _qapp()
    from components.common.inline_search_clear import attach_inline_clear

    host = QWidget()
    edit = QLineEdit(host)
    a = attach_inline_clear(edit)
    b = attach_inline_clear(edit)
    assert a is b

    host.close()
    host.deleteLater()


def test_clear_survives_partial_textchanged_disconnect():
    """业务侧 disconnect 指定槽后，清除显隐仍可用；全拆后 refresh 可恢复。"""
    _qapp()
    from components.common.inline_search_clear import attach_inline_clear, refresh_inline_clear
    from components.common.inline_search_field import refresh_inline_search_field

    host = QWidget()
    edit = QLineEdit(host)
    host.resize(240, 40)
    edit.setGeometry(0, 0, 220, 30)
    btn = attach_inline_clear(edit)

    def business(_text: str) -> None:
        pass

    edit.textChanged.connect(business)
    edit.setText("abc")
    assert not btn.isHidden()

    edit.textChanged.disconnect(business)
    edit.setText("abcd")
    assert not btn.isHidden()

    # 模拟误用 disconnect() 全拆
    edit.textChanged.disconnect()
    edit.setText("xy")
    # 全拆后显隐会停；refresh 应重新挂上
    refresh_inline_search_field(edit)
    edit.setText("xyz")
    assert not btn.isHidden()
    btn.click()
    assert edit.text() == ""
    assert btn.isHidden()

    host.close()
    host.deleteLater()

