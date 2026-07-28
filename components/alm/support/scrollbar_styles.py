"""公共滚动条：QSS 固定最大占位，避免悬停改变布局导致抖动；视觉缩放由自绘完成。"""

from __future__ import annotations

from components.alm.support.color_utils import qss_color
from components.alm.theme_bridge import ThemeTokens, tokens_for_theme

VERT_WIDTH = 8
VERT_WIDTH_EXPANDED = 12

PUBLIC_SCROLL_AREA_STYLE = """
QScrollArea {
    background: transparent;
    border: none;
}
QScrollArea > QWidget > QWidget {
    background: transparent;
}
QAbstractScrollArea::corner {
    background: transparent;
    border: none;
}
"""

_SCROLLBAR_LAYOUT_QSS = """
QScrollBar {{
    background: transparent;
    border: none;
}}
QScrollBar::add-line, QScrollBar::sub-line,
QScrollBar::add-page, QScrollBar::sub-page {{
    background: transparent;
    border: none;
    width: 0;
    height: 0;
    margin: 0;
}}
QScrollBar:vertical {{
    width: {vert_w_exp}px;
    margin: 8px 3px 8px 2px;
}}
QScrollBar:horizontal {{
    height: {vert_w_exp}px;
    margin: 2px 8px 3px 8px;
}}
"""


def get_scroll_area_corner_style(tokens: ThemeTokens | str | None = None, *, table_viewport: bool = False) -> str:
    """横纵滚动条交汇处：与视口/容器同色，避免出现默认方格块。"""
    t = tokens_for_theme(tokens)
    bg = qss_color(t.alm_table_bg if table_viewport else t.left_container_bg)
    return f"""
QAbstractScrollArea::corner {{
    background-color: {bg};
    border: none;
}}
"""


def get_public_scrollbar_style(tokens: ThemeTokens | str | None = None) -> str:
    """返回滚动条布局样式（尺寸恒定，悬停不改变占位）。"""
    _ = tokens
    return _SCROLLBAR_LAYOUT_QSS.format(
        vert_w_exp=VERT_WIDTH_EXPANDED,
    )
