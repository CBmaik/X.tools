"""带指向三角的悬停提示（Popup + 智能贴边）。"""

from __future__ import annotations

from enum import Enum

from PyQt6.QtCore import QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer, QEvent
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QTextCharFormat, QTextCursor, QTextDocument, QTextOption
from PyQt6.QtWidgets import QApplication, QWidget

_ARROW = 6
_GAP = 8
_PAD_H = 10
_PAD_V = 6
_PAD_H_MULTILINE = 12
_PAD_V_MULTILINE = 8
_MAX_WIDTH = 440
_MIN_INNER_WIDTH = 40
_MIN_RICH_INNER_WIDTH = 180
_MIN_BODY_HEIGHT = 28
_SCREEN_MARGIN = 8
_FONT_POINT_SIZE = 10

try:
    import shiboken6
except ImportError:  # pragma: no cover
    shiboken6 = None  # type: ignore[assignment]


def _qt_widget_alive(widget: QWidget | None) -> bool:
    if widget is None:
        return False
    if shiboken6 is not None:
        try:
            return bool(shiboken6.isValid(widget))
        except Exception:
            pass
    try:
        widget.isVisible()
        return True
    except RuntimeError:
        return False


def _looks_like_html(text: str) -> bool:
    stripped = str(text or "").strip()
    return stripped.startswith("<") and ("</" in stripped or "/>" in stripped)


def _build_text_document(
    font: QFont,
    content: str,
    *,
    is_html: bool,
    fg: QColor | None = None,
) -> QTextDocument:
    doc = QTextDocument()
    doc.setDefaultFont(font)
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    doc.setDefaultTextOption(option)
    doc.setDocumentMargin(0)
    if is_html:
        doc.setHtml(content)
        return doc

    doc.setPlainText(content)
    if fg is not None:
        cursor = QTextCursor(doc)
        cursor.select(QTextCursor.SelectionType.Document)
        char_fmt = QTextCharFormat()
        char_fmt.setForeground(fg)
        cursor.mergeCharFormat(char_fmt)
    return doc


def _measure_document_body(
    font: QFont,
    content: str,
    *,
    is_html: bool,
    pad_h: int,
    pad_v: int,
    max_width: int,
    min_width: int,
    fg: QColor | None = None,
    max_body_h: int = 360,
) -> tuple[int, int, float]:
    """按 QTextDocument 理想宽度与高度上限自适应气泡尺寸。"""
    doc = _build_text_document(font, content, is_html=is_html, fg=fg)
    max_inner = max(_MIN_INNER_WIDTH, max_width - pad_h * 2)
    min_inner = max(
        _MIN_RICH_INNER_WIDTH if is_html else _MIN_INNER_WIDTH,
        min_width - pad_h * 2,
        _MIN_INNER_WIDTH,
    )

    ideal = max(min_inner, min(max_inner, int(doc.idealWidth()) + 6))
    inner_w = float(ideal)
    doc.setTextWidth(inner_w)
    height = doc.size().height()

    max_body_h = max(_MIN_BODY_HEIGHT, int(max_body_h))
    if height > max_body_h and inner_w < max_inner:
        for try_w in range(int(inner_w) + 48, max_inner + 1, 48):
            doc.setTextWidth(float(try_w))
            new_h = doc.size().height()
            if new_h <= max_body_h or new_h < height * 0.92:
                inner_w = float(try_w)
                height = new_h
            if height <= max_body_h:
                break

    body_w = int(inner_w) + pad_h * 2
    body_h = min(int(height) + pad_v * 2, max_body_h + pad_v * 2)
    return body_w, body_h, inner_w


def _line_pixel_width(metrics: QFontMetrics, line: str) -> int:
    return metrics.horizontalAdvance(line)


def _compute_inner_width(metrics: QFontMetrics, text: str, max_inner: int) -> int:
    """按最长行或最优折行宽度计算内容区，避免多行话术右侧大量留白。"""
    max_inner = max(_MIN_INNER_WIDTH, max_inner)
    lines = text.split("\n")

    if len(lines) > 1:
        longest = max((_line_pixel_width(metrics, line) for line in lines if line), default=0)
        return min(max_inner, max(longest + 2, _MIN_INNER_WIDTH))

    natural = _line_pixel_width(metrics, text)
    if natural <= max_inner:
        return max(_MIN_INNER_WIDTH, natural + 2)

    full_rect = metrics.boundingRect(
        0,
        0,
        max_inner,
        10000,
        int(Qt.TextFlag.TextWordWrap),
        text,
    )
    target_h = full_rect.height()
    best = max_inner
    step = max(8, metrics.averageCharWidth())
    for try_w in range(max_inner, _MIN_INNER_WIDTH - 1, -step):
        rect = metrics.boundingRect(
            0,
            0,
            try_w,
            10000,
            int(Qt.TextFlag.TextWordWrap),
            text,
        )
        if rect.height() > target_h + metrics.height() // 2:
            continue
        best = try_w
        break
    return best


def _measure_body(
    metrics: QFontMetrics,
    text: str,
    *,
    pad_h: int,
    pad_v: int,
    max_width: int,
    compact: bool,
) -> tuple[int, int]:
    max_inner = max(_MIN_INNER_WIDTH, max_width - pad_h * 2)
    inner_w = _compute_inner_width(metrics, text, max_inner)
    wrapped = metrics.boundingRect(
        0,
        0,
        inner_w,
        10000,
        int(Qt.TextFlag.TextWordWrap),
        text,
    )
    body_w = inner_w + pad_h * 2
    body_h = max(metrics.height(), wrapped.height()) + pad_v * 2
    if compact:
        body_h = max(body_h, _MIN_BODY_HEIGHT)
        min_w = metrics.horizontalAdvance(text) + pad_h * 2
        body_w = max(body_w, min_w)
    return body_w, body_h


class _ArrowEdge(str, Enum):
    TOP = "top"
    BOTTOM = "bottom"
    LEFT = "left"
    RIGHT = "right"


def _anchor_target_for_edge(edge: _ArrowEdge, anchor_global_rect: QRect) -> QPoint:
    """箭头落点：对齐锚点对应边的中点，避免随鼠标偏移。"""
    if edge == _ArrowEdge.BOTTOM:
        return QPoint(anchor_global_rect.center().x(), anchor_global_rect.top())
    if edge == _ArrowEdge.TOP:
        return QPoint(anchor_global_rect.center().x(), anchor_global_rect.bottom())
    if edge == _ArrowEdge.LEFT:
        return QPoint(anchor_global_rect.right(), anchor_global_rect.center().y())
    return QPoint(anchor_global_rect.left(), anchor_global_rect.center().y())


def _available_body_height_for_edge(
    edge: _ArrowEdge,
    target: QPoint,
    screen_rect: QRect,
) -> int:
    """估算当前朝向在屏幕内可容纳的正文区高度（不含箭头）。"""
    if edge == _ArrowEdge.BOTTOM:
        return max(0, target.y() - screen_rect.top() - _GAP - _ARROW)
    if edge == _ArrowEdge.TOP:
        return max(0, screen_rect.bottom() - target.y() - _GAP - _ARROW)
    above = max(0, target.y() - screen_rect.top())
    below = max(0, screen_rect.bottom() - target.y())
    return max(0, min(above + below, screen_rect.height()) - _ARROW)


def _clamp_popup_rect(popup_rect: QRect, screen_rect: QRect) -> QRect:
    """将气泡整体限制在可用屏幕区域内。"""
    x = popup_rect.x()
    y = popup_rect.y()
    w = popup_rect.width()
    h = popup_rect.height()
    if w > screen_rect.width():
        x = screen_rect.left()
    elif x < screen_rect.left():
        x = screen_rect.left()
    elif x + w > screen_rect.right():
        x = max(screen_rect.left(), screen_rect.right() - w + 1)

    if h > screen_rect.height():
        y = screen_rect.top()
    elif y < screen_rect.top():
        y = screen_rect.top()
    elif y + h > screen_rect.bottom():
        y = max(screen_rect.top(), screen_rect.bottom() - h + 1)
    return QRect(x, y, w, h)


def _resolve_arrow_offset(
    edge: _ArrowEdge,
    popup_rect: QRect,
    body_rect: QRect,
    *,
    anchor_global_rect: QRect | None,
    target_global: QPoint,
    pad_h: int,
    pad_v: int,
) -> int:
    if anchor_global_rect is not None and anchor_global_rect.isValid():
        target = _anchor_target_for_edge(edge, anchor_global_rect)
    else:
        target = target_global
    if edge in (_ArrowEdge.BOTTOM, _ArrowEdge.TOP):
        offset = target.x() - popup_rect.x()
        limit = body_rect.width()
        margin = pad_h
    else:
        offset = target.y() - popup_rect.y()
        limit = body_rect.height()
        margin = pad_v
    return max(margin, min(int(offset), limit - margin))


class _PointedTooltipPopup(QWidget):
    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._text = ""
        self._arrow_edge = _ArrowEdge.BOTTOM
        self._arrow_offset = 0
        self._body_rect = QRect()
        self._bg = QColor("#24272c")
        self._fg = QColor("#f2f4f7")
        self._border = QColor("#3a3f47")
        self._font = QFont()
        self._font.setPointSize(_FONT_POINT_SIZE)
        self._font.setWeight(QFont.Weight.Medium)
        self._pad_h = _PAD_H
        self._pad_v = _PAD_V
        self._compact = True
        self._force_multiline = False
        self._rich_text = False
        self._min_width = 120
        self._inner_text_width = 0.0
        self._is_html = False
        self._paint_pad_h = _PAD_H
        self._paint_pad_v = _PAD_V
        self._max_width = _MAX_WIDTH
        self._text_scroll_y = 0
        self._text_content_height = 0.0
        self._apply_theme_colors()

    def _apply_theme_colors(self) -> None:
        from utils.xiaotai.support.theme import global_theme_manager

        t = global_theme_manager.tokens
        self._bg = QColor(t.tooltip_bg)
        self._fg = QColor(t.tooltip_text)
        self._border = QColor(t.tooltip_border)

    def apply_layout_options(
        self,
        *,
        max_width: int | None = None,
        pad_h: int | None = None,
        pad_v: int | None = None,
        font_point_size: int | None = None,
        font_weight: QFont.Weight | None = None,
        force_multiline: bool | None = None,
        rich_text: bool | None = None,
        min_width: int | None = None,
    ) -> None:
        if max_width is not None:
            self._max_width = max(120, int(max_width))
        if pad_h is not None:
            self._pad_h = max(6, int(pad_h))
        if pad_v is not None:
            self._pad_v = max(4, int(pad_v))
        if font_point_size is not None and font_point_size > 0:
            self._font.setPointSize(font_point_size)
        if font_weight is not None:
            self._font.setWeight(font_weight)
        if force_multiline is not None:
            self._force_multiline = bool(force_multiline)
        if rich_text is not None:
            self._rich_text = bool(rich_text)
        if min_width is not None:
            self._min_width = max(80, int(min_width))

    def configure(
        self,
        text: str,
        target_global: QPoint,
        screen_rect: QRect,
        *,
        anchor_global_rect: QRect | None = None,
    ) -> QRect:
        self._text = str(text or "").strip()
        self._is_html = self._rich_text or _looks_like_html(self._text)
        self._compact = (
            not self._force_multiline
            and not self._is_html
            and "\n" not in self._text
        )
        pad_h = self._pad_h if not self._compact else _PAD_H
        pad_v = self._pad_v if not self._compact else _PAD_V
        if not self._compact:
            pad_h = max(pad_h, _PAD_H_MULTILINE)
            pad_v = max(pad_v, _PAD_V_MULTILINE)

        def _target_for(edge: _ArrowEdge) -> QPoint:
            if anchor_global_rect is not None and anchor_global_rect.isValid():
                return _anchor_target_for_edge(edge, anchor_global_rect)
            return target_global

        def _measure_for_edge(edge: _ArrowEdge) -> tuple[int, int, float]:
            if self._compact:
                metrics = QFontMetrics(self._font)
                body_w, body_h = _measure_body(
                    metrics,
                    self._text,
                    pad_h=pad_h,
                    pad_v=pad_v,
                    max_width=self._max_width,
                    compact=self._compact,
                )
                return body_w, body_h, 0.0
            target = _target_for(edge)
            available_h = _available_body_height_for_edge(edge, target, screen_rect)
            max_body_h = min(360, max(_MIN_BODY_HEIGHT, available_h - pad_v * 2))
            return _measure_document_body(
                self._font,
                self._text,
                is_html=self._is_html,
                pad_h=pad_h,
                pad_v=pad_v,
                max_width=self._max_width,
                min_width=self._min_width,
                fg=None if self._is_html else self._fg,
                max_body_h=max_body_h,
            )

        candidates: list[tuple[int, _ArrowEdge, QRect, QRect, int]] = []

        # 气泡在目标上方，三角朝下指向单元格
        body_w, body_h, inner_w = _measure_for_edge(_ArrowEdge.BOTTOM)
        target = _target_for(_ArrowEdge.BOTTOM)
        w, h = body_w, body_h + _ARROW
        x = target.x() - w // 2
        y = target.y() - _GAP - h
        candidates.append(
            (
                0,
                _ArrowEdge.BOTTOM,
                QRect(x, y, w, h),
                QRect(0, 0, w, body_h),
                target.x() - x,
            )
        )
        # 气泡在目标下方，三角朝上
        body_w, body_h, inner_w = _measure_for_edge(_ArrowEdge.TOP)
        target = _target_for(_ArrowEdge.TOP)
        w, h = body_w, body_h + _ARROW
        x = target.x() - w // 2
        y = target.y() + _GAP
        candidates.append(
            (
                1,
                _ArrowEdge.TOP,
                QRect(x, y, w, h),
                QRect(0, _ARROW, w, body_h),
                target.x() - x,
            )
        )
        # 气泡在目标右侧，三角在气泡左侧朝左指向按钮
        body_w, body_h, inner_w = _measure_for_edge(_ArrowEdge.LEFT)
        target = _target_for(_ArrowEdge.LEFT)
        w, h = body_w + _ARROW, body_h
        x = target.x() + _GAP
        y = target.y() - h // 2
        candidates.append(
            (
                2,
                _ArrowEdge.LEFT,
                QRect(x, y, w, h),
                QRect(_ARROW, 0, body_w, body_h),
                target.y() - y,
            )
        )
        # 气泡在目标左侧，三角在气泡右侧朝右指向按钮
        body_w, body_h, inner_w = _measure_for_edge(_ArrowEdge.RIGHT)
        target = _target_for(_ArrowEdge.RIGHT)
        w, h = body_w + _ARROW, body_h
        x = target.x() - _GAP - w
        y = target.y() - h // 2
        candidates.append(
            (
                3,
                _ArrowEdge.RIGHT,
                QRect(x, y, w, h),
                QRect(0, 0, body_w, body_h),
                target.y() - y,
            )
        )
        self._inner_text_width = inner_w if not self._compact else 0.0

        def _placement_bias(edge: _ArrowEdge) -> int:
            if anchor_global_rect is None or not anchor_global_rect.isValid():
                return 0
            bias = 0
            span = max(1, screen_rect.width())
            rel_x = (anchor_global_rect.center().x() - screen_rect.left()) / span
            if rel_x < 0.28 and edge == _ArrowEdge.LEFT:
                bias -= 48
            if rel_x > 0.72 and edge == _ArrowEdge.RIGHT:
                bias -= 48

            above = max(0, anchor_global_rect.top() - screen_rect.top())
            below = max(0, screen_rect.bottom() - anchor_global_rect.bottom())
            if not self._compact:
                if edge == _ArrowEdge.TOP and below > above + 64:
                    bias -= 36
                if edge == _ArrowEdge.BOTTOM and above < below - 64:
                    bias += 36
                if edge == _ArrowEdge.LEFT and below > above and below > 220:
                    bias -= 24
            return bias

        def _penalty(rect: QRect) -> int:
            overflow = 0
            if rect.left() < screen_rect.left():
                overflow += screen_rect.left() - rect.left()
            if rect.top() < screen_rect.top():
                overflow += screen_rect.top() - rect.top()
            if rect.right() > screen_rect.right():
                overflow += rect.right() - screen_rect.right()
            if rect.bottom() > screen_rect.bottom():
                overflow += rect.bottom() - screen_rect.bottom()
            return overflow

        ranked = sorted(
            [
                (_penalty(pop) + _placement_bias(edge), prio, edge, pop, body, off)
                for prio, edge, pop, body, off in candidates
            ],
            key=lambda item: (item[0], item[1]),
        )
        _, _, edge, popup_rect, body_rect, _arrow_offset = ranked[0]
        popup_rect = _clamp_popup_rect(popup_rect, screen_rect)
        self._arrow_edge = edge
        self._body_rect = body_rect
        self._arrow_offset = _resolve_arrow_offset(
            edge,
            popup_rect,
            body_rect,
            anchor_global_rect=anchor_global_rect,
            target_global=target_global,
            pad_h=pad_h,
            pad_v=pad_v,
        )
        self._paint_pad_h = pad_h
        self._paint_pad_v = pad_v
        if not self._compact:
            doc = _build_text_document(
                self._font,
                self._text,
                is_html=self._is_html,
                fg=None if self._is_html else self._fg,
            )
            inner_w = self._inner_text_width or float(max(40, body_rect.width() - pad_h * 2))
            doc.setTextWidth(inner_w)
            self._text_content_height = float(doc.size().height())
            text_area_h = max(0.0, float(body_rect.height() - pad_v * 2))
            max_scroll = max(0.0, self._text_content_height - text_area_h)
            self._text_scroll_y = max(0, min(self._text_scroll_y, int(max_scroll)))
        else:
            self._text_content_height = 0.0
            self._text_scroll_y = 0
        self.setFixedSize(popup_rect.size())
        return popup_rect

    def wheelEvent(self, event) -> None:  # noqa: N802
        if self._compact or self._text_content_height <= 0:
            super().wheelEvent(event)
            return
        pad_v = getattr(self, "_paint_pad_v", self._pad_v)
        text_area_h = max(0.0, float(self._body_rect.height() - pad_v * 2))
        max_scroll = max(0.0, self._text_content_height - text_area_h)
        if max_scroll <= 0:
            super().wheelEvent(event)
            return
        delta = event.angleDelta().y()
        if delta == 0:
            super().wheelEvent(event)
            return
        self._text_scroll_y = max(0, min(int(max_scroll), self._text_scroll_y - delta // 8))
        self.update()
        event.accept()

    def paintEvent(self, event) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = self._outline_path()
        painter.setPen(QPen(self._border, 1))
        painter.setBrush(self._bg)
        painter.drawPath(path)

        painter.setPen(self._fg)
        painter.setFont(self._font)
        pad_h = getattr(self, "_paint_pad_h", self._pad_h)
        pad_v = getattr(self, "_paint_pad_v", self._pad_v)
        text_rect = self._body_rect.adjusted(pad_h, pad_v, -pad_h, -pad_v)
        if self._compact:
            alignment = int(Qt.AlignmentFlag.AlignCenter)
            flags = int(Qt.TextFlag.TextSingleLine | alignment)
            painter.drawText(text_rect, flags, self._text)
            return

        doc = _build_text_document(
            self._font,
            self._text,
            is_html=self._is_html,
            fg=None if self._is_html else self._fg,
        )
        inner_w = self._inner_text_width or float(max(40, text_rect.width()))
        doc.setTextWidth(inner_w)
        painter.save()
        painter.setClipRect(text_rect)
        painter.translate(text_rect.topLeft())
        if self._text_scroll_y > 0:
            painter.translate(0, -self._text_scroll_y)
        doc.drawContents(painter)
        painter.restore()

    def _outline_path(self) -> QPainterPath:
        r = 8
        body = self._body_rect
        path = QPainterPath()
        path.addRoundedRect(QRectF(body), r, r)
        tip = self._arrow_tip_point()
        base_a, base_b = self._arrow_base_points()
        tri = QPainterPath()
        tri.moveTo(QPointF(tip))
        tri.lineTo(QPointF(base_a))
        tri.lineTo(QPointF(base_b))
        tri.closeSubpath()
        return path.united(tri)

    def _arrow_tip_point(self) -> QPoint:
        if self._arrow_edge == _ArrowEdge.BOTTOM:
            return QPoint(self._arrow_offset, self.height())
        if self._arrow_edge == _ArrowEdge.TOP:
            return QPoint(self._arrow_offset, 0)
        if self._arrow_edge == _ArrowEdge.LEFT:
            return QPoint(0, self._arrow_offset)
        return QPoint(self.width(), self._arrow_offset)

    def _arrow_base_points(self) -> tuple[QPoint, QPoint]:
        half = max(5, _ARROW)
        if self._arrow_edge == _ArrowEdge.BOTTOM:
            y = self._body_rect.bottom()
            x = self._arrow_offset
            return QPoint(x - half, y), QPoint(x + half, y)
        if self._arrow_edge == _ArrowEdge.TOP:
            y = self._body_rect.top()
            x = self._arrow_offset
            return QPoint(x - half, y), QPoint(x + half, y)
        if self._arrow_edge == _ArrowEdge.LEFT:
            x = self._body_rect.left()
            y = self._arrow_offset
            return QPoint(x, y - half), QPoint(x, y + half)
        x = self._body_rect.right()
        y = self._arrow_offset
        return QPoint(x, y - half), QPoint(x, y + half)


class PointedTooltipController:
    _FOLLOW_MOVE_THRESHOLD_PX = 3

    def __init__(self) -> None:
        self._popup: _PointedTooltipPopup | None = None
        self._anchor: QWidget | None = None
        self._anchor_key: tuple[int, str] | tuple[int, str, int, int] | None = None
        self._follow_cursor = False
        self._follow_last_target: QPoint | None = None
        self._hide_timer = QTimer()
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)

    def hide(self) -> None:
        self._hide_timer.stop()
        self._follow_cursor = False
        self._follow_last_target = None
        if self._popup is not None:
            popup = self._popup
            self._popup = None
            self._anchor = None
            self._anchor_key = None
            popup.hide()
            popup.deleteLater()

    def _content_key(self) -> tuple[int, str] | None:
        if self._anchor_key is None or len(self._anchor_key) < 2:
            return None
        return (self._anchor_key[0], self._anchor_key[1])

    def _reposition_popup(self, msg: str, target: QPoint) -> bool:
        popup = self._popup
        if popup is None or not popup.isVisible():
            return False
        screen = self._screen_rect(target)
        popup_rect = popup.configure(msg, target, screen)
        popup.move(popup_rect.topLeft())
        return True

    def _screen_rect(self, at: QPoint) -> QRect:
        screen = QApplication.screenAt(at)
        if screen is None:
            screen = QApplication.primaryScreen()
        if screen is None:
            return QRect(0, 0, 1920, 1080)
        geo = screen.availableGeometry()
        return geo.adjusted(
            _SCREEN_MARGIN,
            _SCREEN_MARGIN,
            -_SCREEN_MARGIN,
            -_SCREEN_MARGIN,
        )

    def show(
        self,
        text: str,
        *,
        anchor_widget: QWidget | None = None,
        anchor_global_rect: QRect | None = None,
        target_global: QPoint | None = None,
        duration_ms: int = 0,
        max_width: int | None = None,
        pad_h: int | None = None,
        pad_v: int | None = None,
        font_point_size: int | None = None,
        font_weight: QFont.Weight | None = None,
        force_multiline: bool = False,
        follow_cursor: bool = False,
        rich_text: bool = False,
        min_width: int | None = None,
    ) -> bool:
        msg = str(text or "").strip()
        if not msg:
            self.hide()
            return False

        if follow_cursor and target_global is not None:
            target = target_global
            content_key = (id(anchor_widget), msg)
            if (
                self._popup is not None
                and self._popup.isVisible()
                and self._content_key() == content_key
            ):
                last_target = self._follow_last_target
                if (
                    last_target is not None
                    and (last_target - target).manhattanLength()
                    < self._FOLLOW_MOVE_THRESHOLD_PX
                ):
                    return True
                if self._reposition_popup(msg, target):
                    self._follow_last_target = target
                    self._anchor_key = content_key
                    self._follow_cursor = True
                    return True
            self._follow_cursor = True
            self._follow_last_target = target
            key: tuple[int, str] | tuple[int, str, int, int] = content_key
        elif anchor_global_rect is not None and anchor_global_rect.isValid():
            self._follow_cursor = False
            self._follow_last_target = None
            target = anchor_global_rect.center()
            key = (id(anchor_widget), msg, anchor_global_rect.x(), anchor_global_rect.y())
        elif target_global is not None:
            self._follow_cursor = False
            self._follow_last_target = None
            target = target_global
            key = (id(anchor_widget), msg, target.x(), target.y())
        else:
            self._follow_cursor = False
            self._follow_last_target = None
            from PyQt6.QtGui import QCursor

            target = QCursor.pos()
            key = (id(anchor_widget), msg, target.x(), target.y())

        if (
            not follow_cursor
            and self._popup is not None
            and self._popup.isVisible()
            and self._anchor_key == key
        ):
            return True

        self.hide()
        if follow_cursor:
            self._follow_cursor = True
            self._follow_last_target = target
        popup = _PointedTooltipPopup()
        popup.apply_layout_options(
            max_width=max_width,
            pad_h=pad_h,
            pad_v=pad_v,
            font_point_size=font_point_size,
            font_weight=font_weight,
            force_multiline=force_multiline,
            rich_text=rich_text,
            min_width=min_width,
        )
        screen = self._screen_rect(target)
        popup_rect = popup.configure(
            msg,
            target,
            screen,
            anchor_global_rect=anchor_global_rect
            if anchor_global_rect is not None and anchor_global_rect.isValid()
            else None,
        )
        popup.move(popup_rect.topLeft())
        popup.show()
        self._popup = popup
        self._anchor = anchor_widget
        self._anchor_key = key

        if duration_ms > 0:
            self._hide_timer.start(duration_ms)
        else:
            self._hide_timer.stop()
        return True

    def refresh_theme(self) -> None:
        if self._popup is not None and self._popup.isVisible():
            self._popup._apply_theme_colors()
            self._popup.update()

    def visible(self) -> bool:
        return self._popup is not None and self._popup.isVisible()

    def anchor_contains_global(self, global_pos: QPoint) -> bool:
        anchor = self._anchor
        if not _qt_widget_alive(anchor):
            if self._popup is not None and self._popup.isVisible():
                self.hide()
            return False
        local = anchor.mapFromGlobal(global_pos)
        return anchor.rect().contains(local)

    def pointer_on_tooltip_surface(self, global_pos: QPoint) -> bool:
        if self.popup_contains_global(global_pos):
            return True
        return self.anchor_contains_global(global_pos)

    def popup_contains_global(self, global_pos: QPoint) -> bool:
        popup = self._popup
        if popup is not None and popup.isVisible():
            return popup.frameGeometry().contains(global_pos)
        return False


_controller = PointedTooltipController()


def hide_pointed_tooltip() -> None:
    from PyQt6.QtWidgets import QToolTip

    QToolTip.hideText()
    _controller.hide()


def hide_pointed_tooltip_if_away() -> None:
    """内容刷新时若指针已不在锚点/气泡上，则收起悬停提示。"""
    if not pointed_tooltip_visible():
        return
    from PyQt6.QtGui import QCursor

    if not _controller.pointer_on_tooltip_surface(QCursor.pos()):
        _controller.hide()


def show_pointed_tooltip(
    text: str,
    *,
    anchor_widget: QWidget | None = None,
    anchor_global_rect: QRect | None = None,
    target_global: QPoint | None = None,
    duration_ms: int = 0,
    max_width: int | None = None,
    pad_h: int | None = None,
    pad_v: int | None = None,
    font_point_size: int | None = None,
    font_weight: QFont.Weight | None = None,
    force_multiline: bool = False,
    follow_cursor: bool = False,
    rich_text: bool = False,
    min_width: int | None = None,
) -> bool:
    return _controller.show(
        text,
        anchor_widget=anchor_widget,
        anchor_global_rect=anchor_global_rect,
        target_global=target_global,
        duration_ms=duration_ms,
        max_width=max_width,
        pad_h=pad_h,
        pad_v=pad_v,
        font_point_size=font_point_size,
        font_weight=font_weight,
        force_multiline=force_multiline,
        follow_cursor=follow_cursor,
        rich_text=rich_text,
        min_width=min_width,
    )


def show_pointed_tooltip_follow(
    text: str,
    *,
    anchor_widget: QWidget | None = None,
    target_global: QPoint,
    duration_ms: int = 0,
) -> bool:
    """跟随鼠标移动的气泡提示：同文案仅平移，避免反复销毁重建导致闪烁。"""
    return show_pointed_tooltip(
        text,
        anchor_widget=anchor_widget,
        target_global=target_global,
        duration_ms=duration_ms,
        follow_cursor=True,
    )


def refresh_pointed_tooltip_theme() -> None:
    _controller.refresh_theme()


def pointed_tooltip_visible() -> bool:
    return _controller.visible()


def install_pointed_tooltip_filter(app) -> None:
    """对带 setToolTip 的控件统一走三角指向提示（表格等自行处理的事件除外）。"""
    if getattr(app, "_pointed_tooltip_filter_installed", False):
        return
    app.installEventFilter(_PointedTooltipAppFilter(app))
    app._pointed_tooltip_filter_installed = True


class _PointedTooltipAppFilter(QObject):
    def __init__(self, app) -> None:
        super().__init__(app)
        self._app = app

    def _hide_if_pointer_away(self) -> None:
        if not pointed_tooltip_visible():
            return
        from PyQt6.QtGui import QCursor

        if not _controller.pointer_on_tooltip_surface(QCursor.pos()):
            hide_pointed_tooltip()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        et = event.type()

        if et in {
            QEvent.Type.Leave,
            QEvent.Type.Hide,
            QEvent.Type.WindowDeactivate,
            QEvent.Type.ApplicationDeactivate,
        }:
            self._hide_if_pointer_away()
            return False

        if et == QEvent.Type.MouseMove:
            if not getattr(_controller, "_follow_cursor", False):
                self._hide_if_pointer_away()
            return False

        if et != QEvent.Type.ToolTip:
            return False
        if getattr(watched, "_skip_pointed_tooltip", False):
            return False
        from PyQt6.QtGui import QHelpEvent

        if not isinstance(event, QHelpEvent):
            return False
        widget = watched if isinstance(watched, QWidget) else None
        if widget is None:
            return False
        if getattr(widget, "_skip_pointed_tooltip", False):
            return False
        text, anchor = _resolve_tooltip_target(widget)
        if not text or anchor is None:
            hide_pointed_tooltip()
            return True
        global_rect = QRect(anchor.mapToGlobal(QPoint(0, 0)), anchor.size())
        from PyQt6.QtWidgets import QToolTip

        QToolTip.hideText()
        show_pointed_tooltip(
            text,
            anchor_widget=anchor,
            anchor_global_rect=global_rect,
        )
        return True


def _widget_parent_chain(widget: QWidget | None) -> QWidget | None:
    if widget is None:
        return None
    return widget.parentWidget()


def _resolve_tooltip_target(widget: QWidget) -> tuple[str, QWidget | None]:
    current: QWidget | None = widget
    while current is not None:
        if hasattr(current, "toolTip"):
            text = str(current.toolTip() or "").strip()
            if text:
                return text, current
        current = _widget_parent_chain(current)
    return "", None
