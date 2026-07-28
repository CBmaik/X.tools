"""应用悬停提示配色 — 全局唯一来源。

修改 ``hover_tooltip_palette`` 即可同步影响：
  - 控件 setToolTip 圆角悬停
  - 表格省略单元格悬停
  - 大文本/日志悬停浮层
"""

from __future__ import annotations

from PyQt6.QtGui import QColor


def hover_tooltip_palette() -> tuple[QColor, QColor, str]:
    """返回 (背景色, 边框色, 文字 CSS 颜色)。

    与窗口主题反色，保证在列表/页面背景上清晰可辨。
    """
    from utils.theme_palette import is_app_dark

    if is_app_dark():
        return (
            QColor(255, 255, 255, 248),
            QColor(0, 0, 0, 28),
            "rgba(28, 36, 35, 0.94)",
        )
    return (
        QColor(28, 36, 35, 248),
        QColor(255, 255, 255, 30),
        "rgba(242, 244, 247, 0.96)",
    )
