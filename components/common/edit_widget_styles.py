"""表格/编辑态控件 QSS 常量（独立模块，避免与 edit_mode_manager 循环导入）。"""

# 单元格内编辑控件统一外高（与 ValueEditWidget、服务测点多选选择器等对齐）
EDIT_CELL_WIDGET_HEIGHT_PX = 32
# 分段控件（类型下拉 + 参数框）内部行高
EDIT_INNER_CONTROL_HEIGHT_PX = 30

# 批量工具栏行：外高 40 = 上下留白 + 包裹 inset + ValueEditWidget 外高
BATCH_TOOLBAR_ROW_HEIGHT_PX = 40
BATCH_TOOLBAR_LAYOUT_V_MARGIN_PX = 3
BATCH_TOOLBAR_VALUE_WRAP_INSET_PX = 1
BATCH_TOOLBAR_VALUE_WRAP_HEIGHT_PX = (
    EDIT_CELL_WIDGET_HEIGHT_PX + 2 * BATCH_TOOLBAR_VALUE_WRAP_INSET_PX
)

# 与测点页搜索框 / 导入芯片一致的深色底（#2e3033）
VALUE_EDIT_CHIP_BG = "#2e3033"
VALUE_EDIT_CHIP_BG_HOVER = "#35383c"
VALUE_EDIT_CHIP_BG_FOCUS = "#3a3d40"
VALUE_EDIT_CHIP_BORDER = "rgba(255, 255, 255, 0.12)"
VALUE_EDIT_CHIP_BORDER_HOVER = "rgba(255, 255, 255, 0.2)"
VALUE_EDIT_CHIP_BORDER_FOCUS = "rgba(13, 148, 136, 0.65)"
VALUE_EDIT_CHIP_DIVIDER = "rgba(255, 255, 255, 0.14)"
VALUE_EDIT_CHIP_RADIUS = 6

# ValueEditWidget 下拉宽度测算（与 QSS padding 一致）
VALUE_EDIT_COMBO_DROPDOWN_AFFORDANCE = 26
VALUE_EDIT_COMBO_PAD_LEFT = 4
VALUE_EDIT_COMBO_ARROW_GAP = 3
VALUE_EDIT_COMBO_TAIL_CHROME = (
    VALUE_EDIT_COMBO_DROPDOWN_AFFORDANCE + VALUE_EDIT_COMBO_ARROW_GAP
)


def build_value_edit_widget_stylesheet(arrow_rule: str, *, show_divider: bool) -> str:
    """融合胶囊 QSS：外框完整圆角，内部分段无独立描边。"""
    from utils.theme_styles import (
        chip_border,
        chip_border_hover,
        edit_field_bg_hover,
        edit_popup_bg,
        edit_popup_border,
        edit_popup_item_hover_bg,
        edit_popup_item_selected_bg,
        on_accent_text,
        surface_chip,
        surface_chip_hover,
        text_primary,
        text_muted,
    )

    r = VALUE_EDIT_CHIP_RADIUS
    inner_h = EDIT_INNER_CONTROL_HEIGHT_PX
    divider_color = chip_border()
    divider = (
        f"border-right: 1px solid {divider_color};"
        if show_divider
        else "border-right: none;"
    )
    tail = VALUE_EDIT_COMBO_TAIL_CHROME
    pad_l = VALUE_EDIT_COMBO_PAD_LEFT
    drop_w = VALUE_EDIT_COMBO_DROPDOWN_AFFORDANCE
    chip_bg = surface_chip()
    chip_hover = surface_chip_hover()
    chip_focus = edit_field_bg_hover()
    border = chip_border()
    border_hover = chip_border_hover()
    focus_border = VALUE_EDIT_CHIP_BORDER_FOCUS
    popup_bg = edit_popup_bg()
    popup_border = edit_popup_border()
    item_hover = edit_popup_item_hover_bg()
    item_selected = edit_popup_item_selected_bg()
    return f"""
            #valueEditRoot {{
                background: transparent;
                border: none;
            }}
            #valueEditFused {{
                background-color: {chip_bg};
                border: 1px solid {border};
                border-radius: {r}px;
                padding: 0px;
            }}
            #valueEditRoot:hover #valueEditFused {{
                background-color: {chip_hover};
                border-color: {border_hover};
            }}
            #valueEditRoot[editFocus="true"] #valueEditFused {{
                background-color: {chip_focus};
                border: 1px solid {focus_border};
            }}
            #valueEditRoot QComboBox {{
                background: transparent;
                color: {text_primary()};
                border: none;
                border-radius: 0px;
                {divider}
                padding: 2px {tail}px 2px {pad_l}px;
                min-height: {inner_h}px;
                max-height: {inner_h}px;
                font-size: 13px;
                font-family: 'Segoe UI', 'Microsoft YaHei UI', Arial, sans-serif;
                margin: 0;
                outline: none;
            }}
            #valueEditRoot QComboBox:hover,
            #valueEditRoot QComboBox:focus {{
                background: transparent;
                border: none;
                {divider}
                outline: none;
            }}
            #valueEditRoot QComboBox::drop-down {{
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: {drop_w}px;
                border: none;
                background: transparent;
            }}
            {arrow_rule}
            #valueEditRoot QComboBox::separator {{
                width: 0px;
                background: transparent;
            }}
            #valueEditRoot QComboBox QAbstractItemView {{
                background-color: {popup_bg};
                color: {text_primary()};
                border: 1px solid {popup_border};
                border-radius: 6px;
                padding: 4px 2px;
                selection-background-color: {item_selected};
                selection-color: {text_primary()};
                outline: none;
                font-family: 'Segoe UI', 'Microsoft YaHei UI', Arial, sans-serif;
                min-width: 140px;
            }}
            #valueEditRoot QComboBox QAbstractItemView::item {{
                min-height: 24px;
                padding: 4px 8px;
                border-radius: 4px;
                color: {text_primary()};
            }}
            #valueEditRoot QComboBox QAbstractItemView::item:hover {{
                background-color: {item_hover};
            }}
            #valueEditRoot QComboBox QAbstractItemView::item:selected {{
                background-color: {item_selected};
                color: {text_primary()};
            }}
            #valueEditRoot QLineEdit {{
                background: transparent;
                color: {text_primary()};
                border: none;
                border-radius: 0px;
                padding: 2px 10px;
                min-height: {inner_h}px;
                max-height: {inner_h}px;
                font-size: 13px;
                font-family: 'Segoe UI', 'Microsoft YaHei UI', Arial, sans-serif;
                margin: 0;
                outline: none;
                selection-background-color: rgba(13, 148, 136, 0.35);
                selection-color: {on_accent_text()};
            }}
            #valueEditRoot QLineEdit:hover,
            #valueEditRoot QLineEdit:focus {{
                background: transparent;
                border: none;
                outline: none;
            }}
            #valueEditRoot QLineEdit::placeholder {{
                color: {text_muted()};
            }}
        """


# 表格全局 QLineEdit/QComboBox 规则不作用于融合测点值编辑器（由 ValueEditWidget 自带 QSS）
EDIT_TABLE_VALUE_EDIT_RESET_QSS = """
    #valueEditRoot QLineEdit,
    #valueEditRoot QComboBox {
        background: transparent;
        border: none;
        border-radius: 0;
        padding: 0;
        outline: none;
    }
    #valueEditRoot QLineEdit:hover,
    #valueEditRoot QLineEdit:focus,
    #valueEditRoot QComboBox:hover,
    #valueEditRoot QComboBox:focus {
        background: transparent;
        border: none;
        outline: none;
    }
"""


def get_edit_lineedit_style() -> str:
    from utils.theme_styles import edit_lineedit_stylesheet

    return edit_lineedit_stylesheet()


def get_edit_textedit_style() -> str:
    from utils.theme_styles import edit_textedit_stylesheet

    return edit_textedit_stylesheet()


def get_edit_combobox_style(arrow_path: str) -> str:
    from utils.theme_styles import edit_combobox_stylesheet

    return edit_combobox_stylesheet(arrow_path)


def get_edit_table_lineedit_qss() -> str:
    from utils.theme_styles import edit_lineedit_stylesheet

    return edit_lineedit_stylesheet()


def get_edit_table_combobox_qss() -> str:
    from utils.theme_styles import edit_combobox_stylesheet
    from utils.path_manager import global_path_manager

    return edit_combobox_stylesheet(global_path_manager.get_icon_path("down_arrow.svg"))


# 向后兼容：模块导入时快照（主题切换后请使用 getter）
EDIT_LINEEDIT_STYLE = get_edit_lineedit_style()
EDIT_TEXTEDIT_STYLE = get_edit_textedit_style()
EDIT_TABLE_DESCENDANT_LINEEDIT_QSS = get_edit_table_lineedit_qss()
EDIT_TABLE_DESCENDANT_COMBOBOX_QSS = get_edit_table_combobox_qss()
