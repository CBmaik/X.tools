"""由 ThemeTokens 生成的弹窗/下拉/日期等组件 QSS。"""

from __future__ import annotations

from PyQt6.QtGui import QColor

from utils.color_utils import qcolor_from_css, qss_color
from utils.theme_manager import global_theme_manager
from utils.theme_tokens import ThemeTokens


def _alpha_qss(css: str, alpha: int) -> str:
    color = qcolor_from_css(css)
    color.setAlpha(max(0, min(255, int(alpha))))
    return color.name(QColor.NameFormat.HexArgb)


def _t() -> ThemeTokens:
    return global_theme_manager.tokens


def http_log_popup_tokens() -> ThemeTokens:
    """接口请求日志：主窗口浅色时用深色 token。"""
    from utils.theme_tokens import THEME_DARK, tokens_for_theme

    if global_theme_manager.is_dark:
        return _t()
    return tokens_for_theme(THEME_DARK)


def todo_popup_tokens() -> ThemeTokens:
    """待办清单：与主窗口反色（主窗口浅→弹窗深，主窗口深→弹窗浅）。"""
    from utils.theme_tokens import THEME_DARK, THEME_LIGHT, tokens_for_theme

    if global_theme_manager.is_dark:
        return tokens_for_theme(THEME_LIGHT)
    return tokens_for_theme(THEME_DARK)


def todo_popup_is_dark() -> bool:
    from utils.theme_tokens import THEME_DARK, tokens_for_theme

    return todo_popup_tokens() == tokens_for_theme(THEME_DARK)


def todo_popup_list_bg(*, opaque: bool = False) -> str:
    """待办列表区背景；opaque 用于日历等需实底、避免透黑的控件。"""
    t = todo_popup_tokens()
    is_dark = todo_popup_is_dark()
    base = t.popup_meta_bg if is_dark else t.row_divider
    if opaque:
        return qss_color(base)
    return _alpha_qss(base, 195 if is_dark else 205)


def dialog_stylesheet() -> str:
    t = _t()
    return f"""
    QDialog {{
        background: {t.dialog_bg};
        border: 1px solid {t.dialog_border};
        border-radius: 10px;
    }}
    QLabel {{
        color: {t.text_primary};
        background: transparent;
    }}
    QLabel#LoginTitle, QLabel#AuthorizationTitle, QLabel#Title {{
        font-size: 18px;
        font-weight: 700;
    }}
    QLabel#LoginHint, QLabel#Hint {{
        color: {t.dialog_hint};
        font-size: 12px;
    }}
    QLabel#AuthorizationTitle {{
        font-size: 17px;
    }}
    QLabel#AuthorizationFieldLabel {{
        color: {t.text_secondary};
        font-size: 12px;
        font-weight: 600;
    }}
    QTextEdit#AuthorizationInput {{
        background: {t.dialog_input_bg};
        color: {t.input_text};
        border: 1px solid {t.input_border};
        border-radius: 8px;
        padding: 0;
        selection-background-color: {t.primary_btn};
        selection-color: #ffffff;
    }}
    QTextEdit#AuthorizationInput:hover {{
        border-color: {t.alm_filter_field_border};
        background: {t.alm_filter_field_bg};
    }}
    QTextEdit#AuthorizationInput:focus {{
        border: 1px solid {t.focus_ring};
        background: {t.alm_filter_field_bg};
    }}
    QLabel#Field {{
        color: {t.text_secondary};
        font-size: 12px;
        font-weight: 600;
    }}
    QCheckBox {{
        color: {t.text_secondary};
        background: transparent;
        spacing: 8px;
    }}
    QCheckBox::indicator {{
        width: 14px;
        height: 14px;
    }}
    QLineEdit, QTextEdit, QPlainTextEdit {{
        background: {t.dialog_input_bg};
        color: {t.input_text};
        border: 1px solid {t.input_border};
        border-radius: 6px;
        padding: 8px 10px;
    }}
    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus {{
        border-color: {t.focus_ring};
    }}
    QPushButton {{
        background: {t.btn_bg};
        color: {t.btn_text};
        border: none;
        border-radius: 6px;
        padding: 8px 14px;
    }}
    QPushButton:hover {{
        background: {t.btn_bg_hover};
    }}
    QPushButton#LoginPrimary, QPushButton#Primary {{
        background: {t.primary_btn};
        color: #ffffff;
        font-weight: 600;
    }}
    QPushButton#LoginPrimary:hover, QPushButton#Primary:hover {{
        background: {t.primary_btn_hover};
    }}
    """


def member_dropdown_stylesheet() -> str:
    t = _t()
    return f"""
    QFrame#MemberDropdown {{
        background: {t.popup_bg};
        border: 1px solid {t.popup_border};
        border-radius: 6px;
    }}
    QFrame#MemberDropdown QListWidget {{
        background: transparent;
        border: none;
        outline: none;
        padding: 4px;
    }}
    QFrame#MemberDropdown QListWidget::item {{
        border-radius: 4px;
        padding: 0;
        margin: 0;
    }}
    QFrame#MemberDropdown QListWidget::item:hover {{
        background: {t.popup_item_hover};
    }}
    QFrame#MemberDropdown QListWidget::item:selected {{
        background: {t.popup_item_hover};
    }}
    QFrame#MemberDropdown QLabel#MemberNameLabel {{
        color: {t.text_primary};
        font-size: 13px;
        background: transparent;
    }}
    """


def member_dropdown_row_text_style() -> str:
    t = _t()
    return f"color: {t.text_primary}; background: transparent;"


def searchable_filter_popup_stylesheet() -> str:
    t = _t()
    return f"""
    QFrame#SearchableFilterPopup {{
        background: {t.popup_bg};
        border: 1px solid {t.popup_border};
        border-radius: 6px;
    }}
    QFrame#SearchableFilterSearchBox {{
        background: {t.alm_filter_field_bg};
        border: 1px solid {t.alm_filter_field_border};
        border-radius: 4px;
    }}
    QLineEdit#SearchableFilterSearchInput {{
        background: transparent;
        border: none;
        color: {t.alm_filter_field_text};
        font-size: 12px;
        padding: 0 2px;
    }}
    QFrame#SearchableFilterPopup QListWidget {{
        background: transparent;
        border: none;
        outline: none;
        padding: 2px 4px 4px 4px;
    }}
    QFrame#SearchableFilterPopup QListWidget::item {{
        border-radius: 4px;
        padding: 4px 8px;
        margin: 0;
        color: {t.text_primary};
        font-size: 12px;
    }}
    QFrame#SearchableFilterPopup QListWidget::item:hover {{
        background: {t.popup_item_hover};
    }}
    QFrame#SearchableFilterPopup QListWidget::item:selected {{
        background: {t.popup_item_hover};
    }}
    """


def assignee_picker_popup_stylesheet() -> str:
    t = _t()
    return f"""
    QFrame#AssigneeMemberPickerPopup {{
        background: {t.popup_bg};
        border: 1px solid {t.popup_border};
        border-radius: 6px;
    }}
    QFrame#AssigneeMemberPickerSearchBox {{
        background: {t.alm_filter_field_bg};
        border: 1px solid {t.alm_filter_field_border};
        border-radius: 4px;
    }}
    QLineEdit#AssigneeMemberPickerSearchInput {{
        background: transparent;
        border: none;
        color: {t.input_text};
        font-size: 12px;
        padding: 0;
    }}
    QFrame#AssigneeMemberPickerPopup QListWidget {{
        background: transparent;
        border: none;
        outline: none;
        padding: 2px 0;
    }}
    QFrame#AssigneeMemberPickerPopup QListWidget::item {{
        border-radius: 4px;
        padding: 0;
        margin: 0;
    }}
    QFrame#AssigneeMemberPickerPopup QListWidget::item:hover {{
        background: {t.popup_item_hover};
    }}
    QFrame#AssigneeMemberPickerPopup QListWidget::item:selected {{
        background: {t.popup_item_hover};
    }}
    QLabel#AssigneeMemberPickerMemberPrimary {{
        color: {t.text_primary};
        font-size: 12px;
        background: transparent;
    }}
    QLabel#AssigneeMemberPickerMemberSecondary {{
        color: {t.text_muted};
        font-size: 11px;
        background: transparent;
    }}
    """


def http_log_popup_stylesheet() -> str:
    t = http_log_popup_tokens()
    return f"""
    #HttpRequestLogPopup {{
        background: {t.popup_bg};
        border: 1px solid {t.popup_border};
        border-radius: 6px;
    }}
    """


def todo_popup_stylesheet() -> str:
    from utils.scrollbar_styles import get_public_scrollbar_style

    t = todo_popup_tokens()
    is_dark = todo_popup_is_dark()
    list_bg = todo_popup_list_bg()
    list_bg_opaque = todo_popup_list_bg(opaque=True)
    input_bg = _alpha_qss(t.table_bg if is_dark else "#ffffff", 225 if is_dark else 240)
    return f"""
    QWidget#TodoPopup {{
        background: transparent;
    }}
    QFrame#TodoPopupGlass {{
        background: transparent;
        border: none;
    }}
    QLabel#TodoPopupTitle {{
        color: {t.text_primary};
        font-size: 14px;
        font-weight: 600;
        background: transparent;
    }}
    QLabel#TodoPopupStats {{
        color: {t.text_secondary};
        font-size: 12px;
        background: transparent;
        padding-left: 6px;
    }}
    QLabel#TodoPopupEmpty {{
        color: {t.text_secondary};
        font-size: 13px;
        background: transparent;
        padding: 24px 12px;
    }}
    QFrame#TodoPopupInputFrame {{
        background: {input_bg};
        border: 1px solid {t.alm_filter_field_border};
        border-radius: 12px;
    }}
    QLineEdit#TodoPopupInput {{
        background: transparent;
        border: none;
        color: {t.input_text};
        font-size: 13px;
        padding: 0;
        min-height: 0;
        max-height: 24px;
    }}
    QLineEdit#TodoPopupInput::placeholder {{
        color: {t.table_text_muted};
    }}
    QPushButton#TodoPopupAddBtn {{
        background: {t.accent_soft};
        color: {t.accent};
        border: 1px solid {t.accent_border};
        border-radius: 8px;
        font-size: 12px;
        font-weight: 600;
        padding: 0 10px;
        min-height: 24px;
        max-height: 24px;
    }}
    QPushButton#TodoPopupAddBtn:hover {{
        background: {t.accent_border};
        color: {t.text_on_accent};
    }}
    QPushButton#TodoPopupAddBtn:disabled {{
        color: {t.table_text_muted};
        background: {t.btn_bg};
        border-color: {t.alm_filter_field_border};
    }}
    QWidget#TodoPopupGroupTabBar {{
        background: transparent;
    }}
    QScrollArea#TodoPopupGroupTabScroll {{
        background: transparent;
        border: none;
    }}
    QWidget#TodoPopupGroupTabHost {{
        background: transparent;
    }}
    QFrame#TodoPopupListCard {{
        background: transparent;
        border: none;
    }}
    QFrame#TodoPopupTabShell {{
        background: {list_bg_opaque};
        border: 1px solid {t.popup_border};
        border-bottom: none;
        border-top-left-radius: 12px;
        border-top-right-radius: 12px;
    }}
    QPushButton#TodoPopupGroupTabBtn {{
        background: transparent;
        color: {t.text_secondary};
        border: none;
        border-bottom: 2px solid transparent;
        padding: 4px 8px 6px 8px;
        font-size: 12px;
        min-height: 22px;
        max-height: 26px;
    }}
    QPushButton#TodoPopupGroupTabBtn:hover {{
        color: {t.text_primary};
    }}
    QPushButton#TodoPopupGroupTabBtn:checked {{
        color: {t.text_primary};
        border-bottom: 2px solid {t.accent};
        font-weight: 600;
    }}
    QPushButton#TodoPopupGroupAddBtn {{
        background: transparent;
        color: {t.text_secondary};
        border: 1px dashed {t.alm_filter_field_border};
        border-radius: 6px;
        font-size: 14px;
        padding: 0;
    }}
    QPushButton#TodoPopupGroupAddBtn:hover {{
        color: {t.accent};
        border-color: {t.accent_border};
    }}
    QLineEdit#TodoPopupGroupTabEdit {{
        background: {input_bg};
        border: 1px solid {t.accent_border};
        border-radius: 6px;
        color: {t.input_text};
        font-size: 12px;
        padding: 0 6px;
        min-height: 0;
        max-height: 24px;
    }}
    QPushButton#TodoPopupMinimizeBtn,
    QPushButton#TodoPopupCloseBtn {{
        background: {_alpha_qss(t.table_bg if is_dark else "#ffffff", 180 if is_dark else 210)};
        color: {t.text_secondary};
        border: 1px solid {t.alm_member_card_border};
        border-radius: 8px;
        font-size: 12px;
    }}
    QPushButton#TodoPopupMinimizeBtn:hover,
    QPushButton#TodoPopupCloseBtn:hover {{
        background: {t.btn_bg_hover};
        color: {t.text_primary};
    }}
    QFrame#TodoPopupMinimizedChip {{
        background: transparent;
        border: none;
    }}
    QLabel#TodoPopupMinimizedLabel {{
        color: {t.text_primary};
        font-size: 13px;
        font-weight: 600;
        background: transparent;
    }}
    QPushButton#TodoPopupClearBtn {{
        background: transparent;
        color: {t.text_secondary};
        border: none;
        border-radius: 8px;
        font-size: 12px;
        padding: 4px 8px;
    }}
    QPushButton#TodoPopupClearBtn:hover {{
        color: {t.accent};
    }}
    QWidget#TodoPopupFooter {{
        background: transparent;
    }}
    QFrame#TodoPopupListShell {{
        background: {list_bg};
        border: 1px solid {t.popup_border};
        border-top: none;
        border-bottom-left-radius: 12px;
        border-bottom-right-radius: 12px;
        border-top-left-radius: 0;
        border-top-right-radius: 0;
    }}
    QWidget#TodoPopupRowLeading,
    QWidget#TodoPopupRowTrailing {{
        background: transparent;
    }}
    QWidget#TodoPopupRow {{
        background: transparent;
        border: none;
        border-radius: 0;
    }}
    QWidget#TodoPopupRow[showDivider="true"] {{
        border-bottom: 1px solid {t.row_divider};
    }}
    QWidget#TodoPopupRow:hover {{
        background: {_alpha_qss(t.accent_soft, 90 if is_dark else 110)};
    }}
    QLabel#TodoPopupItemText {{
        color: {t.table_text_primary};
        font-size: 13px;
        background: transparent;
        padding-top: 5px;
    }}
    QLabel#TodoPopupItemText[done="true"] {{
        color: {t.table_text_muted};
        text-decoration: line-through;
    }}
    QLineEdit#TodoPopupItemEdit {{
        background: {input_bg};
        border: 1px solid {t.accent_border};
        border-radius: 6px;
        color: {t.input_text};
        font-size: 13px;
        padding: 0 6px;
        min-height: 0;
        max-height: 24px;
    }}
    QLabel#TodoPopupDueDate {{
        color: {t.text_secondary};
        font-size: 12px;
        background: transparent;
        padding: 0 4px;
        min-height: 26px;
        max-height: 26px;
        border-radius: 6px;
    }}
    QLabel#TodoPopupDueDate:hover {{
        color: {t.accent};
        background: {_alpha_qss(t.accent_soft, 80 if is_dark else 100)};
    }}
    QLabel#TodoPopupDueDate[done="true"] {{
        color: {t.table_text_muted};
    }}
    QLabel#TodoPopupDueDate[overdue="true"] {{
        color: {t.error_text};
        font-weight: 600;
    }}
    QLabel#TodoPopupDueDate[overdue="true"]:hover {{
        color: {t.error_text};
    }}
    QPushButton#TodoPopupTimeBtn,
    QPushButton#TodoPopupMoveBtn {{
        background: transparent;
        border: none;
        border-radius: 6px;
        min-width: 26px;
        max-width: 26px;
        min-height: 26px;
        max-height: 26px;
    }}
    QPushButton#TodoPopupTimeBtn:hover,
    QPushButton#TodoPopupMoveBtn:hover {{
        background: {_alpha_qss(t.accent_soft, 100 if is_dark else 120)};
    }}
    QScrollArea#TodoPopupScroll {{
        background: transparent;
        border: none;
    }}
    QScrollArea#TodoPopupScroll > QWidget > QWidget {{
        background: transparent;
    }}
    QWidget#TodoPopupListHost {{
        background: transparent;
    }}
    QScrollBar#TodoPopupScrollBar:vertical,
    QScrollBar#TodoPopupScrollBar:horizontal {{
        background: transparent;
        border: none;
    }}
    QAbstractScrollArea::corner {{
        background: {list_bg_opaque};
        border: none;
    }}
    """ + get_public_scrollbar_style(t)


def todo_calendar_nav_button_stylesheet() -> str:
    t = todo_popup_tokens()
    is_dark = todo_popup_is_dark()
    return f"""
    QToolButton {{
        color: {qss_color(t.text_primary)};
        background: transparent;
        border: none;
        border-radius: 4px;
        padding: 2px 8px;
        font-size: 15px;
        font-weight: 600;
        min-width: 22px;
    }}
    QToolButton:hover {{
        color: {qss_color(t.text_primary)};
        background: {_alpha_qss(t.accent_soft, 100 if is_dark else 120)};
    }}
    QToolButton:pressed {{
        background: {_alpha_qss(t.accent_soft, 140 if is_dark else 160)};
    }}
    """


def todo_calendar_month_header_button_stylesheet() -> str:
    t = todo_popup_tokens()
    is_dark = todo_popup_is_dark()
    return f"""
    QToolButton {{
        color: {qss_color(t.text_primary)};
        background: transparent;
        border: none;
        border-radius: 4px;
        padding: 4px 6px;
        font-weight: 600;
    }}
    QToolButton::menu-indicator,
    QToolButton::down-arrow {{
        image: none;
        width: 0px;
        height: 0px;
        border: none;
        padding: 0px;
        margin: 0px;
    }}
    QToolButton:hover {{
        color: {qss_color(t.text_primary)};
        background: {_alpha_qss(t.accent_soft, 100 if is_dark else 120)};
    }}
    """


def build_alm_calendar_today_format():
    """ALM 筛选日历「今天」单元格：主题色描边感 + 加粗，与选中态区分。"""
    from PyQt6.QtGui import QBrush, QFont, QTextCharFormat

    t = _t()
    fmt = QTextCharFormat()
    accent = qcolor_from_css(t.link_accent)
    if accent.isValid():
        fmt.setForeground(QBrush(accent))
        fmt.setFontWeight(QFont.Weight.DemiBold)
        soft = qcolor_from_css(t.accent_soft)
        if soft.isValid():
            fmt.setBackground(QBrush(soft))
    return fmt


def build_todo_calendar_today_format():
    """待办日历「今天」单元格：高对比底色 + 加粗，便于辨认。"""
    from PyQt6.QtGui import QBrush, QFont, QTextCharFormat

    t = todo_popup_tokens()
    fmt = QTextCharFormat()
    bg = qcolor_from_css(t.accent)
    if bg.isValid():
        fmt.setBackground(QBrush(bg))
    fg = qcolor_from_css(t.text_on_accent)
    if fg.isValid():
        fmt.setForeground(QBrush(fg))
    fmt.setFontWeight(QFont.Weight.DemiBold)
    return fmt


def apply_todo_calendar_palette(calendar) -> None:
    """Fusion 日历表格默认 Palette 易露黑底，需与待办列表区对齐。"""
    from PyQt6.QtGui import QPalette

    t = todo_popup_tokens()
    bg = qcolor_from_css(todo_popup_list_bg(opaque=True))
    if not bg.isValid():
        return
    text = qcolor_from_css(t.text_primary)
    palette = calendar.palette()
    palette.setColor(QPalette.ColorRole.Window, bg)
    palette.setColor(QPalette.ColorRole.Base, bg)
    palette.setColor(QPalette.ColorRole.AlternateBase, bg)
    palette.setColor(QPalette.ColorRole.Button, bg)
    if text.isValid():
        palette.setColor(QPalette.ColorRole.WindowText, text)
        palette.setColor(QPalette.ColorRole.Text, text)
    calendar.setPalette(palette)
    calendar.setAutoFillBackground(True)


def todo_date_picker_stylesheet() -> str:
    """待办日期选择弹窗：背景与待办清单列表区一致。"""
    t = todo_popup_tokens()
    is_dark = todo_popup_is_dark()
    surface_bg = todo_popup_list_bg(opaque=True)
    footer_btn_bg = _alpha_qss(t.table_bg if is_dark else "#ffffff", 180 if is_dark else 210)
    hover_bg = _alpha_qss(t.accent_soft, 90 if is_dark else 110)
    return f"""
    QDialog#TodoDatePickerPopup {{
        background: {surface_bg};
        border: 1px solid {t.popup_border};
        border-radius: 12px;
    }}
    QDialog#TodoDatePickerPopup QCalendarWidget#TodoDatePickerCalendar {{
        background: {surface_bg};
        color: {qss_color(t.text_primary)};
        border: none;
    }}
    QDialog#TodoDatePickerPopup QCalendarWidget#TodoDatePickerCalendar QTableView {{
        background: {surface_bg};
        alternate-background-color: {surface_bg};
        gridline-color: {t.row_divider};
        selection-background-color: {qss_color(t.accent_soft)};
        selection-color: {qss_color(t.text_primary)};
        outline: none;
    }}
    QDialog#TodoDatePickerPopup QCalendarWidget#TodoDatePickerCalendar QHeaderView {{
        background: {surface_bg};
        color: {qss_color(t.text_secondary)};
    }}
    QDialog#TodoDatePickerPopup QCalendarWidget#TodoDatePickerCalendar QMenu {{
        background: {qss_color(t.popup_bg)};
        color: {qss_color(t.text_primary)};
        border: 1px solid {qss_color(t.popup_border)};
    }}
    QDialog#TodoDatePickerPopup QCalendarWidget#TodoDatePickerCalendar QSpinBox {{
        background: {qss_color(t.input_bg)};
        color: {qss_color(t.input_text)};
        border: 1px solid {qss_color(t.alm_filter_field_border)};
        border-radius: 4px;
    }}
    QDialog#TodoDatePickerPopup QCalendarWidget#TodoDatePickerCalendar QAbstractItemView {{
        background: {surface_bg};
        color: {qss_color(t.text_primary)};
        selection-background-color: {qss_color(t.accent_soft)};
        selection-color: {qss_color(t.text_primary)};
    }}
    QDialog#TodoDatePickerPopup QCalendarWidget#TodoDatePickerCalendar QWidget#qt_calendar_navigationbar {{
        background: {surface_bg};
    }}
    QDialog#TodoDatePickerPopup QWidget#TodoDatePickerFooter {{
        background: {surface_bg};
    }}
    QDialog#TodoDatePickerPopup QPushButton#TodoDatePickerTodayBtn,
    QDialog#TodoDatePickerPopup QPushButton#TodoDatePickerClearBtn {{
        background: {footer_btn_bg};
        color: {t.text_secondary};
        border: 1px solid {t.alm_member_card_border};
        border-radius: 8px;
        padding: 4px 12px;
        font-size: 12px;
    }}
    QDialog#TodoDatePickerPopup QPushButton#TodoDatePickerTodayBtn:hover,
    QDialog#TodoDatePickerPopup QPushButton#TodoDatePickerClearBtn:hover {{
        color: {t.text_primary};
        border-color: {t.alm_filter_field_border};
        background: {hover_bg};
    }}
    """


def http_log_popup_title_style() -> str:
    t = http_log_popup_tokens()
    return f"color: {t.text_primary}; font-size: 13px; font-weight: 600;"


def http_log_popup_close_btn_style() -> str:
    t = http_log_popup_tokens()
    return f"""
    QPushButton {{
        background: transparent;
        color: {t.text_secondary};
        border: 1px solid {t.alm_member_card_border};
        border-radius: 4px;
        font-size: 12px;
    }}
    QPushButton:hover {{
        background: {t.btn_bg_hover};
        color: {t.text_primary};
    }}
    """


def http_log_popup_meta_frame_style() -> str:
    t = http_log_popup_tokens()
    return f"QFrame {{ background: {t.popup_meta_bg}; border-radius: 5px; }}"


def http_log_popup_meta_text_style(*, bold: bool = False) -> str:
    t = http_log_popup_tokens()
    weight = "font-weight: 600;" if bold else ""
    return f"color: {t.text_primary}; font-size: 12px; {weight}"


def http_log_popup_hint_style() -> str:
    t = http_log_popup_tokens()
    return f"color: {t.text_muted}; font-size: 11px;"


def http_log_popup_body_style() -> str:
    t = http_log_popup_tokens()
    return f"""
    QPlainTextEdit {{
        background: {t.code_bg};
        color: {t.code_text};
        border: 1px solid {t.code_border};
        border-radius: 5px;
        font-size: 11px;
        padding: 8px;
    }}
    """


def xiaotai_input_popup_stylesheet() -> str:
    """顶层窗口透明，圆角与底色由内层 Surface 绘制，避免四角露黑。"""
    return """
    #XiaotaiInputPopup {
        background: transparent;
    }
    """


def xiaotai_input_surface_style() -> str:
    t = _t()
    return f"""
    QFrame#XiaotaiInputSurface {{
        background: {t.popup_bg};
        border: 1px solid {t.popup_border};
        border-radius: 14px;
    }}
    """


def xiaotai_input_bar_style() -> str:
    t = _t()
    return f"""
    QFrame#XiaotaiInputBar {{
        background: {t.input_bg};
        border: 1px solid {t.input_border};
        border-radius: 10px;
    }}
    """


def xiaotai_reply_popup_stylesheet() -> str:
    return """
    #XiaotaiReplyPopup {
        background: transparent;
    }
    """


def xiaotai_reply_surface_style() -> str:
    t = _t()
    return f"""
    QFrame#XiaotaiReplySurface {{
        background: {t.popup_bg};
        border: 1px solid {t.popup_border};
        border-radius: 14px;
    }}
    #XiaotaiAccentBar {{
        background: {t.accent};
        border: none;
        border-top-left-radius: 13px;
        border-top-right-radius: 13px;
        min-height: 2px;
        max-height: 2px;
    }}
    """


def xiaotai_popup_title_style() -> str:
    t = _t()
    return (
        f"color: {t.text_primary}; font-size: 14px; font-weight: 600; "
        "background: transparent; padding: 0;"
    )


def xiaotai_popup_subtitle_style() -> str:
    t = _t()
    return f"color: {t.text_muted}; font-size: 12px; background: transparent;"


def xiaotai_popup_status_chip_style() -> str:
    t = _t()
    return (
        f"color: {t.text_secondary}; font-size: 12px; background: transparent; "
        "border: none; padding: 0;"
    )


def xiaotai_popup_header_divider_style() -> str:
    t = _t()
    return f"background: {t.popup_border}; max-height: 1px; min-height: 1px; border: none;"


def xiaotai_popup_body_frame_style() -> str:
    return """
    QFrame#XiaotaiReplyBodyFrame {
        background: transparent;
        border: none;
    }
    """


def xiaotai_popup_footer_frame_style() -> str:
    return "background: transparent; border: none;"


def xiaotai_popup_close_btn_style() -> str:
    t = _t()
    return f"""
    QPushButton {{
        background: transparent;
        color: {t.text_muted};
        border: none;
        border-radius: 11px;
        font-size: 16px;
        font-weight: 400;
        padding: 0;
        min-width: 22px;
        max-width: 22px;
        min-height: 22px;
        max-height: 22px;
    }}
    QPushButton:hover {{
        background: {t.btn_bg_hover};
        color: {t.text_primary};
    }}
    """


def xiaotai_popup_line_input_style() -> str:
    t = _t()
    return f"""
    QLineEdit {{
        background: transparent;
        color: {t.text_primary};
        border: none;
        font-size: 13px;
        padding: 0 10px;
        min-height: 20px;
        selection-background-color: {t.accent_soft};
    }}
    QLineEdit::placeholder {{
        color: {t.text_muted};
    }}
    """


def xiaotai_popup_reply_style() -> str:
    t = _t()
    return f"""
    QTextEdit#XiaotaiReplyBody {{
        background: transparent;
        color: {t.text_primary};
        border: none;
        font-size: 13px;
        padding: 2px 0;
        selection-background-color: {t.accent_soft};
    }}
    """


def xiaotai_popup_chip_style() -> str:
    t = _t()
    chip = f"""
        background: transparent;
        color: {t.text_muted};
        border: none;
        border-radius: 8px;
        font-size: 11px;
        padding: 2px 6px;
        min-height: 20px;
        max-height: 26px;
    """
    return f"""
    QPushButton, QToolButton {{
        {chip}
    }}
    QPushButton:hover, QToolButton:hover {{
        background: {t.btn_bg_hover};
        color: {t.text_primary};
    }}
    QPushButton:checked {{
        background: {t.accent_soft};
        color: {t.accent};
        font-weight: 600;
    }}
    """


def xiaotai_popup_quick_menu_style() -> str:
    return (
        xiaotai_popup_chip_style()
        + """
    QToolButton::menu-indicator {
        image: none;
        width: 0;
        height: 0;
        border: none;
        padding: 0;
        margin: 0;
    }
    """
    )


def xiaotai_popup_primary_btn_style() -> str:
    """发送：浅底 + 强调色文字，避免整块实心橙过于抢眼。"""
    t = _t()
    return f"""
    QPushButton {{
        background: {t.accent_soft};
        color: {t.accent};
        border: 1px solid {t.accent_border};
        border-radius: 8px;
        font-size: 12px;
        font-weight: 600;
        padding: 0 12px;
    }}
    QPushButton:hover {{
        background: {t.accent_border};
        color: {t.accent};
    }}
    QPushButton:pressed {{
        background: {t.accent_soft};
        color: {t.accent};
    }}
    QPushButton:disabled {{
        background: {t.btn_bg};
        color: {t.text_muted};
        border: 1px solid {t.input_border};
    }}
    """


def xiaotai_popup_stop_btn_style() -> str:
    t = _t()
    return f"""
    QPushButton {{
        background: {t.accent_soft};
        color: {t.accent};
        border: 1px solid {t.accent_border};
        border-radius: 6px;
        font-size: 11px;
        font-weight: 600;
        padding: 4px 10px;
        min-height: 22px;
        max-height: 22px;
    }}
    QPushButton:hover {{
        background: {t.accent_soft};
        color: {t.text_primary};
        border-color: {t.accent};
    }}
    QPushButton:disabled {{
        background: transparent;
        color: {t.text_muted};
        border-color: {t.popup_border};
    }}
    """


def calendar_month_header_button_stylesheet() -> str:
    """年月标题钮：无下拉三角，仅文字。"""
    t = _t()
    return f"""
    QToolButton {{
        color: {qss_color(t.link_accent)};
        background: transparent;
        border: none;
        border-radius: 4px;
        padding: 4px 6px;
        font-weight: 600;
    }}
    QToolButton::menu-indicator,
    QToolButton::down-arrow {{
        image: none;
        width: 0px;
        height: 0px;
        border: none;
        padding: 0px;
        margin: 0px;
    }}
    QToolButton:hover {{
        background: {qss_color(t.popup_item_hover)};
    }}
    """


def calendar_nav_button_stylesheet() -> str:
    """月份左右切换钮（与年月下拉区分）。"""
    t = _t()
    return f"""
    QToolButton {{
        color: {qss_color(t.text_primary)};
        background: transparent;
        border: none;
        border-radius: 4px;
        padding: 2px 8px;
        font-size: 15px;
        font-weight: 600;
        min-width: 22px;
    }}
    QToolButton:hover {{
        color: {qss_color(t.icon_hover)};
        background: {qss_color(t.popup_item_hover)};
    }}
    QToolButton:pressed {{
        background: {qss_color(t.icon_btn_pressed_bg)};
    }}
    """


def calendar_popup_stylesheet() -> str:
    t = _t()
    return f"""
    QDialog {{
        background: {t.calendar_bg};
        border: 1px solid {t.calendar_border};
        border-radius: 8px;
    }}
    QCalendarWidget {{
        background: {t.calendar_bg};
        color: {qss_color(t.text_primary)};
        border: none;
    }}
    QCalendarWidget QToolButton#qt_calendar_prevmonth,
    QCalendarWidget QToolButton#qt_calendar_nextmonth {{
        color: {qss_color(t.text_primary)};
        background: transparent;
        border: none;
        border-radius: 4px;
        padding: 2px 8px;
        font-size: 15px;
        font-weight: 600;
        min-width: 22px;
    }}
    QCalendarWidget QToolButton#qt_calendar_prevmonth:hover,
    QCalendarWidget QToolButton#qt_calendar_nextmonth:hover {{
        color: {qss_color(t.icon_hover)};
        background: {qss_color(t.popup_item_hover)};
    }}
    QCalendarWidget QToolButton#qt_calendar_monthbutton,
    QCalendarWidget QToolButton#qt_calendar_yearbutton {{
        color: {qss_color(t.link_accent)};
        background: transparent;
        border: none;
        border-radius: 4px;
        padding: 4px 6px;
        font-weight: 600;
    }}
    QCalendarWidget QToolButton#qt_calendar_monthbutton::menu-indicator,
    QCalendarWidget QToolButton#qt_calendar_monthbutton::down-arrow {{
        image: none;
        width: 0px;
        height: 0px;
        border: none;
        padding: 0px;
        margin: 0px;
    }}
    QCalendarWidget QToolButton#qt_calendar_monthbutton:hover,
    QCalendarWidget QToolButton#qt_calendar_yearbutton:hover {{
        background: {qss_color(t.popup_item_hover)};
    }}
    QCalendarWidget QMenu {{
        background: {qss_color(t.popup_bg)};
        color: {qss_color(t.text_primary)};
        border: 1px solid {qss_color(t.popup_border)};
    }}
    QCalendarWidget QSpinBox {{
        background: {qss_color(t.input_bg)};
        color: {qss_color(t.input_text)};
        border: 1px solid {qss_color(t.input_border)};
        border-radius: 4px;
    }}
    QCalendarWidget QAbstractItemView {{
        background: {qss_color(t.calendar_bg)};
        color: {qss_color(t.text_primary)};
        selection-background-color: {qss_color(t.alm_table_selection_bg)};
        selection-color: {qss_color(t.text_primary)};
    }}
    QCalendarWidget QWidget#qt_calendar_navigationbar {{
        background: {qss_color(t.calendar_bg)};
    }}
    QPushButton#TodayButton {{
        background: {qss_color(t.calendar_bg)};
        color: {qss_color(t.link_accent)};
        border: none;
        border-top: 1px solid {qss_color(t.popup_border)};
        padding: 8px 12px;
        font-weight: 600;
        font-size: 12px;
    }}
    QPushButton#TodayButton:hover {{
        background: {qss_color(t.popup_item_hover)};
    }}
    """


def datetime_picker_container_style() -> str:
    t = _t()
    return f"""
    QFrame {{
        background: {t.input_bg};
        border: 1px solid {t.input_border};
        border-radius: 4px;
    }}
    """


def datetime_picker_label_style() -> str:
    t = _t()
    return f"color: {t.input_text}; background: transparent; border: none;"


def datetime_picker_focus_in_style() -> str:
    t = _t()
    return f"""
    QFrame {{
        background: {t.input_bg};
        border: 1px solid {t.focus_ring};
        border-radius: 4px;
    }}
    """


def datetime_picker_focus_out_style() -> str:
    return datetime_picker_container_style()


def datetime_picker_calendar_style() -> str:
    return calendar_popup_stylesheet()


def datetime_picker_list_style() -> str:
    t = _t()
    return f"""
    QListWidget {{
        background: {t.popup_bg};
        color: {t.text_primary};
        border: 1px solid {t.popup_border};
        border-radius: 4px;
        outline: none;
    }}
    QListWidget::item {{
        padding: 4px;
    }}
    QListWidget::item:selected {{
        background: {t.popup_item_hover};
        color: {t.text_primary};
    }}
    """


def datetime_picker_save_button_style() -> str:
    t = _t()
    return f"""
    QPushButton {{
        background: {t.primary_btn};
        color: #ffffff;
        border: none;
        border-radius: 4px;
        padding: 4px 10px;
    }}
    QPushButton:hover {{
        background: {t.primary_btn_hover};
    }}
    """


def context_menu_stylesheet() -> str:
    t = _t()
    return f"""
    QMenu {{
        background-color: {t.popup_bg};
        border: 1px solid {t.popup_border};
        border-radius: 6px;
        padding: 6px 0;
    }}
    QMenu::item {{
        background-color: transparent;
        color: {t.text_primary};
        padding: 8px 20px 8px 16px;
        font-size: 14px;
        min-width: 0px;
        border: none;
    }}
    QMenu::item:hover {{
        background-color: {t.popup_item_hover};
        border-radius: 4px;
    }}
    QMenu::item:selected {{
        background-color: {t.alm_table_selection_bg};
        color: {t.text_primary};
        border-radius: 4px;
    }}
    QMenu::icon, QMenu::indicator, QMenu::separator {{
        width: 0px;
        height: 0px;
        max-width: 0px;
        margin: 0px;
        padding: 0px;
        background: transparent;
    }}
    """


def form_dialog_shell_style() -> str:
    t = _t()
    return f"background-color: {t.dialog_bg}; border-radius: 8px;"


def confirm_dialog_shell_style() -> str:
    return dialog_stylesheet()


def confirm_dialog_title_style() -> str:
    t = _t()
    return f"color: {t.text_primary}; font-size: 16px; font-weight: 600; background: transparent;"


def confirm_dialog_message_style() -> str:
    t = _t()
    return f"color: {t.text_secondary}; font-size: 14px; background: transparent;"


def confirm_dialog_cancel_button_style() -> str:
    t = _t()
    return f"""
    QPushButton {{
        background: {t.btn_bg};
        color: {t.btn_text};
        border: none;
        border-radius: 6px;
        padding: 8px 16px;
        min-width: 80px;
    }}
    QPushButton:hover {{ background: {t.btn_bg_hover}; }}
    """


def confirm_dialog_confirm_button_style() -> str:
    t = _t()
    return f"""
    QPushButton {{
        background: {t.primary_btn};
        color: #ffffff;
        border: none;
        border-radius: 6px;
        padding: 8px 16px;
        min-width: 80px;
        font-weight: 600;
    }}
    QPushButton:hover {{ background: {t.primary_btn_hover}; }}
    """


def datetime_picker_cancel_button_style() -> str:
    t = _t()
    return f"""
    QPushButton {{
        background: {t.btn_bg};
        color: {t.btn_text};
        border: none;
        border-radius: 4px;
        padding: 4px 10px;
    }}
    QPushButton:hover {{
        background: {t.btn_bg_hover};
    }}
    """
