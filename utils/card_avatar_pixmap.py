"""Load device-card avatar images (SVG / raster) into rounded QPixmaps."""

from __future__ import annotations

import os

from PyQt6.QtCore import QRect, QRectF, QSize, Qt
from PyQt6.QtGui import QImage, QPainter, QPainterPath, QPixmap

# 忽略近透明噪点；装入格子时留 1px，避免圆角裁到设备边缘
_ALPHA_THRESHOLD = 8
_FIT_MARGIN_PX = 1


def load_avatar_pixmap(path: str, size: int = 40, radius: int = 8) -> QPixmap:
    """Load image at path and return a rounded pixmap of ``size``×``size``.

    Raster assets are trimmed to the opaque content bbox, then scaled with
    KeepAspectRatio so the device fills the tile without cropping the body.
    """
    size = max(16, int(size))
    radius = max(0, min(int(radius), size // 2))
    src = _load_source_pixmap(path, size)
    if src.isNull():
        src = QPixmap(size, size)
        src.fill(Qt.GlobalColor.transparent)
    return _round_pixmap(src, size, radius)


def _load_source_pixmap(path: str, size: int) -> QPixmap:
    if not path or not os.path.isfile(path):
        return QPixmap()
    ext = os.path.splitext(path)[1].lower()
    if ext == ".svg":
        try:
            from PyQt6.QtSvg import QSvgRenderer

            renderer = QSvgRenderer(path)
            if not renderer.isValid():
                return QPixmap()
            # SVG：按 viewBox 宽高比 contain，不拉伸变形
            vb = renderer.viewBoxF()
            if vb.width() > 0 and vb.height() > 0:
                fit = _fit_size(vb.width(), vb.height(), size)
            else:
                fit = QSize(size, size)
            pm = QPixmap(size, size)
            pm.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pm)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            x = (size - fit.width()) // 2
            y = (size - fit.height()) // 2
            renderer.render(painter, QRectF(x, y, fit.width(), fit.height()))
            painter.end()
            return pm
        except Exception:
            return QPixmap()

    pm = QPixmap(path)
    if pm.isNull():
        return QPixmap()
    pm = _trim_transparent_margins(pm)
    if pm.isNull():
        return QPixmap()
    # 等比放入正方形（contain），透明留白；先 trim 后设备本体可尽量填满格子
    fit = max(1, size - 2 * _FIT_MARGIN_PX)
    scaled = pm.scaled(
        QSize(fit, fit),
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    out = QPixmap(size, size)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.drawPixmap(
        (size - scaled.width()) // 2,
        (size - scaled.height()) // 2,
        scaled,
    )
    painter.end()
    return out


def _fit_size(src_w: float, src_h: float, box: int) -> QSize:
    """Contain ``src`` into ``box``×``box``."""
    box = max(1, int(box))
    if src_w <= 0 or src_h <= 0:
        return QSize(box, box)
    scale = min(box / src_w, box / src_h)
    return QSize(max(1, int(src_w * scale)), max(1, int(src_h * scale)))


def _opaque_bounding_rect(image: QImage) -> QRect:
    """Bounding rect of pixels with alpha above threshold; empty if none."""
    if image.isNull():
        return QRect()
    img = image
    if img.format() != QImage.Format.Format_ARGB32 and img.format() != QImage.Format.Format_ARGB32_Premultiplied:
        img = img.convertToFormat(QImage.Format.Format_ARGB32)
    w, h = img.width(), img.height()
    if w <= 0 or h <= 0:
        return QRect()
    thr = _ALPHA_THRESHOLD
    bpl = img.bytesPerLine()
    # ARGB32 little-endian: B,G,R,A per pixel
    ptr = img.constBits()
    nbytes = h * bpl
    try:
        ptr.setsize(nbytes)
    except Exception:
        pass
    try:
        mv = memoryview(ptr).cast("B")
    except (TypeError, IndexError, ValueError):
        mv = memoryview(bytes(ptr[:nbytes]))

    def _row_has_opaque(y: int) -> bool:
        base = y * bpl
        for i in range(3, w * 4, 4):
            if mv[base + i] > thr:
                return True
        return False

    def _col_has_opaque(x: int, y0: int, y1: int) -> bool:
        off = x * 4 + 3
        for y in range(y0, y1 + 1):
            if mv[y * bpl + off] > thr:
                return True
        return False

    min_y = 0
    while min_y < h and not _row_has_opaque(min_y):
        min_y += 1
    if min_y >= h:
        return QRect()
    max_y = h - 1
    while max_y > min_y and not _row_has_opaque(max_y):
        max_y -= 1
    min_x = 0
    while min_x < w and not _col_has_opaque(min_x, min_y, max_y):
        min_x += 1
    max_x = w - 1
    while max_x > min_x and not _col_has_opaque(max_x, min_y, max_y):
        max_x -= 1
    return QRect(min_x, min_y, max_x - min_x + 1, max_y - min_y + 1)


def _trim_transparent_margins(pm: QPixmap) -> QPixmap:
    """Crop to opaque content so large transparent padding does not shrink the device."""
    if pm.isNull():
        return pm
    rect = _opaque_bounding_rect(pm.toImage())
    if rect.isEmpty():
        return pm
    if rect.width() >= pm.width() and rect.height() >= pm.height():
        return pm
    # 略扩 1px，避免抗锯齿边缘被切掉
    rect = rect.adjusted(-1, -1, 1, 1).intersected(QRect(0, 0, pm.width(), pm.height()))
    return pm.copy(rect)


def _round_pixmap(src: QPixmap, size: int, radius: int) -> QPixmap:
    out = QPixmap(size, size)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), radius, radius)
    painter.setClipPath(path)
    if not src.isNull():
        painter.drawPixmap(0, 0, src)
    painter.end()
    return out
