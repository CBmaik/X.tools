from __future__ import annotations

import re
from datetime import datetime
from typing import Optional

from PyQt6.QtCore import QPoint, Qt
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

from components.common.draggable_popup import DraggablePopupHeader, DraggablePopupMixin

from utils.component_theme_styles import (
    http_log_popup_body_style,
    http_log_popup_close_btn_style,
    http_log_popup_hint_style,
    http_log_popup_meta_frame_style,
    http_log_popup_meta_text_style,
    http_log_popup_stylesheet,
    http_log_popup_title_style,
)
from utils.logger import read_recent_log_lines
from utils.scrollbar_helper import install_custom_scrollbars
from utils.text_limits import truncate_text
from utils.component_theme_styles import http_log_popup_tokens


class HttpRequestLogPopup(DraggablePopupMixin, QWidget):
    current_popup: Optional["HttpRequestLogPopup"] = None
    request_history: list[dict[str, str]] = []
    max_history_size = 200
    max_record_field_chars = 48_000

    def __init__(self, anchor: QWidget, snapshot: dict[str, str], title: str = "HTTP 请求日志"):
        super().__init__(None)
        self._anchor = anchor
        self._snapshot = snapshot
        self._title_text = title
        self._init_drag_state()
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setObjectName("HttpRequestLogPopup")
        self._title_label: QLabel | None = None
        self._close_btn: QPushButton | None = None
        self._meta_frame: QFrame | None = None
        self._method_row: QLabel | None = None
        self._status_row: QLabel | None = None
        self._hint_row: QLabel | None = None
        self._build_ui()
        self.apply_theme()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(10)

        header = DraggablePopupHeader(self)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(8)

        title = QLabel(self._title_text, self)
        title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._title_label = title
        header_layout.addWidget(title)
        header_layout.addStretch(1)

        close_btn = QPushButton("x", self)
        close_btn.setFixedSize(22, 22)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.close)
        self._close_btn = close_btn
        header_layout.addWidget(close_btn)
        layout.addWidget(header)

        meta_frame = QFrame(self)
        self._meta_frame = meta_frame
        meta_layout = QVBoxLayout(meta_frame)
        meta_layout.setContentsMargins(10, 8, 10, 8)
        meta_layout.setSpacing(5)

        method = (self._snapshot.get("method") or "GET").strip().upper()
        url = (self._snapshot.get("url") or "").strip()
        status = (self._snapshot.get("status") or "").strip()
        request_time = (self._snapshot.get("request_time") or "").strip()
        method_row = QLabel(f"{method}  {url or '未设置 URL'}", meta_frame)
        method_row.setWordWrap(True)
        self._method_row = method_row
        meta_layout.addWidget(method_row)

        if status:
            status_text = f"{request_time}  Status: {status}" if request_time else f"Status: {status}"
            status_row = QLabel(status_text, meta_frame)
            self._status_row = status_row
            meta_layout.addWidget(status_row)

        hint_row = QLabel("展示当前请求的摘要与持久化日志", meta_frame)
        self._hint_row = hint_row
        meta_layout.addWidget(hint_row)
        layout.addWidget(meta_frame)

        body = QPlainTextEdit(self)
        body.setReadOnly(True)
        body.setFrameShape(QFrame.Shape.NoFrame)
        body.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        body.setPlainText(self._format_snapshot())
        body.setMinimumSize(360, 220)
        install_custom_scrollbars(body)
        layout.addWidget(body, 1)
        self._body = body

    def apply_theme(self) -> None:
        self.setStyleSheet(http_log_popup_stylesheet())
        if self._title_label is not None:
            self._title_label.setStyleSheet(http_log_popup_title_style())
        if self._close_btn is not None:
            self._close_btn.setStyleSheet(http_log_popup_close_btn_style())
        if self._meta_frame is not None:
            self._meta_frame.setStyleSheet(http_log_popup_meta_frame_style())
        if self._method_row is not None:
            self._method_row.setStyleSheet(http_log_popup_meta_text_style(bold=True))
        if self._status_row is not None:
            status = (self._snapshot.get("status") or "").strip()
            self._status_row.setStyleSheet(
                f"color: {self._status_color(status)}; font-size: 11px;"
            )
        if self._hint_row is not None:
            self._hint_row.setStyleSheet(http_log_popup_hint_style())
        if hasattr(self, "_body"):
            self._body.setStyleSheet(http_log_popup_body_style())

    def refresh_content(self, snapshot: dict[str, str] | None = None) -> None:
        if snapshot is not None:
            self._snapshot = snapshot
        if hasattr(self, "_body"):
            self._body.setPlainText(self._format_snapshot())

    def _format_snapshot(self) -> str:
        method = (self._snapshot.get("method") or "GET").strip().upper()
        url = (self._snapshot.get("url") or "").strip() or "未设置 URL"
        request_body = (self._snapshot.get("request_body") or "").rstrip()
        response_preview = (self._snapshot.get("response_preview") or "").rstrip()
        persisted_logs = read_recent_log_lines(120)
        log_tail = persisted_logs[-60:] if persisted_logs else ["(no log records yet)"]
        history_lines = self._format_history_lines()

        parts = [
            f"Request: {method} {url}",
            "",
            "[Request Body]",
            request_body or "(empty)",
            "",
            "[Response Preview]",
            response_preview or "(empty)",
            "",
            "[All Interface Requests]",
            *history_lines,
            "",
            "[Persisted Logs]",
            *log_tail,
        ]
        return "\n".join(parts)

    @classmethod
    def record_snapshot(cls, snapshot: dict[str, str], title: str = "") -> None:
        if not snapshot:
            return
        record = {str(key): str(value) for key, value in snapshot.items() if value is not None}
        for field in ("response_preview", "request_body"):
            if field in record:
                record[field] = truncate_text(record[field], cls.max_record_field_chars)
        record.setdefault("method", "POST")
        record.setdefault("url", "")
        record.setdefault("status", "")
        record.setdefault("request_time", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        if title:
            record["title"] = title
        cls.request_history.append(record)
        if len(cls.request_history) > cls.max_history_size:
            del cls.request_history[: len(cls.request_history) - cls.max_history_size]
        if cls.current_popup is not None and cls.current_popup.isVisible():
            cls.current_popup.refresh_content(record)

    @classmethod
    def latest_snapshot(cls) -> dict[str, str]:
        if cls.request_history:
            return dict(cls.request_history[-1])
        return {
            "method": "GET",
            "url": "",
            "status": "",
            "request_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "request_body": "",
            "response_preview": "暂无接口请求记录。",
        }

    @classmethod
    def _format_history_lines(cls) -> list[str]:
        if not cls.request_history:
            return ["(no interface requests yet)"]

        lines: list[str] = []
        start_index = max(1, len(cls.request_history) - 79)
        for index, item in enumerate(cls.request_history[-80:], start=start_index):
            method = (item.get("method") or "POST").strip().upper()
            url = (item.get("url") or "").strip()
            status = (item.get("status") or "").strip() or "-"
            request_time = (item.get("request_time") or "").strip()
            title = (item.get("title") or "").strip()
            label = f"{title} " if title else ""
            lines.append(f"{index}. {request_time}  {label}{method} {url}  Status: {status}")
        return lines

    @staticmethod
    def _status_color(status: str) -> str:
        t = http_log_popup_tokens()
        if re.fullmatch(r"\d+", status) and int(status) != 200:
            return t.error_text
        return t.text_secondary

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
        record: bool = True,
    ) -> None:
        if record:
            HttpRequestLogPopup.record_snapshot(snapshot, title)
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

    @staticmethod
    def show_history(anchor: QWidget, title: str = "接口请求日志") -> None:
        HttpRequestLogPopup.show_popup(
            anchor,
            HttpRequestLogPopup.latest_snapshot(),
            title,
            toggle=True,
            record=False,
        )
