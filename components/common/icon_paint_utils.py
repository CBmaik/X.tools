"""矢量图标绘制辅助：抗锯齿、浮点几何与统一线宽。"""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QPainter, QPen


def apply_icon_render_hints(painter: QPainter) -> None:
    painter.setRenderHints(
        QPainter.RenderHint.Antialiasing
        | QPainter.RenderHint.SmoothPixmapTransform
        | QPainter.RenderHint.TextAntialiasing
    )


def icon_geometry(
    rect,
    icon_size: int,
    *,
    pad_ratio: float = 0.2,
) -> tuple[float, float, float]:
    """返回图标中心与半径（逻辑像素，浮点）。"""
    box = QRectF(rect)
    pad_x = box.width() * pad_ratio
    pad_y = box.height() * pad_ratio
    inner = box.adjusted(pad_x, pad_y, -pad_x, -pad_y)
    center = inner.center()
    if icon_size > 0:
        radius = icon_size / 2.0
    else:
        radius = min(inner.width(), inner.height()) * 0.36
    return center.x(), center.y(), radius


def stroke_pen(color, line_width: float = 1.5) -> QPen:
    pen = QPen(color)
    pen.setWidthF(line_width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    pen.setCosmetic(True)
    return pen


def paint_settings_gear_icon(
    painter: QPainter,
    rect,
    color,
    *,
    hovered: bool = False,
    pad_ratio: float = 0.22,
) -> None:
    """表头列设置齿轮图标（矢量绘制）。"""
    from components.alm.support.color_utils import qcolor_from_css

    apply_icon_render_hints(painter)
    cx, cy, radius = icon_geometry(rect, 0, pad_ratio=pad_ratio)
    if hovered:
        radius *= 1.05
    line_w = max(1.2, radius * 0.14)
    pen = stroke_pen(qcolor_from_css(str(color)), line_w)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    tooth_count = 8
    outer_r = radius * 0.92
    inner_r = radius * 0.62
    import math

    from PyQt6.QtGui import QPainterPath

    path = QPainterPath()
    for index in range(tooth_count * 2):
        angle = (math.pi * 2 * index) / (tooth_count * 2) - math.pi / 2
        r = outer_r if index % 2 == 0 else inner_r
        x = cx + math.cos(angle) * r
        y = cy + math.sin(angle) * r
        if index == 0:
            path.moveTo(x, y)
        else:
            path.lineTo(x, y)
    path.closeSubpath()
    painter.drawPath(path)

    hole_r = radius * 0.28
    painter.drawEllipse(QRectF(cx - hole_r, cy - hole_r, hole_r * 2, hole_r * 2))


def paint_calendar_today_icon(
    painter: QPainter,
    rect,
    color,
    *,
    pad_ratio: float = 0.18,
) -> None:
    """日历 + 当日圆点，用于日期选择器「今天」入口。"""
    from PyQt6.QtGui import QBrush, QColor

    from components.alm.support.color_utils import qcolor_from_css

    apply_icon_render_hints(painter)
    cx, cy, r = icon_geometry(rect, 0, pad_ratio=pad_ratio)
    stroke = qcolor_from_css(str(color))
    if not stroke.isValid():
        stroke = QColor(color)
    line_w = max(1.15, r * 0.11)
    pen = stroke_pen(stroke, line_w)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    body_w = r * 1.42
    body_h = r * 1.18
    body_left = cx - body_w / 2.0
    body_top = cy - body_h / 2.0 + r * 0.1
    body = QRectF(body_left, body_top, body_w, body_h)
    radius = max(1.0, r * 0.14)
    painter.drawRoundedRect(body, radius, radius)

    header_h = body_h * 0.3
    header_bottom = body_top + header_h
    painter.drawLine(QPointF(body_left, header_bottom), QPointF(body_left + body_w, header_bottom))

    hook_drop = r * 0.2
    hook_inset = r * 0.38
    painter.drawLine(
        QPointF(cx - hook_inset, body_top),
        QPointF(cx - hook_inset, body_top - hook_drop),
    )
    painter.drawLine(
        QPointF(cx + hook_inset, body_top),
        QPointF(cx + hook_inset, body_top - hook_drop),
    )

    dot_r = max(1.0, r * 0.13)
    dot_cy = body_top + header_h + (body_h - header_h) * 0.58
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(stroke))
    painter.drawEllipse(QRectF(cx - dot_r, dot_cy - dot_r, dot_r * 2, dot_r * 2))


def paint_drag_grip_icon(painter: QPainter, rect, color) -> None:
    """六点拖动手柄（2×3）。"""
    from PyQt6.QtGui import QColor

    apply_icon_render_hints(painter)
    box = QRectF(rect)
    dot_r = max(1.2, min(box.width(), box.height()) * 0.09)
    gap_x = dot_r * 2.8
    gap_y = dot_r * 2.6
    cx = box.center().x()
    cy = box.center().y()
    cols = (-gap_x / 2, gap_x / 2)
    rows = (-gap_y, 0.0, gap_y)
    fill = QColor(color)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(fill)
    for row_offset in rows:
        for col_offset in cols:
            painter.drawEllipse(
                QRectF(cx + col_offset - dot_r, cy + row_offset - dot_r, dot_r * 2, dot_r * 2)
            )


def paint_chevron_back_icon(painter: QPainter, rect, color, *, pad_ratio: float = 0.22) -> None:
    """苹果风返回 chevron（<）。"""
    from components.alm.support.color_utils import qcolor_from_css

    apply_icon_render_hints(painter)
    cx, cy, r = icon_geometry(rect, 0, pad_ratio=pad_ratio)
    pen = stroke_pen(qcolor_from_css(str(color)), max(1.6, r * 0.22))
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawLine(QPointF(cx + r * 0.28, cy - r * 0.72), QPointF(cx - r * 0.42, cy))
    painter.drawLine(QPointF(cx - r * 0.42, cy), QPointF(cx + r * 0.28, cy + r * 0.72))


def paint_clipboard_icon(painter: QPainter, rect, color, *, pad_ratio: float = 0.18) -> None:
    """工作项 / 清单剪贴板。"""
    from components.alm.support.color_utils import qcolor_from_css

    apply_icon_render_hints(painter)
    cx, cy, r = icon_geometry(rect, 0, pad_ratio=pad_ratio)
    stroke = qcolor_from_css(str(color))
    pen = stroke_pen(stroke, max(1.2, r * 0.12))
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    body_w = r * 1.35
    body_h = r * 1.55
    body = QRectF(cx - body_w / 2, cy - body_h / 2 + r * 0.08, body_w, body_h)
    painter.drawRoundedRect(body, r * 0.16, r * 0.16)

    clip_w = body_w * 0.46
    clip_h = r * 0.38
    clip = QRectF(cx - clip_w / 2, body.top() - clip_h * 0.45, clip_w, clip_h)
    painter.drawRoundedRect(clip, r * 0.1, r * 0.1)

    for i, y_ratio in enumerate((0.38, 0.55, 0.72)):
        y = body.top() + body_h * y_ratio
        inset = body_w * (0.22 if i < 2 else 0.32)
        painter.drawLine(QPointF(body.left() + inset, y), QPointF(body.right() - inset, y))


def paint_hourglass_icon(painter: QPainter, rect, color, *, pad_ratio: float = 0.18) -> None:
    """待处理沙漏。"""
    from components.alm.support.color_utils import qcolor_from_css

    apply_icon_render_hints(painter)
    cx, cy, r = icon_geometry(rect, 0, pad_ratio=pad_ratio)
    pen = stroke_pen(qcolor_from_css(str(color)), max(1.2, r * 0.12))
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    top = cy - r * 0.78
    bot = cy + r * 0.78
    half = r * 0.62
    painter.drawLine(QPointF(cx - half, top), QPointF(cx + half, top))
    painter.drawLine(QPointF(cx - half, bot), QPointF(cx + half, bot))
    painter.drawLine(QPointF(cx - half, top), QPointF(cx, cy))
    painter.drawLine(QPointF(cx + half, top), QPointF(cx, cy))
    painter.drawLine(QPointF(cx - half, bot), QPointF(cx, cy))
    painter.drawLine(QPointF(cx + half, bot), QPointF(cx, cy))


def paint_flame_icon(painter: QPainter, rect, color, *, pad_ratio: float = 0.16) -> None:
    """高优先级火焰轮廓。"""
    from PyQt6.QtGui import QPainterPath

    from components.alm.support.color_utils import qcolor_from_css

    apply_icon_render_hints(painter)
    cx, cy, r = icon_geometry(rect, 0, pad_ratio=pad_ratio)
    pen = stroke_pen(qcolor_from_css(str(color)), max(1.2, r * 0.12))
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    path = QPainterPath()
    path.moveTo(cx, cy + r * 0.78)
    path.cubicTo(cx - r * 0.78, cy + r * 0.35, cx - r * 0.7, cy - r * 0.15, cx - r * 0.2, cy - r * 0.55)
    path.cubicTo(cx - r * 0.05, cy - r * 0.15, cx + r * 0.15, cy - r * 0.05, cx + r * 0.05, cy - r * 0.85)
    path.cubicTo(cx + r * 0.85, cy - r * 0.25, cx + r * 0.75, cy + r * 0.4, cx, cy + r * 0.78)
    painter.drawPath(path)

    inner = QPainterPath()
    inner.moveTo(cx, cy + r * 0.42)
    inner.cubicTo(cx - r * 0.32, cy + r * 0.15, cx - r * 0.18, cy - r * 0.05, cx, cy - r * 0.28)
    inner.cubicTo(cx + r * 0.28, cy - r * 0.02, cx + r * 0.28, cy + r * 0.18, cx, cy + r * 0.42)
    painter.drawPath(inner)


def paint_bug_icon(painter: QPainter, rect, color, *, pad_ratio: float = 0.18) -> None:
    """缺陷虫子轮廓。"""
    from components.alm.support.color_utils import qcolor_from_css

    apply_icon_render_hints(painter)
    cx, cy, r = icon_geometry(rect, 0, pad_ratio=pad_ratio)
    pen = stroke_pen(qcolor_from_css(str(color)), max(1.15, r * 0.11))
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    body = QRectF(cx - r * 0.42, cy - r * 0.28, r * 0.84, r * 0.95)
    painter.drawEllipse(body)
    painter.drawEllipse(QRectF(cx - r * 0.28, cy - r * 0.78, r * 0.56, r * 0.48))
    painter.drawLine(QPointF(cx, cy - r * 0.28), QPointF(cx, cy + r * 0.62))
    for y_off, x_span in ((-0.05, 0.72), (0.22, 0.78), (0.48, 0.62)):
        painter.drawLine(
            QPointF(cx - r * x_span, cy + r * y_off),
            QPointF(cx - r * 0.42, cy + r * y_off),
        )
        painter.drawLine(
            QPointF(cx + r * 0.42, cy + r * y_off),
            QPointF(cx + r * x_span, cy + r * y_off),
        )


def paint_chart_bars_icon(painter: QPainter, rect, color, *, pad_ratio: float = 0.18) -> None:
    """测试计划柱状图。"""
    from components.alm.support.color_utils import qcolor_from_css

    apply_icon_render_hints(painter)
    cx, cy, r = icon_geometry(rect, 0, pad_ratio=pad_ratio)
    pen = stroke_pen(qcolor_from_css(str(color)), max(1.3, r * 0.14))
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    base = cy + r * 0.7
    widths = (0.28, 0.5, 0.72)
    xs = (-0.55, -0.1, 0.35)
    for x_off, h in zip(xs, widths):
        x = cx + r * x_off
        painter.drawLine(QPointF(x, base), QPointF(x, base - r * h * 1.5))


def paint_flask_icon(painter: QPainter, rect, color, *, pad_ratio: float = 0.18) -> None:
    """测试用例烧瓶。"""
    from PyQt6.QtGui import QPainterPath

    from components.alm.support.color_utils import qcolor_from_css

    apply_icon_render_hints(painter)
    cx, cy, r = icon_geometry(rect, 0, pad_ratio=pad_ratio)
    pen = stroke_pen(qcolor_from_css(str(color)), max(1.2, r * 0.12))
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    path = QPainterPath()
    path.moveTo(cx - r * 0.28, cy - r * 0.78)
    path.lineTo(cx + r * 0.28, cy - r * 0.78)
    path.moveTo(cx - r * 0.16, cy - r * 0.78)
    path.lineTo(cx - r * 0.16, cy - r * 0.15)
    path.lineTo(cx - r * 0.62, cy + r * 0.72)
    path.lineTo(cx + r * 0.62, cy + r * 0.72)
    path.lineTo(cx + r * 0.16, cy - r * 0.15)
    path.lineTo(cx + r * 0.16, cy - r * 0.78)
    painter.drawPath(path)
    painter.drawLine(QPointF(cx - r * 0.42, cy + r * 0.28), QPointF(cx + r * 0.42, cy + r * 0.28))

