"""日志列表视图（QListView + Delegate）——真虚拟化，仅渲染可见行。

替代 QPlainTextEdit 全量文档：QListView 仅绘制可见 ± 缓存行，内存与滚动复杂度
从 O(总行数) 降至 O(可见行数)。Delegate 在 paint 中绘制时间戳 + 类型色 + 换行全文
+ 搜索高亮片段（QTextLayout），不创建持久 widget。

JSON 全展示：可变行高（setUniformItemSizes(False)），body 按视口宽度自动换行
（展示层 2048 字符上限内全显示，超出走 hover tooltip 看完整原文）。

滚动策略：
- 自定义 CustomScrollBar + 溢出常驻（rowCount>视口时不 auto-hide）
- 用户交互窗口内不强制贴底（_user_interacting_until，默认 1500ms）
- 模型化裁剪天然无 head-trim 像素错位
"""

from __future__ import annotations

import time
from typing import Optional

from PyQt6.QtCore import QEvent, QModelIndex, QObject, QPointF, QRect, QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QPainter
from PyQt6.QtWidgets import QListView, QStyle, QStyledItemDelegate

from components.custom_scrollbar import CustomScrollBar
from components.log.log_line_layout import (
    body_height,
    build_body_layout,
    draw_body_layout,
    parse_log_text,
)
from components.log.log_text_selection import LogTextSelectionController
from utils.log.config import config


def _user_idle_ms() -> int:
    return max(200, int(getattr(config, "LOG_SCROLL_USER_IDLE_MS", 1500) or 1500))


def _font_px() -> int:
    return int(getattr(config, "LOG_LINE_FONT_PX", 12) or 12)


def _line_h_px() -> int:
    return int(getattr(config, "LOG_LINE_HEIGHT_PX", 16) or 16)


def _margin() -> int:
    return int(getattr(config, "LOG_LINE_LAYOUT_MARGIN_LEFT", 6) or 6)


def _chrome_px() -> int:
    return int(getattr(config, "LOG_LINE_MIN_ROW_HEIGHT_PX", 24) or 24) - _line_h_px()


def _first_line_h() -> int:
    return _line_h_px() + 2


class LogLineDelegate(QStyledItemDelegate):
    """日志行绘制：第1行时间戳+类型，其下 body 按视口宽度换行全文 + 搜索/选区高亮。"""

    def __init__(self, view: "LogListView", parent: QObject = None):
        super().__init__(parent or view)
        self._view = view
        self._font = QFont("Consolas", _font_px())
        self._font.setFamily("Consolas")

    def _wrap_width(self, option) -> int:
        margin = _margin()
        try:
            vw = self._view.viewport().width() if self._view else 0
        except RuntimeError:
            vw = 0
        w = vw if vw > 0 else option.rect.width()
        return max(80, w - 2 * margin)

    def sizeHint(self, option, index):  # noqa: N802
        text = index.data(Qt.ItemDataRole.DisplayRole) or ""
        if not isinstance(text, str):
            text = ""
        _, _, body = parse_log_text(text)
        wrap_w = self._wrap_width(option)
        body_h = body_height(body, self._font, wrap_w) if body else 0
        first_h = _first_line_h()
        total = first_h + body_h + _chrome_px()
        return QSize(0, max(total, int(getattr(config, "LOG_LINE_MIN_ROW_HEIGHT_PX", 24) or 24)))

    def paint(self, painter: QPainter, option, index: QModelIndex):  # noqa: N802
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        rect = option.rect
        if option.state & QStyle.StateFlag.State_MouseOver:
            painter.fillRect(rect, QColor(config.log_line_hover_bg()))
        else:
            painter.fillRect(rect, QColor(0, 0, 0, 0))

        entry = index.data(Qt.ItemDataRole.UserRole)
        text = index.data(Qt.ItemDataRole.DisplayRole) or ""
        if not isinstance(text, str):
            text = ""

        log_type = entry.get("type") if isinstance(entry, dict) else None
        ts_color = QColor(config.log_timestamp_color())
        type_color = QColor(config.log_type_color(log_type or ""))
        text_color = QColor(config.color_text())
        sel_bg = QColor(config.log_selection_bg())
        sel_fg = QColor(config.log_selection_fg())

        row = index.row()
        try:
            selection = self._view.text_selection() if self._view else None
        except RuntimeError:
            selection = None
        body_sel_ranges = selection.selection_ranges_for_row(row) if selection else []
        prefix_sel_ranges = selection.prefix_selection_ranges_for_row(row) if selection else []

        painter.setFont(self._font)
        margin = _margin()
        x = rect.left() + margin
        y = rect.top()
        first_h = _first_line_h()

        ts_seg, kind_seg, body = parse_log_text(text)

        def _draw_segment(seg: str, seg_x: int, color: QColor, sel_ranges: list) -> int:
            if not seg:
                return seg_x
            seg_rect = QRect(seg_x, y, rect.width() - 2 * margin, first_h)
            if sel_ranges:
                for start, length in sel_ranges:
                    if start + length <= 0 or start >= len(seg):
                        continue
                    s = max(0, start)
                    e = min(len(seg), start + length)
                    pre = seg[:s]
                    mid = seg[s:e]
                    post = seg[e:]
                    cx = seg_x
                    if pre:
                        painter.setPen(color)
                        painter.drawText(QRect(cx, y, rect.width(), first_h),
                                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, pre)
                        cx += painter.fontMetrics().horizontalAdvance(pre)
                    if mid:
                        painter.fillRect(
                            cx, y + 2,
                            painter.fontMetrics().horizontalAdvance(mid),
                            first_h - 4,
                            sel_bg,
                        )
                        painter.setPen(sel_fg)
                        painter.drawText(QRect(cx, y, rect.width(), first_h),
                                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, mid)
                        cx += painter.fontMetrics().horizontalAdvance(mid)
                    if post:
                        painter.setPen(color)
                        painter.drawText(QRect(cx, y, rect.width(), first_h),
                                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, post)
                return seg_x + painter.fontMetrics().horizontalAdvance(seg)
            painter.setPen(color)
            painter.drawText(seg_rect,
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, seg)
            return seg_x + painter.fontMetrics().horizontalAdvance(seg)

        cx = x
        ts_prefix_ranges = [(s, l) for s, l in prefix_sel_ranges if s < len(ts_seg)]
        cx = _draw_segment(ts_seg, cx, ts_color, ts_prefix_ranges)
        if kind_seg:
            cx += 4
            kind_start = len(ts_seg) + 1
            kind_ranges = [
                (max(0, s - kind_start), l - max(0, kind_start - s))
                for s, l in prefix_sel_ranges
                if s + l > kind_start
            ]
            kind_ranges = [(s, min(l, len(kind_seg) - s)) for s, l in kind_ranges if s < len(kind_seg) and l > 0]
            _draw_segment(kind_seg, cx, type_color, kind_ranges)

        body_y = y + first_h
        body_w = self._wrap_width(option)
        body_rect = QRect(x, body_y, body_w, max(0, rect.height() - first_h))
        try:
            keyword = self._view.search_keyword() if self._view else ""
        except RuntimeError:
            keyword = ""
        if body:
            layout_result = build_body_layout(
                body,
                self._font,
                body_w,
                keyword=keyword,
                base_color=text_color,
            )
            draw_body_layout(
                painter,
                layout_result,
                QPointF(float(x), float(body_y)),
                clip_rect=body_rect,
                selection_ranges=body_sel_ranges or None,
                selection_bg=sel_bg if body_sel_ranges else None,
            )
        painter.restore()


class _ScrollbarVisibilityFilter(QObject):
    """管理 CustomScrollBar 显隐：溢出时常驻，否则悬停显隐。"""

    def __init__(self, view: "LogListView", vbar: CustomScrollBar):
        super().__init__(view)
        self._view = view
        self._vbar = vbar

    def eventFilter(self, obj, event):  # noqa: N802
        try:
            et = event.type()
            if et == QEvent.Type.Enter:
                self._vbar.set_container_has_cursor(True)
                self._vbar._show_scrollbar()
            elif et == QEvent.Type.Leave:
                try:
                    overflow = self._view.is_overflow()
                except RuntimeError:
                    overflow = False
                self._vbar.set_container_has_cursor(overflow)
                if not overflow:
                    try:
                        if self._vbar.auto_hide_timer:
                            self._vbar.auto_hide_timer.start()
                    except Exception:
                        pass
            elif et == QEvent.Type.Wheel:
                self._vbar._show_scrollbar()
        except RuntimeError:
            pass
        return False


class LogListView(QListView):
    """真虚拟化日志视图（可变行高 + 自定义滚动条 + 文本拖选 + 用户交互窗口不贴底）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("MqttLogListView")
        self.setSelectionMode(QListView.SelectionMode.NoSelection)
        self.setEditTriggers(QListView.EditTrigger.NoEditTriggers)
        self.setUniformItemSizes(False)
        self.setSpacing(0)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.DefaultContextMenu)

        self._vbar = CustomScrollBar(Qt.Orientation.Vertical, self)
        self.setVerticalScrollBar(self._vbar)
        self._overflow = False
        self._vis_filter = _ScrollbarVisibilityFilter(self, self._vbar)
        self.viewport().installEventFilter(self._vis_filter)

        self._user_interacting_until: float = 0.0
        self._idle_ms = _user_idle_ms()
        self._search_keyword: str = ""

        self._delegate = LogLineDelegate(self, self)
        self.setItemDelegate(self._delegate)

        self._text_selection = LogTextSelectionController(self)
        self.viewport().installEventFilter(self._text_selection)

        self._model_signals_connected = False

    def text_selection(self) -> LogTextSelectionController:
        return self._text_selection

    def setModel(self, model):  # noqa: N802
        super().setModel(model)
        if not self._model_signals_connected and model is not None:
            model.rowsInserted.connect(self._on_model_structure_changed)
            model.rowsRemoved.connect(self._on_model_structure_changed)
            model.modelReset.connect(self._on_model_structure_changed)
            model.rowsInserted.connect(self._on_rows_changed)
            model.rowsRemoved.connect(self._on_rows_changed)
            model.modelReset.connect(self._on_rows_changed)
            self._model_signals_connected = True
        self._update_scrollbar_policy()

    def _on_model_structure_changed(self, *args) -> None:
        self._text_selection.on_model_changed()

    def set_search_keyword(self, keyword: str) -> None:
        self._search_keyword = keyword or ""
        self.viewport().update()

    def search_keyword(self) -> str:
        return self._search_keyword

    def copy_selection(self) -> bool:
        return self._text_selection.copy_selection()

    def select_all(self) -> None:
        self._text_selection.select_all()

    def _mark_user_interacting(self) -> None:
        self._user_interacting_until = time.perf_counter() + self._idle_ms / 1000.0

    def user_is_interacting(self) -> bool:
        return time.perf_counter() < self._user_interacting_until

    def maybe_scroll_to_bottom(self) -> None:
        if self.user_is_interacting():
            return
        self.scrollToBottom()

    def is_at_bottom(self) -> bool:
        bar = self.verticalScrollBar()
        if bar is None:
            return True
        return bar.value() >= bar.maximum() - int(getattr(config, "SCROLL_BOTTOM_SLACK_PX", 5) or 5)

    def scroll_to_index(self, row: int) -> None:
        model = self.model()
        if model is None or not (0 <= row < model.rowCount()):
            return
        self.scrollTo(model.index(row, 0), QListView.ScrollHint.PositionAtCenter)

    def is_overflow(self) -> bool:
        return self._overflow

    def _compute_overflow(self) -> bool:
        model = self.model()
        if model is None or model.rowCount() == 0:
            return False
        vh = self.viewport().height()
        if vh <= 0:
            return model.rowCount() > 20
        avg_h = max(_first_line_h() + _line_h_px(), int(getattr(config, "LOG_LINE_MIN_ROW_HEIGHT_PX", 24) or 24))
        return model.rowCount() * avg_h > vh

    def wheelEvent(self, event):  # noqa: N802
        self._mark_user_interacting()
        super().wheelEvent(event)

    def mousePressEvent(self, event):  # noqa: N802
        self._mark_user_interacting()
        if event.button() == Qt.MouseButton.LeftButton:
            return
        super().mousePressEvent(event)

    def contextMenuEvent(self, event):  # noqa: N802
        self._text_selection._show_context_menu(event.globalPos())
        event.accept()

    def keyPressEvent(self, event):  # noqa: N802
        if self._text_selection.handle_key(event):
            return
        if event.key() == Qt.Key.Key_End:
            self._user_interacting_until = 0.0
            self.scrollToBottom()
            return
        self._mark_user_interacting()
        super().keyPressEvent(event)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._relayout_variable_heights()
        self._update_scrollbar_policy()

    def _relayout_variable_heights(self) -> None:
        model = self.model()
        if model is None or model.rowCount() == 0:
            return
        try:
            self.scheduleDelayedItemsLayout()
        except Exception:
            pass

    def _on_rows_changed(self, *args) -> None:
        QTimer.singleShot(0, self._update_scrollbar_policy)

    def _update_scrollbar_policy(self) -> None:
        overflow = self._compute_overflow()
        self._overflow = overflow
        if overflow:
            self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
            try:
                self._vbar.set_container_has_cursor(True)
                self._vbar._show_scrollbar()
            except Exception:
                pass
        else:
            self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            try:
                self._vbar.set_container_has_cursor(False)
            except Exception:
                pass

    def log_index_at_viewport_pos(self, pos) -> Optional[int]:
        idx = self.indexAt(pos)
        if not idx.isValid():
            return None
        return idx.row()

    def closeEvent(self, event):  # noqa: N802
        self.cleanup()
        super().closeEvent(event)

    def cleanup(self) -> None:
        try:
            self.viewport().removeEventFilter(self._vis_filter)
            self.viewport().removeEventFilter(self._text_selection)
        except Exception:
            pass
