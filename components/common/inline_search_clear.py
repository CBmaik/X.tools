"""搜索框内联清除按钮 — 叠在 QLineEdit 内部右侧，有字才显示。

使用 QWidget 子按钮（非 QAction），避免 ToolButton 点击/光标不可靠，
以及业务层 disconnect(triggered) 误拆掉清空逻辑。

使用方式:
    from components.common.inline_search_clear import attach_inline_clear, refresh_inline_clear

    btn = attach_inline_clear(line_edit, on_clear=..., block_text_changed=True)
    refresh_inline_clear(line_edit)
"""
from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import QEvent, QObject, Qt
from PyQt6.QtWidgets import QLineEdit

from components.common.close_x_button import CloseXButton

_CLEAR_SIZE = 16
_CLEAR_MARGIN_RIGHT = 8
_TEXT_MARGIN_RIGHT = _CLEAR_SIZE + _CLEAR_MARGIN_RIGHT + 4


def _apply_clear_style(btn: CloseXButton) -> None:
    from utils.theme_styles import inline_search_clear_stylesheet

    btn.setStyleSheet(inline_search_clear_stylesheet())


class _InlineClearController(QObject):
    """定位/显隐/点击清空。"""

    def __init__(
        self,
        line_edit: QLineEdit,
        btn: CloseXButton,
        *,
        on_clear: Callable[[], None] | None,
        block_text_changed: bool,
    ) -> None:
        super().__init__(line_edit)
        self._edit = line_edit
        self._btn = btn
        self._on_clear = on_clear
        self._block = block_text_changed
        line_edit.installEventFilter(self)
        btn.clicked.connect(self._on_clicked)
        self._ensure_text_changed_connected()
        self._sync(line_edit.text())
        self._reposition()

    def eventFilter(self, obj, event):  # noqa: N802
        if obj is self._edit and event.type() in (
            QEvent.Type.Resize,
            QEvent.Type.Show,
            QEvent.Type.LayoutRequest,
        ):
            self._reposition()
        return False

    def _reposition(self) -> None:
        r = self._edit.rect()
        x = max(0, r.width() - _CLEAR_SIZE - _CLEAR_MARGIN_RIGHT)
        y = max(0, (r.height() - _CLEAR_SIZE) // 2)
        self._btn.setGeometry(x, y, _CLEAR_SIZE, _CLEAR_SIZE)
        self._btn.raise_()

    def _set_right_margin(self, visible: bool) -> None:
        # 左侧留给 Leading 搜索图标；右侧为清除按钮预留，避免文字压住 ×
        m = self._edit.textMargins()
        right = _TEXT_MARGIN_RIGHT if visible else max(6, _CLEAR_MARGIN_RIGHT)
        self._edit.setTextMargins(m.left(), m.top(), right, m.bottom())

    def _sync(self, text: str) -> None:
        visible = bool(text.strip())
        self._btn.setVisible(visible)
        self._set_right_margin(visible)
        if visible:
            self._reposition()

    def _on_text_changed(self, text: str) -> None:
        self._sync(text)

    def _on_clicked(self) -> None:
        if self._block:
            self._edit.blockSignals(True)
            self._edit.clear()
            self._edit.blockSignals(False)
            self._sync("")
            if self._on_clear is not None:
                self._on_clear()
            return
        self._edit.clear()
        self._sync(self._edit.text())
        if self._on_clear is not None:
            self._on_clear()

    def _ensure_text_changed_connected(self) -> None:
        """避免业务侧 textChanged.disconnect() 误拆清除显隐。"""
        try:
            self._edit.textChanged.disconnect(self._on_text_changed)
        except (TypeError, RuntimeError):
            pass
        try:
            self._edit.textChanged.connect(self._on_text_changed)
        except RuntimeError:
            pass

    def refresh_style(self) -> None:
        _apply_clear_style(self._btn)
        self._ensure_text_changed_connected()
        self._sync(self._edit.text())


def attach_inline_clear(
    line_edit: QLineEdit,
    *,
    on_clear: Callable[[], None] | None = None,
    block_text_changed: bool = False,
) -> CloseXButton:
    """在输入框内部右侧挂载轻量清除按钮。"""
    existing = getattr(line_edit, "_inline_clear_btn", None)
    if existing is not None:
        return existing

    btn = CloseXButton(line_edit)
    btn.setObjectName("InlineSearchClear")
    btn.setFixedSize(_CLEAR_SIZE, _CLEAR_SIZE)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    btn.setToolTip("清空搜索")
    btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    btn.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
    btn.hide()
    _apply_clear_style(btn)

    controller = _InlineClearController(
        line_edit,
        btn,
        on_clear=on_clear,
        block_text_changed=block_text_changed,
    )

    line_edit._inline_clear_btn = btn  # type: ignore[attr-defined]
    line_edit._inline_clear_controller = controller  # type: ignore[attr-defined]
    # 兼容仍读 search_clear_btn / _inline_clear_action 的旧代码
    line_edit._inline_clear_action = btn  # type: ignore[attr-defined]

    return btn


def refresh_inline_clear(line_edit: QLineEdit) -> None:
    """主题切换后刷新内联清除按钮样式。"""
    controller = getattr(line_edit, "_inline_clear_controller", None)
    if controller is not None:
        try:
            controller.refresh_style()
        except RuntimeError:
            pass
        return
    btn = getattr(line_edit, "_inline_clear_btn", None)
    if btn is not None:
        try:
            _apply_clear_style(btn)
        except RuntimeError:
            pass
