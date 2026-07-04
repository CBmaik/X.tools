"""测点表格复选框指示器：QSS 与 Delegate 共用同一套视觉规范。"""
from __future__ import annotations

from PyQt6.QtCore import Qt, QRectF
from PyQt6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen

CHECKBOX_INDICATOR_SIZE = 15

# 与 X.tools 主色 #0D9488 / rgba(13, 148, 136) 一致
_ACCENT = QColor(13, 148, 136)
_ACCENT_DARK = QColor(15, 118, 110)
_CHECK = QColor(255, 255, 255, 245)

_CHECKMARK_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="15" height="15" viewBox="0 0 15 15">'
    '<path d="M3.2 7.6 L6.1 10.3 L11.8 4.5" stroke="rgba(255,255,255,0.96)" '
    'stroke-width="1.55" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    '</svg>'
)


_CHECKBOX_INDICATOR_HOVER = """
    border: 1px solid rgba(13, 148, 136, 0.52);
    background: rgba(13, 148, 136, 0.07);
"""

_CHECKBOX_INDICATOR_PRESSED = """
    border: 1px solid rgba(13, 148, 136, 0.72);
    background: rgba(13, 148, 136, 0.13);
"""

_CHECKBOX_INDICATOR_CHECKED = f"""
    border: 1px solid rgba(13, 148, 136, 0.90);
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(13, 148, 136, 0.94), stop:1 rgba(15, 118, 110, 0.97));
    image: url('data:image/svg+xml;utf8,{_CHECKMARK_SVG}');
"""


def _indicator_base_qss() -> str:
    from utils.theme_palette import is_app_dark

    if is_app_dark():
        border = "rgba(255, 255, 255, 0.20)"
        background = "rgba(255, 255, 255, 0.025)"
        disabled_bg = "rgba(255, 255, 255, 0.015)"
    else:
        border = "rgba(0, 0, 0, 0.18)"
        background = "rgba(0, 0, 0, 0.04)"
        disabled_bg = "rgba(0, 0, 0, 0.03)"
    return f"""
    width: {CHECKBOX_INDICATOR_SIZE}px;
    height: {CHECKBOX_INDICATOR_SIZE}px;
    border: 1px solid {border};
    border-radius: 3px;
    background: {background};
"""


def checkbox_stylesheet() -> str:
    base = _indicator_base_qss()
    from utils.theme_palette import is_app_dark

    disabled_bg = "rgba(255, 255, 255, 0.015)" if is_app_dark() else "rgba(0, 0, 0, 0.03)"
    return f"""QCheckBox {{
    spacing: 0;
    margin: 0;
    padding: 0;
}}
QCheckBox::indicator {{
    {base}
}}
QCheckBox::indicator:hover {{
    {_CHECKBOX_INDICATOR_HOVER}
}}
QCheckBox::indicator:pressed {{
    {_CHECKBOX_INDICATOR_PRESSED}
}}
QCheckBox::indicator:checked {{
    {_CHECKBOX_INDICATOR_CHECKED}
}}
QCheckBox:disabled {{
    color: rgba(102, 102, 102, 0.3);
}}
QCheckBox::indicator:disabled {{
    border: 1px solid rgba(102, 102, 102, 0.30);
    background: {disabled_bg};
}}
QCheckBox::indicator:disabled:checked {{
    border: 1px solid rgba(102, 102, 102, 0.45);
    background: rgba(102, 102, 102, 0.50);
    image: url('data:image/svg+xml;utf8,{_CHECKMARK_SVG}');
}}"""


def table_view_checkbox_indicator_qss() -> str:
    base = _indicator_base_qss()
    return f"""
QTableView::indicator {{
    {base}
}}
QTableView::indicator:hover {{
    {_CHECKBOX_INDICATOR_HOVER}
}}
QTableView::indicator:pressed {{
    {_CHECKBOX_INDICATOR_PRESSED}
}}
QTableView::indicator:checked {{
    {_CHECKBOX_INDICATOR_CHECKED}
}}
"""


CHECKBOX_STYLE = checkbox_stylesheet()
TABLE_VIEW_CHECKBOX_INDICATOR_QSS = table_view_checkbox_indicator_qss()


def _indicator_rect(cell_rect, size: int = CHECKBOX_INDICATOR_SIZE) -> QRectF:
    x = cell_rect.x() + (cell_rect.width() - size) / 2.0
    y = cell_rect.y() + (cell_rect.height() - size) / 2.0
    return QRectF(x + 0.5, y + 0.5, size - 1.0, size - 1.0)


def _draw_checkmark(painter: QPainter, rect: QRectF) -> None:
    path = QPainterPath()
    w, h = rect.width(), rect.height()
    path.moveTo(rect.left() + w * 0.18, rect.top() + h * 0.52)
    path.lineTo(rect.left() + w * 0.40, rect.top() + h * 0.74)
    path.lineTo(rect.left() + w * 0.82, rect.top() + h * 0.28)
    pen = QPen(_CHECK, 1.55, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(path)


def _draw_partial_mark(painter: QPainter, rect: QRectF) -> None:
    pen = QPen(_CHECK, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    cx = rect.center().x()
    cy = rect.center().y()
    half = rect.width() * 0.22
    painter.drawLine(int(cx - half), int(cy), int(cx + half), int(cy))


def paint_checkbox_indicator(
    painter: QPainter,
    cell_rect,
    check_state: Qt.CheckState,
    *,
    hover: bool = False,
    pressed: bool = False,
    enabled: bool = True,
    size: int = CHECKBOX_INDICATOR_SIZE,
) -> None:
    """在单元格区域内绘制复选框指示器（供 Delegate 使用）。"""
    box = _indicator_rect(cell_rect, size)
    radius = 3.0

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    if not enabled:
        border = QColor(102, 102, 102, 77)
        fill = QColor(255, 255, 255, 4)
        if check_state != Qt.CheckState.Unchecked:
            border = QColor(102, 102, 102, 115)
            fill = QColor(102, 102, 102, 128)
        painter.setPen(QPen(border, 1.0))
        painter.setBrush(QBrush(fill))
        painter.drawRoundedRect(box, radius, radius)
        if check_state == Qt.CheckState.Checked:
            _draw_checkmark(painter, box)
        elif check_state == Qt.CheckState.PartiallyChecked:
            _draw_partial_mark(painter, box)
        painter.restore()
        return

    checked = check_state == Qt.CheckState.Checked
    partial = check_state == Qt.CheckState.PartiallyChecked

    if checked or partial:
        grad = QLinearGradient(box.topLeft(), box.bottomLeft())
        grad.setColorAt(0.0, QColor(13, 148, 136, 240))
        grad.setColorAt(1.0, _ACCENT_DARK)
        border = QColor(13, 148, 136, 230)
        painter.setPen(QPen(border, 1.0))
        painter.setBrush(QBrush(grad))
    elif pressed:
        painter.setPen(QPen(QColor(13, 148, 136, 185), 1.0))
        painter.setBrush(QBrush(QColor(13, 148, 136, 33)))
    elif hover:
        painter.setPen(QPen(QColor(13, 148, 136, 133), 1.0))
        painter.setBrush(QBrush(QColor(13, 148, 136, 18)))
    else:
        from utils.theme_palette import is_app_dark

        if is_app_dark():
            painter.setPen(QPen(QColor(255, 255, 255, 51), 1.0))
            painter.setBrush(QBrush(QColor(255, 255, 255, 6)))
        else:
            painter.setPen(QPen(QColor(0, 0, 0, 46), 1.0))
            painter.setBrush(QBrush(QColor(0, 0, 0, 10)))

    painter.drawRoundedRect(box, radius, radius)

    if checked:
        _draw_checkmark(painter, box)
    elif partial:
        _draw_partial_mark(painter, box)

    painter.restore()
