from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap

from utils.path_manager import global_path_manager


XIAOTAI_MASCOT_FILE = "xiaotai_mascot.png"


def get_xiaotai_mascot_path() -> str:
    return global_path_manager.get_icon_path(XIAOTAI_MASCOT_FILE)


def load_xiaotai_mascot_pixmap(
    max_width: int,
    max_height: int,
    *,
    path: str | None = None,
) -> QPixmap:
    pixmap = QPixmap(path or get_xiaotai_mascot_path())
    if pixmap.isNull():
        return QPixmap()
    return pixmap.scaled(
        max_width,
        max_height,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
