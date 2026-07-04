"""Other-page empty state (default MQTT icon + caption)."""

from __future__ import annotations

import os

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget
from PyQt6.QtSvgWidgets import QSvgWidget

from utils.left_container.layout_constants import PAGE_TABLE_PAD_H
from utils.path_manager import global_path_manager
from utils.svg_theme import load_themed_svg_widget
from utils.theme_styles import apply_themed_style


class PageEmptyStateWidget(QWidget):
    """空状态容器：主题切换时刷新 SVG 与注册表样式。"""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("PageEmptyState")
        self.setStyleSheet("background: transparent;")
        self._svg_widget: QSvgWidget | None = None
        self._icon_path: str | None = None

    def set_svg_icon(self, svg_widget: QSvgWidget, icon_path: str) -> None:
        self._svg_widget = svg_widget
        self._icon_path = icon_path

    def apply_theme(self) -> None:
        from utils.theme_styles import _refresh_themed_registry

        _refresh_themed_registry(self)
        if self._svg_widget is not None and self._icon_path:
            load_themed_svg_widget(self._svg_widget, self._icon_path)


def build_page_empty_state(parent: QWidget) -> PageEmptyStateWidget:
    """Build centered empty-state widget for an other/MQTT tab page."""
    icon_container = PageEmptyStateWidget(parent)

    icon_v_layout = QVBoxLayout(icon_container)
    icon_v_layout.setContentsMargins(0, 0, 0, 0)
    icon_v_layout.setSpacing(0)
    icon_v_layout.addStretch(1)

    icon_h_layout = QHBoxLayout()
    icon_h_layout.setContentsMargins(0, 0, 0, 0)
    icon_h_layout.setSpacing(0)
    icon_h_layout.addStretch(1)

    icon_path = global_path_manager.get_icon_path("MQTTnull.svg")
    if os.path.exists(icon_path):
        svg_widget = QSvgWidget(icon_container)
        svg_widget.setObjectName("PageEmptyStateIcon")
        svg_widget.setProperty("icon_path", icon_path)
        svg_widget.setFixedSize(70, 70)
        load_themed_svg_widget(svg_widget, icon_path)
        icon_container.set_svg_icon(svg_widget, icon_path)
        icon_h_layout.addWidget(svg_widget, 0, Qt.AlignmentFlag.AlignCenter)
    else:
        icon_label = QLabel("MQTTnull", icon_container)
        icon_label.setObjectName("PageEmptyStateFallback")
        apply_themed_style(icon_label, "page_empty_state_fallback")
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_h_layout.addWidget(icon_label)

    icon_h_layout.addStretch(1)

    icon_text_layout = QVBoxLayout()
    icon_text_layout.setContentsMargins(PAGE_TABLE_PAD_H, 0, PAGE_TABLE_PAD_H, 0)
    icon_text_layout.setSpacing(16)
    icon_text_layout.addLayout(icon_h_layout)

    text_label = QLabel("专为泰无界的 MQTT 消息进行的专属适配", icon_container)
    text_label.setObjectName("PageEmptyStateCaption")
    apply_themed_style(text_label, "page_empty_state_caption")
    text_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    text_label.setWordWrap(True)
    icon_text_layout.addWidget(text_label)

    icon_v_layout.addLayout(icon_text_layout)
    icon_v_layout.addStretch(1)
    icon_container.setLayout(icon_v_layout)
    return icon_container


def attach_empty_state(other_page) -> None:
    """Replace other_page content with the default empty state."""
    other_page.clear_content()
    other_page.layout.addWidget(build_page_empty_state(other_page))
