"""QSS styles: form — 无边框输入，聚焦用面色区分。"""

from __future__ import annotations

from utils.design_tokens import color, font_stack, input_border_default, input_border_focus, primary_rgba, radius
from utils.surface_styles import flat_combo_stylesheet, flat_input_stylesheet


def build_styles(*, down_arrow_path: str, calendar_path: str) -> dict[str, str]:
    down_arrow_path = down_arrow_path.replace("\\", "/")
    fg = color("foreground", dark=True)
    elevated = color("surface-elevated", dark=True)
    primary = color("primary", dark=True)
    primary_hover = color("primary-hover", dark=True)
    on_primary = color("on-primary", dark=True)
    input_bg = color("input-bg", dark=True)
    focus_bg = color("focus-ring-bg", dark=True)
    r = radius("sm")
    sel = primary_rgba(0.25, dark=True)
    return {
        "label": f"color: {fg}; font-size: 14px; background: transparent; font-family: {font_stack('ui')};",
        "input": f"""background: {input_bg};
color: {fg};
border: {input_border_default(dark=True)};
border-radius: {r}px;
padding: 5px;""",
        "combo_box": flat_combo_stylesheet(down_arrow_path=down_arrow_path, dark=True),
        "http": flat_combo_stylesheet(
            down_arrow_path=down_arrow_path,
            dark=True,
            padding="5px 32px 5px 10px",
        ),
        "button": f"""QPushButton {{
                background: {primary};
                color: {on_primary};
                border: none;
                border-radius: {r}px;
                padding: 8px 16px;
                font-size: 14px;
                font-weight: 600;
                font-family: {font_stack('ui')};
            }}
            QPushButton:pressed {{
                background: {primary_hover};
            }}
            QPushButton:focus {{
                outline: none;
            }}
            QPushButton:focus-visible {{
                outline: none;
                background: {primary_hover};
            }}
            QPushButton:hover {{
                background: {primary_hover};
            }}""",
        "detail_edit_primary": f"""
                QPushButton {{
                    background-color: {primary};
                    color: {on_primary};
                    border: none;
                    border-radius: {r}px;
                    padding: 8px 16px;
                    font-size: 14px;
                    font-weight: 600;
                }}
                QPushButton:hover {{
                    background-color: {primary_hover};
                }}
                QPushButton:pressed {{
                    background-color: {color('primary-hover', dark=True)};
                }}
            """,
        "detail_edit_secondary": f"""
                QPushButton {{
                    background-color: {elevated};
                    color: {fg};
                    border: none;
                    border-radius: {r}px;
                    padding: 8px 16px;
                    font-size: 14px;
                    font-weight: 500;
                }}
                QPushButton:hover {{
                    background-color: {input_bg};
                }}
                QPushButton:pressed {{
                    background-color: {color('input-bg-hover', dark=True)};
                }}
            """,
        "detail_close": f"""
                QPushButton {{
                    background-color: transparent;
                    color: {color('muted', dark=True)};
                    border: none;
                    border-radius: {r}px;
                    padding: 8px 16px;
                    font-size: 14px;
                }}
                QPushButton:hover {{
                    color: {fg};
                    background-color: {elevated};
                }}
                QPushButton:pressed {{
                    background-color: {input_bg};
                }}
            """,
        "fields": flat_input_stylesheet(dark=True),
    }
