"""应用图标加载：拒绝全透明 PNG，回退 ICO。"""
from __future__ import annotations

import os

from PyQt6.QtGui import QIcon, QPixmap


def _has_visible_pixels(pixmap: QPixmap) -> bool:
    if pixmap is None or pixmap.isNull():
        return False
    try:
        image = pixmap.toImage()
        if image.isNull():
            return False
        w, h = image.width(), image.height()
        for x in range(0, w, max(1, w // 12)):
            for y in range(0, h, max(1, h // 12)):
                if image.pixelColor(x, y).alpha() > 16:
                    return True
        return image.pixelColor(w // 2, h // 2).alpha() > 16
    except Exception:
        return not pixmap.isNull()


def load_app_icon() -> QIcon:
    """从资源加载可用的应用图标（PNG 优先，空图则 ICO）。"""
    candidates: list[str] = []
    try:
        from utils.path_manager import global_path_manager

        candidates.append(global_path_manager.get_resource_path("creatives/X.tools.png"))
        candidates.append(global_path_manager.get_resource_path("creatives/X.tools.ico"))
    except Exception:
        pass
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.abspath(os.path.join(here, ".."))
    candidates.extend(
        [
            os.path.join(root, "creatives", "X.tools.png"),
            os.path.join(root, "creatives", "X.tools.ico"),
        ]
    )

    seen: set[str] = set()
    for path in candidates:
        if not path:
            continue
        key = os.path.normcase(os.path.abspath(path))
        if key in seen or not os.path.isfile(path):
            continue
        seen.add(key)
        pixmap = QPixmap(path)
        if _has_visible_pixels(pixmap):
            icon = QIcon()
            icon.addPixmap(pixmap)
            return icon
    return QIcon()
