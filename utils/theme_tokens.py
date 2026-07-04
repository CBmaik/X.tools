from __future__ import annotations

from dataclasses import dataclass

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

    # Status chips (online/offline — theme-tuned backgrounds)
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

    # ALM table row paint (hex)
    row_even: str
    row_odd: str
    row_hover: str
    row_selected: str
    row_divider: str
    table_text_primary: str
    table_text_secondary: str
    table_text_muted: str

    # Modal overlay scrim (r,g,b for paint alpha blend)
    overlay_scrim_rgb: tuple[int, int, int]


DARK_TOKENS = ThemeTokens(
    # Apple dark: background-900=#000 background-800=#1c1c1e background-700=#3a3a3c
    main_window_bg="#1c1c1e",
    sidebar_bg="#2c2c2e",
    left_container_bg="#1c1c1e",
    right_container_bg="#1c1c1e",
    splitter_handle="#3a3a3c",
    # text-50=#f5f5f7 text-100=#e3e3e8 text-300=#aeaeb2
    text_primary="#f5f5f7",
    text_secondary="rgba(245,247,247,0.75)",
    text_muted="rgba(245,247,247,0.45)",
    text_on_accent="#ffffff",
    btn_bg="rgba(255,255,255,0.08)",
    btn_bg_hover="rgba(255,255,255,0.14)",
    btn_bg_pressed="rgba(255,255,255,0.20)",
    btn_text="#f5f5f7",
    input_bg="#2c2c2e",
    input_border="#3a3a3c",
    input_text="#f5f5f7",
    table_bg="#1c1c1e",
    table_text="#f5f5f7",
    table_border="#3a3a3c",
    table_header_bg="#2c2c2e",
    table_header_text="rgba(245,247,247,0.85)",
    table_grid="#3a3a3c",
    sidebar_icon_hover="rgba(255,255,255,0.08)",
    # Apple brand-400=#2e8dff (dark primary)
    sidebar_icon_checked="rgba(46,141,255,0.28)",
    sidebar_log_btn_bg="#3a3a3c",
    sidebar_log_btn_hover="#48484a",
    sidebar_log_btn_pressed="#545456",
    sidebar_version_text="#8e8e93",
    icon_default="rgba(245,247,247,0.55)",
    icon_hover="#f5f5f7",
    icon_btn_hover_bg="rgba(255,255,255,0.08)",
    icon_btn_pressed_bg="rgba(255,255,255,0.14)",
    scrollbar_track="rgba(255, 255, 255, 0.06)",
    scrollbar_handle="rgba(255, 255, 255, 0.20)",
    scrollbar_handle_hover="rgba(255, 255, 255, 0.32)",
    scrollbar_handle_pressed="rgba(255, 255, 255, 0.44)",
    # Apple brand-400=#2e8dff (dark mode primary)
    accent="#2e8dff",
    accent_soft="rgba(46, 141, 255, 0.16)",
    accent_border="rgba(46, 141, 255, 0.55)",
    alm_table_bg="#1c1c1e",
    alm_table_text="#f5f5f7",
    alm_table_border="#3a3a3c",
    alm_table_header_bg="#2c2c2e",
    alm_table_header_text="rgba(245, 247, 247, 0.72)",
    alm_table_header_border="#3a3a3c",
    alm_table_header_icon="rgba(245, 247, 247, 0.48)",
    alm_table_header_icon_hover="rgba(245, 247, 247, 0.88)",
    alm_table_header_settings_icon="rgba(46, 141, 255, 0.88)",
    alm_table_header_settings_icon_hover="#66abff",
    alm_table_selection_bg="rgba(46, 141, 255, 0.16)",
    alm_filter_panel_bg="#2c2c2e",
    alm_filter_panel_border="#3a3a3c",
    alm_filter_field_bg="#1c1c1e",
    alm_filter_field_border="#48484a",
    alm_filter_field_text="#f5f5f7",
    alm_filter_label="rgba(245, 247, 247, 0.55)",
    alm_filter_hint="rgba(245, 247, 247, 0.38)",
    alm_member_card_bg="rgba(255, 255, 255, 0.04)",
    alm_member_card_border="rgba(255, 255, 255, 0.08)",
    alm_member_card_hover_bg="rgba(46, 141, 255, 0.08)",
    alm_member_card_empty_border="rgba(255, 255, 255, 0.12)",
    alm_tab_btn_bg="rgba(255, 255, 255, 0.05)",
    alm_tab_btn_text="rgba(245, 247, 247, 0.78)",
    alm_tab_btn_checked_bg="rgba(46, 141, 255, 0.14)",
    alm_tab_btn_checked_border="rgba(46, 141, 255, 0.72)",
    alm_tab_btn_checked_text="#66abff",
    # 深色界面下悬停提示用浅底深字，与表格背景区分
    tooltip_bg="#f5f5f7",
    tooltip_text="#1c1c1e",
    tooltip_border="rgba(28, 28, 30, 0.18)",
    # Apple state-success-dark=#30d158
    status_online_text="#30d158",
    status_online_bg="rgba(48,209,88,0.14)",
    status_online_border="rgba(48,209,88,0.45)",
    # Apple state-error-dark=#ff453a
    status_offline_text="#ff453a",
    status_offline_bg="rgba(255,69,58,0.12)",
    status_offline_border="rgba(255,69,58,0.42)",
    popup_bg="#2c2c2e",
    popup_border="#48484a",
    popup_item_hover="rgba(46,141,255,0.12)",
    popup_meta_bg="#3a3a3c",
    dialog_bg="#2c2c2e",
    dialog_border="#48484a",
    dialog_input_bg="#1c1c1e",
    dialog_hint="rgba(245,247,247,0.55)",
    # Apple brand-400=#2e8dff primary button
    primary_btn="#2e8dff",
    primary_btn_hover="#66abff",
    focus_ring="#66abff",
    code_bg="#1c1c1e",
    code_text="#f5f5f7",
    code_border="#3a3a3c",
    calendar_bg="#2c2c2e",
    calendar_border="#48484a",
    link_accent="#2e8dff",
    # Apple state-error-dark=#ff453a
    error_text="#ff453a",
    row_even="#1c1c1e",
    row_odd="#232326",
    row_hover="rgba(255,255,255,0.04)",
    row_selected="rgba(46, 141, 255, 0.16)",
    row_divider="#3a3a3c",
    table_text_primary="#f5f5f7",
    table_text_secondary="rgba(245,247,247,0.75)",
    table_text_muted="#8e8e93",
    overlay_scrim_rgb=(0, 0, 0),
)

LIGHT_TOKENS = ThemeTokens(
    # Apple light: background-50=#ffffff background-100=#f7f7fa background-200=#f2f2f7
    main_window_bg="#f2f2f7",
    sidebar_bg="#f2f2f7",
    left_container_bg="#ffffff",
    right_container_bg="#ffffff",
    splitter_handle="#e5e5ea",
    # text-800=#1d1d1f text-600=#48484a text-400=#8e8e93
    text_primary="#1d1d1f",
    text_secondary="#48484a",
    text_muted="#8e8e93",
    text_on_accent="#ffffff",
    btn_bg="#ffffff",
    btn_bg_hover="#f7f7fa",
    btn_bg_pressed="#f2f2f7",
    btn_text="#1d1d1f",
    input_bg="#ffffff",
    input_border="#e5e5ea",
    input_text="#1d1d1f",
    table_bg="#ffffff",
    table_text="#1d1d1f",
    table_border="#e5e5ea",
    table_header_bg="#f2f2f7",
    table_header_text="#1d1d1f",
    table_grid="#e5e5ea",
    sidebar_icon_hover="rgba(29,29,31,0.06)",
    # Apple brand-500=#007aff (light primary)
    sidebar_icon_checked="rgba(0, 122, 255, 0.12)",
    sidebar_log_btn_bg="#f2f2f7",
    sidebar_log_btn_hover="#e5e5ea",
    sidebar_log_btn_pressed="#d1d1d6",
    sidebar_version_text="#8e8e93",
    icon_default="rgba(29,29,31,0.55)",
    icon_hover="#1d1d1f",
    icon_btn_hover_bg="rgba(29,29,31,0.06)",
    icon_btn_pressed_bg="rgba(29,29,31,0.10)",
    scrollbar_track="rgba(29, 29, 31, 0.04)",
    scrollbar_handle="rgba(142, 142, 147, 0.45)",
    scrollbar_handle_hover="rgba(142, 142, 147, 0.65)",
    scrollbar_handle_pressed="rgba(142, 142, 147, 0.82)",
    # Apple brand-500=#007aff (light mode primary)
    accent="#007aff",
    accent_soft="rgba(0, 122, 255, 0.10)",
    accent_border="rgba(0, 122, 255, 0.45)",
    alm_table_bg="#ffffff",
    alm_table_text="#1d1d1f",
    alm_table_border="#e5e5ea",
    alm_table_header_bg="#f2f2f7",
    alm_table_header_text="rgba(29, 29, 31, 0.85)",
    alm_table_header_border="#e5e5ea",
    alm_table_header_icon="rgba(29, 29, 31, 0.45)",
    alm_table_header_icon_hover="rgba(29, 29, 31, 0.85)",
    alm_table_header_settings_icon="rgba(0, 122, 255, 0.88)",
    alm_table_header_settings_icon_hover="#0064d6",
    alm_table_selection_bg="rgba(0, 122, 255, 0.12)",
    alm_filter_panel_bg="#ffffff",
    alm_filter_panel_border="#e5e5ea",
    alm_filter_field_bg="#f7f7fa",
    alm_filter_field_border="#e5e5ea",
    alm_filter_field_text="#1d1d1f",
    alm_filter_label="#8e8e93",
    alm_filter_hint="#aeaeb2",
    alm_member_card_bg="#f7f7fa",
    alm_member_card_border="#e5e5ea",
    alm_member_card_hover_bg="rgba(0, 122, 255, 0.06)",
    alm_member_card_empty_border="#d1d1d6",
    alm_tab_btn_bg="#f7f7fa",
    alm_tab_btn_text="#48484a",
    alm_tab_btn_checked_bg="rgba(0, 122, 255, 0.10)",
    alm_tab_btn_checked_border="#007aff",
    alm_tab_btn_checked_text="#007aff",
    # 浅色界面下悬停提示用深底浅字，与表格背景区分
    tooltip_bg="#1d1d1f",
    tooltip_text="#f5f5f7",
    tooltip_border="#3a3a3c",
    # Apple state-success=#34c759
    status_online_text="#34c759",
    status_online_bg="#e9f9ee",
    status_online_border="rgba(52,199,89,0.35)",
    # Apple state-error=#ff3b30
    status_offline_text="#ff3b30",
    status_offline_bg="#ffecea",
    status_offline_border="rgba(255,59,48,0.35)",
    popup_bg="#ffffff",
    popup_border="#e5e5ea",
    popup_item_hover="#f2f2f7",
    popup_meta_bg="#f2f2f7",
    dialog_bg="#ffffff",
    dialog_border="#e5e5ea",
    dialog_input_bg="#ffffff",
    dialog_hint="#8e8e93",
    # Apple brand-500=#007aff primary button
    primary_btn="#007aff",
    primary_btn_hover="#2e8dff",
    focus_ring="#66abff",
    code_bg="#f7f7fa",
    code_text="#1d1d1f",
    code_border="#e5e5ea",
    calendar_bg="#ffffff",
    calendar_border="#e5e5ea",
    link_accent="#007aff",
    # Apple state-error=#ff3b30
    error_text="#ff3b30",
    row_even="#ffffff",
    row_odd="#f7f7fa",
    row_hover="rgba(0, 122, 255, 0.04)",
    row_selected="rgba(0, 122, 255, 0.12)",
    row_divider="#e5e5ea",
    table_text_primary="#1d1d1f",
    table_text_secondary="#48484a",
    table_text_muted="#8e8e93",
    overlay_scrim_rgb=(29, 29, 31),
)


def tokens_for_theme(theme: str) -> ThemeTokens:
    if theme == THEME_LIGHT:
        return LIGHT_TOKENS
    return DARK_TOKENS
