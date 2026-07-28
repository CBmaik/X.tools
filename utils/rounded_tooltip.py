"""
应用级圆角悬停提示：替代原生 QToolTip，在 Windows 上保证 border-radius 生效。

配色全局唯一来源：``utils.hover_tooltip_palette.hover_tooltip_palette``

开发者 API：
  - widget.setToolTip(text) — 悬停提示（由 QApplication 级 filter 拦截）
  - objectName 含 HintIcon 的 ? 图标 — 点击同样展示 toolTip
  - install_app_hover_tooltips(app) — 应用级悬停提示
  - show_hover_hint_at(pos, text, duration_ms) — 校验/短时定位提示
  - show_pointed_tooltip / HoverTooltipController — ALM/BI/小泰显式气泡（同款样式）
"""

from __future__ import annotations

from enum import Enum

from PyQt6.QtCore import QObject, QEvent, QTimer, Qt, QPoint, QRect, QRectF, QSize
from PyQt6.QtGui import QColor, QCursor, QMouseEvent, QPainter, QPen, QPainterPath
from PyQt6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QApplication,
    QSizePolicy,
)

from utils.hover_tooltip_palette import hover_tooltip_palette
from utils.tooltip_geometry import clamp_point_to_rect

_HOVER_HIDE_DEBOUNCE_MS = 120
_HOVER_HIDE_MAX_RETRIES = 5

HOVER_TOOLTIP_RADIUS_PX = 8
HOVER_TOOLTIP_FONT_PX = 12
HOVER_TOOLTIP_PAD_H = 12
HOVER_TOOLTIP_PAD_V = 8
HOVER_TOOLTIP_GAP = 6
HOVER_TOOLTIP_MAX_WIDTH = 320
# 需自动换行时，内容宽度下限（避免过窄竖条）
HOVER_TOOLTIP_WRAP_MIN_WIDTH = 200
HOVER_TOOLTIP_ARROW_WIDTH = 10
HOVER_TOOLTIP_ARROW_HEIGHT = 6
HOVER_TOOLTIP_MIN_WIDTH = 60
HOVER_TOOLTIP_MIN_HEIGHT = 28
# 箭头与主体重叠像素，避免 union 描边出现接缝
_ARROW_BODY_OVERLAP = 1.0


def _tooltip_palette() -> tuple[QColor, QColor, str]:
    """内部别名，统一走 ``hover_tooltip_palette``。"""
    return hover_tooltip_palette()


def table_cell_tooltip_palette() -> tuple[QColor, QColor, str]:
    """向后兼容别名，与 ``hover_tooltip_palette`` 相同。"""
    return hover_tooltip_palette()


def _label_style_sheet_for_text(text_color: str) -> str:
    font_pt = max(1, int(round(HOVER_TOOLTIP_FONT_PX * 72.0 / 96.0)))
    return f"""
    QLabel {{
        color: {text_color};
        font-size: {font_pt}pt;
        background: transparent;
        border: none;
    }}
"""


def _label_style_sheet() -> str:
    _, _, text = _tooltip_palette()
    return _label_style_sheet_for_text(text)


class _Placement(str, Enum):
    BOTTOM = "bottom"
    TOP = "top"
    RIGHT = "right"
    LEFT = "left"


# 候选顺序：下方优先（与常见 ToolTip 一致），空间不足时依次尝试
_PLACEMENT_ORDER = (
    _Placement.BOTTOM,
    _Placement.TOP,
    _Placement.RIGHT,
    _Placement.LEFT,
)

# 气泡箭头所在边（与 _Placement 相对）
_ARROW_EDGE = {
    _Placement.BOTTOM: "top",
    _Placement.TOP: "bottom",
    _Placement.RIGHT: "left",
    _Placement.LEFT: "right",
}


def _rounded_body_rect(body: QRect, arrow_edge: str) -> QRectF:
    """主体区域向箭头方向延伸 overlap，便于合并为无缝路径。"""
    o = _ARROW_BODY_OVERLAP
    bf = QRectF(body)
    if arrow_edge == "top":
        bf.setTop(bf.top() - o)
    elif arrow_edge == "bottom":
        bf.setHeight(bf.height() + o)
    elif arrow_edge == "left":
        bf.setLeft(bf.left() - o)
    else:
        bf.setWidth(bf.width() + o)
    return bf


def _arrow_triangle(arrow_edge: str, body: QRect, tip: float) -> QPainterPath:
    aw = HOVER_TOOLTIP_ARROW_WIDTH
    ah = HOVER_TOOLTIP_ARROW_HEIGHT
    tri = QPainterPath()
    if arrow_edge == "top":
        join = float(body.top())
        tri.moveTo(tip - aw / 2, join)
        tri.lineTo(tip, 0)
        tri.lineTo(tip + aw / 2, join)
    elif arrow_edge == "bottom":
        join = float(body.bottom() + 1)
        tri.moveTo(tip - aw / 2, join)
        tri.lineTo(tip, join + ah)
        tri.lineTo(tip + aw / 2, join)
    elif arrow_edge == "left":
        join = float(body.left())
        tri.moveTo(join, tip - aw / 2)
        tri.lineTo(0, tip)
        tri.lineTo(join, tip + aw / 2)
    else:
        join = float(body.right() + 1)
        tri.moveTo(join, tip - aw / 2)
        tri.lineTo(join + ah, tip)
        tri.lineTo(join, tip + aw / 2)
    tri.closeSubpath()
    return tri


def _bubble_path(body: QRect, arrow_edge: str | None, tip: float) -> QPainterPath:
    """圆角矩形与箭头合并为单一路径（simplified 去除内部描边边）。"""
    r = HOVER_TOOLTIP_RADIUS_PX
    inset = 0.5
    rect = QRectF(body).adjusted(inset, inset, -inset, -inset)

    if not arrow_edge:
        path = QPainterPath()
        path.addRoundedRect(rect, r, r)
        return path

    body_path = QPainterPath()
    body_path.addRoundedRect(_rounded_body_rect(body, arrow_edge), r, r)
    combined = body_path.united(_arrow_triangle(arrow_edge, body, tip))
    simplified = combined.simplified()
    return simplified if not simplified.isEmpty() else combined


def _paint_bubble(painter: QPainter, path: QPainterPath, palette_fn=None) -> None:
    """填充与描边一次完成，圆角连接避免三角与主体之间出现双线。"""
    fn = palette_fn or _tooltip_palette
    bg, border, _ = fn()
    pen = QPen(border, 1.0)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    pen.setCapStyle(Qt.PenCapStyle.FlatCap)
    painter.setPen(pen)
    painter.setBrush(bg)
    painter.drawPath(path)


def _overflow_pixels(avail: QRect, x: int, y: int, w: int, h: int) -> int:
    left = max(0, avail.left() - x)
    top = max(0, avail.top() - y)
    right = max(0, x + w - avail.right())
    bottom = max(0, y + h - avail.bottom())
    return left + top + right + bottom


def _clamp_pos(avail: QRect, x: int, y: int, w: int, h: int) -> QPoint:
    return clamp_point_to_rect(avail, x, y, w, h)


def _place_for_side(
    placement: _Placement,
    anchor: QRect,
    popup_w: int,
    popup_h: int,
) -> QPoint:
    """未夹紧前的全局左上角坐标。"""
    gap = HOVER_TOOLTIP_GAP
    cx = anchor.center().x()
    cy = anchor.center().y()

    if placement == _Placement.BOTTOM:
        return QPoint(cx - popup_w // 2, anchor.bottom() + gap)
    if placement == _Placement.TOP:
        return QPoint(cx - popup_w // 2, anchor.top() - gap - popup_h)
    if placement == _Placement.RIGHT:
        return QPoint(anchor.right() + gap, cy - popup_h // 2)
    return QPoint(anchor.left() - gap - popup_w, cy - popup_h // 2)


def _smart_place(
    anchor: QRect,
    popup_w: int,
    popup_h: int,
    avail: QRect,
) -> tuple[QPoint, _Placement, str]:
    """选择溢出最少的位置；并列时按 _PLACEMENT_ORDER 优先级。"""
    best: tuple[int, int, QPoint, _Placement, str] | None = None

    for rank, placement in enumerate(_PLACEMENT_ORDER):
        pos = _place_for_side(placement, anchor, popup_w, popup_h)
        overflow = _overflow_pixels(avail, pos.x(), pos.y(), popup_w, popup_h)
        clamped = _clamp_pos(avail, pos.x(), pos.y(), popup_w, popup_h)
        arrow_edge = _ARROW_EDGE[placement]
        candidate = (overflow, rank, clamped, placement, arrow_edge)
        if best is None or candidate[:2] < best[:2]:
            best = candidate

    assert best is not None
    _, _, place, placement, arrow_edge = best
    return place, placement, arrow_edge


def _looks_like_html(text: str) -> bool:
    stripped = str(text or "").strip()
    return stripped.startswith("<") and ("</" in stripped or "/>" in stripped)


class _RoundedTooltipPopup(QWidget):
    """单例式圆角提示浮层（智能四向定位 + 箭头）。"""

    def __init__(self) -> None:
        super().__init__(None)
        self.setObjectName("_RoundedTooltipPopup")
        self.setWindowFlags(
            Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

        self._arrow_global_target: QPoint | None = None
        self._arrow_edge: str | None = None
        self._arrow_tip: float = 0.0
        self._max_content_width_override: int | None = None
        self._owned_by_controller = False

        self._layout = QVBoxLayout(self)
        self._label = QLabel(self)
        self._label.setWordWrap(True)
        self._label.setTextFormat(Qt.TextFormat.PlainText)
        self._label.setMaximumWidth(HOVER_TOOLTIP_MAX_WIDTH)
        self._layout.addWidget(self._label)
        self._set_content_margins(None)
        self.setStyleSheet(
            "#_RoundedTooltipPopup { background: transparent; border: none; }"
            + _label_style_sheet()
        )

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)
        self._timed_hint = False
        self._palette_fn = hover_tooltip_palette

        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def set_palette_fn(self, palette_fn) -> None:
        self._palette_fn = palette_fn or hover_tooltip_palette
        _, _, text = self._palette_fn()
        self.setStyleSheet(
            "#_RoundedTooltipPopup { background: transparent; border: none; }"
            + _label_style_sheet_for_text(text)
        )

    def _set_content_margins(self, arrow_edge: str | None) -> None:
        ph, pv = HOVER_TOOLTIP_PAD_H, HOVER_TOOLTIP_PAD_V
        ah = HOVER_TOOLTIP_ARROW_HEIGHT
        if arrow_edge == "top":
            self._layout.setContentsMargins(ph, pv + ah, ph, pv)
        elif arrow_edge == "bottom":
            self._layout.setContentsMargins(ph, pv, ph, pv + ah)
        elif arrow_edge == "left":
            self._layout.setContentsMargins(ph + ah, pv, ph, pv)
        elif arrow_edge == "right":
            self._layout.setContentsMargins(ph, pv, ph + ah, pv)
        else:
            self._layout.setContentsMargins(ph, pv, ph, pv)

    def _line_advances(self) -> list[int]:
        text = (self._label.text() or "").replace("\r", "")
        if not text:
            return []
        fm = self._label.fontMetrics()
        return [fm.horizontalAdvance(line) for line in text.split("\n")]

    def _smart_content_width(self, max_content_w: int | None = None) -> int:
        """按各行文本自然宽度取上限；超长时在合理区间内选较优换行宽度。"""
        cap = max_content_w if max_content_w is not None else HOVER_TOOLTIP_MAX_WIDTH
        cap = max(cap, HOVER_TOOLTIP_MIN_WIDTH)

        advances = self._line_advances()
        if not advances:
            return min(cap, HOVER_TOOLTIP_WRAP_MIN_WIDTH)

        pad = 4
        natural = max(advances) + pad
        if natural <= cap:
            return max(natural, 1)

        wrap_floor = min(cap, max(HOVER_TOOLTIP_WRAP_MIN_WIDTH, cap * 2 // 3))
        best_w = cap
        best_h = 1 << 30
        w = cap
        while w >= wrap_floor:
            h = self._label.heightForWidth(w)
            if 0 < h < best_h or (h == best_h and w > best_w):
                best_h = h
                best_w = w
            w -= 8
        return best_w

    def _measure_popup_size(
        self, arrow_edge: str | None, max_content_w: int | None = None
    ) -> QSize:
        """按换行后的标签高度计算浮层尺寸，避免 adjustSize 低估导致 Windows setGeometry 警告。"""
        self._set_content_margins(arrow_edge)
        margins = self._layout.contentsMargins()
        margin_w = int(margins.left() + margins.right())
        margin_h = int(margins.top() + margins.bottom())

        content_w = self._smart_content_width(max_content_w)
        self._label.setFixedWidth(content_w)
        label_h = self._label.heightForWidth(content_w)
        if label_h <= 0:
            label_h = self._label.sizeHint().height()

        w = max(content_w + margin_w, HOVER_TOOLTIP_MIN_WIDTH)
        h = max(label_h + margin_h, HOVER_TOOLTIP_MIN_HEIGHT)
        return QSize(w, h)

    def _apply_popup_size(
        self, arrow_edge: str | None, max_content_w: int | None = None
    ) -> QSize:
        size = self._measure_popup_size(arrow_edge, max_content_w)
        self.setMinimumSize(size)
        self.setMaximumSize(size)
        self.resize(size)
        return size

    def _release_popup_size_constraints(self) -> None:
        self.setMinimumSize(0, 0)
        self.setMaximumSize(16777215, 16777215)

    def _body_rect(self) -> QRect:
        w, h = self.width(), self.height()
        ah = HOVER_TOOLTIP_ARROW_HEIGHT
        edge = self._arrow_edge
        if edge == "top":
            return QRect(0, ah, w, h - ah)
        if edge == "bottom":
            return QRect(0, 0, w, h - ah)
        if edge == "left":
            return QRect(ah, 0, w - ah, h)
        if edge == "right":
            return QRect(0, 0, w - ah, h)
        return QRect(0, 0, w, h)

    def _build_path(self) -> QPainterPath:
        if self._arrow_edge:
            return _bubble_path(self._body_rect(), self._arrow_edge, self._arrow_tip)
        return _bubble_path(self._body_rect(), None, 0)

    def _sync_arrow_tip(self) -> None:
        if self._arrow_global_target is None or not self._arrow_edge:
            return
        aw = HOVER_TOOLTIP_ARROW_WIDTH
        r = HOVER_TOOLTIP_RADIUS_PX
        margin = r + aw / 2 + 2
        t = self._arrow_global_target
        if self._arrow_edge in ("top", "bottom"):
            local = t.x() - self.x()
            self._arrow_tip = max(margin, min(self.width() - margin, local))
        else:
            local = t.y() - self.y()
            self._arrow_tip = max(margin, min(self.height() - margin, local))

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        _paint_bubble(painter, self._build_path(), getattr(self, '_palette_fn', _tooltip_palette))
        super().paintEvent(event)

    def hide(self) -> None:
        self._arrow_global_target = None
        self._arrow_edge = None
        self._timed_hint = False
        self._max_content_width_override = None
        self._release_popup_size_constraints()
        self._label.setMaximumWidth(HOVER_TOOLTIP_MAX_WIDTH)
        self._label.setTextFormat(Qt.TextFormat.PlainText)
        if not self._owned_by_controller:
            filt = _app_filter
            if filt is not None:
                filt._clear_anchor()
        super().hide()

    def apply_content_options(
        self,
        *,
        max_width: int | None = None,
        rich_text: bool = False,
        font_point_size: int | None = None,
    ) -> None:
        if max_width is not None:
            width = max(80, int(max_width))
            self._max_content_width_override = width
            self._label.setMaximumWidth(width)
        else:
            self._max_content_width_override = None
            self._label.setMaximumWidth(HOVER_TOOLTIP_MAX_WIDTH)
        if font_point_size is not None and font_point_size > 0:
            font = self._label.font()
            font.setPointSize(int(font_point_size))
            self._label.setFont(font)
        self._label.setTextFormat(
            Qt.TextFormat.RichText if rich_text else Qt.TextFormat.PlainText
        )

    def _resolve_screen(self, anchor: QWidget | None, pos: QPoint | None):
        if anchor is not None and anchor.isVisible():
            return anchor.screen()
        if pos is not None:
            return QApplication.screenAt(pos)
        return QApplication.primaryScreen()

    @staticmethod
    def _anchor_rect_from_widget(anchor: QWidget) -> QRect:
        tl = anchor.mapToGlobal(anchor.rect().topLeft())
        return QRect(tl, anchor.size())

    @staticmethod
    def _anchor_rect_from_point(pos: QPoint) -> QRect:
        return QRect(pos.x(), pos.y(), 1, 1)

    def _content_width_cap(self, avail: QRect) -> int:
        margin = HOVER_TOOLTIP_PAD_H * 2 + HOVER_TOOLTIP_ARROW_HEIGHT + 16
        screen_cap = max(avail.width() - margin, HOVER_TOOLTIP_WRAP_MIN_WIDTH)
        base = self._max_content_width_override or HOVER_TOOLTIP_MAX_WIDTH
        return min(max(80, int(base)), screen_cap)

    def _finalize_placement(
        self,
        anchor_rect: QRect,
        arrow_target: QPoint,
        screen,
    ) -> None:
        """按箭头边距迭代测量尺寸并智能定位（heightForWidth 避免低估高度）。"""
        avail = screen.availableGeometry() if screen else anchor_rect
        max_content_w = self._content_width_cap(avail)
        arrow_edge: str | None = "top"
        place = QPoint(anchor_rect.center())
        popup_w, popup_h = HOVER_TOOLTIP_MIN_WIDTH, HOVER_TOOLTIP_MIN_HEIGHT

        for _ in range(3):
            sz = self._apply_popup_size(arrow_edge, max_content_w)
            popup_w, popup_h = sz.width(), sz.height()
            place, _, arrow_edge = _smart_place(
                anchor_rect, popup_w, popup_h, avail
            )

        sz = self._apply_popup_size(arrow_edge, max_content_w)
        place, _, arrow_edge = _smart_place(
            anchor_rect, sz.width(), sz.height(), avail
        )
        self._apply_popup_size(arrow_edge, max_content_w)
        self._arrow_edge = arrow_edge
        self._arrow_global_target = arrow_target
        self.move(place)
        self._sync_arrow_tip()

    def _present(
        self,
        text: str,
        duration_ms: int,
        *,
        anchor: QWidget | None = None,
        pos: QPoint | None = None,
        arrow_target: QPoint | None = None,
        anchor_rect: QRect | None = None,
        max_width: int | None = None,
        rich_text: bool = False,
        font_point_size: int | None = None,
    ) -> None:
        if not (text or "").strip():
            self.hide()
            return

        use_rich = bool(rich_text) or _looks_like_html(text)
        self.apply_content_options(
            max_width=max_width,
            rich_text=use_rich,
            font_point_size=None,
        )
        self.setStyleSheet(
            "#_RoundedTooltipPopup { background: transparent; border: none; }"
            + _label_style_sheet_for_text(self._palette_fn()[2])
        )
        if font_point_size is not None and font_point_size > 0:
            font = self._label.font()
            font.setPointSize(int(font_point_size))
            self._label.setFont(font)
        self._label.setText(text)

        screen = self._resolve_screen(anchor, pos)
        if anchor_rect is not None and anchor_rect.isValid():
            target = arrow_target or anchor_rect.center()
            if screen is not None:
                self._finalize_placement(anchor_rect, target, screen)
            else:
                sz = self._apply_popup_size("top")
                self._arrow_edge = "top"
                self._arrow_global_target = target
                self.move(
                    _place_for_side(
                        _Placement.BOTTOM,
                        anchor_rect,
                        sz.width(),
                        sz.height(),
                    )
                )
                self._sync_arrow_tip()
        elif anchor is not None and anchor.isVisible():
            widget_rect = self._anchor_rect_from_widget(anchor)
            target = arrow_target or widget_rect.center()
            if screen is not None:
                self._finalize_placement(widget_rect, target, screen)
            else:
                sz = self._apply_popup_size("top")
                self._arrow_edge = "top"
                self._arrow_global_target = target
                self.move(
                    _place_for_side(
                        _Placement.BOTTOM,
                        widget_rect,
                        sz.width(),
                        sz.height(),
                    )
                )
                self._sync_arrow_tip()
        elif pos is not None and screen is not None:
            anchor_rect = self._anchor_rect_from_point(pos)
            self._finalize_placement(anchor_rect, arrow_target or pos, screen)
        elif pos is not None:
            self._apply_popup_size("top")
            self._arrow_edge = "top"
            self._arrow_global_target = arrow_target or pos
            self.move(pos)
            self._sync_arrow_tip()
        else:
            self._arrow_edge = None
            self._arrow_global_target = None
            self._apply_popup_size(None)
            primary = QApplication.primaryScreen()
            if primary:
                self.move(primary.availableGeometry().center())

        self.show()
        self.raise_()

        self._timed_hint = duration_ms > 0
        self._hide_timer.stop()
        if duration_ms > 0:
            self._hide_timer.start(duration_ms)

    def show_for(self, anchor: QWidget | None, text: str, duration_ms: int = 0) -> None:
        if not (text or "").strip():
            self.hide()
            return
        arrow_target = None
        if anchor is not None and anchor.isVisible():
            arrow_target = anchor.mapToGlobal(anchor.rect().center())
        self._present(text, duration_ms, anchor=anchor, arrow_target=arrow_target)


_popup: _RoundedTooltipPopup | None = None
_app_filter: _AppHoverTooltipFilter | None = None


def _popup_instance() -> _RoundedTooltipPopup:
    global _popup
    if _popup is None:
        _popup = _RoundedTooltipPopup()
    return _popup


def _host_with_tooltip(widget: QWidget) -> QWidget | None:
    """向上查找携带 toolTip 的控件（子控件悬停时命中父按钮）。"""
    w: QWidget | None = widget
    while w is not None:
        if (w.toolTip() or "").strip():
            return w
        w = w.parentWidget()
    return None


def _is_hint_icon(widget: QWidget) -> bool:
    name = widget.objectName()
    return bool(name and "HintIcon" in name)


def _hint_icon_host(widget: QWidget) -> QWidget | None:
    """解析点击/悬停目标对应的 ? 提示图标（自身或祖先）。"""
    w: QWidget | None = widget
    while w is not None:
        if _is_hint_icon(w) and (w.toolTip() or "").strip():
            return w
        w = w.parentWidget()
    return None


def _in_widget_tree(descendant: QWidget | None, ancestor: QWidget | None) -> bool:
    if descendant is None or ancestor is None:
        return False
    w: QWidget | None = descendant
    while w is not None:
        if w is ancestor:
            return True
        w = w.parentWidget()
    return False


class _AppHoverTooltipFilter(QObject):
    """拦截 ToolTip 事件，用圆角浮层替代原生 QToolTip。"""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._anchor_host: QWidget | None = None
        self._hide_retries = 0
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._deferred_hide)

    def _clear_anchor(self) -> None:
        self._anchor_host = None
        self._hide_retries = 0
        self._hide_timer.stop()

    def _cancel_hide(self) -> None:
        self._hide_timer.stop()
        self._hide_retries = 0

    @staticmethod
    def _popup_visible() -> bool:
        popup = _popup_instance()
        try:
            return popup.isVisible()
        except RuntimeError:
            return False

    @staticmethod
    def _timed_hover_blocked() -> bool:
        popup = _popup_instance()
        if popup._timed_hint and popup._hide_timer.isActive():
            return True
        if popup._timed_hint and not popup._hide_timer.isActive():
            popup._timed_hint = False
        return False

    def _force_hide_popup(self) -> None:
        self._clear_anchor()
        _popup_instance().hide()

    @staticmethod
    def _is_cursor_over_anchor(host: QWidget) -> bool:
        try:
            if not host.isVisible():
                return False
            if host.underMouse():
                return True
            under = QApplication.widgetAt(QCursor.pos())
            return _in_widget_tree(under, host)
        except RuntimeError:
            return False

    def _show_for_host(self, host: QWidget) -> None:
        text = (host.toolTip() or "").strip()
        if not text:
            self._force_hide_popup()
            return
        self._cancel_hide()
        self._anchor_host = host
        _popup_instance().show_for(host, text)

    def _schedule_hide(self) -> None:
        if self._timed_hover_blocked():
            return
        self._hide_timer.start(_HOVER_HIDE_DEBOUNCE_MS)

    def _deferred_hide(self) -> None:
        if self._timed_hover_blocked():
            return

        popup = _popup_instance()
        if not popup.isVisible():
            self._clear_anchor()
            return

        host = self._anchor_host
        if host is not None:
            try:
                if not host.isVisible():
                    self._force_hide_popup()
                    return
                if self._is_cursor_over_anchor(host):
                    self._hide_retries += 1
                    if self._hide_retries < _HOVER_HIDE_MAX_RETRIES:
                        self._schedule_hide()
                        return
            except RuntimeError:
                pass

        self._force_hide_popup()

    def _on_escape_hide(self) -> None:
        if self._timed_hover_blocked():
            return
        if self._popup_visible():
            self._force_hide_popup()

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        et = event.type()

        if et == QEvent.Type.ApplicationStateChange:
            if QApplication.applicationState() != Qt.ApplicationState.ApplicationActive:
                self._on_escape_hide()
            return False

        if et == QEvent.Type.WindowDeactivate:
            self._on_escape_hide()
            return False

        if et == QEvent.Type.Wheel and self._popup_visible() and not self._timed_hover_blocked():
            self._schedule_hide()
            return False

        if not isinstance(obj, QWidget):
            return False

        host = _host_with_tooltip(obj)

        if et == QEvent.Type.ToolTip:
            from PyQt6.QtWidgets import QAbstractItemView

            view = obj.parentWidget() if isinstance(obj, QWidget) else None
            is_item_viewport = (
                isinstance(obj, QWidget)
                and isinstance(view, QAbstractItemView)
                and obj is view.viewport()
            )
            if is_item_viewport:
                return False
            anchor = host or obj
            text = (anchor.toolTip() or "").strip()
            if text:
                self._show_for_host(anchor)
            else:
                self._clear_anchor()
                _popup_instance().hide()
            return True

        if et == QEvent.Type.MouseButtonRelease:
            if isinstance(event, QMouseEvent) and event.button() == Qt.MouseButton.LeftButton:
                hint_host = _hint_icon_host(obj)
                if hint_host is not None:
                    self._show_for_host(hint_host)
            return False

        if et == QEvent.Type.Enter:
            if host is not None:
                self._cancel_hide()
                # 禁用按钮无 ToolTip 事件；含 SVG 子控件时悬停子控件也需显示父级提示
                if not host.isEnabled() or host is not obj:
                    self._show_for_host(host)
            return False

        if et in (
            QEvent.Type.Leave,
            QEvent.Type.Hide,
            QEvent.Type.HideToParent,
        ):
            if self._anchor_host is not None and _in_widget_tree(obj, self._anchor_host):
                self._schedule_hide()
            return False

        if et == QEvent.Type.EnabledChange and obj is self._anchor_host:
            if host is not None and (host.toolTip() or "").strip():
                try:
                    under = QApplication.widgetAt(QCursor.pos())
                    if _in_widget_tree(under, host):
                        self._show_for_host(host)
                        return False
                except Exception:
                    pass
            self._schedule_hide()

        return False


def install_app_hover_tooltips(app: QApplication) -> None:
    """在应用级安装圆角悬停提示（仅需调用一次）。"""
    global _app_filter
    if _app_filter is not None:
        return
    _app_filter = _AppHoverTooltipFilter(app)
    app.installEventFilter(_app_filter)


def dismiss_app_hover_tooltip() -> None:
    """关闭当前悬停提示（模态框关闭等场景下避免误展示）。"""
    if _app_filter is not None:
        _app_filter._force_hide_popup()
    else:
        try:
            _popup_instance().hide()
        except RuntimeError:
            pass


def show_hover_hint_at(pos: QPoint, text: str, duration_ms: int) -> None:
    """在全局坐标显示短时提示（如表单校验气泡）。"""
    if _app_filter is not None:
        _app_filter._clear_anchor()
    _popup_instance()._present(text, duration_ms, pos=pos, arrow_target=pos)


# ---------------------------------------------------------------------------
# 大文本可滚动悬停（日志截断行完整 JSON 等）
# ---------------------------------------------------------------------------

_large_popup: "_ScrollableTextTooltipPopup | None" = None


class _ScrollableTextTooltipPopup(QWidget):
    """只读可滚动大文本 tooltip。"""

    def __init__(self) -> None:
        super().__init__(None)
        from PyQt6.QtWidgets import QPlainTextEdit

        self.setObjectName("_ScrollableTextTooltipPopup")
        self.setWindowFlags(
            Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

        self._outer = QWidget(self)
        self._outer.setObjectName("_ScrollableTextTooltipBody")
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.addWidget(self._outer)

        layout = QVBoxLayout(self._outer)
        layout.setContentsMargins(10, 8, 10, 8)
        self._editor = QPlainTextEdit(self._outer)
        self._editor.setReadOnly(True)
        self._editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self._editor.setFrameShape(QPlainTextEdit.Shape.NoFrame)
        self._editor.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._editor.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._editor.setTabChangesFocus(False)
        from utils.qt_font_utils import ensure_positive_point_size

        font = self._editor.font()
        font.setFamily("Consolas")
        font.setStyleHint(font.StyleHint.Monospace)
        font.setPointSize(max(1, int(round(HOVER_TOOLTIP_FONT_PX * 72.0 / 96.0))))
        self._editor.setFont(ensure_positive_point_size(font, default_pt=9))
        from components.scrollbar_helper import install_custom_scrollbars

        install_custom_scrollbars(self._editor)
        layout.addWidget(self._editor)
        self._apply_theme()

    def _apply_theme(self) -> None:
        bg, border, text = hover_tooltip_palette()
        self._outer.setStyleSheet(
            f"""
            #_ScrollableTextTooltipBody {{
                background-color: rgba({bg.red()}, {bg.green()}, {bg.blue()}, {bg.alpha()});
                border: 1px solid rgba({border.red()}, {border.green()}, {border.blue()}, {border.alpha()});
                border-radius: {HOVER_TOOLTIP_RADIUS_PX}px;
            }}
            """
        )
        self._editor.setStyleSheet(
            f"QPlainTextEdit {{ color: {text}; background: transparent; border: none; }}"
        )

    def show_text(
        self,
        global_pos: QPoint,
        text: str,
        *,
        max_width: int | None = None,
        max_height: int | None = None,
    ) -> None:
        from utils.log.config import config as log_cfg

        if not (text or "").strip():
            self.hide()
            return
        self._apply_theme()
        mw = max_width or int(getattr(log_cfg, "LOG_TOOLTIP_MAX_WIDTH_PX", 480) or 480)
        mh = max_height or int(getattr(log_cfg, "LOG_TOOLTIP_MAX_HEIGHT_PX", 360) or 360)
        self._editor.setPlainText(text)
        self._editor.setFixedWidth(mw)
        self._editor.setFixedHeight(mh)
        self._outer.setFixedSize(mw + 20, mh + 16)
        self.adjustSize()
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            x = min(global_pos.x(), avail.right() - self.width())
            y = min(global_pos.y() + 16, avail.bottom() - self.height())
            x = max(avail.left(), x)
            y = max(avail.top(), y)
            self.move(x, y)
        else:
            self.move(global_pos)
        self.show()


def _large_popup_instance() -> _ScrollableTextTooltipPopup:
    global _large_popup
    if _large_popup is None:
        _large_popup = _ScrollableTextTooltipPopup()
    return _large_popup


def show_large_hover_text_at(
    global_pos: QPoint,
    text: str,
    *,
    max_width: int | None = None,
    max_height: int | None = None,
) -> None:
    """在全局坐标显示可滚动大文本悬停层（日志完整 JSON 等）。"""
    dismiss_large_hover_text()
    _large_popup_instance().show_text(
        global_pos,
        text,
        max_width=max_width,
        max_height=max_height,
    )


def dismiss_large_hover_text() -> None:
    global _large_popup
    if _large_popup is None:
        return
    try:
        _large_popup.hide()
    except RuntimeError:
        pass


# ---------------------------------------------------------------------------
# 可编程三角指向提示（ALM/BI/小泰复用同一圆角样式）
# ---------------------------------------------------------------------------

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
    except RuntimeError:
        return False
    return True


class HoverTooltipController:
    """独立气泡实例控制器（与全局 setToolTip 浮层隔离）。"""

    _FOLLOW_MOVE_THRESHOLD_PX = 3

    def __init__(self) -> None:
        self._popup: _RoundedTooltipPopup | None = None
        self._anchor: QWidget | None = None
        self._anchor_key: tuple | None = None
        self._follow_cursor = False
        self._follow_last_target: QPoint | None = None
        self._last_options: dict = {}
        self._hide_timer = QTimer()
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)

    def hide(self) -> None:
        self._hide_timer.stop()
        self._follow_cursor = False
        self._follow_last_target = None
        self._last_options = {}
        if self._popup is not None:
            popup = self._popup
            self._popup = None
            self._anchor = None
            self._anchor_key = None
            popup.hide()
            popup.deleteLater()

    def _content_key(self) -> tuple | None:
        if self._anchor_key is None or len(self._anchor_key) < 2:
            return None
        return (self._anchor_key[0], self._anchor_key[1])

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
        font_weight=None,
        force_multiline: bool = False,
        follow_cursor: bool = False,
        rich_text: bool = False,
        min_width: int | None = None,
    ) -> bool:
        del pad_h, pad_v, font_weight, force_multiline, min_width
        msg = str(text or "").strip()
        if not msg:
            self.hide()
            return False

        dismiss_app_hover_tooltip()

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
                opts = dict(self._last_options)
                self._popup._present(
                    msg,
                    0,
                    pos=target,
                    arrow_target=target,
                    max_width=opts.get("max_width"),
                    rich_text=bool(opts.get("rich_text")),
                    font_point_size=opts.get("font_point_size"),
                )
                self._follow_last_target = target
                self._anchor_key = content_key
                self._follow_cursor = True
                return True
            self._follow_cursor = True
            self._follow_last_target = target
            key: tuple = content_key
        elif anchor_global_rect is not None and anchor_global_rect.isValid():
            self._follow_cursor = False
            self._follow_last_target = None
            target = target_global or anchor_global_rect.center()
            key = (id(anchor_widget), msg, anchor_global_rect.x(), anchor_global_rect.y())
        elif target_global is not None:
            self._follow_cursor = False
            self._follow_last_target = None
            target = target_global
            key = (id(anchor_widget), msg, target.x(), target.y())
        else:
            self._follow_cursor = False
            self._follow_last_target = None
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

        popup = _RoundedTooltipPopup()
        popup._owned_by_controller = True
        self._last_options = {
            "max_width": max_width,
            "rich_text": rich_text,
            "font_point_size": font_point_size,
        }
        # 时长由控制器计时器统一管理，避免与 popup 内部 timer 双重关闭
        if anchor_global_rect is not None and anchor_global_rect.isValid():
            popup._present(
                msg,
                0,
                anchor=anchor_widget,
                anchor_rect=anchor_global_rect,
                arrow_target=target,
                max_width=max_width,
                rich_text=rich_text,
                font_point_size=font_point_size,
            )
        else:
            live_anchor = (
                anchor_widget
                if anchor_widget is not None and anchor_widget.isVisible()
                else None
            )
            popup._present(
                msg,
                0,
                anchor=live_anchor,
                pos=target,
                arrow_target=target,
                max_width=max_width,
                rich_text=rich_text,
                font_point_size=font_point_size,
            )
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
            _, _, text_css = hover_tooltip_palette()
            self._popup.setStyleSheet(
                "#_RoundedTooltipPopup { background: transparent; border: none; }"
                + _label_style_sheet_for_text(text_css)
            )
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


PointedTooltipController = HoverTooltipController

_pointed_compat_controller = HoverTooltipController()


def hide_pointed_tooltip() -> None:
    from PyQt6.QtWidgets import QToolTip

    QToolTip.hideText()
    dismiss_app_hover_tooltip()
    _pointed_compat_controller.hide()


def hide_pointed_tooltip_if_away() -> None:
    if not _pointed_compat_controller.visible():
        return
    if not _pointed_compat_controller.pointer_on_tooltip_surface(QCursor.pos()):
        _pointed_compat_controller.hide()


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
    font_weight=None,
    force_multiline: bool = False,
    follow_cursor: bool = False,
    rich_text: bool = False,
    min_width: int | None = None,
) -> bool:
    return _pointed_compat_controller.show(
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
    return show_pointed_tooltip(
        text,
        anchor_widget=anchor_widget,
        target_global=target_global,
        duration_ms=duration_ms,
        follow_cursor=True,
    )


def refresh_pointed_tooltip_theme() -> None:
    _pointed_compat_controller.refresh_theme()


def pointed_tooltip_visible() -> bool:
    return _pointed_compat_controller.visible()


def install_pointed_tooltip_filter(app) -> None:
    """兼容旧调用：全局悬停已由 install_app_hover_tooltips 覆盖。"""
    del app


_table_cell_popup: _RoundedTooltipPopup | None = None


def _table_cell_popup_instance() -> _RoundedTooltipPopup:
    global _table_cell_popup
    if _table_cell_popup is None:
        _table_cell_popup = _RoundedTooltipPopup()
    return _table_cell_popup


def show_table_cell_tooltip(viewport: QWidget, text: str, cell_rect) -> None:
    """表格单元格省略悬停：反色气泡，锚定于单元格区域。"""
    if not (text or "").strip():
        dismiss_table_cell_tooltip()
        return
    dismiss_app_hover_tooltip()
    popup = _table_cell_popup_instance()
    popup._label.setText(text)
    tl = viewport.mapToGlobal(cell_rect.topLeft())
    global_rect = QRect(tl, cell_rect.size())
    target = global_rect.center()
    screen = popup._resolve_screen(viewport, target)
    if screen is not None:
        popup._finalize_placement(global_rect, target, screen)
    else:
        popup._apply_popup_size("top")
        popup.move(target)
    popup._timed_hint = False
    popup._hide_timer.stop()
    popup.show()
    popup.raise_()


def dismiss_table_cell_tooltip() -> None:
    global _table_cell_popup
    if _table_cell_popup is None:
        return
    try:
        _table_cell_popup.hide()
    except RuntimeError:
        pass


def _refresh_rounded_tooltip_popup(popup: _RoundedTooltipPopup | None) -> None:
    if popup is None:
        return
    try:
        popup.set_palette_fn(hover_tooltip_palette)
        if popup.isVisible():
            text = popup._label.text()
            popup._label.setText(text)
            popup.update()
    except RuntimeError:
        pass


def refresh_hover_tooltip_theme() -> None:
    """主题切换后刷新全部圆角悬停提示配色。"""
    _refresh_rounded_tooltip_popup(_popup)
    _refresh_rounded_tooltip_popup(_table_cell_popup)
    if _large_popup is not None:
        try:
            _large_popup._apply_theme()
            if _large_popup.isVisible():
                _large_popup.update()
        except RuntimeError:
            pass
    refresh_pointed_tooltip_theme()
    try:
        from utils.xiaotai_pointed_tooltip import refresh_xiaotai_pointed_tooltip_theme

        refresh_xiaotai_pointed_tooltip_theme()
    except Exception:
        pass


def refresh_table_cell_tooltip_theme() -> None:
    """向后兼容：委托 ``refresh_hover_tooltip_theme``。"""
    refresh_hover_tooltip_theme()

