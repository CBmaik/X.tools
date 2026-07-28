from __future__ import annotations

from collections.abc import Iterable

from PyQt6.QtGui import QFontMetrics
from PyQt6.QtWidgets import QMenu, QStyleFactory

from utils.qt_font_utils import ensure_positive_point_size


def install_fusion_menu_style(menu: QMenu) -> None:
    """Use Fusion so stylesheet metrics stay stable across Windows themes."""
    fusion = QStyleFactory.create("Fusion")
    if fusion is not None:
        menu.setStyle(fusion)
    menu.setTearOffEnabled(False)


def menu_width_for_texts(menu: QMenu, texts: Iterable[str], *, default: int = 140) -> int:
    items = [str(text) for text in texts]
    if not items:
        return default
    font = ensure_positive_point_size(menu.font(), default_pt=14)
    font.setPointSize(14)
    metrics = QFontMetrics(font)
    max_width = max(metrics.horizontalAdvance(text) for text in items)
    return max(120, max_width + 56)