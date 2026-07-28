"""QTreeView/QTreeWidget 在启用 QSS 后需显式提供 branch 展开/收起图标。"""

from __future__ import annotations

import hashlib
import os

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QPainter, QPixmap, QPolygonF

from components.alm.support.color_utils import qcolor_from_css
from utils.path_manager import global_path_manager


def _qss_url(path: str) -> str:
    return os.path.abspath(path).replace("\\", "/")


def _branch_icon_cache_dir() -> str:
    root = os.path.join(global_path_manager.get_config_path(), "cache", "tree_branch")
    os.makedirs(root, exist_ok=True)
    return root


def _color_key(color_css: str) -> str:
    return hashlib.md5(str(color_css).encode("utf-8")).hexdigest()[:10]


def _render_branch_pixmap(*, expanded: bool, color_css: str, size: int = 16) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    color = qcolor_from_css(color_css)
    cx = size / 2.0
    cy = size / 2.0
    half = size * 0.17
    poly = QPolygonF()
    if expanded:
        poly.append(QPointF(cx - half * 1.4, cy - half * 0.65))
        poly.append(QPointF(cx + half * 1.4, cy - half * 0.65))
        poly.append(QPointF(cx, cy + half * 1.2))
    else:
        poly.append(QPointF(cx - half * 0.85, cy - half * 1.3))
        poly.append(QPointF(cx + half * 1.35, cy))
        poly.append(QPointF(cx - half * 0.85, cy + half * 1.3))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    painter.drawPolygon(poly)
    painter.end()
    return pixmap


def tree_branch_icon_paths(color_css: str, *, size: int = 16) -> tuple[str, str]:
    """返回 (closed, open) PNG 绝对路径，供 QSS url() 使用。"""
    key = _color_key(color_css)
    cache_dir = _branch_icon_cache_dir()
    closed_path = os.path.join(cache_dir, f"{key}_closed_{size}.png")
    open_path = os.path.join(cache_dir, f"{key}_open_{size}.png")
    if not os.path.isfile(closed_path):
        _render_branch_pixmap(expanded=False, color_css=color_css, size=size).save(closed_path, "PNG")
    if not os.path.isfile(open_path):
        _render_branch_pixmap(expanded=True, color_css=color_css, size=size).save(open_path, "PNG")
    return closed_path, open_path


def tree_branch_indicator_qss(*, selector: str, color_css: str, size: int = 16) -> str:
    closed_path, open_path = tree_branch_icon_paths(color_css, size=size)
    closed_url = _qss_url(closed_path)
    open_url = _qss_url(open_path)
    return f"""
{selector}:has-children:!has-siblings:closed,
{selector}:closed:has-children:has-siblings {{
    border-image: none;
    image: url("{closed_url}");
    width: {size}px;
    height: {size}px;
}}
{selector}:open:has-children:!has-siblings,
{selector}:open:has-children:has-siblings {{
    border-image: none;
    image: url("{open_url}");
    width: {size}px;
    height: {size}px;
}}
"""
