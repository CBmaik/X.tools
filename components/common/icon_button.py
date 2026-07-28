"""
自定义图标按钮组件

支持多种预定义的线性图标，使用 QPainter 矢量绘制。
"""

from PyQt6.QtWidgets import QPushButton
from PyQt6.QtCore import Qt, QRectF, QPointF
from PyQt6.QtGui import (
    QPainter, QPen, QColor, QBrush,
    QPainterPath, QPaintEvent,
    QMouseEvent, QTransform, QFont,
)

from components.alm.support.color_utils import qcolor_from_css

from .icon_paint_utils import apply_icon_render_hints, icon_geometry, stroke_pen


class IconButton(QPushButton):
    """
    自定义图标按钮
    
    使用 QPainter 绘制线性矢量图标，
    支持多种预设图标类型。
    """
    
    ICON_EYE = 'eye'
    ICON_EDIT = 'edit'
    ICON_DELETE = 'delete'
    ICON_SAVE = 'save'
    ICON_CANCEL = 'cancel'
    ICON_PLUS = 'plus'
    ICON_MINUS = 'minus'
    ICON_PAPER_AIRPLANE = 'paper_airplane'
    ICON_SIDEBAR = 'sidebar'
    ICON_SIDEBAR_RIGHT = 'sidebar_right'
    ICON_LOG = 'log'
    ICON_TODO = 'todo'
    ICON_ALM = 'alm'
    ICON_BI = 'bi'
    ICON_FS = 'fs'
    ICON_HTTP = 'http'
    ICON_AI = 'ai'
    ICON_FILTER = 'filter'
    ICON_SEARCH = 'search'
    ICON_SYNC = 'sync'
    ICON_CHART_LINE = 'chart_line'
    ICON_CHART_BAR = 'chart_bar'
    ICON_CHART_PIE = 'chart_pie'
    ICON_CHART_DONUT = 'chart_donut'
    ICON_THEME_SUN = 'theme_sun'
    ICON_THEME_MOON = 'theme_moon'
    ICON_THEME_SYSTEM = 'theme_system'
    ICON_TIME_NODE = 'time_node'
    
    def __init__(self, icon_type: str = None, parent=None):
        super().__init__(parent)
        
        self._icon_type = icon_type or self.ICON_EYE
        self._icon_color = None
        self._line_width = 1.8
        self._icon_size = 14
        self._accent_active = False
        self._sidebar_expanded = True
        
        self._is_hovered = False
        self._timeline_header = False
        self.setMouseTracking(True)
        
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)
        self.setFixedSize(32, 28)

        self._apply_base_style()
    
    def _apply_base_style(self):
        from components.alm.theme_bridge import global_theme_manager

        t = global_theme_manager.tokens
        self.setStyleSheet(f"""
            QPushButton {{
                background: transparent;
                border: none;
                border-radius: 4px;
            }}
            QPushButton:hover {{
                background: {t.icon_btn_hover_bg};
            }}
            QPushButton:pressed {{
                background: {t.icon_btn_pressed_bg};
            }}
        """)

    def apply_timeline_header_style(self) -> None:
        """ALM 页头：圆形时间节点按钮。"""
        from components.alm.http.alm_surface_styles import alm_timeline_node_btn_style

        self._timeline_header = True
        self.setObjectName("AppPageHeaderTimelineIcon")
        self.setFixedSize(32, 32)
        self.setStyleSheet(alm_timeline_node_btn_style())
        self.update()

    def refresh_theme(self) -> None:
        if self._timeline_header:
            self.apply_timeline_header_style()
        else:
            self._apply_base_style()
        self.update()

    def apply_theme(self) -> None:
        """MQTT/common alias for theme refresh."""
        self.refresh_theme()

    def set_accent_active(self, active: bool) -> None:
        """纸飞机按钮：面板展开时使用主题绿高亮图标。"""
        self._accent_active = bool(active)
        self.update()

    def set_sidebar_expanded(self, expanded: bool) -> None:
        """侧栏切换图标：展开态轨条浅填，收起态纯线框。"""
        self._sidebar_expanded = bool(expanded)
        self.update()

    def set_line_width(self, width: float):
        self._line_width = width
        self.update()
    
    def set_icon_size(self, size: int):
        self._icon_size = size
        self.update()

    def _resolve_mqtt_icon_color(self) -> QColor:
        """MQTT 侧栏/纸飞机：沿用 theme_palette 色，避免与 ALM tokens 混用。"""
        if self._icon_color:
            return self._icon_color

        from utils.theme_palette import is_app_dark

        if self._icon_type == self.ICON_PAPER_AIRPLANE:
            if self._accent_active:
                return QColor(13, 148, 136) if self._is_hovered else QColor(20, 184, 166)
            if is_app_dark():
                return QColor(255, 255, 255) if self._is_hovered else QColor(230, 230, 230)
            return QColor(38, 38, 38) if self._is_hovered else QColor(67, 67, 67)

        if self._icon_type in (self.ICON_SIDEBAR, self.ICON_SIDEBAR_RIGHT):
            if is_app_dark():
                return QColor(255, 255, 255, 235) if self._is_hovered else QColor(232, 241, 244, 200)
            return QColor(28, 36, 35) if self._is_hovered else QColor(90, 102, 100)

        if is_app_dark():
            return QColor(255, 255, 255, 230) if self._is_hovered else QColor(255, 255, 255, 153)
        return QColor(38, 38, 38) if self._is_hovered else QColor(107, 107, 107)

    def paintEvent(self, event: QPaintEvent):
        del event

        painter = QPainter(self)
        apply_icon_render_hints(painter)
        painter.setClipRect(self.rect())

        rect = self.rect()
        mqtt_chrome = self._icon_type in (
            self.ICON_PAPER_AIRPLANE,
            self.ICON_SIDEBAR,
            self.ICON_SIDEBAR_RIGHT,
        )
        if self._icon_type in (self.ICON_SIDEBAR, self.ICON_SIDEBAR_RIGHT):
            pad = max(2, int(min(rect.width(), rect.height()) * 0.16))
            inner = rect.adjusted(pad, pad, -pad, -pad)
            center_x = inner.center().x()
            center_y = inner.center().y()
            r = min(inner.width(), inner.height()) * 0.40
        elif self._icon_type == self.ICON_PAPER_AIRPLANE:
            center_x, center_y, r = icon_geometry(rect, self._icon_size, pad_ratio=0.14)
        else:
            center_x, center_y, r = icon_geometry(rect, self._icon_size, pad_ratio=0.2)

        if mqtt_chrome:
            color = self._resolve_mqtt_icon_color()
        else:
            from components.alm.theme_bridge import global_theme_manager

            t = global_theme_manager.tokens
            if self._timeline_header and self._icon_type == self.ICON_TIME_NODE:
                color = qcolor_from_css(t.primary_btn_hover if self._is_hovered else t.accent)
            elif self.isCheckable() and self.isChecked():
                color = qcolor_from_css(t.accent)
            elif self._is_hovered:
                color = qcolor_from_css(t.icon_hover)
            else:
                color = qcolor_from_css(t.icon_default)
            if not color.isValid():
                color = qcolor_from_css(t.text_primary)

        line_w = self._line_width
        if self._timeline_header and self._icon_type == self.ICON_TIME_NODE:
            line_w = max(1.55, line_w)
        elif self._icon_type == self.ICON_PAPER_AIRPLANE:
            line_w = max(line_w, 1.85)
        elif self._icon_type in (self.ICON_SIDEBAR, self.ICON_SIDEBAR_RIGHT):
            line_w = max(1.15, min(float(self._line_width), 1.35))
        elif self._icon_type in {
            self.ICON_ALM,
            self.ICON_BI,
            self.ICON_FS,
            self.ICON_HTTP,
            self.ICON_AI,
            self.ICON_FILTER,
            self.ICON_SEARCH,
            self.ICON_SYNC,
            self.ICON_CHART_LINE,
            self.ICON_CHART_BAR,
            self.ICON_CHART_PIE,
            self.ICON_CHART_DONUT,
            self.ICON_LOG,
            self.ICON_TODO,
            self.ICON_TIME_NODE,
        }:
            line_w = max(1.35, line_w * 0.82)

        painter.setPen(stroke_pen(color, line_w))

        if self._icon_type == self.ICON_EYE:
            self._draw_eye_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_EDIT:
            self._draw_edit_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_DELETE or self._icon_type == self.ICON_CANCEL:
            self._draw_delete_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_SAVE:
            self._draw_save_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_PLUS:
            self._draw_plus_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_MINUS:
            self._draw_minus_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_PAPER_AIRPLANE:
            self._draw_paper_airplane_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_SIDEBAR:
            self._draw_sidebar_icon(painter, center_x, center_y, r, rail_right=False)
        elif self._icon_type == self.ICON_SIDEBAR_RIGHT:
            self._draw_sidebar_icon(painter, center_x, center_y, r, rail_right=True)
        elif self._icon_type == self.ICON_LOG:
            self._draw_log_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_TODO:
            self._draw_todo_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_ALM:
            self._draw_alm_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_BI:
            self._draw_bi_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_FS:
            self._draw_fs_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_HTTP:
            self._draw_http_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_AI:
            self._draw_ai_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_FILTER:
            self._draw_filter_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_SEARCH:
            self._draw_search_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_SYNC:
            self._draw_sync_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_CHART_LINE:
            self._draw_chart_line_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_CHART_BAR:
            self._draw_chart_bar_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_CHART_PIE:
            self._draw_chart_pie_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_CHART_DONUT:
            self._draw_chart_donut_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_THEME_SUN:
            self._draw_theme_sun_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_THEME_MOON:
            self._draw_theme_moon_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_THEME_SYSTEM:
            self._draw_theme_system_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_TIME_NODE:
            self._draw_time_node_icon(painter, center_x, center_y, r)
        else:
            self._draw_default_icon(painter, center_x, center_y, r)

        painter.end()

    def _draw_eye_icon(self, painter: QPainter, cx: int, cy: int, r: int):
        eye_rect = QRectF(cx - r, cy - r * 0.55, r * 2, r * 1.1)
        painter.drawEllipse(eye_rect)
        
        pupil_radius = r * 0.3
        pupil_rect = QRectF(
            cx - pupil_radius,
            cy - pupil_radius,
            pupil_radius * 2,
            pupil_radius * 2
        )
        painter.setBrush(QColor(painter.pen().color()))
        painter.drawEllipse(pupil_rect)
        painter.setBrush(Qt.BrushStyle.NoBrush)
    
    def _draw_edit_icon(self, painter: QPainter, cx: int, cy: int, r: int):
        transform = QTransform()
        transform.translate(cx, cy)
        transform.rotate(-45)
        painter.setTransform(transform)
        
        body_rect = QRectF(-r * 0.6, -r * 0.15, r * 1.4, r * 0.3)
        painter.drawRect(body_rect)
        
        tip_path = QPainterPath()
        tip_path.moveTo(r * 0.8, -r * 0.15)
        tip_path.lineTo(r * 1.1, 0)
        tip_path.lineTo(r * 0.8, r * 0.15)
        painter.drawPath(tip_path)
        
        eraser_rect = QRectF(-r * 0.75, -r * 0.18, r * 0.25, r * 0.36)
        painter.drawRect(eraser_rect)
        
        painter.resetTransform()
    
    def _draw_delete_icon(self, painter: QPainter, cx: float, cy: float, r: float):
        offset = float(r) * 0.5
        painter.drawLine(
            QPointF(cx - offset, cy - offset),
            QPointF(cx + offset, cy + offset),
        )
        painter.drawLine(
            QPointF(cx + offset, cy - offset),
            QPointF(cx - offset, cy + offset),
        )
    
    def _draw_save_icon(self, painter: QPainter, cx: int, cy: int, r: int):
        path = QPainterPath()
        path.moveTo(cx - r * 0.5, cy)
        path.lineTo(cx - r * 0.1, cy + r * 0.5)
        path.lineTo(cx + r * 0.6, cy - r * 0.45)
        painter.drawPath(path)
    
    def _draw_plus_icon(self, painter: QPainter, cx: float, cy: float, r: float):
        half = float(r) * 0.5
        painter.drawLine(QPointF(cx - half, cy), QPointF(cx + half, cy))
        painter.drawLine(QPointF(cx, cy - half), QPointF(cx, cy + half))

    def _draw_minus_icon(self, painter: QPainter, cx: float, cy: float, r: float):
        half = float(r) * 0.5
        painter.drawLine(QPointF(cx - half, cy), QPointF(cx + half, cy))

    def _draw_paper_airplane_icon(self, painter: QPainter, cx: int, cy: int, r: int):
        """发送纸飞机：加宽双翼与尾翼，侧视折纸造型更易辨认。"""
        transform = QTransform()
        transform.translate(cx, cy)
        transform.rotate(-44)
        painter.setTransform(transform)

        s = float(r)
        back_top = (-s * 0.64, -s * 0.42)
        back_bot = (-s * 0.64, s * 0.36)
        nose = (s * 0.86, 0.0)
        tail = (-s * 0.22, s * 0.40)
        fold = (-s * 0.12, -s * 0.04)

        body = QPainterPath()
        body.moveTo(*back_top)
        body.lineTo(*nose)
        body.lineTo(*tail)
        body.lineTo(*back_bot)
        body.lineTo(*fold)
        body.closeSubpath()

        stroke = painter.pen().color()
        fill = QColor(stroke)
        fill.setAlpha(55 if self._is_hovered else 38)
        painter.setBrush(QBrush(fill))
        painter.drawPath(body)
        painter.setBrush(QBrush(Qt.BrushStyle.NoBrush))
        painter.drawPath(body)

        painter.drawLine(int(back_top[0]), int(back_top[1]), int(back_bot[0]), int(back_bot[1]))
        painter.drawLine(int(back_top[0]), int(back_top[1]), int(fold[0]), int(fold[1]))
        painter.drawLine(int(fold[0]), int(fold[1]), int(nose[0]), int(nose[1]))
        painter.drawLine(int(back_bot[0]), int(back_bot[1]), int(tail[0]), int(tail[1]))

        painter.resetTransform()

    def _draw_log_icon(self, painter: QPainter, cx: float, cy: float, r: float) -> None:
        w = float(r) * 1.12
        h = float(r) * 1.32
        x0 = cx - w * 0.5
        y0 = cy - h * 0.5
        x1 = cx + w * 0.5
        y1 = cy + h * 0.5
        fold = min(w, h) * 0.2

        def line(xa: float, ya: float, xb: float, yb: float) -> None:
            painter.drawLine(QPointF(xa, ya), QPointF(xb, yb))

        line(x0, y0, x1 - fold, y0)
        line(x1 - fold, y0, x1, y0 + fold)
        line(x1, y0 + fold, x1, y1)
        line(x1, y1, x0, y1)
        line(x0, y1, x0, y0)
        line(x1 - fold, y0, x1 - fold, y0 + fold)

        left = x0 + w * 0.18
        right = x1 - w * 0.18
        line(left, y0 + h * 0.3, right, y0 + h * 0.3)
        line(left, y0 + h * 0.52, right - w * 0.08, y0 + h * 0.52)
        line(left, y0 + h * 0.74, right - w * 0.14, y0 + h * 0.74)

    def _draw_todo_icon(self, painter: QPainter, cx: float, cy: float, r: float) -> None:
        w = float(r) * 1.05
        h = float(r) * 1.15
        x0 = cx - w * 0.42
        y0 = cy - h * 0.42
        row_h = h / 3.4
        gap = h * 0.06
        box = min(w * 0.22, row_h * 0.55)

        def line(xa: float, ya: float, xb: float, yb: float) -> None:
            painter.drawLine(QPointF(xa, ya), QPointF(xb, yb))

        for i in range(3):
            y = y0 + i * (row_h + gap)
            painter.drawRect(QRectF(x0, y + (row_h - box) / 2, box, box))
            mid_y = y + row_h * 0.5
            line(x0 + box + gap * 2, mid_y, x0 + w, mid_y)

    def _draw_sidebar_text_icon(
        self,
        painter: QPainter,
        cx: float,
        cy: float,
        r: float,
        text: str,
        *,
        point_scale: float = 1.05,
    ) -> None:
        font = QFont("Segoe UI")
        if not font.exactMatch():
            font = QFont("Microsoft YaHei UI")
        font.setPointSizeF(max(7.0, r * point_scale))
        font.setBold(True)
        font.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
        painter.setFont(font)
        painter.setPen(stroke_pen(painter.pen().color(), 1.0))
        metrics = painter.fontMetrics()
        text_w = metrics.horizontalAdvance(text)
        text_h = metrics.height()
        baseline_x = cx - text_w / 2.0
        baseline_y = cy + text_h / 2.0 - metrics.descent()
        painter.drawText(QPointF(baseline_x, baseline_y), text)

    def _draw_alm_icon(self, painter: QPainter, cx: float, cy: float, r: float) -> None:
        self._draw_sidebar_text_icon(painter, cx, cy, r, "ALM")

    @staticmethod
    def _bi_tint(color: QColor, alpha: int) -> QColor:
        tinted = QColor(color)
        tinted.setAlpha(max(0, min(255, alpha)))
        return tinted

    def _draw_bi_donut(
        self,
        painter: QPainter,
        center: QPointF,
        outer_r: float,
        color: QColor,
        *,
        line_w: float,
    ) -> None:
        """迷你环形图（看板右侧占比图）。"""
        ring = QRectF(
            center.x() - outer_r,
            center.y() - outer_r,
            outer_r * 2,
            outer_r * 2,
        )
        inner_r = outer_r * 0.52
        hole = QRectF(
            center.x() - inner_r,
            center.y() - inner_r,
            inner_r * 2,
            inner_r * 2,
        )
        segments = (118, 88, 74, 80)
        start = 92.0
        for span in segments:
            slice_path = QPainterPath()
            slice_path.moveTo(center)
            slice_path.arcTo(ring, start, span)
            slice_path.closeSubpath()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(self._bi_tint(color, 58 + int(span) % 36)))
            painter.drawPath(slice_path)
            start += span

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(stroke_pen(color, max(0.9, line_w * 0.88)))
        painter.drawEllipse(ring)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(self._bi_tint(color, 18)))
        painter.drawEllipse(hole)
        painter.setPen(stroke_pen(self._bi_tint(color, 70), max(0.75, line_w * 0.72)))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(hole)

    def _draw_bi_icon(self, painter: QPainter, cx: float, cy: float, r: float) -> None:
        """BI 数据看板：顶栏 + 柱折图区 + 环形占比 + KPI 条。"""
        color = painter.pen().color()
        line_w = painter.pen().widthF()
        pen = stroke_pen(color, line_w)
        fine_pen = stroke_pen(self._bi_tint(color, 72), max(0.75, line_w * 0.68))

        frame_w = float(r) * 1.42
        frame_h = float(r) * 1.08
        card = QRectF(cx - frame_w, cy - frame_h * 0.94, frame_w * 2, frame_h * 1.88)
        corner = max(1.8, float(r) * 0.22)
        inset = max(0.8, float(r) * 0.1)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(self._bi_tint(color, 24)))
        painter.drawRoundedRect(card, corner, corner)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(pen)
        painter.drawRoundedRect(card, corner, corner)

        header_h = card.height() * 0.24
        header = QRectF(card.left(), card.top(), card.width(), header_h)
        header_path = QPainterPath()
        header_path.addRoundedRect(card, corner, corner)
        clip_header = QPainterPath()
        clip_header.addRect(
            QRectF(card.left(), card.top(), card.width(), header_h + corner * 0.35)
        )
        header_path = header_path.intersected(clip_header)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(self._bi_tint(color, 42)))
        painter.drawPath(header_path)

        dot_r = max(0.55, float(r) * 0.07)
        dot_y = header.center().y()
        for ratio, alpha in ((0.2, 95), (0.36, 70), (0.52, 48)):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(self._bi_tint(color, alpha)))
            painter.drawEllipse(QPointF(header.left() + header.width() * ratio, dot_y), dot_r, dot_r)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(self._bi_tint(color, 110)))
        painter.drawRoundedRect(
            QRectF(
                header.right() - float(r) * 0.52,
                header.top() + header_h * 0.28,
                float(r) * 0.42,
                header_h * 0.44,
            ),
            1.2,
            1.2,
        )

        body = QRectF(
            card.left() + inset,
            header.bottom() + inset * 0.35,
            card.width() - inset * 2,
            card.bottom() - header.bottom() - inset * 1.1,
        )
        plot = QRectF(
            body.left(),
            body.top(),
            body.width() * 0.6,
            body.height(),
        )
        widgets = QRectF(
            plot.right() + inset * 0.45,
            body.top(),
            body.right() - plot.right() - inset * 0.45,
            body.height(),
        )

        plot_bottom = plot.bottom() - float(r) * 0.06
        plot_top = plot.top() + float(r) * 0.08
        plot_left = plot.left() + float(r) * 0.14

        painter.setPen(fine_pen)
        for ratio in (0.34, 0.62, 0.86):
            gy = plot_top + (plot_bottom - plot_top) * ratio
            painter.drawLine(QPointF(plot_left, gy), QPointF(plot.right() - float(r) * 0.04, gy))
        painter.drawLine(QPointF(plot_left, plot_top), QPointF(plot_left, plot_bottom))
        painter.drawLine(QPointF(plot_left, plot_bottom), QPointF(plot.right(), plot_bottom))

        bar_count = 4
        slot = (plot.right() - plot_left - float(r) * 0.08) / bar_count
        bar_w = max(1.35, slot * 0.48)
        heights = (0.36, 0.52, 0.44, 0.72)
        bar_tops: list[tuple[float, float]] = []
        for index, ratio in enumerate(heights):
            bx = plot_left + slot * (index + 0.5)
            bh = (plot_bottom - plot_top) * ratio
            bar = QRectF(bx - bar_w * 0.5, plot_bottom - bh, bar_w, bh)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(self._bi_tint(color, 52 + index * 14)))
            painter.drawRoundedRect(bar, bar_w * 0.38, bar_w * 0.38)
            bar_tops.append((bx, plot_bottom - bh))

        x0, y0 = bar_tops[0][0], bar_tops[0][1] + float(r) * 0.08
        x1, y1 = bar_tops[1][0], bar_tops[1][1] - float(r) * 0.04
        x2, y2 = bar_tops[2][0], bar_tops[2][1] + float(r) * 0.06
        x3, y3 = bar_tops[3][0], bar_tops[3][1] - float(r) * 0.05
        trend = QPainterPath()
        trend.moveTo(x0, y0)
        trend.cubicTo(
            plot_left + slot * 0.7,
            y0 - float(r) * 0.16,
            plot_left + slot * 1.35,
            y1 - float(r) * 0.12,
            x1,
            y1,
        )
        trend.cubicTo(
            plot_left + slot * 2.05,
            y1 + float(r) * 0.08,
            plot_left + slot * 2.55,
            y2 - float(r) * 0.1,
            x2,
            y2,
        )
        trend.cubicTo(
            plot_left + slot * 3.1,
            y2 + float(r) * 0.06,
            plot_left + slot * 3.55,
            y3 - float(r) * 0.14,
            x3,
            y3,
        )
        area = QPainterPath(trend)
        area.lineTo(x3, plot_bottom)
        area.lineTo(x0, plot_bottom)
        area.closeSubpath()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(self._bi_tint(color, 22)))
        painter.drawPath(area)

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(stroke_pen(color, max(0.95, line_w * 0.92)))
        painter.drawPath(trend)
        marker_r = max(0.7, line_w * 0.46)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(color))
        for px, py in ((x0, y0), (x1, y1), (x2, y2), (x3, y3)):
            painter.drawEllipse(QPointF(px, py), marker_r, marker_r)
            painter.setPen(stroke_pen(self._bi_tint(color, 200), max(0.55, line_w * 0.42)))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(px, py), marker_r + 0.55, marker_r + 0.55)

        donut_c = QPointF(widgets.center().x(), widgets.top() + widgets.height() * 0.4)
        self._draw_bi_donut(painter, donut_c, float(r) * 0.34, color, line_w=line_w)

        kpi_top = widgets.top() + widgets.height() * 0.72
        kpi_w = widgets.width() * 0.82
        kpi_x = widgets.center().x() - kpi_w * 0.5
        kpi_h = max(1.1, float(r) * 0.14)
        kpi_gap = max(1.0, float(r) * 0.1)
        for idx, width_ratio in enumerate((0.92, 0.62)):
            ky = kpi_top + idx * (kpi_h + kpi_gap)
            track = QRectF(kpi_x, ky, kpi_w, kpi_h)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(self._bi_tint(color, 30)))
            painter.drawRoundedRect(track, 0.8, 0.8)
            fill = QRectF(track.left(), track.top(), track.width() * width_ratio, track.height())
            painter.setBrush(QBrush(self._bi_tint(color, 96 - idx * 18)))
            painter.drawRoundedRect(fill, 0.8, 0.8)

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(pen)

    def _draw_fs_icon(self, painter: QPainter, cx: float, cy: float, r: float) -> None:
        self._draw_sidebar_text_icon(painter, cx, cy, r, "FS", point_scale=1.22)

    def _draw_ai_icon(self, painter: QPainter, cx: float, cy: float, r: float) -> None:
        bubble_w = float(r) * 1.45
        bubble_h = float(r) * 1.05
        bubble = QRectF(cx - bubble_w, cy - bubble_h * 0.55, bubble_w * 2, bubble_h * 1.1)
        painter.drawRoundedRect(bubble, 3.0, 3.0)
        tail = QPainterPath()
        tail.moveTo(cx - bubble_w * 0.15, cy + bubble_h * 0.42)
        tail.lineTo(cx - bubble_w * 0.55, cy + bubble_h * 0.95)
        tail.lineTo(cx + bubble_w * 0.05, cy + bubble_h * 0.42)
        tail.closeSubpath()
        painter.drawPath(tail)
        dot_r = float(r) * 0.11
        for offset in (-0.34, 0.0, 0.34):
            painter.drawEllipse(
                QRectF(
                    cx + float(r) * offset - dot_r,
                    cy - dot_r,
                    dot_r * 2,
                    dot_r * 2,
                )
            )

    def _draw_http_icon(self, painter: QPainter, cx: float, cy: float, r: float) -> None:
        radius = float(r) * 0.82
        outer = QRectF(cx - radius, cy - radius, radius * 2, radius * 2)
        painter.drawEllipse(outer)
        painter.drawLine(
            QPointF(cx - radius, cy),
            QPointF(cx + radius, cy),
        )
        painter.drawLine(
            QPointF(cx, cy - radius),
            QPointF(cx, cy + radius),
        )
        arc_rect = QRectF(
            cx - radius * 0.62,
            cy - radius * 0.42,
            radius * 1.24,
            radius * 0.82,
        )
        painter.drawArc(arc_rect, 10 * 16, 160 * 16)

    def _draw_theme_sun_icon(self, painter: QPainter, cx: int, cy: int, r: int) -> None:
        radius = float(r) * 0.42
        painter.drawEllipse(QRectF(cx - radius, cy - radius, radius * 2, radius * 2))
        for angle in range(0, 360, 45):
            transform = QTransform()
            transform.translate(cx, cy)
            transform.rotate(angle)
            painter.setTransform(transform)
            painter.drawLine(0, int(-radius * 1.55), 0, int(-radius * 2.05))
            painter.resetTransform()

    def _draw_theme_moon_icon(self, painter: QPainter, cx: int, cy: int, r: int) -> None:
        radius = float(r) * 0.82
        path = QPainterPath()
        path.addEllipse(QRectF(cx - radius, cy - radius, radius * 2, radius * 2))
        path.addEllipse(QRectF(cx - radius * 0.35, cy - radius, radius * 1.65, radius * 2))
        path.setFillRule(Qt.FillRule.OddEvenFill)
        painter.drawPath(path)

    def _draw_time_node_icon(self, painter: QPainter, cx: float, cy: float, r: float) -> None:
        """时间节点：三节点时间轴，中心为当前节点。"""
        axis_y = cy + float(r) * 0.1
        span = float(r) * 0.9
        color = painter.pen().color()
        line_w = painter.pen().widthF()

        painter.drawLine(QPointF(cx - span, axis_y), QPointF(cx + span, axis_y))

        side_r = float(r) * 0.15
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for offset in (-span * 0.7, span * 0.7):
            painter.drawEllipse(QPointF(cx + offset, axis_y), side_r, side_r)

        node_r = float(r) * 0.27
        node_cy = axis_y - float(r) * 0.3
        if self._timeline_header:
            halo = QColor(255, 255, 255, 230)
            painter.setPen(QPen(halo, max(1.4, line_w * 0.9)))
            painter.setBrush(QBrush(halo))
            painter.drawEllipse(QPointF(cx, node_cy), node_r + 1.8, node_r + 1.8)
        painter.setBrush(QBrush(color))
        painter.setPen(stroke_pen(color.darker(108), line_w))
        painter.drawEllipse(QPointF(cx, node_cy), node_r, node_r)
        painter.setPen(stroke_pen(color, max(1.2, line_w * 0.85)))
        painter.drawLine(QPointF(cx, node_cy + node_r), QPointF(cx, axis_y))

    def _draw_theme_system_icon(self, painter: QPainter, cx: int, cy: int, r: int) -> None:
        """跟随系统：显示器轮廓 + 中心圆点。"""
        screen_w = float(r) * 1.35
        screen_h = float(r) * 0.95
        screen = QRectF(cx - screen_w, cy - screen_h * 0.62, screen_w * 2, screen_h * 1.05)
        painter.drawRoundedRect(screen, 2.0, 2.0)
        foot_y = screen.bottom() + float(r) * 0.08
        painter.drawLine(
            int(cx - screen_w * 0.42),
            int(foot_y),
            int(cx + screen_w * 0.42),
            int(foot_y),
        )
        painter.drawLine(int(cx), int(foot_y), int(cx), int(foot_y + float(r) * 0.22))
        dot_r = float(r) * 0.16
        painter.drawEllipse(QRectF(cx - dot_r, cy - dot_r, dot_r * 2, dot_r * 2))

    def _draw_search_icon(self, painter: QPainter, cx: float, cy: float, r: float) -> None:
        import math

        lens_r = float(r) * 0.52
        lens_cx = cx - float(r) * 0.16
        lens_cy = cy - float(r) * 0.16
        painter.drawEllipse(
            QRectF(lens_cx - lens_r, lens_cy - lens_r, lens_r * 2.0, lens_r * 2.0)
        )
        angle = math.radians(45.0)
        start_x = lens_cx + lens_r * 0.72 * math.cos(angle)
        start_y = lens_cy + lens_r * 0.72 * math.sin(angle)
        handle_len = float(r) * 0.78
        end_x = start_x + handle_len * math.cos(angle)
        end_y = start_y + handle_len * math.sin(angle)
        painter.drawLine(QPointF(start_x, start_y), QPointF(end_x, end_y))

    def _draw_filter_icon(self, painter: QPainter, cx: float, cy: float, r: float) -> None:
        path = QPainterPath()
        top_w = float(r) * 1.5
        neck_w = float(r) * 0.52
        top_y = cy - float(r) * 0.7
        neck_y = cy + float(r) * 0.02
        bot_y = cy + float(r) * 0.62

        path.moveTo(cx - top_w / 2, top_y)
        path.lineTo(cx + top_w / 2, top_y)
        path.lineTo(cx + neck_w / 2, neck_y)
        path.lineTo(cx + neck_w / 2, bot_y)
        path.lineTo(cx - neck_w / 2, bot_y)
        path.lineTo(cx - neck_w / 2, neck_y)
        path.closeSubpath()
        painter.drawPath(path)

    def _draw_sync_icon(self, painter: QPainter, cx: float, cy: float, r: float) -> None:
        """双弧循环箭头（同步/刷新），实心箭头 + 精确弧段间距。"""
        import math

        pen = painter.pen()
        color = pen.color()
        rr = float(r) * 0.86
        rect = QRectF(cx - rr, cy - rr, rr * 2, rr * 2)
        arc_span = -134.0
        arrow_len = max(2.6, float(r) * 0.42)
        arrow_half_w = max(1.6, float(r) * 0.24)
        tip_outset = float(r) * 0.07

        for start_angle in (54.0, 234.0):
            path = QPainterPath()
            path.arcMoveTo(rect, start_angle)
            path.arcTo(rect, start_angle, arc_span)
            painter.drawPath(path)
            end_angle = start_angle + arc_span
            self._draw_sync_arrow_head(
                painter,
                cx,
                cy,
                rr + tip_outset,
                end_angle,
                arrow_len,
                arrow_half_w,
                color,
                pen,
            )

    def _draw_sync_arrow_head(
        self,
        painter: QPainter,
        cx: float,
        cy: float,
        radius: float,
        angle_deg: float,
        length: float,
        half_width: float,
        color: QColor,
        pen: QPen,
    ) -> None:
        import math

        rad = math.radians(angle_deg)
        tip_x = cx + radius * math.cos(rad)
        tip_y = cy + radius * math.sin(rad)
        tangent = angle_deg - 90.0
        t_rad = math.radians(tangent)
        perp_rad = t_rad + math.pi / 2.0
        base_x = tip_x - length * math.cos(t_rad)
        base_y = tip_y - length * math.sin(t_rad)

        head = QPainterPath()
        head.moveTo(tip_x, tip_y)
        head.lineTo(
            base_x + half_width * math.cos(perp_rad),
            base_y + half_width * math.sin(perp_rad),
        )
        head.lineTo(
            base_x - half_width * math.cos(perp_rad),
            base_y - half_width * math.sin(perp_rad),
        )
        head.closeSubpath()

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(color))
        painter.drawPath(head)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _draw_chart_line_icon(self, painter: QPainter, cx: float, cy: float, r: float) -> None:
        left = cx - r * 0.82
        right = cx + r * 0.82
        bottom = cy + r * 0.72
        top = cy - r * 0.78
        painter.drawLine(QPointF(left, bottom), QPointF(right, bottom))
        painter.drawLine(QPointF(left, bottom), QPointF(left, top))
        points = [
            QPointF(left + r * 0.18, bottom - r * 0.18),
            QPointF(left + r * 0.52, bottom - r * 0.52),
            QPointF(left + r * 0.86, bottom - r * 0.34),
            QPointF(left + r * 1.18, bottom - r * 0.66),
        ]
        path = QPainterPath(points[0])
        for point in points[1:]:
            path.lineTo(point)
        painter.drawPath(path)
        painter.setBrush(painter.pen().color())
        for point in points:
            painter.drawEllipse(point, max(0.8, r * 0.08), max(0.8, r * 0.08))
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _draw_chart_bar_icon(self, painter: QPainter, cx: float, cy: float, r: float) -> None:
        left = cx - r * 0.82
        right = cx + r * 0.82
        bottom = cy + r * 0.72
        top = cy - r * 0.78
        painter.drawLine(QPointF(left, bottom), QPointF(right, bottom))
        painter.drawLine(QPointF(left, bottom), QPointF(left, top))
        slot = (right - left) / 3.0
        bar_w = slot * 0.46
        heights = (0.34, 0.58, 0.42)
        for index, ratio in enumerate(heights):
            center_x = left + slot * (index + 0.5)
            bar_h = (bottom - top) * ratio
            bar = QRectF(center_x - bar_w / 2, bottom - bar_h, bar_w, bar_h)
            painter.setBrush(painter.pen().color())
            painter.drawRoundedRect(bar, 1.0, 1.0)
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _draw_chart_pie_icon(self, painter: QPainter, cx: float, cy: float, r: float) -> None:
        outer = r * 0.78
        rect = QRectF(cx - outer, cy - outer, outer * 2, outer * 2)
        painter.setBrush(painter.pen().color())
        path = QPainterPath()
        path.moveTo(cx, cy)
        path.arcTo(rect, 90, -250)
        path.closeSubpath()
        painter.drawPath(path)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(rect)

    def _draw_chart_donut_icon(self, painter: QPainter, cx: float, cy: float, r: float) -> None:
        outer = r * 0.78
        inner = outer * 0.48
        outer_rect = QRectF(cx - outer, cy - outer, outer * 2, outer * 2)
        inner_rect = QRectF(cx - inner, cy - inner, inner * 2, inner * 2)
        painter.setBrush(painter.pen().color())
        path = QPainterPath()
        path.arcMoveTo(outer_rect, 90)
        path.arcTo(outer_rect, 90, -280)
        path.arcTo(inner_rect, -190, 280)
        path.closeSubpath()
        painter.drawPath(path)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(outer_rect)
        painter.drawEllipse(inner_rect)

    def _draw_sidebar_icon(
        self,
        painter: QPainter,
        cx: float,
        cy: float,
        r: float,
        *,
        rail_right: bool = False,
    ):
        """侧栏符号：圆角窗框 + 左/右轨分隔线（展开时轨条浅填）。"""
        w = r * 1.92
        h = r * 1.58
        x = cx - w / 2
        y = cy - h / 2
        corner = max(1.6, r * 0.22)
        frame = QRectF(x, y, w, h)
        stroke_w = max(1.15, min(float(self._line_width), 1.35))
        rail_ratio = 0.28

        stroke = painter.pen().color()
        pen = QPen(stroke)
        pen.setWidthF(stroke_w)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)

        if self._sidebar_expanded:
            fill = QColor(stroke)
            fill.setAlpha(40 if self._is_hovered else 28)
            rail_w = w * rail_ratio
            rail_x = x + w - rail_w if rail_right else x
            path = QPainterPath()
            path.addRoundedRect(frame, corner, corner)
            rail_path = QPainterPath()
            rail_path.addRect(QRectF(rail_x, y, rail_w, h))
            painter.setBrush(QBrush(fill))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPath(path.intersected(rail_path))
            painter.setBrush(Qt.BrushStyle.NoBrush)

        painter.setPen(pen)
        painter.drawRoundedRect(frame, corner, corner)

        inset = max(0.9, stroke_w * 0.65)
        divider_x = x + w * (1.0 - rail_ratio if rail_right else rail_ratio)
        painter.drawLine(
            QPointF(divider_x, y + inset),
            QPointF(divider_x, y + h - inset),
        )

    def _draw_default_icon(self, painter: QPainter, cx: int, cy: int, r: int):
        painter.drawEllipse(QRectF(cx - r//2, cy - r//2, r, r))
    
    def enterEvent(self, event: QMouseEvent):
        self._is_hovered = True
        self.update()
        super().enterEvent(event)
    
    def leaveEvent(self, event: QMouseEvent):
        self._is_hovered = False
        self.update()
        super().leaveEvent(event)
