"""ST semantic ThemeTokens derived from ui_theme design_tokens (Teal)."""

from __future__ import annotations

from dataclasses import dataclass

from utils.design_tokens import color, primary_rgba, state_layer_hover, state_layer_pressed

THEME_DARK = "dark"
THEME_LIGHT = "light"
THEME_SYSTEM = "system"
VALID_THEME_PREFERENCES = frozenset({THEME_DARK, THEME_LIGHT, THEME_SYSTEM})
THEME_PREFERENCE_CYCLE = (THEME_DARK, THEME_LIGHT, THEME_SYSTEM)


@dataclass(frozen=True)
class ThemeTokens:
    # Shell
    main_window_bg: str
    sidebar_bg: str
    left_container_bg: str
    right_container_bg: str
    splitter_handle: str

    # Text
    text_primary: str
    text_secondary: str
    text_muted: str
    text_on_accent: str

    # Controls
    btn_bg: str
    btn_bg_hover: str
    btn_bg_pressed: str
    btn_text: str
    input_bg: str
    input_border: str
    input_text: str
    table_bg: str
    table_text: str
    table_border: str
    table_header_bg: str
    table_header_text: str
    table_grid: str

    # Sidebar chrome
    sidebar_icon_hover: str
    sidebar_icon_checked: str
    sidebar_log_btn_bg: str
    sidebar_log_btn_hover: str
    sidebar_log_btn_pressed: str
    sidebar_version_text: str
    icon_default: str
    icon_hover: str
    icon_btn_hover_bg: str
    icon_btn_pressed_bg: str

    # Scrollbar
    scrollbar_track: str
    scrollbar_handle: str
    scrollbar_handle_hover: str
    scrollbar_handle_pressed: str

    # ALM accent (shared)
    accent: str
    accent_soft: str
    accent_border: str

    # ALM surfaces
    alm_table_bg: str
    alm_table_text: str
    alm_table_border: str
    alm_table_header_bg: str
    alm_table_header_text: str
    alm_table_header_border: str
    alm_table_header_icon: str
    alm_table_header_icon_hover: str
    alm_table_header_settings_icon: str
    alm_table_header_settings_icon_hover: str
    alm_table_selection_bg: str
    alm_filter_panel_bg: str
    alm_filter_panel_border: str
    alm_filter_field_bg: str
    alm_filter_field_border: str
    alm_filter_field_text: str
    alm_filter_label: str
    alm_filter_hint: str
    alm_member_card_bg: str
    alm_member_card_border: str
    alm_member_card_hover_bg: str
    alm_member_card_empty_border: str
    alm_tab_btn_bg: str
    alm_tab_btn_text: str
    alm_tab_btn_checked_bg: str
    alm_tab_btn_checked_border: str
    alm_tab_btn_checked_text: str
    tooltip_bg: str
    tooltip_text: str
    tooltip_border: str

    # Status chips
    status_online_text: str
    status_online_bg: str
    status_online_border: str
    status_offline_text: str
    status_offline_bg: str
    status_offline_border: str

    # Popups / dialogs
    popup_bg: str
    popup_border: str
    popup_item_hover: str
    popup_meta_bg: str
    dialog_bg: str
    dialog_border: str
    dialog_input_bg: str
    dialog_hint: str
    primary_btn: str
    primary_btn_hover: str
    focus_ring: str
    code_bg: str
    code_text: str
    code_border: str
    calendar_bg: str
    calendar_border: str
    link_accent: str
    error_text: str

    # ALM table row paint
    row_even: str
    row_odd: str
    row_hover: str
    row_selected: str
    row_divider: str
    table_text_primary: str
    table_text_secondary: str
    table_text_muted: str

    # Modal overlay scrim
    overlay_scrim_rgb: tuple[int, int, int]


def _build_tokens(*, dark: bool) -> ThemeTokens:
    bg = color("background", dark=dark)
    surface = color("surface", dark=dark)
    elevated = color("surface-elevated", dark=dark)
    inset = color("surface-inset", dark=dark)
    fg = color("foreground", dark=dark)
    muted = color("muted", dark=dark)
    border = color("border", dark=dark)
    border_subtle = color("border-subtle", dark=dark)
    primary = color("primary", dark=dark)
    primary_hover = color("primary-hover", dark=dark)
    on_primary = color("on-primary", dark=dark)
    link = color("link", dark=dark)
    destructive = color("destructive", dark=dark)
    input_bg = color("input-bg", dark=dark)
    selection = color("selection-bg", dark=dark)
    hover = state_layer_hover(dark=dark)
    pressed = state_layer_pressed(dark=dark)

    if dark:
        text_secondary = "rgba(232,241,244,0.75)"
        text_muted = "rgba(232,241,244,0.45)"
        btn_bg = "rgba(255,255,255,0.08)"
        btn_bg_hover = hover
        btn_bg_pressed = "rgba(255,255,255,0.20)"
        sidebar_icon_checked = primary_rgba(0.28, dark=True)
        icon_default = "rgba(232,241,244,0.55)"
        scrollbar_track = "rgba(255, 255, 255, 0.06)"
        scrollbar_handle = "rgba(255, 255, 255, 0.20)"
        scrollbar_handle_hover = "rgba(255, 255, 255, 0.32)"
        scrollbar_handle_pressed = "rgba(255, 255, 255, 0.44)"
        # Inverted tooltip for contrast on dark UI
        tooltip_bg = color("foreground", dark=False)
        tooltip_text = color("background", dark=True)
        tooltip_border = "rgba(15, 20, 25, 0.18)"
        status_online_text = "#34D399"
        status_online_bg = "rgba(52,211,153,0.14)"
        status_online_border = "rgba(52,211,153,0.45)"
        status_offline_text = destructive
        status_offline_bg = "rgba(220,38,38,0.12)"
        status_offline_border = "rgba(220,38,38,0.42)"
        row_odd = elevated
        row_hover = "rgba(255,255,255,0.04)"
        overlay_scrim_rgb = (0, 0, 0)
        member_card_bg = "rgba(255, 255, 255, 0.04)"
        member_card_border = "rgba(255, 255, 255, 0.08)"
        member_empty = "rgba(255, 255, 255, 0.12)"
        tab_btn_bg = "rgba(255, 255, 255, 0.05)"
        tab_btn_text = "rgba(232, 241, 244, 0.78)"
        header_text = "rgba(232, 241, 244, 0.72)"
        header_icon = "rgba(232, 241, 244, 0.48)"
        header_icon_hover = "rgba(232, 241, 244, 0.88)"
        filter_label = "rgba(232, 241, 244, 0.55)"
        filter_hint = "rgba(232, 241, 244, 0.38)"
        log_btn_bg = border
        log_btn_hover = elevated
        log_btn_pressed = color("input-bg-focus", dark=True)
        popup_item_hover = primary_rgba(0.12, dark=True)
        left_bg = surface
        right_bg = bg
        table_header_bg = elevated
        filter_panel_bg = elevated
        filter_field_bg = bg
        filter_field_border = elevated
        dialog_hint = filter_label
        code_bg = bg
        calendar_bg = elevated
        popup_meta = border
    else:
        text_secondary = muted
        text_muted = muted
        btn_bg = surface
        btn_bg_hover = color("input-bg-hover", dark=False)
        btn_bg_pressed = color("background", dark=False)
        sidebar_icon_checked = primary_rgba(0.12, dark=False)
        icon_default = "rgba(28,36,35,0.55)"
        scrollbar_track = "rgba(28, 36, 35, 0.04)"
        scrollbar_handle = "rgba(90, 102, 100, 0.45)"
        scrollbar_handle_hover = "rgba(90, 102, 100, 0.65)"
        scrollbar_handle_pressed = "rgba(90, 102, 100, 0.82)"
        # Inverted tooltip for contrast on light UI
        tooltip_bg = color("foreground", dark=True)
        tooltip_text = color("foreground", dark=False)
        tooltip_border = color("border", dark=True)
        status_online_text = "#059669"
        status_online_bg = "#ECFDF5"
        status_online_border = "rgba(5,150,105,0.35)"
        status_offline_text = destructive
        status_offline_bg = "#FEF2F2"
        status_offline_border = "rgba(220,38,38,0.35)"
        row_odd = color("background", dark=False)
        row_hover = primary_rgba(0.04, dark=False)
        overlay_scrim_rgb = (28, 36, 35)
        member_card_bg = color("background", dark=False)
        member_card_border = border
        member_empty = border_subtle
        tab_btn_bg = color("background", dark=False)
        tab_btn_text = muted
        header_text = "rgba(28, 36, 35, 0.85)"
        header_icon = "rgba(28, 36, 35, 0.45)"
        header_icon_hover = "rgba(28, 36, 35, 0.85)"
        filter_label = muted
        filter_hint = muted
        log_btn_bg = color("background", dark=False)
        log_btn_hover = border
        log_btn_pressed = inset
        popup_item_hover = color("background", dark=False)
        left_bg = surface
        right_bg = surface
        table_header_bg = color("background", dark=False)
        filter_panel_bg = surface
        filter_field_bg = color("background", dark=False)
        filter_field_border = border
        dialog_hint = muted
        code_bg = color("background", dark=False)
        calendar_bg = surface
        popup_meta = color("background", dark=False)

    return ThemeTokens(
        main_window_bg=bg,
        sidebar_bg=elevated if dark else color("background", dark=False),
        left_container_bg=left_bg,
        right_container_bg=right_bg,
        splitter_handle=border,
        text_primary=fg,
        text_secondary=text_secondary,
        text_muted=text_muted,
        text_on_accent=on_primary,
        btn_bg=btn_bg,
        btn_bg_hover=btn_bg_hover,
        btn_bg_pressed=btn_bg_pressed,
        btn_text=fg,
        input_bg=input_bg if dark else surface,
        input_border=border,
        input_text=fg,
        table_bg=surface if not dark else bg,
        table_text=fg,
        table_border=border,
        table_header_bg=table_header_bg,
        table_header_text=header_text if dark else fg,
        table_grid=border,
        sidebar_icon_hover=hover,
        sidebar_icon_checked=sidebar_icon_checked,
        sidebar_log_btn_bg=log_btn_bg,
        sidebar_log_btn_hover=log_btn_hover,
        sidebar_log_btn_pressed=log_btn_pressed,
        sidebar_version_text=muted,
        icon_default=icon_default,
        icon_hover=fg,
        icon_btn_hover_bg=hover,
        icon_btn_pressed_bg=pressed if not dark else "rgba(255,255,255,0.14)",
        scrollbar_track=scrollbar_track,
        scrollbar_handle=scrollbar_handle,
        scrollbar_handle_hover=scrollbar_handle_hover,
        scrollbar_handle_pressed=scrollbar_handle_pressed,
        accent=primary,
        accent_soft=primary_rgba(0.16 if dark else 0.10, dark=dark),
        accent_border=primary_rgba(0.55 if dark else 0.45, dark=dark),
        alm_table_bg=bg if dark else surface,
        alm_table_text=fg,
        alm_table_border=border,
        alm_table_header_bg=table_header_bg,
        alm_table_header_text=header_text,
        alm_table_header_border=border,
        alm_table_header_icon=header_icon,
        alm_table_header_icon_hover=header_icon_hover,
        alm_table_header_settings_icon=primary_rgba(0.88, dark=dark),
        alm_table_header_settings_icon_hover=primary_hover,
        alm_table_selection_bg=selection,
        alm_filter_panel_bg=filter_panel_bg,
        alm_filter_panel_border=border,
        alm_filter_field_bg=filter_field_bg,
        alm_filter_field_border=filter_field_border,
        alm_filter_field_text=fg,
        alm_filter_label=filter_label,
        alm_filter_hint=filter_hint,
        alm_member_card_bg=member_card_bg,
        alm_member_card_border=member_card_border,
        alm_member_card_hover_bg=primary_rgba(0.08 if dark else 0.06, dark=dark),
        alm_member_card_empty_border=member_empty,
        alm_tab_btn_bg=tab_btn_bg,
        alm_tab_btn_text=tab_btn_text,
        alm_tab_btn_checked_bg=primary_rgba(0.14 if dark else 0.10, dark=dark),
        alm_tab_btn_checked_border=primary_rgba(0.72, dark=dark) if dark else primary,
        alm_tab_btn_checked_text=primary_hover if dark else primary,
        tooltip_bg=tooltip_bg,
        tooltip_text=tooltip_text,
        tooltip_border=tooltip_border,
        status_online_text=status_online_text,
        status_online_bg=status_online_bg,
        status_online_border=status_online_border,
        status_offline_text=status_offline_text,
        status_offline_bg=status_offline_bg,
        status_offline_border=status_offline_border,
        popup_bg=elevated if dark else surface,
        popup_border=elevated if dark else border,
        popup_item_hover=popup_item_hover,
        popup_meta_bg=popup_meta,
        dialog_bg=elevated if dark else surface,
        dialog_border=elevated if dark else border,
        dialog_input_bg=bg if dark else surface,
        dialog_hint=dialog_hint,
        primary_btn=primary,
        primary_btn_hover=primary_hover,
        focus_ring=primary_hover if dark else color("ring", dark=False),
        code_bg=code_bg,
        code_text=fg,
        code_border=border,
        calendar_bg=calendar_bg,
        calendar_border=elevated if dark else border,
        link_accent=link,
        error_text=destructive,
        row_even=bg if dark else surface,
        row_odd=row_odd,
        row_hover=row_hover,
        row_selected=selection,
        row_divider=border,
        table_text_primary=fg,
        table_text_secondary=text_secondary,
        table_text_muted=muted,
        overlay_scrim_rgb=overlay_scrim_rgb,
    )


DARK_TOKENS = _build_tokens(dark=True)
LIGHT_TOKENS = _build_tokens(dark=False)


def tokens_for_theme(theme: str) -> ThemeTokens:
    if theme == THEME_LIGHT:
        return LIGHT_TOKENS
    return DARK_TOKENS
