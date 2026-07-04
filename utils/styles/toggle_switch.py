"""QSS styles: toggle_switch.

注意：以下为基础（深色）样式，浅色模式由 light_patches.py 自动补丁切换。
开关组件使用绿色作为激活状态色，与主色调一致。
"""

from __future__ import annotations


def build_styles(*, down_arrow_path: str, calendar_path: str) -> dict[str, str]:
    down_arrow_path = down_arrow_path.replace("\\", "/")
    return {
            'default': """QWidget {
    background: transparent;
    border: none;
}""",
        }
