"""自绘圆角投影：供主窗口 / 弹窗壳层共用（无 QGraphicsDropShadowEffect）。"""

from __future__ import annotations

from typing import Mapping

from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QPainter, QPainterPath


def paint_rounded_drop_shadow(
    painter: QPainter,
    content_rect: QRectF,
    radius: float,
    spec: Mapping[str, int],
) -> int:
    """在 content_rect 外侧绘制分层软阴影，返回实际层数。

    阴影严格限制在 content_rect 外扩 pad 的包围盒内，避免 offset 画出控件。
    """
    pad = max(0, int(spec.get("pad", 0)))
    steps = max(1, min(8, int(spec.get("blur_steps", 6))))
    offset_y = int(spec.get("offset_y", 0))
    peak_alpha = max(0, min(255, int(spec.get("alpha", 50))))
    if pad <= 0 or peak_alpha <= 0:
        return 0

    # 外包围盒 = content 外扩 pad；所有层必须落在此内
    outer = QRectF(content_rect).adjusted(-pad, -pad, pad, pad)
    painter.save()
    try:
        painter.setClipRect(outer)

        painted = 0
        # 下偏移不超过剩余底边空隙，防止阴影「探出」控件外
        max_oy = max(0.0, min(float(offset_y), float(pad) * 0.45))
        for i in range(steps):
            t = (i + 1) / steps
            # 收敛：最大外扩约 0.85*pad，比满 pad 更贴内容
            spread = pad * 0.85 * (1.0 - t)
            falloff = t * (1.0 - t) * 4.0
            alpha = int(peak_alpha * (0.25 + 0.55 * falloff) * t / steps * 1.6)
            alpha = max(0, min(255, alpha))
            if alpha <= 0:
                continue
            r = QRectF(content_rect)
            dy = max_oy * t
            r.adjust(-spread, -spread + dy, spread, spread + dy)
            # 夹紧到 outer，杜绝任何像素越界
            if r.left() < outer.left():
                r.setLeft(outer.left())
            if r.top() < outer.top():
                r.setTop(outer.top())
            if r.right() > outer.right():
                r.setRight(outer.right())
            if r.bottom() > outer.bottom():
                r.setBottom(outer.bottom())
            path = QPainterPath()
            rr = max(0.0, float(radius) + spread * 0.25)
            path.addRoundedRect(r, rr, rr)
            painter.fillPath(path, QColor(0, 0, 0, alpha))
            painted += 1
        return painted
    finally:
        painter.restore()
