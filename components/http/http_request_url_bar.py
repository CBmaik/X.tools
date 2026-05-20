"""HTTP 请求 URL 栏：协议/路径分段输入，宽度随内容与窗口智能自适应。"""

from PyQt6.QtWidgets import QWidget, QHBoxLayout, QComboBox, QLineEdit, QSizePolicy
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtCore import Qt, QTimer
from components.http.http_method_button import HttpMethodButton
from utils.components.http.http_styles import (
    combo_box_request_bar_stylesheet,
    line_edit_request_bar_stylesheet,
)


class HttpRequestUrlBar(QWidget):
    """GET | 协议/主机 | 路径 | 次数 — 横向自适应分配宽度。"""

    BAR_HEIGHT = 32
    PROTOCOL_MIN_W = 96
    PROTOCOL_MAX_W = 176
    PATH_MIN_W = 120
    COUNT_W = 48

    def __init__(self, parent=None):
        super().__init__(parent)
        self._width_sync_timer = QTimer(self)
        self._width_sync_timer.setSingleShot(True)
        self._width_sync_timer.setInterval(0)
        self._width_sync_timer.timeout.connect(self._apply_adaptive_widths)

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(40)
        self.setStyleSheet("background: transparent;")

        layout = QHBoxLayout(self)
        layout.setSpacing(0)
        layout.setContentsMargins(0, 0, 0, 0)

        self.method_button = HttpMethodButton(self)
        self.combo_input = self._create_protocol_combo()
        self.input_box = self._create_path_input()
        self.count_input = self._create_count_input()

        layout.addWidget(self.method_button, 0)
        layout.addWidget(self.combo_input, 0)
        layout.addWidget(self.input_box, 1)
        layout.addWidget(self.count_input, 0)

        self.combo_input.currentTextChanged.connect(self._schedule_width_sync)
        line_edit = self.combo_input.lineEdit()
        if line_edit is not None:
            line_edit.textChanged.connect(self._schedule_width_sync)

        self._schedule_width_sync()

    def _create_protocol_combo(self) -> QComboBox:
        combo = QComboBox(self)
        combo.setEditable(True)
        combo.setFixedHeight(self.BAR_HEIGHT)
        combo.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        for item in ("http://", "https://", "127.0.0.1", "localhost"):
            combo.addItem(item)
        combo.setStyleSheet(combo_box_request_bar_stylesheet(no_left_border=True))
        line_edit = combo.lineEdit()
        if line_edit is not None:
            line_edit.setPlaceholderText("协议/主机")
            line_edit.setClearButtonEnabled(False)
        return combo

    def _create_path_input(self) -> QLineEdit:
        field = QLineEdit(self)
        field.setPlaceholderText("接口路径")
        field.setFixedHeight(self.BAR_HEIGHT)
        field.setMinimumWidth(self.PATH_MIN_W)
        field.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        field.setStyleSheet(line_edit_request_bar_stylesheet(no_left_border=True))
        return field

    def _create_count_input(self) -> QLineEdit:
        field = QLineEdit(self)
        field.setText("1")
        field.setFixedSize(self.COUNT_W, self.BAR_HEIGHT)
        field.setAlignment(Qt.AlignmentFlag.AlignCenter)
        field.setToolTip("请求次数")
        field.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        field.setStyleSheet(
            line_edit_request_bar_stylesheet(no_left_border=True, right_rounded=True)
        )
        return field

    def _schedule_width_sync(self):
        self._width_sync_timer.start()

    def _protocol_display_text(self) -> str:
        line_edit = self.combo_input.lineEdit()
        text = line_edit.text().strip() if line_edit else self.combo_input.currentText().strip()
        return text or "http://"

    def _ideal_protocol_width(self) -> int:
        metrics = QFontMetrics(self.combo_input.font())
        text_w = metrics.horizontalAdvance(self._protocol_display_text())
        # 下拉箭头 + 左右内边距
        return max(self.PROTOCOL_MIN_W, min(text_w + 46, self.PROTOCOL_MAX_W))

    def _apply_adaptive_widths(self):
        bar_width = self.width()
        if bar_width <= 0:
            return

        method_w = self.method_button.width()
        count_w = self.count_input.width()
        available = bar_width - method_w - count_w

        proto_ideal = self._ideal_protocol_width()
        proto_w = min(proto_ideal, max(self.PROTOCOL_MIN_W, available - self.PATH_MIN_W))
        proto_w = max(self.PROTOCOL_MIN_W, min(proto_w, available - 48))
        self.combo_input.setFixedWidth(int(proto_w))

        path_budget = available - proto_w
        self.input_box.setMinimumWidth(max(48, min(self.PATH_MIN_W, path_budget)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_adaptive_widths()

    def showEvent(self, event):
        super().showEvent(event)
        self._schedule_width_sync()
