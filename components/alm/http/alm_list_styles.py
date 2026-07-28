"""ALM 工作区列表/表格统一样式（随全局主题切换）。"""

from __future__ import annotations

from components.alm.support.color_utils import qss_color
from components.alm.theme_bridge import ThemeTokens, tokens_for_theme

# 表格内标签尺寸
ALM_TABLE_TAG_HEIGHT = 20
ALM_TABLE_TAG_RADIUS = 4
ALM_TABLE_TAG_HPADDING = 8
ALM_TABLE_STATUS_USE_CAPSULE = True
ALM_TABLE_ROW_HEIGHT = 34
ALM_MEMBER_AVATAR_SIZE = 28
ALM_MEMBER_CARD_SPACING = 8

# 由 refresh_alm_theme_styles 维护
ALM_TABLE_TOOLTIP_STYLE = ""
ALM_TASK_TABLE_STYLE = ""
ALM_MEMBER_CARD_STYLE = ""
ALM_MEMBER_CARD_STYLE_FOCUSED = ""
ALM_MEMBER_CARD_EMPTY_STYLE = ""
ALM_MEMBER_SUBTITLE_STYLE = ""
ALM_TAB_BUTTON_STYLE = ""

_ALM_TOOLTIP_STYLE_MARKER = "/*alm-app-tooltip*/"


def _build_tooltip_style(t: ThemeTokens) -> str:
    bg = qss_color(t.tooltip_bg)
    fg = qss_color(t.tooltip_text)
    border = qss_color(t.tooltip_border)
    return f"""
QToolTip {{
    background-color: {bg};
    color: {fg};
    border: 1px solid {border};
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 10pt;
    font-weight: 500;
}}
"""


def _build_task_table_style(t: ThemeTokens) -> str:
    table_bg = qss_color(t.alm_table_bg)
    table_border = qss_color(t.alm_table_border)
    header_bg = qss_color(t.alm_table_header_bg)
    header_text = qss_color(t.alm_table_header_text)
    header_border = qss_color(t.alm_table_header_border)
    return f"""
QTableView {{
    background-color: {table_bg};
    color: {t.alm_table_text};
    border: 1px solid {table_border};
    border-radius: 8px;
    gridline-color: transparent;
    outline: none;
    show-decoration-selected: 0;
    selection-background-color: transparent;
    selection-color: {t.alm_table_text};
}}
QTableView QAbstractScrollArea::viewport {{
    background-color: {table_bg};
    border: none;
}}
QTableView::item {{
    padding: 0;
    border: none;
    outline: none;
}}
QTableView::item:focus,
QTableView::item:selected,
QTableView::item:selected:focus,
QTableView::item:selected:active,
QTableView::item:selected:active:focus,
QTableView::item:selected:!active,
QTableView::item:selected:!active:focus {{
    background: transparent;
    border: none;
    border-left: none;
    outline: none;
}}
QTableView:focus {{
    outline: none;
}}
QHeaderView::section {{
    background-color: {header_bg};
    color: {header_text};
    border: none;
    border-bottom: 1px solid {header_border};
    border-right: 1px solid {table_border};
    padding: 8px 10px;
    font-size: 12px;
    font-weight: 600;
}}
QHeaderView::section:last {{
    border-right: none;
}}
QAbstractScrollArea::corner {{
    background-color: {table_bg};
    border: none;
}}
"""


def _build_member_card_style(t: ThemeTokens) -> str:
    return f"""
QFrame#AlmMemberCard {{
    background-color: {qss_color(t.alm_member_card_bg)};
    border: 1px solid {qss_color(t.alm_member_card_border)};
    border-left: 3px solid transparent;
    border-radius: 8px;
}}
QFrame#AlmMemberCard:hover {{
    background-color: {qss_color(t.alm_member_card_hover_bg)};
    border-color: {qss_color(t.accent_border)};
    border-left-color: {qss_color(t.accent_border)};
}}
QLabel#AlmMemberName {{
    color: {qss_color(t.alm_table_text)};
    font-size: 14px;
    font-weight: 600;
    background: transparent;
    border: none;
}}
"""


def _build_member_card_focused_style(t: ThemeTokens) -> str:
    return f"""
QFrame#AlmMemberCard {{
    background-color: {qss_color(t.alm_member_card_hover_bg)};
    border: 1px solid {qss_color(t.accent_border)};
    border-left: 3px solid {qss_color(t.accent)};
    border-radius: 8px;
}}
QLabel#AlmMemberName {{
    color: {qss_color(t.text_primary)};
    font-size: 14px;
    font-weight: 600;
    background: transparent;
    border: none;
}}
"""


def _build_member_card_empty_style(t: ThemeTokens) -> str:
    return f"""
QFrame#AlmMemberCardEmpty {{
    background-color: {t.alm_member_card_bg};
    border: 1px dashed {t.alm_member_card_empty_border};
    border-radius: 8px;
}}
QFrame#AlmMemberCardEmpty QLabel {{
    color: {qss_color(t.alm_filter_hint)};
    background: transparent;
    border: none;
}}
"""


def _build_member_name_style(t: ThemeTokens, *, focused: bool = False) -> str:
    color = t.text_primary if focused else t.alm_table_text
    return (
        f"color: {qss_color(color)}; font-size: 14px; font-weight: 600; "
        "background: transparent; border: none;"
    )


def _build_member_subtitle_style(t: ThemeTokens, *, focused: bool = False) -> str:
    del focused
    color = t.text_muted
    return (
        f"color: {qss_color(color)}; font-size: 11px; "
        "background: transparent; border: none;"
    )


def _build_member_metric_count_style(t: ThemeTokens, *, focused: bool = False) -> str:
    color = t.accent if focused else t.text_primary
    return (
        f"color: {qss_color(color)}; font-size: 12px; font-weight: 700; "
        "background: transparent; border: none; min-width: 10px;"
    )


def _build_member_metric_label_style(t: ThemeTokens, *, focused: bool = False) -> str:
    del focused
    return (
        f"color: {qss_color(t.text_muted)}; font-size: 11px; font-weight: 400; "
        "background: transparent; border: none;"
    )


def _build_member_metric_empty_style(t: ThemeTokens, *, focused: bool = False) -> str:
    del focused
    return (
        f"color: {qss_color(t.text_muted)}; font-size: 11px; "
        "background: transparent; border: none;"
    )


def member_name_stylesheet(*, focused: bool = False) -> str:
    from components.alm.theme_bridge import global_theme_manager

    return _build_member_name_style(global_theme_manager.tokens, focused=focused)


def member_subtitle_stylesheet(*, focused: bool = False) -> str:
    from components.alm.theme_bridge import global_theme_manager

    return _build_member_subtitle_style(global_theme_manager.tokens, focused=focused)


def member_metric_count_stylesheet(*, focused: bool = False) -> str:
    from components.alm.theme_bridge import global_theme_manager

    return _build_member_metric_count_style(global_theme_manager.tokens, focused=focused)


def member_metric_label_stylesheet(*, focused: bool = False) -> str:
    from components.alm.theme_bridge import global_theme_manager

    return _build_member_metric_label_style(global_theme_manager.tokens, focused=focused)


def member_metric_empty_stylesheet(*, focused: bool = False) -> str:
    from components.alm.theme_bridge import global_theme_manager

    return _build_member_metric_empty_style(global_theme_manager.tokens, focused=focused)


def member_card_stylesheet(*, focused: bool = False) -> str:
    from components.alm.theme_bridge import global_theme_manager

    t = global_theme_manager.tokens
    if focused:
        return _build_member_card_focused_style(t)
    return _build_member_card_style(t)


def build_alm_filter_date_picker_style(
    t: ThemeTokens,
    *,
    is_dark: bool = True,
    focused: bool = False,
) -> str:
    # 日期控件在 CreatedDateBox 内，外框与 focus 由容器 :focus-within 负责。
    _ = (is_dark, focused)
    return f"""
    QFrame#AlmCreatedDatePicker {{
        background: transparent;
        border: none;
        border-radius: 0;
        color: {t.alm_filter_field_text};
        font-size: 12px;
        min-height: 22px;
    }}
    """


def _build_tab_button_style(t: ThemeTokens) -> str:
    return f"""
QPushButton {{
    background: {t.alm_tab_btn_bg};
    color: {t.alm_tab_btn_text};
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 6px 14px;
    min-width: 72px;
    font-size: 13px;
}}
QPushButton:hover {{
    background: {t.alm_member_card_hover_bg};
    color: {t.alm_table_text};
}}
QPushButton:checked {{
    background: {t.alm_tab_btn_checked_bg};
    border: 1px solid {t.alm_tab_btn_checked_border};
    color: {t.alm_tab_btn_checked_text};
    font-weight: 600;
}}
"""


def alm_tab_badge_style(*, diameter: int = 16, font_size: int = 10) -> str:
    """Tab 右上角数量角标（半透明 Teal、圆角胶囊，可叠在按钮外缘）。"""
    from components.alm.theme_bridge import global_theme_manager
    from utils.design_tokens import primary_rgba

    is_dark = global_theme_manager.is_dark
    if is_dark:
        bg = primary_rgba(0.46)
        border = primary_rgba(0.32)
        text = "#ffffff"
    else:
        bg = primary_rgba(0.42)
        border = "rgba(255, 255, 255, 0.52)"
        text = "#ffffff"
    _ = is_dark
    radius = max(8, diameter // 2)
    return f"""
QLabel#AlmTabBadge {{
    background-color: {bg};
    color: {text};
    border: 1px solid {border};
    border-radius: {radius}px;
    padding: 0px;
    font-size: {font_size}px;
    font-weight: 600;
    min-width: {diameter}px;
    min-height: {diameter}px;
    max-height: {diameter}px;
    qproperty-alignment: AlignCenter;
}}
"""


def alm_column_settings_panel_style() -> str:
    from components.alm.theme_bridge import global_theme_manager

    t = global_theme_manager.tokens
    return f"""
QFrame#AlmColumnSettingsPanel {{
    background: transparent;
    border: none;
}}
QLabel#AlmColumnSettingsTitle {{
    color: {t.alm_filter_field_text};
    font-size: 13px;
    font-weight: 600;
    background: transparent;
    border: none;
}}
QLabel#AlmColumnSettingsHint {{
    color: {t.alm_filter_hint};
    font-size: 11px;
    background: transparent;
    border: none;
}}
QWidget#AlmColumnSettingsList {{
    background: {t.alm_filter_field_bg};
    border: 1px solid {t.alm_filter_field_border};
    border-radius: 6px;
    outline: none;
    padding: 4px 0;
}}
QScrollArea#CheckboxReorderScroll {{
    background: transparent;
    border: none;
}}
QWidget#CheckboxReorderListHost {{
    background: transparent;
}}
QFrame#CheckboxReorderRow {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
}}
QFrame#CheckboxReorderRow:hover {{
    background: {t.alm_member_card_hover_bg};
}}
QFrame#CheckboxReorderRow[drag_target="true"] {{
    background: {t.accent_soft};
    border-color: {t.accent_border};
}}
QFrame#CheckboxReorderRow[dragging="true"] {{
    background: transparent;
    border: 1px dashed {t.alm_filter_field_border};
}}
QLabel#CheckboxReorderTitle {{
    color: {t.alm_filter_field_text};
    font-size: 12px;
    background: transparent;
    border: none;
}}
QFrame#CheckboxReorderDropIndicator {{
    background: {t.accent};
    border: none;
    border-radius: 1px;
}}
QLabel#CheckboxReorderDragGhost {{
    background: {t.alm_filter_panel_bg};
    color: {t.alm_filter_field_text};
    border: 1px solid {t.accent_border};
    border-radius: 6px;
    padding: 6px 12px;
    font-size: 12px;
    font-weight: 500;
}}
QPushButton#AlmColumnSettingsResetBtn,
QPushButton#AlmColumnSettingsApplyBtn {{
    background-color: {t.alm_tab_btn_bg};
    color: {t.alm_tab_btn_text};
    border: 1px solid {t.alm_filter_field_border};
    border-radius: 6px;
    padding: 4px 14px;
    min-height: 26px;
    font-size: 12px;
}}
QPushButton#AlmColumnSettingsApplyBtn {{
    background-color: {t.accent_soft};
    color: {t.accent};
    border-color: {t.accent_border};
}}
QPushButton#AlmColumnSettingsResetBtn:hover,
QPushButton#AlmColumnSettingsApplyBtn:hover {{
    border-color: {t.accent_border};
}}
""".replace("\\", "/")


def refresh_alm_theme_styles(theme: str) -> None:
    global ALM_TABLE_TOOLTIP_STYLE, ALM_TASK_TABLE_STYLE
    global ALM_MEMBER_CARD_STYLE, ALM_MEMBER_CARD_STYLE_FOCUSED, ALM_MEMBER_CARD_EMPTY_STYLE
    global ALM_MEMBER_SUBTITLE_STYLE, ALM_TAB_BUTTON_STYLE

    t = tokens_for_theme(theme)
    ALM_TABLE_TOOLTIP_STYLE = _build_tooltip_style(t)
    ALM_TASK_TABLE_STYLE = _build_task_table_style(t)
    ALM_MEMBER_CARD_STYLE = _build_member_card_style(t)
    ALM_MEMBER_CARD_STYLE_FOCUSED = _build_member_card_focused_style(t)
    ALM_MEMBER_CARD_EMPTY_STYLE = _build_member_card_empty_style(t)
    ALM_MEMBER_SUBTITLE_STYLE = _build_member_subtitle_style(t, focused=False)
    ALM_TAB_BUTTON_STYLE = _build_tab_button_style(t)


def alm_filter_field_control_stylesheet() -> str:
    """筛选区「字段标签 + 下拉框」样式，供 BI 工具栏等复用。"""
    from components.alm.theme_bridge import global_theme_manager
    from utils.surface_styles import combo_down_arrow_path

    t = global_theme_manager.tokens
    is_dark = global_theme_manager.is_dark
    combo_arrow_path = combo_down_arrow_path(dark=is_dark)
    from utils.design_tokens import primary_rgba

    focus_border = primary_rgba(0.55 if not is_dark else 0.52)
    return f"""
QLabel#AlmFilterFieldLabel {{
    color: {t.alm_filter_label};
    font-size: 12px;
    background: transparent;
    border: none;
    padding: 0;
    margin: 0;
}}
QLabel#AlmFilterSectionSeparator {{
    color: {t.alm_filter_hint};
    background: transparent;
    border: none;
    font-size: 13px;
    padding: 0 2px;
}}
#AlmFilterFieldCombo {{
    background-color: {t.alm_filter_field_bg};
    color: {t.alm_filter_field_text};
    border: 1px solid {t.alm_filter_field_border};
    border-radius: 6px;
    padding: 0 26px 0 8px;
    min-height: 28px;
    max-height: 28px;
    font-size: 12px;
}}
#AlmFilterFieldCombo::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    border: none;
    width: 22px;
    border-left: 1px solid {t.alm_member_card_border};
    background: transparent;
}}
#AlmFilterFieldCombo::down-arrow {{
    image: url("{combo_arrow_path}");
    width: 12px;
    height: 12px;
    subcontrol-position: center;
}}
#AlmFilterFieldCombo:hover {{
    border-color: {t.alm_table_header_border};
}}
#AlmFilterFieldCombo:focus {{
    border-color: {focus_border};
}}
#AlmFilterFieldCombo QAbstractItemView {{
    background-color: {t.alm_filter_panel_bg};
    color: {t.alm_filter_field_text};
    border: 1px solid {t.alm_filter_field_border};
    selection-background-color: {t.alm_table_selection_bg};
    outline: none;
    padding: 4px;
}}
#AlmFilterFieldCombo QAbstractItemView::item {{
    min-height: 26px;
    padding: 2px 8px;
}}
#AlmFilterFieldCombo:disabled {{
    color: {t.alm_filter_hint};
}}
QWidget#AlmFilterFieldComboWrap {{
    background-color: {t.alm_filter_field_bg};
    border: 1px solid {t.alm_filter_field_border};
    border-radius: 6px;
    min-height: 28px;
    max-height: 28px;
}}
QWidget#AlmFilterFieldComboWrap:hover {{
    border-color: {t.alm_table_header_border};
}}
QLineEdit#AlmFilterFieldComboDisplay {{
    background: transparent;
    border: none;
    color: {t.alm_filter_field_text};
    font-size: 12px;
    padding: 0;
    min-height: 26px;
}}
QLineEdit#AlmFilterFieldComboDisplay:disabled {{
    color: {t.alm_filter_hint};
}}
QLabel#AlmFilterFieldComboArrow {{
    color: {t.alm_filter_hint};
    font-size: 10px;
    background: transparent;
    border: none;
    border-left: 1px solid {t.alm_member_card_border};
    padding: 0 6px;
}}
QPushButton#AlmFilterFieldComboClearButton {{
    background: transparent;
    color: {t.alm_filter_hint};
    border: none;
    border-radius: 4px;
    padding: 0;
    font-size: 12px;
    font-weight: 600;
    min-width: 18px;
    max-width: 18px;
    min-height: 18px;
    max-height: 18px;
}}
QPushButton#AlmFilterFieldComboClearButton:hover {{
    background: {t.alm_member_card_hover_bg};
    color: {t.alm_table_text};
}}
"""


def build_alm_toolbar_search_style(
    t: ThemeTokens,
    *,
    is_dark: bool = True,
) -> str:
    from utils.design_tokens import primary_rgba

    focus_border = primary_rgba(0.55 if not is_dark else 0.52)
    return f"""
QFrame#AlmToolbarSearchBox {{
    background-color: {t.alm_filter_field_bg};
    border: 1px solid {t.alm_filter_field_border};
    border-radius: 6px;
    min-height: 26px;
    max-height: 26px;
    max-width: 168px;
    padding: 0;
    margin: 0;
}}
QWidget#AlmToolbarSearch {{
    background: transparent;
    border: none;
    margin: 0;
    padding: 0;
}}
QFrame#AlmToolbarSearchBox:focus-within {{
    border-color: {focus_border};
}}
QLineEdit#AlmToolbarSearchInput {{
    background: transparent;
    border: none;
    padding: 0 2px 0 0;
    min-height: 16px;
    max-height: 18px;
    min-width: 0;
    color: {t.alm_filter_field_text};
    font-size: 12px;
    selection-background-color: {t.accent_soft};
}}
QLineEdit#AlmToolbarSearchInput::placeholder {{
    color: {t.alm_filter_hint};
}}
"""


def build_alm_filter_panel_style(
    t: ThemeTokens,
    combo_arrow_path: str,
    *,
    is_dark: bool = True,
) -> str:
    from utils.design_tokens import primary_rgba

    focus_border = primary_rgba(0.55 if not is_dark else 0.52)
    return f"""
QFrame#AlmMemberFilterPanel {{
    background-color: {t.alm_filter_panel_bg};
    border: 1px solid {t.alm_filter_panel_border};
    border-radius: 7px;
}}
QLabel#AlmFilterFieldLabel {{
    color: {t.alm_filter_label};
    font-size: 12px;
    background: transparent;
    border: none;
}}
QLabel#AlmFilterHint {{
    color: {t.alm_filter_hint};
    font-size: 11px;
    background: transparent;
    border: none;
    padding: 0;
    margin: 0;
}}
QLabel#AlmFilterSectionSeparator {{
    color: {t.alm_filter_hint};
    background: transparent;
    border: none;
    font-size: 13px;
    padding: 0 4px;
}}
#MemberSearchBox {{
    background-color: {t.alm_filter_field_bg};
    border: 1px solid {t.alm_filter_field_border};
    border-radius: 6px;
    min-height: 28px;
    max-height: 28px;
}}
#MemberChipsHost {{
    background: transparent;
    border: none;
}}
#MemberSearchBox:focus-within {{
    border-color: {focus_border};
}}
#MemberSearchBox QLineEdit {{
    background: transparent;
    border: none;
    padding: 0 2px;
    min-height: 20px;
    max-height: 20px;
    color: {t.alm_filter_field_text};
    font-size: 12px;
    selection-background-color: {t.accent_soft};
}}
#MemberSearchBox QLineEdit::placeholder {{
    color: {t.alm_filter_hint};
}}
#PageSearchBox {{
    background-color: {t.alm_filter_field_bg};
    border: 1px solid {t.alm_filter_field_border};
    border-radius: 6px;
    min-height: 28px;
    max-height: 28px;
}}
#PageSearchBox:focus-within {{
    border-color: {focus_border};
}}
#PageSearchBox QLineEdit#PageSearchInput {{
    background: transparent;
    border: none;
    padding: 0;
    min-height: 20px;
    max-height: 20px;
    color: {t.alm_filter_field_text};
    font-size: 12px;
    selection-background-color: {t.accent_soft};
}}
#PageSearchBox QLineEdit#PageSearchInput::placeholder {{
    color: {t.alm_filter_hint};
}}
#MemberFilterSettingsPopup {{
    background: transparent;
    border: none;
}}
#MemberFilterSettingsPopup QLabel#MemberFilterSettingsLabel {{
    color: {t.alm_filter_label};
    font-size: 12px;
    background: transparent;
    border: none;
    padding: 0;
}}
#CreatedDateBox {{
    background-color: {t.alm_filter_field_bg};
    border: 1px solid {t.alm_filter_field_border};
    border-radius: 6px;
    min-height: 28px;
    max-height: 28px;
}}
#CreatedDateBox:focus-within {{
    border-color: {focus_border};
}}
#CreatedDateBox QLabel {{
    color: {t.alm_filter_label};
    background: transparent;
    border: none;
    font-size: 12px;
}}
#CreatedDateBox #AlmCreatedDatePicker {{
    background: transparent;
    border: none;
    border-radius: 0;
    color: {t.alm_filter_field_text};
    font-size: 12px;
    padding: 0;
    min-height: 22px;
}}
#CreatedDateBox QLabel#AlmCreatedDateBoundLabel {{
    color: {t.alm_filter_hint};
    background: transparent;
    border: none;
    font-size: 11px;
    padding: 0 2px;
}}
#CreatedDateBox QLabel#AlmCreatedDateRangeSep {{
    color: {t.alm_filter_label};
    background: transparent;
    border: none;
    font-size: 12px;
    padding: 0 4px;
    min-width: 14px;
}}
#CreatedDateBox QPushButton#AlmCreatedDateClearButton {{
    background: transparent;
    color: {t.alm_filter_hint};
    border: none;
    border-radius: 4px;
    padding: 0;
    font-size: 12px;
    font-weight: 600;
}}
#CreatedDateBox QPushButton#AlmCreatedDateClearButton:hover {{
    background: {t.alm_member_card_hover_bg};
    color: {t.alm_table_text};
}}
#AlmFilterFieldCombo {{
    background-color: {t.alm_filter_field_bg};
    color: {t.alm_filter_field_text};
    border: 1px solid {t.alm_filter_field_border};
    border-radius: 6px;
    padding: 0 26px 0 8px;
    min-height: 28px;
    max-height: 28px;
    font-size: 12px;
}}
#AlmFilterFieldCombo::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    border: none;
    width: 22px;
    border-left: 1px solid {t.alm_member_card_border};
    background: transparent;
}}
#AlmFilterFieldCombo::down-arrow {{
    image: url("{combo_arrow_path}");
    width: 12px;
    height: 12px;
    subcontrol-position: center;
}}
#AlmFilterFieldCombo:hover {{
    border-color: {t.alm_table_header_border};
}}
#AlmFilterFieldCombo:focus {{
    border-color: {focus_border};
}}
#AlmFilterFieldCombo QAbstractItemView {{
    background-color: {t.alm_filter_panel_bg};
    color: {t.alm_filter_field_text};
    border: 1px solid {t.alm_filter_field_border};
    selection-background-color: {t.alm_table_selection_bg};
    outline: none;
    padding: 4px;
}}
#AlmFilterFieldCombo QAbstractItemView::item {{
    min-height: 26px;
    padding: 2px 8px;
}}
#MemberChip {{
    background-color: {t.alm_member_card_bg};
    border: 1px solid {t.alm_member_card_border};
    border-radius: 10px;
    max-height: 22px;
}}
#MemberChip:hover {{
    background-color: {t.alm_member_card_hover_bg};
    border-color: {t.accent_border};
}}
#MemberChip QLabel#MemberNameLabel {{
    color: {t.alm_filter_field_text};
    font-size: 11px;
    background: transparent;
    border: none;
    padding: 0;
}}
#MemberChip QPushButton {{
    background: transparent;
    color: {t.alm_filter_hint};
    border: none;
    border-radius: 7px;
    padding: 0;
    min-width: 14px;
    max-width: 14px;
    min-height: 14px;
    max-height: 14px;
    font-size: 12px;
    font-weight: 600;
}}
#MemberChip QPushButton:hover {{
    background: {t.alm_member_card_hover_bg};
    color: {t.accent};
}}
""".replace("\\", "/")


def install_alm_table_tooltip_style() -> None:
    """全局 QToolTip 样式（ALM 表格悬停与主窗口共用）。"""
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return
    _apply_app_tooltip_style(app)


def _apply_app_tooltip_style(app) -> None:
    base = app.styleSheet() or ""
    marker = _ALM_TOOLTIP_STYLE_MARKER
    if marker in base:
        base = base[: base.index(marker)].rstrip()
    app.setStyleSheet(f"{base}\n{marker}\n{ALM_TABLE_TOOLTIP_STYLE}")


# 模块加载时按当前生效主题初始化（避免在 theme_manager 之前 import 时样式为空）
try:
    from components.alm.theme_bridge import global_theme_manager

    refresh_alm_theme_styles(global_theme_manager.effective_theme)
except Exception:
    from utils.app_theme_manager import global_app_theme_manager

    refresh_alm_theme_styles(getattr(global_app_theme_manager, "effective_theme", "dark"))
