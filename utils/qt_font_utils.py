"""Qt 字体辅助：避免 Windows 等平台默认 QFont pointSize=-1 触发 QFont::setPointSize 警告。"""

from __future__ import annotations

from PyQt6.QtGui import QFont


def ensure_positive_point_size(font: QFont, default_pt: int = 10) -> QFont:
    """返回带合法字号度量的字体副本（point 或 pixel 至少一种为正）。

    Windows 等平台默认 QFont 常为 pointSize=-1 / pointSizeF()<=0，直接用于
    QFontMetrics、setBold 等会触发「QFont::setPointSize: Point size <= 0 (-1)」。
    统一落到显式 point 或 pixel，避免依赖未解析的系统字体度量。
    """
    out = QFont(font)
    pt_f = float(out.pointSizeF())
    if pt_f > 0:
        out.setPointSize(max(1, int(round(pt_f))))
        return out
    pt_i = int(out.pointSize())
    if pt_i > 0:
        out.setPointSize(max(1, pt_i))
        return out
    px = int(out.pixelSize())
    if px > 0:
        out.setPixelSize(max(px, default_pt))
        return out
    out.setPointSize(max(1, default_pt))
    return out


def bold_header_font_for_widget(widget, min_pt: int = 11, fallback_pt: int = 15) -> QFont:
    """为 QHeaderView 构造粗体字体：不继承「仅 pointSize=-1」的无效度量，再 setBold。"""
    base = QFont(widget.font())
    family = (base.family() or "").strip() or QFont().defaultFamily()
    header = QFont(family)
    pt = base.pointSizeF()
    if pt > 0:
        target = max(pt, float(min_pt)) + 2.0
        header.setPointSize(max(int(round(target)), 1))
    else:
        px = base.pixelSize()
        if px > 0:
            header.setPixelSize(max(min_pt, px + 2))
        else:
            header.setPointSize(fallback_pt)
    header.setBold(True)
    return header
