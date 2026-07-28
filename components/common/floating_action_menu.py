"""设备卡片三点菜单抽象：实色四角圆角悬浮菜单（全应用复用）。"""

from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import QEvent, QEventLoop, QPoint, QRect, Qt, pyqtSignal
from PyQt6.QtGui import QCursor, QFontMetrics, QMouseEvent
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from components.common.floating_menu_style import (
    floating_menu_border_css,
    floating_menu_item_hover_css,
    floating_menu_popup_host_qss,
    floating_menu_text_css,
)
from components.common.popup_drag import clamp_popup_to_screen
from components.common.rounded_popup_shell import RoundedPopupShellMixin
from utils.design_tokens import radius
from utils.qt_font_utils import ensure_positive_point_size


def _floating_action_menu_stylesheet() -> str:
    r_row = radius("sm")
    hover = floating_menu_item_hover_css()
    text = floating_menu_text_css()
    return floating_menu_popup_host_qss("FloatingActionMenu") + f"""
    QWidget#FloatingMenuRow {{
        background: transparent;
        border-radius: {r_row}px;
    }}
    QWidget#FloatingMenuRow:hover,
    QWidget#FloatingMenuRow[hovered="true"] {{
        background: {hover};
    }}
    QLabel#FloatingMenuRowIcon, QLabel#FloatingMenuRowTitle {{
        background: transparent;
        border: none;
        color: {text};
        font-size: 13px;
    }}
    QFrame#FloatingMenuSeparator {{
        background: {floating_menu_border_css()};
        border: none;
        max-height: 1px;
        min-height: 1px;
    }}
    """


class FloatingMenuRow(QWidget):
    """图标 + 标题 + 可选右侧控件。"""

    activated = pyqtSignal()

    def __init__(
        self,
        *,
        title: str,
        icon: str = "",
        trailing: QWidget | None = None,
        clickable: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("FloatingMenuRow")
        self._clickable = clickable
        self._title_text = title
        self._trailing = trailing
        # Windows 上 QWidget:hover 需显式开启
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 7, 10, 7)
        layout.setSpacing(8)

        self._icon = QLabel(icon or "", self)
        self._icon.setObjectName("FloatingMenuRowIcon")
        self._icon.setFixedWidth(22 if icon else 0)
        self._icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if icon:
            layout.addWidget(self._icon, 0, Qt.AlignmentFlag.AlignVCenter)

        self._title = QLabel(title, self)
        self._title.setObjectName("FloatingMenuRowTitle")
        self._title.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        layout.addWidget(self._title, 0, Qt.AlignmentFlag.AlignVCenter)

        if trailing is not None:
            layout.addStretch(1)
            trailing.setSizePolicy(
                QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
            )
            layout.addWidget(trailing, 0, Qt.AlignmentFlag.AlignVCenter)
        else:
            layout.addStretch(1)

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(34)

    def title_text(self) -> str:
        return self._title_text

    def sizeHint(self):  # noqa: N802
        from PyQt6.QtCore import QSize

        font = ensure_positive_point_size(self._title.font(), default_pt=13)
        metrics = QFontMetrics(font)
        w = 20 + metrics.horizontalAdvance(self._title_text) + 20
        if self._icon.isVisible() and self._icon.width() > 0:
            w += self._icon.width() + 8
        if self._trailing is not None:
            tw = max(
                int(self._trailing.sizeHint().width()),
                int(self._trailing.minimumWidth()),
                int(self._trailing.width()),
            )
            w += 8 + tw
        return QSize(max(w, 140), 34)

    def enterEvent(self, event) -> None:  # noqa: N802
        self.setProperty("hovered", "true")
        self.style().unpolish(self)
        self.style().polish(self)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.setProperty("hovered", "false")
        self.style().unpolish(self)
        self.style().polish(self)
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        if (
            self._clickable
            and event is not None
            and event.button() == Qt.MouseButton.LeftButton
        ):
            self.activated.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class FloatingActionMenu(RoundedPopupShellMixin, QFrame):
    """设备卡片三点菜单同款公共悬浮菜单。"""

    option_clicked = pyqtSignal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("FloatingActionMenu")
        self._init_rounded_shell()
        self.menu_items: list[str] = []
        self._callbacks: dict[str, Callable[[], None]] = {}
        self._rows: list[QWidget] = []
        self._chosen: str | None = None
        self._loop: QEventLoop | None = None
        self._min_width = 0

        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(6, 6, 6, 6)
        self._root.setSpacing(2)

        self.apply_theme()
        self.installEventFilter(self)

    def apply_theme(self) -> None:
        self.setStyleSheet(_floating_action_menu_stylesheet())
        self.invalidate_rounded_shell()

    def clear(self) -> None:
        while self._root.count():
            item = self._root.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self.menu_items.clear()
        self._callbacks.clear()
        self._rows.clear()

    def add_option(
        self,
        text: str,
        callback: Callable[[], None] | None = None,
        icon: str | None = None,
    ):
        display = str(text)
        self.menu_items.append(f"{icon} {display}".strip() if icon else display)
        if callback is not None:
            self._callbacks[display] = callback

        row = FloatingMenuRow(title=display, icon=icon or "", parent=self)
        row.activated.connect(lambda t=display: self._activate(t))
        self._root.addWidget(row)
        self._rows.append(row)
        return row

    def add_separator(self) -> None:
        line = QFrame(self)
        line.setObjectName("FloatingMenuSeparator")
        line.setFixedHeight(1)
        self._root.addWidget(line)
        self._rows.append(line)

    def add_custom_row(
        self,
        widget: QWidget,
        *,
        stretch: int = 0,
    ) -> QWidget:
        """嵌入自定义行（如侧栏外观分段、页签切换行）。"""
        widget.setParent(self)
        self._root.addWidget(widget, stretch)
        self._rows.append(widget)
        return widget

    def addAction(self, text: str, slot=None):  # noqa: N802 — QMenu 兼容
        """兼容旧 QMenu.addAction 调用。"""
        return self.add_option(text, callback=slot, icon="")

    def _activate(self, text: str) -> None:
        self._chosen = text
        self.option_clicked.emit(text)
        cb = self._callbacks.get(text)
        self.close()
        if cb is not None:
            cb()
        if self._loop is not None and self._loop.isRunning():
            self._loop.quit()

    def _content_width(self) -> int:
        font = ensure_positive_point_size(self.font(), default_pt=13)
        metrics = QFontMetrics(font)
        max_w = 120
        for label in self.menu_items:
            max_w = max(max_w, metrics.horizontalAdvance(label) + 56)
        for row in self._rows:
            hint = row.sizeHint()
            max_w = max(max_w, int(hint.width()) + 24)
        if self._min_width > 0:
            max_w = max(max_w, self._min_width)
        return max_w

    def setMinimumWidth(self, width: int) -> None:  # noqa: N802
        self._min_width = max(0, int(width))
        super().setMinimumWidth(width)

    def setMaximumWidth(self, width: int) -> None:  # noqa: N802
        super().setMaximumWidth(width)

    def _prepare_show(self) -> None:
        self.apply_theme()
        w = self._content_width()
        max_w = int(self.maximumWidth())
        if 0 < max_w < 16777215:
            w = min(w, max_w)
        self.setFixedWidth(w)
        self.adjustSize()
        self._apply_rounded_mask()

    def show_at(self, pos: QPoint, *, clamp_to: QWidget | None = None) -> None:
        self._prepare_show()
        exec_pos = QPoint(pos)
        if clamp_to is not None:
            from components.collapsed_tab_switch_menu import clamp_menu_global_pos

            exec_pos = clamp_menu_global_pos(self, exec_pos, clamp_widget=clamp_to)
        else:
            exec_pos = clamp_popup_to_screen(self, exec_pos, margin=8)
        self.move(exec_pos)
        self.show()
        self.raise_()
        self.activateWindow()

    def show_near(
        self,
        anchor: QWidget,
        *,
        prefer: str = "below-left",
    ) -> None:
        """相对锚点弹出。prefer: below-left / below-right / right-bottom。"""
        self._prepare_show()
        ar = QRect(anchor.mapToGlobal(QPoint(0, 0)), anchor.size())
        if prefer == "right-bottom":
            x = ar.right() + 6
            y = ar.bottom() - self.height()
        elif prefer == "below-right":
            x = ar.right() - self.width()
            y = ar.bottom() + 4
        else:
            x = ar.left()
            y = ar.bottom() + 4
        pos = clamp_popup_to_screen(self, QPoint(x, y), margin=8)
        self.move(pos)
        self.show()
        self.raise_()
        self.activateWindow()

    def exec(self, pos: QPoint):  # noqa: A003
        """阻塞至菜单关闭；返回选中文案（兼容旧 QMenu.exec）。"""
        self._chosen = None
        self.show_at(pos)
        loop = QEventLoop(self)
        self._loop = loop
        loop.exec()
        self._loop = None
        return self._chosen

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._loop is not None and self._loop.isRunning():
            self._loop.quit()
        super().closeEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        if self._loop is not None and self._loop.isRunning():
            self._loop.quit()
        super().hideEvent(event)

    def eventFilter(self, source, event):
        if source is self and event.type() == QEvent.Type.MouseMove:
            self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        return super().eventFilter(source, event)


# 设备卡片默认图标（emoji，与历史 UI 一致）
DEVICE_CARD_MENU_ICONS: dict[str, str] = {
    "编辑": "✏️",
    "更换图标": "🖼️",
    "复制": "📋",
    "转换为DB格式": "🔄",
    "禁用": "🚫",
    "启用": "✅",
    "删除": "🗑️",
}


def build_device_card_menu(
    parent: QWidget | None,
    options: list[str],
    *,
    on_option: Callable[[str], None],
    icons: dict[str, str] | None = None,
) -> FloatingActionMenu:
    """构建设备卡片三点菜单。"""
    icon_map = icons or DEVICE_CARD_MENU_ICONS
    menu = FloatingActionMenu(parent)
    for option in options:
        menu.add_option(
            option,
            callback=lambda opt=option: on_option(opt),
            icon=icon_map.get(option, ""),
        )
    return menu
