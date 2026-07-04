from PyQt6.QtWidgets import QFrame, QHeaderView, QStyleFactory, QTableView
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from datetime import datetime

from utils.qt_font_utils import bold_header_font_for_widget

from components.common.edit_widget_styles import (
    EDIT_TABLE_VALUE_EDIT_RESET_QSS,
    get_edit_table_combobox_qss,
    get_edit_table_lineedit_qss,
)
from components.table.checkbox_indicator import table_view_checkbox_indicator_qss
from components.table.checkbox_column_delegate import CheckboxColumnDelegate

_TABLE_HEADER_ALIGNMENT = (
    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
)
_TABLE_CHROME_CONFIGURED_PROP = "_table_chrome_configured"


def build_table_view_stylesheet() -> str:
    from utils.theme_palette import is_app_dark, text_header, text_primary

    text = text_primary()
    header_text = text_header()
    if is_app_dark():
        table_bg = "transparent"
        header_bg = "rgba(255, 255, 255, 0.04)"
        alternate_bg = "rgba(255, 255, 255, 0.03)"
        edit_row_bg = "rgba(255, 255, 255, 0.05)"
        item_pad = "8px 10px"
        link_color = "#4da3ff"
        link_hover = "#7bb8ff"
    else:
        table_bg = "transparent"
        header_bg = "rgba(0, 0, 0, 0.025)"
        alternate_bg = "rgba(0, 0, 0, 0.022)"
        edit_row_bg = "rgba(0, 0, 0, 0.03)"
        item_pad = "8px 12px"
        link_color = "#005a9e"
        link_hover = "#0D9488"
    return (
        f"""
            QTableView {{
                background: {table_bg};
                border: none;
                color: {text};
                gridline-color: transparent;
                outline: none;
                show-decoration-selected: 0;
                selection-background-color: transparent;
                selection-color: {text};
                alternate-background-color: {alternate_bg};
            }}
            QTableView::item {{
                padding: {item_pad};
                border-left: none;
                border-right: none;
                border-top: none;
                outline: none;
                min-height: 40px;
            }}
            QTableView::item:selected {{
                background: transparent;
                selection-background-color: transparent;
                color: {text};
                outline: none;
            }}
            QTableView::item:focus {{
                background: transparent;
                outline: none;
            }}
            QTableView:focus {{
                outline: none;
                border: none;
            }}
            QTableView:focus-visible {{
                outline: none;
                border: none;
            }}
            QHeaderView::section {{
                background: {header_bg};
                color: {header_text};
                padding: {item_pad};
                border-left: none;
                border-right: none;
                border-top: none;
                font-size: 14px;
                font-weight: bold;
                text-align: left;
                outline: none;
            }}
            QHeaderView {{
                border: none;
                outline: none;
            }}
            QTableCornerButton::section {{
                background: transparent;
                border: none;
                outline: none;
            }}
            """
        + get_edit_table_lineedit_qss()
        + get_edit_table_combobox_qss()
        + EDIT_TABLE_VALUE_EDIT_RESET_QSS
        + f"""
            .edit-mode {{
                background: {edit_row_bg};
            }}
            .hyperlink-item {{
                color: {link_color};
                text-decoration: none;
            }}
            .hyperlink-item:hover {{
                color: {link_hover};
            }}
        """
        + table_view_checkbox_indicator_qss()
    )


def apply_table_view_chrome(table: QTableView) -> None:
    """统一表格 chrome：Fusion 样式避免 Windows 原生列网格，QSS 去除列竖线。

    Fusion ``setStyle`` 仅在首次配置时调用。对已挂载 CustomScrollBar / ItemDelegate
    的 QTableView 重复 ``setStyle`` 会在 Windows 上触发 0xC0000005 崩溃。
    """
    configured = bool(table.property(_TABLE_CHROME_CONFIGURED_PROP))
    if not configured:
        fusion = QStyleFactory.create("Fusion")
        if fusion is not None:
            table.setStyle(fusion)
        table.setFrameShape(QFrame.Shape.NoFrame)
        table.setShowGrid(False)
        table.setAlternatingRowColors(True)
        header = table.horizontalHeader()
        header.setHighlightSections(False)
        table.setProperty(_TABLE_CHROME_CONFIGURED_PROP, True)
    # #region agent log
    try:
        import json, time
        with open("debug-b36b03.log", "a", encoding="utf-8") as _f:
            _f.write(json.dumps({"sessionId": "b36b03", "timestamp": int(time.time() * 1000), "location": "table_core_abstract.py:apply_table_view_chrome", "message": "apply_table_view_chrome", "data": {"configured_before": configured, "style_name": table.style().objectName()}, "hypothesisId": "A", "runId": "post-fix"}) + "\n")
    except Exception:
        pass
    # #endregion
    table.setStyleSheet(build_table_view_stylesheet())


class TableCoreAbstract:
    """表格核心抽象基类，封装表格的核心逻辑"""
    
    def __init__(self, table_widget=None):
        self.table = table_widget

    def apply_table_theme(self) -> None:
        if not self.table:
            return
        # #region agent log
        try:
            import json, time
            with open("debug-b36b03.log", "a", encoding="utf-8") as _f:
                _f.write(json.dumps({"sessionId": "b36b03", "timestamp": int(time.time() * 1000), "location": "table_core_abstract.py:apply_table_theme", "message": "apply_table_theme_start", "data": {"table": type(self.table).__name__}, "hypothesisId": "A", "runId": "post-fix"}) + "\n")
        except Exception:
            pass
        # #endregion
        apply_table_view_chrome(self.table)
        model = getattr(self.table, "points_model", None)
        if model is not None and hasattr(model, "apply_theme"):
            model.apply_theme()
        sort_ui = getattr(self.table, "sort_ui", None)
        if sort_ui is not None and hasattr(sort_ui, "sync_header_icons_with_sort_state"):
            sort_ui.sync_header_icons_with_sort_state()
        try:
            self.table.viewport().update()
        except Exception:
            pass

    def init_table(self, columns_count=7):
        """初始化表格设置"""
        if not self.table:
            return
        
        apply_table_view_chrome(self.table)

        self._checkbox_column_delegate = CheckboxColumnDelegate(self.table)
        self.table.setItemDelegateForColumn(0, self._checkbox_column_delegate)

        # 设置编辑触发器，禁止通过点击进入编辑模式
        self.table.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        
        # 去除点击焦点
        self.table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        
        # 设置列宽
        header = self.table.horizontalHeader()
        # 启用列宽拖动（核心修改）：默认使用Interactive模式允许用户拖动调整
        header.setSectionsMovable(False)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        # 设置拖动时的性能优化
        header.setStretchLastSection(False)
        
        # 表头：左对齐 + 垂直居中（与 setMinimumHeight 配合，避免文字贴顶）
        header.setDefaultAlignment(_TABLE_HEADER_ALIGNMENT)
        
        # 隐藏垂直表头
        self.table.verticalHeader().setVisible(False)
        
        # 优化表格性能
        # 统一行高，提高渲染性能
        if hasattr(self.table, 'setUniformRowHeights'):
            self.table.setUniformRowHeights(True)
        # 禁用Qt内置排序，提高大数据量性能（使用自定义排序逻辑）
        if hasattr(self.table, 'setSortingEnabled'):
            self.table.setSortingEnabled(False)
        # 启用表头点击（用于自定义排序）
        if hasattr(self.table.horizontalHeader(), 'setSectionsClickable'):
            self.table.horizontalHeader().setSectionsClickable(True)
        # 启用自动换行，支持两行时间显示
        if hasattr(self.table, 'setWordWrap'):
            self.table.setWordWrap(True)

        # 表头粗体：用独立 QFont(family)+合法 point/pixel，避免继承 pointSize=-1 后 setBold 触发 Qt 警告。
        self.table.horizontalHeader().setFont(bold_header_font_for_widget(self.table))

    def format_timestamp(self, timestamp):
        """将时间戳转换为年月日时分秒格式，一行显示"""
        if not timestamp:
            return ''
        
        try:
            if isinstance(timestamp, str):
                ts = float(timestamp.strip())
            else:
                ts = float(timestamp)
            # 处理毫秒时间戳
            if ts > 10**12:
                ts = ts / 1000.0
            
            dt = datetime.fromtimestamp(ts)
            return dt.strftime('%m-%d %H:%M:%S')
        except Exception:
            return ''
    
    def set_column_widths(self, value_col_index, publish_col_index):
        """设置值列和发布值列的宽度约束"""
        if not self.table:
            return
        
        header = self.table.horizontalHeader()
        
        # 设置最小宽度约束，确保编辑态内容可见
        header.setMinimumSectionSize(60)
        
        # 值列：编辑态含「类型下拉 + 参数框」，需要足够宽度
        header.resizeSection(value_col_index, max(
            header.sectionSize(value_col_index),
            220
        ))
        
        # 发布值列：数值型，宽度较小
        header.resizeSection(publish_col_index, max(
            header.sectionSize(publish_col_index),
            80
        ))
    
    def fill_data(self, data):
        """填充表格数据"""
        if not self.table:
            return
        
        # 清空表格现有行
        self.table.setRowCount(0)
        
        # 填充数据行
        for row, item in enumerate(data):
            self.table.insertRow(row)
            self.fill_row_data(row, item)
    
    def fill_row_data(self, row, item):
        """填充单行数据"""
        pass
    
    def set_row_heights(self, height=40):
        """设置表格行高"""
        if not self.table:
            return
        
        for row in range(self.table.rowCount()):
            self.table.setRowHeight(row, height)
    
    def set_action_column_width(self, width=170):
        """设置操作列固定宽度"""
        if not self.table:
            return
        
        action_col_index = self.table.columnCount() - 1
        self.table.horizontalHeader().setSectionResizeMode(action_col_index, self.table.horizontalHeader().ResizeMode.Fixed)
        self.table.horizontalHeader().resizeSection(action_col_index, width)
    
    def cleanup(self):
        """清理资源"""
        if not self.table:
            return
        
        try:
            # 清空表格
            self.table.clear()
        except Exception:
            pass