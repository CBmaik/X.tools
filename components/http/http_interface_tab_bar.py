from PyQt6.QtWidgets import QTabBar
from PyQt6.QtGui import QPainter, QColor, QFont


class HttpInterfaceTabBar(QTabBar):
    """HTTP 接口 Tab 栏，在相邻标签之间绘制 | 分隔符。"""

    SEPARATOR_TEXT = "|"
    SEPARATOR_COLOR = QColor(255, 255, 255, 28)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDocumentMode(True)
        self.setExpanding(False)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.count() < 2:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        font = QFont(self.font())
        font.setPixelSize(12)
        painter.setFont(font)
        painter.setPen(self.SEPARATOR_COLOR)

        metrics = painter.fontMetrics()
        sep_w = metrics.horizontalAdvance(self.SEPARATOR_TEXT)
        baseline_y = (self.height() + metrics.ascent()) // 2 - 1

        for i in range(self.count() - 1):
            left_rect = self.tabRect(i)
            right_rect = self.tabRect(i + 1)
            if not left_rect.isValid() or not right_rect.isValid():
                continue
            x = (left_rect.right() + right_rect.left() - sep_w) // 2
            painter.drawText(x, baseline_y, self.SEPARATOR_TEXT)

        painter.end()

    def tabInserted(self, index):
        super().tabInserted(index)
        self.update()

    def tabRemoved(self, index):
        super().tabRemoved(index)
        self.update()
