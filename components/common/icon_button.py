"""
自定义图标按钮组件

支持多种预定义的线性图标，使用 QPainter 矢量绘制。
"""

from PyQt6.QtWidgets import QPushButton
from PyQt6.QtCore import Qt, QRectF, QPointF
from PyQt6.QtGui import (
    QPainter, QPen, QColor, QBrush,
    QPainterPath, QPaintEvent,
    QMouseEvent, QTransform, QFont
)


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
    ICON_LOG = 'log'
    ICON_ALM = 'alm'
    ICON_HTTP = 'http'
    
    def __init__(self, icon_type: str = None, parent=None):
        super().__init__(parent)
        
        self._icon_type = icon_type or self.ICON_EYE
        self._icon_color = None
        self._line_width = 1.8
        self._icon_size = 14
        
        self._is_hovered = False
        self.setMouseTracking(True)
        
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(32, 28)
        
        self._apply_base_style()
    
    def _apply_base_style(self):
        self.setStyleSheet("""
            QPushButton {
                background: transparent;
                border: none;
                border-radius: 4px;
            }
            QPushButton:hover {
                background: rgba(255, 255, 255, 0.1);
            }
            QPushButton:pressed {
                background: rgba(255, 255, 255, 0.18);
            }
        """)
    
    def set_icon_type(self, icon_type: str):
        self._icon_type = icon_type
        self.update()
    
    def set_line_width(self, width: float):
        self._line_width = width
        self.update()
    
    def set_icon_size(self, size: int):
        self._icon_size = size
        self.update()
    
    def set_icon_color(self, color: QColor):
        self._icon_color = color
        self.update()
    
    def paintEvent(self, event: QPaintEvent):
        super().paintEvent(event)
        
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        
        rect = self.rect()
        if self._icon_type == self.ICON_PAPER_AIRPLANE:
            pad = max(3, int(min(rect.width(), rect.height()) * 0.12))
            inner = rect.adjusted(pad, pad, -pad, -pad)
            center_x = inner.center().x()
            center_y = inner.center().y()
            r = min(inner.width(), inner.height()) * 0.38
        else:
            center_x = rect.width() // 2
            center_y = rect.height() // 2
            r = self._icon_size // 2
        
        if self._icon_color:
            color = self._icon_color
        elif self._icon_type == self.ICON_PAPER_AIRPLANE:
            color = QColor(255, 255, 255) if self._is_hovered else QColor(245, 245, 245)
        elif self._is_hovered:
            color = QColor(255, 255, 255, 230)
        else:
            color = QColor(255, 255, 255, 153)
        
        line_w = self._line_width
        if self._icon_type == self.ICON_PAPER_AIRPLANE:
            line_w = max(line_w, 1.85)

        pen = QPen(color)
        pen.setWidthF(line_w)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        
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
        elif self._icon_type == self.ICON_LOG:
            self._draw_log_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_ALM:
            self._draw_alm_icon(painter, center_x, center_y, r)
        elif self._icon_type == self.ICON_HTTP:
            self._draw_http_icon(painter, center_x, center_y, r)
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
    
    def _draw_delete_icon(self, painter: QPainter, cx: int, cy: int, r: int):
        offset = r * 0.5
        painter.drawLine(cx - offset, cy - offset, cx + offset, cy + offset)
        painter.drawLine(cx + offset, cy - offset, cx - offset, cy + offset)
    
    def _draw_save_icon(self, painter: QPainter, cx: int, cy: int, r: int):
        path = QPainterPath()
        path.moveTo(cx - r * 0.5, cy)
        path.lineTo(cx - r * 0.1, cy + r * 0.5)
        path.lineTo(cx + r * 0.6, cy - r * 0.45)
        painter.drawPath(path)
    
    def _draw_cancel_icon(self, painter: QPainter, cx: int, cy: int, r: int):
        self._draw_delete_icon(painter, cx, cy, r)
    
    def _draw_plus_icon(self, painter: QPainter, cx: int, cy: int, r: int):
        half = r * 0.5
        painter.drawLine(cx - half, cy, cx + half, cy)
        painter.drawLine(cx, cy - half, cx, cy + half)
    
    def _draw_minus_icon(self, painter: QPainter, cx: int, cy: int, r: int):
        half = r * 0.5
        painter.drawLine(cx - half, cy, cx + half, cy)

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

    def _draw_log_icon(self, painter: QPainter, cx: int, cy: int, r: int):
        """日志图标：线条绘制的文档轮廓加文本行。"""
        w = float(r) * 1.18
        h = float(r) * 1.38
        x0 = cx - w * 0.5
        y0 = cy - h * 0.5
        x1 = cx + w * 0.5
        y1 = cy + h * 0.5
        fold = min(w, h) * 0.22

        painter.drawLine(int(x0), int(y0), int(x1 - fold), int(y0))
        painter.drawLine(int(x1 - fold), int(y0), int(x1), int(y0 + fold))
        painter.drawLine(int(x1), int(y0 + fold), int(x1), int(y1))
        painter.drawLine(int(x1), int(y1), int(x0), int(y1))
        painter.drawLine(int(x0), int(y1), int(x0), int(y0))
        painter.drawLine(int(x1 - fold), int(y0), int(x1 - fold), int(y0 + fold))

        top = y0 + h * 0.28
        mid = y0 + h * 0.52
        bot = y0 + h * 0.76
        left = x0 + w * 0.16
        right = x1 - w * 0.20
        painter.drawLine(int(left), int(top), int(right), int(top))
        painter.drawLine(int(left), int(mid), int(right - w * 0.08), int(mid))
        painter.drawLine(int(left), int(bot), int(right - w * 0.16), int(bot))

    def _draw_alm_icon(self, painter: QPainter, cx: int, cy: int, r: int):
        font = QFont("Arial")
        font.setBold(True)
        font.setItalic(False)
        font.setPointSizeF(max(7.5, r * 1.18))
        painter.setFont(font)
        metrics = painter.fontMetrics()
        text = "ALM"
        text_w = metrics.horizontalAdvance(text)
        text_h = metrics.height()
        baseline_x = cx - text_w / 2.0
        baseline_y = cy + text_h / 2.0 - metrics.descent()
        painter.drawText(QPointF(baseline_x, baseline_y), text)

    def _draw_http_icon(self, painter: QPainter, cx: int, cy: int, r: int):
        radius = float(r) * 0.88
        outer = QRectF(cx - radius, cy - radius, radius * 2, radius * 2)
        painter.drawEllipse(outer)

        painter.drawLine(int(cx - radius), int(cy), int(cx + radius), int(cy))
        painter.drawLine(int(cx), int(cy - radius), int(cx), int(cy + radius))

        top_arc_y = cy - radius * 0.45
        painter.drawArc(
            QRectF(cx - radius * 0.68, top_arc_y, radius * 1.36, radius * 0.9),
            0 * 16,
            180 * 16,
        )
        painter.drawArc(
            QRectF(cx - radius * 0.68, cy - radius * 0.45, radius * 1.36, radius * 0.9),
            180 * 16,
            180 * 16,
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
