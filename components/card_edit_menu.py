from PyQt6.QtWidgets import QWidget, QLabel
from PyQt6.QtCore import Qt, QObject, pyqtSignal, QRect
from PyQt6.QtGui import QFont, QFontMetrics

from components.common.floating_action_menu import build_device_card_menu


def _qt_widget_alive(widget) -> bool:
    if widget is None:
        return False
    try:
        from sip import isdeleted

        return not isdeleted(widget)
    except ImportError:
        try:
            widget.objectName()
            return True
        except RuntimeError:
            return False


class CardEditMenu(QObject):
    """卡片编辑菜单逻辑：三点按钮 + 公共悬浮菜单。"""

    DOTS_TEXT = "•••"
    DOTS_FONT_SIZE_PX = 12
    DOTS_RIGHT_MARGIN = 8
    DOTS_TOP_MARGIN = 8
    DOTS_MARGIN_TOP = -3
    DOTS_H_PADDING = 4

    option_clicked = pyqtSignal(str)

    def __init__(self, host: QWidget | None = None, options=None, position="bottom-right"):
        super().__init__(host)
        self._host = host
        self.options = options or ["编辑", "复制", "禁用", "删除"]
        self.position = position
        self.dots_button = self._create_dots_button()
        self.apply_theme()

    @classmethod
    def create_dots_font(cls) -> QFont:
        from utils.qt_font_utils import ensure_positive_point_size

        font = QFont()
        font.setPointSize(max(1, int(round(cls.DOTS_FONT_SIZE_PX * 72.0 / 96.0))))
        font.setBold(True)
        font.setWeight(QFont.Weight.Bold)
        return ensure_positive_point_size(font, default_pt=9)

    @classmethod
    def dots_hit_rect(cls, host_rect: QRect) -> QRect:
        font = cls.create_dots_font()
        fm = QFontMetrics(font)
        text_w = fm.horizontalAdvance(cls.DOTS_TEXT)
        btn_w = text_w + cls.DOTS_H_PADDING * 2
        x = host_rect.right() - btn_w - cls.DOTS_RIGHT_MARGIN
        y = host_rect.top() + cls.DOTS_TOP_MARGIN + cls.DOTS_MARGIN_TOP
        h = max(fm.height(), fm.lineSpacing())
        return QRect(int(x), int(y), int(btn_w), int(h))

    def apply_theme(self) -> None:
        from utils.theme_palette import text_primary

        btn = getattr(self, "dots_button", None)
        if btn is None:
            return
        color = text_primary()
        font_pt = max(1, int(round(self.DOTS_FONT_SIZE_PX * 72.0 / 96.0)))
        btn.setStyleSheet(f"""
            background: transparent;
            color: {color};
            font-size: {font_pt}pt;
            font-weight: bold;
            margin-top: {self.DOTS_MARGIN_TOP}px;
            padding: 0 {self.DOTS_H_PADDING}px;
            border: none;
        """)

    def _create_dots_button(self) -> QLabel:
        dots_button = QLabel(self._host)
        dots_button.setText(self.DOTS_TEXT)
        dots_button.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        dots_button.setCursor(Qt.CursorShape.PointingHandCursor)
        dots_button.hide()
        dots_button.mouseReleaseEvent = self._on_dots_button_clicked
        return dots_button

    def _on_dots_button_clicked(self, event):
        self.show_menu()
        event.accept()

    def show_dots(self, show=True):
        if show:
            self.dots_button.show()
        else:
            self.dots_button.hide()

    def get_dots_button(self):
        return self.dots_button

    def show_menu(self):
        menu = build_device_card_menu(
            self._host,
            list(self.options),
            on_option=self._on_menu_option_clicked,
        )
        pos = self.dots_button.mapToGlobal(self.dots_button.rect().bottomLeft())
        menu.show_at(pos)

    def _on_menu_option_clicked(self, option):
        self.option_clicked.emit(option)

    def update_options(self, new_options):
        self.options = new_options

    def check_dots_click(self, event) -> bool:
        if not self.dots_button.isVisible():
            return False
        return self.dots_button.geometry().contains(event.pos())

    def cleanup(self):
        btn = self.dots_button
        self.dots_button = None
        self._host = None
        if not _qt_widget_alive(btn):
            return
        try:
            btn.deleteLater()
        except RuntimeError:
            pass
