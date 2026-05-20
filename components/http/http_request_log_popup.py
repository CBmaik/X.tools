from __future__ import annotations

import re
from typing import Optional

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from utils.logger import read_recent_log_lines


class HttpRequestLogPopup(QWidget):
    current_popup: Optional["HttpRequestLogPopup"] = None

    def __init__(self, anchor: QWidget, snapshot: dict[str, str], title: str = "HTTP 请求日志"):
        super().__init__(None)
        self._anchor = anchor
        self._snapshot = snapshot
        self._title_text = title
        self._dragging = False
        self._drag_offset = QPoint()
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setObjectName("HttpRequestLogPopup")
        self.setStyleSheet(
            """
            #HttpRequestLogPopup {
                background: #25282d;
                border: 1px solid #41454b;
                border-radius: 6px;
            }
            """
        )
        self._build_ui()

    def start_drag(self, global_pos: QPoint) -> None:
        self._dragging = True
        self._drag_offset = global_pos - self.frameGeometry().topLeft()

    def update_drag(self, global_pos: QPoint) -> None:
        if self._dragging:
            self.move(global_pos - self._drag_offset)

    def stop_drag(self) -> None:
        self._dragging = False

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(10)

        header = DraggableHeader(self)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(8)

        title = QLabel(self._title_text, self)
        title.setStyleSheet("color: #ffffff; font-size: 13px; font-weight: 600;")
        title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        header_layout.addWidget(title)
        header_layout.addStretch(1)

        close_btn = QPushButton("x", self)
        close_btn.setFixedSize(22, 22)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setStyleSheet(
            """
            QPushButton {
                background: transparent;
                color: rgba(255, 255, 255, 0.72);
                border: 1px solid rgba(255, 255, 255, 0.18);
                border-radius: 4px;
                font-size: 12px;
            }
            QPushButton:hover {
                background: rgba(255, 255, 255, 0.08);
                color: #ffffff;
            }
            """
        )
        close_btn.clicked.connect(self.close)
        header_layout.addWidget(close_btn)
        layout.addWidget(header)

        meta_frame = QFrame(self)
        meta_frame.setStyleSheet("QFrame { background: #2b2e33; border-radius: 5px; }")
        meta_layout = QVBoxLayout(meta_frame)
        meta_layout.setContentsMargins(10, 8, 10, 8)
        meta_layout.setSpacing(5)

        method = (self._snapshot.get("method") or "GET").strip().upper()
        url = (self._snapshot.get("url") or "").strip()
        status = (self._snapshot.get("status") or "").strip()
        request_time = (self._snapshot.get("request_time") or "").strip()
        method_row = QLabel(f"{method}  {url or '未设置 URL'}", meta_frame)
        method_row.setStyleSheet("color: #f0f0f0; font-size: 12px; font-weight: 600;")
        method_row.setWordWrap(True)
        meta_layout.addWidget(method_row)

        if status:
            status_text = f"{request_time}  Status: {status}" if request_time else f"Status: {status}"
            status_row = QLabel(status_text, meta_frame)
            status_row.setStyleSheet(f"color: {self._status_color(status)}; font-size: 11px;")
            meta_layout.addWidget(status_row)

        hint_row = QLabel("展示当前请求的摘要与持久化日志", meta_frame)
        hint_row.setStyleSheet("color: rgba(255,255,255,0.55); font-size: 11px;")
        meta_layout.addWidget(hint_row)
        layout.addWidget(meta_frame)

        body = QPlainTextEdit(self)
        body.setReadOnly(True)
        body.setFrameShape(QFrame.Shape.NoFrame)
        body.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        body.setStyleSheet(
            """
            QPlainTextEdit {
                background: #1f2226;
                color: #e8e8e8;
                border: 1px solid #34383d;
                border-radius: 5px;
                font-size: 11px;
                padding: 8px;
            }
            """
        )
        body.setPlainText(self._format_snapshot())
        body.setMinimumSize(360, 220)
        layout.addWidget(body, 1)

    def _format_snapshot(self) -> str:
        method = (self._snapshot.get("method") or "GET").strip().upper()
        url = (self._snapshot.get("url") or "").strip() or "未设置 URL"
        request_body = (self._snapshot.get("request_body") or "").rstrip()
        response_preview = (self._snapshot.get("response_preview") or "").rstrip()
        persisted_logs = read_recent_log_lines(120)
        log_tail = persisted_logs[-60:] if persisted_logs else ["(no log records yet)"]

        parts = [
            f"Request: {method} {url}",
            "",
            "[Request Body]",
            request_body or "(empty)",
            "",
            "[Response Preview]",
            response_preview or "(empty)",
            "",
            "[Persisted Logs]",
            *log_tail,
        ]
        return "\n".join(parts)

    @staticmethod
    def _status_color(status: str) -> str:
        if re.fullmatch(r"\d+", status) and int(status) != 200:
            return "#ff6b6b"
        return "rgba(255,255,255,0.78)"

    def _position_near_anchor(self) -> None:
        self.adjustSize()
        top_left = self._anchor.mapToGlobal(QPoint(0, 0))
        screen = QApplication.screenAt(top_left) or QApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else None

        x = top_left.x() + self._anchor.width() + 8
        y = top_left.y() - 4

        if geo is not None:
            if x + self.width() > geo.right():
                x = top_left.x() - self.width() - 8
            x = max(geo.left() + 4, min(x, geo.right() - self.width() - 4))
            y = max(geo.top() + 4, min(y, geo.bottom() - self.height() - 4))

        self.move(QPoint(x, y))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._position_near_anchor()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        if HttpRequestLogPopup.current_popup is self:
            HttpRequestLogPopup.current_popup = None
            self.deleteLater()

    @staticmethod
    def show_popup(
        anchor: QWidget,
        snapshot: dict[str, str],
        title: str = "HTTP 请求日志",
        *,
        toggle: bool = True,
    ) -> None:
        if (
            toggle
            and HttpRequestLogPopup.current_popup is not None
            and HttpRequestLogPopup.current_popup._anchor is anchor
            and HttpRequestLogPopup.current_popup.isVisible()
        ):
            HttpRequestLogPopup.current_popup.close()
            return
        if HttpRequestLogPopup.current_popup is not None:
            HttpRequestLogPopup.current_popup.close()
        popup = HttpRequestLogPopup(anchor, snapshot, title)
        HttpRequestLogPopup.current_popup = popup
        popup.show()


class DraggableHeader(QFrame):
    def __init__(self, popup: HttpRequestLogPopup):
        super().__init__(popup)
        self._popup = popup
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.setStyleSheet("background: transparent;")

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._popup.start_drag(event.globalPosition().toPoint())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._popup.update_drag(event.globalPosition().toPoint())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._popup.stop_drag()
            event.accept()
            return
        super().mouseReleaseEvent(event)
