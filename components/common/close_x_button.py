"""关闭/清空用 × 按钮：自绘几何叉号，保证在圆形/方形按钮内真正居中。

QPushButton 对「×」字形按基线排版，再叠加非对称 padding 时会偏下/偏右。
本控件清空样式绘制中的文字，用两条对角线绘制，颜色仍跟随 QSS ``color``。
"""

from __future__ import annotations

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QPainter, QPaintEvent, QPalette, QPen
from PyQt6.QtWidgets import QPushButton, QStyle, QStyleOptionButton, QWidget

# 保留文本供无障碍/测试读取；实际绘制不依赖字形度量
CLOSE_X_GLYPH = "\u00d7"


class CloseXButton(QPushButton):
    """几何 × 关闭按钮（上下左右居中）。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(CLOSE_X_GLYPH, parent)
        self.setFlat(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event: QPaintEvent) -> None:
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        opt.text = ""

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.style().drawControl(
            QStyle.ControlElement.CE_PushButton, opt, painter, self
        )

        color = opt.palette.color(QPalette.ColorRole.ButtonText)
        if not self.isEnabled():
            color.setAlpha(max(70, color.alpha() // 2))

        side = float(min(opt.rect.width(), opt.rect.height()))
        if side <= 0:
            return

        half = max(3.0, side * 0.22)
        cx = opt.rect.x() + opt.rect.width() / 2.0
        cy = opt.rect.y() + opt.rect.height() / 2.0

        pen = QPen(color)
        pen.setWidthF(max(1.35, side * 0.075))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawLine(QPointF(cx - half, cy - half), QPointF(cx + half, cy + half))
        painter.drawLine(QPointF(cx + half, cy - half), QPointF(cx - half, cy + half))


def close_x_centering_qss() -> str:
    """供关闭/清空类 QPushButton 共用的居中规则（无非对称 padding）。"""
    return "padding: 0; margin: 0; text-align: center;"
