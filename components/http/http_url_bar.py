"""HTTP 请求地址栏：方法 + 协议 + 路径 + 次数，宽度随容器智能分配。"""

from PyQt6.QtWidgets import (
    QWidget,
    QHBoxLayout,
    QComboBox,
    QLineEdit,
    QSizePolicy,
)
from PyQt6.QtCore import Qt, QEvent
from PyQt6.QtGui import QFontMetrics

from components.http.http_method_button import HttpMethodButton
from utils.components.http.http_styles import (
    combo_box_request_bar_stylesheet,
    line_edit_request_bar_stylesheet,
)


class HttpUrlBar(QWidget):
    """可伸缩 URL 输入条。"""

    BAR_HEIGHT = 32
    METHOD_WIDTH = 88
    COUNT_WIDTH = 48
    PROTOCOL_MIN = 92
    PROTOCOL_MAX = 168
    PATH_MIN = 96
    PROTOCOL_RATIO = 0.28

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(self.BAR_HEIGHT)
        self.setStyleSheet("background: transparent;")

        layout = QHBoxLayout(self)
        layout.setSpacing(1)
        layout.setContentsMargins(0, 0, 0, 0)

        self.method_button = HttpMethodButton(self)
        self.protocol_combo = self._create_protocol_combo()
        self.path_input = self._create_path_input()
        self.count_input = self._create_count_input()

        layout.addWidget(self.method_button, 0)
        layout.addWidget(self.protocol_combo, 0)
        layout.addWidget(self.path_input, 1)
        layout.addWidget(self.count_input, 0)

        self._apply_adaptive_widths()

    def _create_protocol_combo(self) -> QComboBox:
        combo = QComboBox(self)
        combo.setEditable(True)
        combo.setFixedHeight(self.BAR_HEIGHT)
        combo.setCursor(Qt.CursorShape.IBeamCursor)
        for item in ("", "http://", "https://", "127.0.0.1", "localhost"):
            combo.addItem(item)
        combo.setStyleSheet(
            combo_box_request_bar_stylesheet(no_left_border=True)
        )
        combo.currentTextChanged.connect(lambda _: self._apply_adaptive_widths())
        line_edit = combo.lineEdit()
        if line_edit is not None:
            line_edit.setPlaceholderText("协议/域名")
            line_edit.setClearButtonEnabled(True)
            line_edit.textChanged.connect(lambda _: self._apply_adaptive_widths())
        return combo

    def _create_path_input(self) -> QLineEdit:
        field = QLineEdit(self)
        field.setPlaceholderText("接口路径或完整 URL")
        field.setFixedHeight(self.BAR_HEIGHT)
        field.setMinimumWidth(self.PATH_MIN)
        field.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        field.setClearButtonEnabled(True)
        field.setStyleSheet(line_edit_request_bar_stylesheet(no_left_border=True))
        return field

    def _create_count_input(self) -> QLineEdit:
        field = QLineEdit(self)
        field.setText("1")
        field.setFixedHeight(self.BAR_HEIGHT)
        field.setAlignment(Qt.AlignmentFlag.AlignCenter)
        field.setToolTip("请求次数")
        field.setStyleSheet(
            line_edit_request_bar_stylesheet(no_left_border=True, right_rounded=True)
        )
        return field

    def _protocol_content_width(self) -> int:
        fm = QFontMetrics(self.protocol_combo.font())
        text_w = fm.horizontalAdvance(self.protocol_combo.currentText())
        for i in range(self.protocol_combo.count()):
            text_w = max(text_w, fm.horizontalAdvance(self.protocol_combo.itemText(i)))
        return text_w + 40

    def _apply_adaptive_widths(self):
        total = max(0, self.width())
        if total <= 0:
            return

        reserved = self.METHOD_WIDTH + self.COUNT_WIDTH + 3
        available = max(0, total - reserved)

        ideal_protocol = self._protocol_content_width()
        protocol_w = int(min(
            self.PROTOCOL_MAX,
            max(self.PROTOCOL_MIN, ideal_protocol),
            max(self.PROTOCOL_MIN, available * self.PROTOCOL_RATIO),
        ))

        path_space = available - protocol_w
        if path_space < self.PATH_MIN:
            protocol_w = max(self.PROTOCOL_MIN, available - self.PATH_MIN)
            protocol_w = min(protocol_w, self.PROTOCOL_MAX)

        self.protocol_combo.setFixedWidth(protocol_w)
        self.count_input.setFixedWidth(self.COUNT_WIDTH)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_adaptive_widths()

    def showEvent(self, event):
        super().showEvent(event)
        self._apply_adaptive_widths()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self._apply_adaptive_widths()
