"""Shared labeled filter field group + section separator for ALM/BI toolbars."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QWidget

DEFAULT_FILTER_LABEL_WIDTH = 48
DEFAULT_FILTER_GROUP_SPACING = 4
DEFAULT_SEPARATOR_WIDTH = 12


def build_filter_section_separator(*, width: int = DEFAULT_SEPARATOR_WIDTH) -> QLabel:
    separator = QLabel("|")
    separator.setObjectName("AlmFilterSectionSeparator")
    separator.setAlignment(Qt.AlignmentFlag.AlignCenter)
    separator.setFixedWidth(max(8, int(width)))
    return separator


def build_filter_field_group(
    label_text: str,
    control: QWidget,
    *,
    label_width: int = DEFAULT_FILTER_LABEL_WIDTH,
    spacing: int = DEFAULT_FILTER_GROUP_SPACING,
    object_name: str = "BiFilterFieldGroup",
) -> QWidget:
    host = QWidget()
    host.setObjectName(object_name)
    host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    layout = QHBoxLayout(host)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(max(0, int(spacing)))
    label = QLabel(label_text)
    label.setObjectName("AlmFilterFieldLabel")
    label.setFixedWidth(max(12, int(label_width)))
    label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    layout.addWidget(label, 0, Qt.AlignmentFlag.AlignVCenter)
    layout.addWidget(control, 1)
    return host
