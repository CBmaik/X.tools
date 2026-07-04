"""日志列表跨行文本选择与复制（QListView 虚拟化下的 QPlainTextEdit 等价能力）。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt, QObject
from PyQt6.QtGui import QColor, QFont, QFontMetrics
from PyQt6.QtWidgets import QApplication, QMenu

from components.log.log_line_layout import (
    body_height,
    hit_test_body,
    parse_log_text,
    prefix_char_length,
)
from utils.log.config import config

if TYPE_CHECKING:
    from components.log.log_list_view import LogListView


@dataclass
class TextPos:
    row: int
    offset: int  # 基于 display_text 全行字符偏移


def _first_line_h() -> int:
    return int(getattr(config, "LOG_LINE_HEIGHT_PX", 16) or 16) + 2


def _margin() -> int:
    return int(getattr(config, "LOG_LINE_LAYOUT_MARGIN_LEFT", 6) or 6)


class LogTextSelectionController(QObject):
    """跨条目文本选区：鼠标拖选 + Ctrl+C/A + 右键复制。"""

    def __init__(self, view: "LogListView"):
        super().__init__(view)
        self._view = view
        self._anchor: Optional[TextPos] = None
        self._cursor: Optional[TextPos] = None
        self._dragging = False
        self._font = QFont("Consolas", int(getattr(config, "LOG_LINE_FONT_PX", 12) or 12))
        self._font.setFamily("Consolas")

    # ------ 公开 API ------

    def has_selection(self) -> bool:
        return self._anchor is not None and self._cursor is not None and not self._is_collapsed()

    def selection_anchor(self) -> Optional[TextPos]:
        return self._anchor

    def selection_cursor(self) -> Optional[TextPos]:
        return self._cursor

    def normalized_range(self) -> Optional[tuple[TextPos, TextPos]]:
        if self._anchor is None or self._cursor is None:
            return None
        a, b = self._anchor, self._cursor
        if (a.row, a.offset) <= (b.row, b.offset):
            return a, b
        return b, a

    def clear_selection(self) -> None:
        self._anchor = None
        self._cursor = None
        self._dragging = False
        try:
            self._view.viewport().update()
        except RuntimeError:
            pass

    def select_all(self) -> None:
        try:
            model = self._view.model()
        except RuntimeError:
            return
        if model is None or model.rowCount() == 0:
            self.clear_selection()
            return
        last_row = model.rowCount() - 1
        last_text = self._display_text_at(last_row)
        self._anchor = TextPos(0, 0)
        self._cursor = TextPos(last_row, len(last_text))
        try:
            self._view.viewport().update()
        except RuntimeError:
            pass

    def copy_selection(self) -> bool:
        text = self.selected_text()
        if not text:
            return False
        QApplication.clipboard().setText(text)
        return True

    def selected_text(self) -> str:
        rng = self.normalized_range()
        if rng is None:
            return ""
        start, end = rng
        if start.row == end.row and start.offset == end.offset:
            return ""
        model = self._view.model()
        if model is None:
            return ""
        parts: list[str] = []
        for row in range(start.row, end.row + 1):
            line = self._display_text_at(row)
            if row == start.row and row == end.row:
                parts.append(line[start.offset : end.offset])
            elif row == start.row:
                parts.append(line[start.offset :])
            elif row == end.row:
                parts.append(line[: end.offset])
            else:
                parts.append(line)
        return "\n".join(parts)

    def selection_ranges_for_row(self, row: int) -> list[tuple[int, int]]:
        """返回该行 body 内应高亮的 (start, length) 列表。"""
        rng = self.normalized_range()
        if rng is None:
            return []
        start, end = rng
        if row < start.row or row > end.row:
            return []
        text = self._display_text_at(row)
        _, _, body = parse_log_text(text)
        if not body:
            return []
        prefix_len = prefix_char_length(*parse_log_text(text)[:2])
        body_start_in_line = prefix_len
        body_end_in_line = prefix_len + len(body)

        sel_start = start.offset if row == start.row else 0
        sel_end = end.offset if row == end.row else len(text)
        clip_start = max(sel_start, body_start_in_line)
        clip_end = min(sel_end, body_end_in_line)
        if clip_start >= clip_end:
            return []
        rel_start = clip_start - body_start_in_line
        rel_len = clip_end - clip_start
        return [(rel_start, rel_len)]

    def prefix_selection_ranges_for_row(self, row: int) -> list[tuple[int, int]]:
        """前缀区（时间戳+类型）选区片段，供 delegate drawText 高亮。"""
        rng = self.normalized_range()
        if rng is None:
            return []
        start, end = rng
        if row < start.row or row > end.row:
            return []
        text = self._display_text_at(row)
        ts_seg, kind_seg, _ = parse_log_text(text)
        prefix = ts_seg + (" " + kind_seg + "  " if kind_seg else " ")
        prefix_len = len(prefix)
        sel_start = start.offset if row == start.row else 0
        sel_end = end.offset if row == end.row else len(text)
        clip_start = max(0, sel_start)
        clip_end = min(prefix_len, sel_end)
        if clip_start >= clip_end:
            return []
        return [(clip_start, clip_end - clip_start)]

    # ------ 坐标映射 ------

    def hit_test_viewport(self, pos: QPoint) -> Optional[TextPos]:
        try:
            idx = self._view.indexAt(pos)
        except RuntimeError:
            return None
        if not idx.isValid():
            return None
        row = idx.row()
        try:
            rect = self._view.visualRect(idx)
        except RuntimeError:
            return None
        local_x = pos.x() - rect.left() - _margin()
        local_y = pos.y() - rect.top()

        text = self._display_text_at(row)
        ts_seg, kind_seg, body = parse_log_text(text)
        first_h = _first_line_h()
        fm = QFontMetrics(self._font)
        prefix = ts_seg + (" " + kind_seg if kind_seg else "")
        prefix_px = fm.horizontalAdvance(prefix) + (4 if kind_seg else 0)
        prefix_len = prefix_char_length(ts_seg, kind_seg)

        if local_y < first_h and local_x < prefix_px + 8:
            off = self._hit_test_prefix(local_x, ts_seg, kind_seg, prefix_len)
            return TextPos(row, off)

        body_y = local_y - first_h
        if body_y < 0:
            return TextPos(row, min(prefix_len, len(text)))

        wrap_w = self._wrap_width()
        base_color = QColor(config.color_text())
        body_off = hit_test_body(
            body, self._font, wrap_w, local_x, body_y, keyword="", base_color=base_color
        )
        if body_off < 0:
            body_off = len(body)
        return TextPos(row, prefix_len + body_off)

    def _hit_test_prefix(self, local_x: float, ts_seg: str, kind_seg: str, prefix_len: int) -> int:
        fm = QFontMetrics(self._font)
        x = 0.0
        if ts_seg:
            w = fm.horizontalAdvance(ts_seg)
            if local_x <= w:
                ratio = max(0.0, min(1.0, local_x / max(w, 1)))
                return int(len(ts_seg) * ratio)
            x = w + 4
        if kind_seg:
            w = fm.horizontalAdvance(kind_seg)
            if local_x <= x + w:
                ratio = max(0.0, min(1.0, (local_x - x) / max(w, 1)))
                return len(ts_seg) + 1 + int(len(kind_seg) * ratio)
        return prefix_len

    def _wrap_width(self) -> int:
        try:
            vw = self._view.viewport().width()
        except RuntimeError:
            vw = 600
        return max(80, vw - 2 * _margin())

    def _display_text_at(self, row: int) -> str:
        try:
            model = self._view.model()
        except RuntimeError:
            return ""
        if model is None:
            return ""
        idx = model.index(row, 0)
        text = idx.data(Qt.ItemDataRole.DisplayRole) or ""
        return text if isinstance(text, str) else ""

    def _is_collapsed(self) -> bool:
        if self._anchor is None or self._cursor is None:
            return True
        return self._anchor.row == self._cursor.row and self._anchor.offset == self._cursor.offset

    # ------ 事件 ------

    def _is_view_valid(self) -> bool:
        try:
            _ = self._view.viewport()
            return True
        except RuntimeError:
            return False

    def eventFilter(self, obj, event):  # noqa: N802
        try:
            if obj is not self._view.viewport():
                return False
        except RuntimeError:
            return False
        et = event.type()
        if et == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            try:
                self._view.setFocus(Qt.FocusReason.MouseFocusReason)
                pos = self.hit_test_viewport(event.pos())
                if pos is None:
                    self.clear_selection()
                    return False
                self._anchor = pos
                self._cursor = pos
                self._dragging = True
                self._view._mark_user_interacting()
                self._view.viewport().update()
                return True
            except RuntimeError:
                return False
        if et == QEvent.Type.MouseMove and self._dragging and event.buttons() & Qt.MouseButton.LeftButton:
            try:
                pos = self.hit_test_viewport(event.pos())
                if pos is not None:
                    self._cursor = pos
                    self._view._mark_user_interacting()
                    self._view.viewport().update()
                return True
            except RuntimeError:
                return False
        if et == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            if self._dragging:
                try:
                    self._dragging = False
                    pos = self.hit_test_viewport(event.pos())
                    if pos is not None:
                        self._cursor = pos
                    self._view.viewport().update()
                    return True
                except RuntimeError:
                    return False
        return False

    def handle_key(self, event) -> bool:
        mods = event.modifiers()
        if event.key() == Qt.Key.Key_C and mods & Qt.KeyboardModifier.ControlModifier:
            if self.copy_selection():
                return True
        if event.key() == Qt.Key.Key_A and mods & Qt.KeyboardModifier.ControlModifier:
            self.select_all()
            return True
        return False

    def _show_context_menu(self, global_pos) -> None:
        try:
            menu = QMenu(self._view)
            copy_act = menu.addAction("复制")
            copy_all_act = menu.addAction("复制全部")
            chosen = menu.exec(global_pos)
            if chosen is copy_act:
                if not self.copy_selection():
                    try:
                        row = self._view.log_index_at_viewport_pos(
                            self._view.viewport().mapFromGlobal(global_pos)
                        )
                        if row is not None:
                            QApplication.clipboard().setText(self._display_text_at(row))
                    except RuntimeError:
                        pass
            elif chosen is copy_all_act:
                self.select_all()
                self.copy_selection()
        except RuntimeError:
            pass

    def on_model_changed(self) -> None:
        try:
            model = self._view.model()
        except RuntimeError:
            return
        if model is None or self._anchor is None:
            self.clear_selection()
            return
        max_row = model.rowCount() - 1
        if max_row < 0:
            self.clear_selection()
            return
        for pos in (self._anchor, self._cursor):
            if pos is None:
                continue
            if pos.row > max_row:
                self.clear_selection()
                return
            line_len = len(self._display_text_at(pos.row))
            if pos.offset > line_len:
                pos.offset = line_len
