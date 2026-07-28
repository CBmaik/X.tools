"""收起态页签切换菜单：窗口内弹出、每项带 MQTT 状态圆点。"""

from __future__ import annotations

from PyQt6.QtCore import QPoint, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QCursor, QFontMetrics
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QToolTip,
    QWidget,
)

from components.common_menu import CommonMenu
from utils.qt_font_utils import ensure_positive_point_size


class TabSwitchMenuRow(QWidget):
    """单行：状态圆点 + 标题 + 当前页签勾选。"""

    activated = pyqtSignal()

    def __init__(
        self,
        title: str,
        status,
        *,
        active: bool = False,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("CollapsedTabSwitchRow")
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.setFixedHeight(34)

        from utils.mqtt_status_colors import mqtt_status_indicator_stylesheet
        from utils.mqtt import MqttConnectionStatus

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 4, 12, 4)
        layout.setSpacing(8)

        self._dot = QLabel(self)
        self._dot.setFixedSize(8, 8)
        self._dot.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._dot.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._dot.setStyleSheet(mqtt_status_indicator_stylesheet(status))
        tip = {
            MqttConnectionStatus.DISCONNECTED: "未连接",
            MqttConnectionStatus.CONNECTING: "连接中",
            MqttConnectionStatus.RECONNECTING: "重连中",
            MqttConnectionStatus.CONNECTED: "已连接",
            MqttConnectionStatus.FAILED: "连接失败",
        }.get(status, "未知")
        self.setToolTip(f"MQTT状态：{tip}")
        layout.addWidget(self._dot, 0, Qt.AlignmentFlag.AlignVCenter)

        self._title = QLabel(title, self)
        self._title.setObjectName("CollapsedTabSwitchTitle")
        self._title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(self._title, 1, Qt.AlignmentFlag.AlignVCenter)

        self._check = QLabel("✓" if active else "", self)
        self._check.setObjectName("CollapsedTabSwitchCheck")
        self._check.setFixedWidth(16)
        self._check.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._check.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(self._check, 0, Qt.AlignmentFlag.AlignVCenter)

        self._apply_row_style(active=active)

    def _apply_row_style(self, *, active: bool) -> None:
        from components.common.floating_menu_style import floating_menu_item_hover_css
        from utils.design_tokens import color, font_stack, radius
        from utils.theme_palette import is_app_dark, text_primary

        dark = is_app_dark()
        fg = color("primary", dark=dark) if active else text_primary()
        r = radius("sm")
        hover = floating_menu_item_hover_css()
        self.setStyleSheet(
            f"""
            QWidget#CollapsedTabSwitchRow {{
                background: transparent;
                border-radius: {r}px;
            }}
            QWidget#CollapsedTabSwitchRow:hover {{
                background: {hover};
            }}
            QLabel#CollapsedTabSwitchTitle, QLabel#CollapsedTabSwitchCheck {{
                background: transparent;
                border: none;
                color: {fg};
                font-size: 13px;
                font-weight: {"600" if active else "500"};
                font-family: {font_stack("ui")};
            }}
            """
        )

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.activated.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def sizeHint(self) -> QSize:
        font = ensure_positive_point_size(self._title.font(), default_pt=13)
        metrics = QFontMetrics(font)
        text_w = metrics.horizontalAdvance(self._title.text())
        return QSize(max(160, 12 + 8 + 8 + text_w + 8 + 16 + 12), 34)


def build_collapsed_tab_switch_menu(
    parent: QWidget,
    *,
    pages: list,
    active_index: int,
    on_switch,
    get_status,
) -> CommonMenu:
    """构建带 MQTT 状态的页签切换菜单。"""
    from utils.mqtt import MqttConnectionStatus

    menu = CommonMenu(parent)

    if not pages:
        menu.add_option("无页签", callback=None)
        return menu

    max_w = 160
    for i, page in enumerate(pages):
        title = ""
        if isinstance(page, dict):
            title = str(page.get("title") or "")
        if not title:
            title = f"页签{i + 1}"
        try:
            status = get_status(title) if callable(get_status) else None
        except Exception:
            status = None
        if status is None:
            status = MqttConnectionStatus.DISCONNECTED

        row = TabSwitchMenuRow(title, status, active=(i == active_index), parent=menu)
        max_w = max(max_w, row.sizeHint().width())
        menu.add_custom_row(row)
        menu.menu_items.append(title)

        def _on_row(i=i, m=menu, cb=on_switch):
            m.close()
            if callable(cb):
                cb(i)

        row.activated.connect(_on_row)

    menu.setMinimumWidth(max_w)
    menu.setMaximumWidth(max(280, max_w + 8))
    return menu



def clamp_menu_global_pos(
    menu: QWidget,
    pos: QPoint,
    *,
    clamp_widget: QWidget | None,
) -> QPoint:
    """将菜单弹出点限制在 clamp_widget 所在顶层窗口客户区内。"""
    if clamp_widget is None:
        return pos
    win = clamp_widget.window()
    if win is None:
        return pos
    menu.ensurePolished()
    hint = menu.sizeHint()
    width = max(int(hint.width()), int(menu.minimumWidth() or 0), 180)
    height = max(
        int(hint.height()),
        max(40, len(getattr(menu, "menu_items", []) or []) * 34 + 12),
    )

    top_left = win.mapToGlobal(QPoint(0, 0))
    bottom_right = win.mapToGlobal(QPoint(win.width(), win.height()))
    margin = 6
    x = min(max(pos.x(), top_left.x() + margin), bottom_right.x() - width - margin)
    y = min(max(pos.y(), top_left.y() + margin), bottom_right.y() - height - margin)
    return QPoint(int(x), int(y))


def hide_hover_tooltips() -> None:
    QToolTip.hideText()
