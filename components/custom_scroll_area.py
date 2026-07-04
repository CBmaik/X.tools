from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QScrollArea, QWidget

from components.custom_scrollbar import CustomScrollBar
from utils.scrollbar_helper import (
    cleanup_custom_scrollbars,
    install_custom_scrollbars,
    suppress_related_scrollbars,
    suppress_scroll_area_corner,
)
from utils.scrollbar_styles import PUBLIC_SCROLL_AREA_STYLE


class CustomScrollArea(QScrollArea):
    """自定义滚动区域：透明背景 + 胶囊圆角滚动条。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        install_custom_scrollbars(self)
        suppress_scroll_area_corner(self)
        self.apply_theme()

    @property
    def vertical_scrollbar(self):
        return getattr(self, "_custom_vertical_scrollbar", None) or self.verticalScrollBar()

    @property
    def horizontal_scrollbar(self):
        return getattr(self, "_custom_horizontal_scrollbar", None) or self.horizontalScrollBar()

    def apply_theme(self) -> None:
        self.setStyleSheet(PUBLIC_SCROLL_AREA_STYLE)
        for bar in (self.vertical_scrollbar, self.horizontal_scrollbar):
            if isinstance(bar, CustomScrollBar):
                bar.apply_theme_style()
        suppress_related_scrollbars(self)

    def setWidget(self, widget: QWidget) -> None:
        super().setWidget(widget)

    def closeEvent(self, event) -> None:
        cleanup_custom_scrollbars(self)
        super().closeEvent(event)
