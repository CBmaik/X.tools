"""QSS styles: publish_control — 无边框分区。"""

from __future__ import annotations

from utils.design_tokens import color, font_stack, input_border_default, input_border_focus, radius


def build_styles(*, down_arrow_path: str, calendar_path: str) -> dict[str, str]:
    down_arrow_path = down_arrow_path.replace("\\", "/")
    fg = color("foreground", dark=True)
    muted = color("muted", dark=True)
    elevated = color("surface-elevated", dark=True)
    input_bg = color("input-bg", dark=True)
    primary = color("primary", dark=True)
    primary_hover = color("primary-hover", dark=True)
    on_primary = color("on-primary", dark=True)
    focus_bg = color("focus-ring-bg", dark=True)
    r = radius("sm")
    return {
        "container": f"""background: #1E2630;
border-radius: {radius('lg')}px;
margin: 0 8px 8px 8px;
border: none;""",
        "divider": "background: transparent; max-height: 0px; margin: 8px 15px; border: none;",
        "mode_label": f"color: {fg}; font-size: 18px; margin-left: 12px; font-family: {font_stack('ui')};",
        "field_label": f"color: {fg}; font-size: 12px; margin: 0 10px; background: transparent;",
        "field_label_dimmed": f"color: {muted}; font-size: 12px; margin: 0 10px; background: transparent;",
        "field_input": f"""background: {input_bg};
color: {fg};
border: {input_border_default(dark=True)};
border-radius: {r}px;
padding: 5px;""",
        "field_input_disabled": f"""background: {elevated};
color: {muted};
border: none;
border-radius: {r}px;
padding: 5px;""",
        "edit_field_label": f"color: {fg}; font-size: 12px; margin: 0; padding: 0; background: transparent;",
        "edit_cancel_btn": f"""QPushButton {{
    background-color: {elevated};
    color: {fg};
    border: none;
    border-radius: {r}px;
    font-size: 14px;
    font-weight: 500;
    padding: 0px 12px;
    margin: 0px;
    min-height: 36px;
    max-height: 36px;
    height: 36px;
    font-family: {font_stack('ui')};
}}
QPushButton:hover {{
    background-color: {input_bg};
}}
QPushButton:pressed {{
    background-color: {color('input-bg-hover', dark=True)};
}}
QPushButton:focus {{
    outline: none;
}}
QPushButton:focus-visible {{
    outline: none;
    background-color: {focus_bg};
}}""",
        "edit_save_btn": f"""QPushButton {{
    background: {primary};
    color: {on_primary};
    border: none;
    border-radius: {r}px;
    font-size: 14px;
    font-weight: 600;
    padding: 0px 12px;
    margin: 0px;
    min-height: 36px;
    max-height: 36px;
    height: 36px;
    font-family: {font_stack('ui')};
}}
QPushButton:hover {{
    background: {primary_hover};
}}
QPushButton:disabled {{
    background: {elevated};
    color: {muted};
}}
QPushButton:focus {{
    outline: none;
}}""",
    }
