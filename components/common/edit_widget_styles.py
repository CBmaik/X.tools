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
VALUE_EDIT_CHIP_BORDER_FOCUS = "rgba(57, 189, 139, 0.65)"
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
    r = VALUE_EDIT_CHIP_RADIUS
    inner_h = EDIT_INNER_CONTROL_HEIGHT_PX
    divider = (
        f"border-right: 1px solid {VALUE_EDIT_CHIP_DIVIDER};"
        if show_divider
        else "border-right: none;"
    )
    tail = VALUE_EDIT_COMBO_TAIL_CHROME
    pad_l = VALUE_EDIT_COMBO_PAD_LEFT
    drop_w = VALUE_EDIT_COMBO_DROPDOWN_AFFORDANCE
    return f"""
            #valueEditRoot {{
                background: transparent;
                border: none;
            }}
            #valueEditFused {{
                background-color: {VALUE_EDIT_CHIP_BG};
                border: 1px solid {VALUE_EDIT_CHIP_BORDER};
                border-radius: {r}px;
                padding: 0px;
            }}
            #valueEditRoot:hover #valueEditFused {{
                background-color: {VALUE_EDIT_CHIP_BG_HOVER};
                border-color: {VALUE_EDIT_CHIP_BORDER_HOVER};
            }}
            #valueEditRoot[editFocus="true"] #valueEditFused {{
                background-color: {VALUE_EDIT_CHIP_BG_FOCUS};
                border: 1px solid {VALUE_EDIT_CHIP_BORDER_FOCUS};
            }}
            #valueEditRoot QComboBox {{
                background: transparent;
                color: rgba(255, 255, 255, 0.95);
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
            #valueEditRoot QComboBox QAbstractItemView {{
                background-color: rgba(32, 34, 38, 0.98);
                color: rgba(255, 255, 255, 0.94);
                border: 1px solid rgba(57, 189, 139, 0.35);
                border-radius: 6px;
                padding: 4px 2px;
                selection-background-color: rgba(57, 189, 139, 0.35);
                selection-color: #ffffff;
                outline: none;
                font-family: 'Segoe UI', 'Microsoft YaHei UI', Arial, sans-serif;
                min-width: 140px;
            }}
            #valueEditRoot QComboBox QAbstractItemView::item {{
                min-height: 24px;
                padding: 4px 8px;
                border-radius: 4px;
            }}
            #valueEditRoot QLineEdit {{
                background: transparent;
                color: #ffffff;
                border: none;
                border-radius: 0px;
                padding: 2px 10px;
                min-height: {inner_h}px;
                max-height: {inner_h}px;
                font-size: 13px;
                font-family: 'Segoe UI', 'Microsoft YaHei UI', Arial, sans-serif;
                margin: 0;
                outline: none;
                selection-background-color: rgba(57, 189, 139, 0.35);
                selection-color: #ffffff;
            }}
            #valueEditRoot QLineEdit:hover,
            #valueEditRoot QLineEdit:focus {{
                background: transparent;
                border: none;
                outline: none;
            }}
            #valueEditRoot QLineEdit::placeholder {{
                color: rgba(255, 255, 255, 0.38);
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

EDIT_LINEEDIT_STYLE = """
    QLineEdit {
        background: rgba(30, 30, 30, 0.92);
        color: white;
        border: 1px solid rgba(255, 255, 255, 0.14);
        border-radius: 4px;
        padding: 5px 8px;
        font-size: 14px;
        font-family: 'Segoe UI', Arial, sans-serif;
        outline: none;
    }
    QLineEdit:hover {
        background: rgba(35, 35, 35, 1);
        border-color: rgba(255, 255, 255, 0.22);
    }
    QLineEdit:focus {
        background: rgba(35, 35, 35, 1);
        border: 1px solid #0098ff;
        outline: none;
    }
"""

EDIT_COMBOBOX_STYLE_TEMPLATE = """
    QComboBox {{
        background: rgba(30, 30, 30, 0.92);
        color: white;
        border: 1px solid rgba(255, 255, 255, 0.14);
        border-radius: 4px;
        padding: 4px 6px;
        font-size: 14px;
        font-family: 'Segoe UI', Arial, sans-serif;
    }}
    QComboBox:hover {{
        background: rgba(35, 35, 35, 1);
        border-color: rgba(255, 255, 255, 0.22);
    }}
    QComboBox:focus {{
        background: rgba(35, 35, 35, 1);
        border: 1px solid #0098ff;
        outline: none;
    }}
    QComboBox::down-arrow {{
        image: url("{}");
        width: 16px;
        height: 16px;
    }}
    QComboBox QAbstractItemView {{
        background: rgba(30, 30, 30, 0.92);
        color: white;
        border: 1px solid #007acc;
        border-radius: 4px;
        selection-background-color: #007acc;
        font-family: 'Segoe UI', Arial, sans-serif;
    }}
"""

EDIT_TEXTEDIT_STYLE = """
    QTextEdit {
        background: rgba(30, 30, 30, 0.92);
        color: white;
        border: 1px solid rgba(255, 255, 255, 0.14);
        border-radius: 4px;
        padding: 4px 6px;
        font-size: 14px;
        font-family: 'Segoe UI', Arial, sans-serif;
        min-height: 60px;
    }
    QTextEdit:hover {
        background: rgba(35, 35, 35, 1);
        border-color: rgba(255, 255, 255, 0.22);
    }
    QTextEdit:focus {
        background: rgba(35, 35, 35, 1);
        border: 1px solid #0098ff;
        outline: none;
    }
"""

# 供 QTableWidget 全局样式使用：与 EDIT_LINEEDIT 语义一致，避免未单独 setStyleSheet 的子控件仍显示常驻蓝框
EDIT_TABLE_DESCENDANT_LINEEDIT_QSS = """
    QLineEdit {
        background: rgba(30, 30, 30, 0.92);
        border: 1px solid rgba(255, 255, 255, 0.14);
        border-radius: 4px;
        color: white;
        padding: 5px 8px;
        outline: none;
        font-size: 14px;
        font-family: 'Segoe UI', Arial, sans-serif;
    }
    QLineEdit:hover {
        background: rgba(35, 35, 35, 1);
        border-color: rgba(255, 255, 255, 0.22);
    }
    QLineEdit:focus {
        border: 1px solid #0098ff;
        background: rgba(35, 35, 35, 1);
    }
"""

EDIT_TABLE_DESCENDANT_COMBOBOX_QSS = """
    QComboBox {
        background: rgba(30, 30, 30, 0.92);
        color: white;
        border: 1px solid rgba(255, 255, 255, 0.14);
        border-radius: 4px;
        padding: 4px 6px;
        outline: none;
        font-size: 14px;
        font-family: 'Segoe UI', Arial, sans-serif;
    }
    QComboBox:hover {
        background: rgba(35, 35, 35, 1);
        border-color: rgba(255, 255, 255, 0.22);
    }
    QComboBox:focus {
        border: 1px solid #0098ff;
        background: rgba(35, 35, 35, 1);
        outline: none;
    }
"""
