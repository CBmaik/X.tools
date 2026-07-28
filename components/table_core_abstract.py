from PyQt6.QtWidgets import QFrame, QHeaderView, QStyleFactory, QTableView, QWidget
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPalette

from utils.qt_font_utils import bold_header_font_for_widget

from components.common.edit_widget_styles import (
    EDIT_TABLE_VALUE_EDIT_RESET_QSS,
    get_edit_table_combobox_qss,
    get_edit_table_lineedit_qss,
)
from components.table.checkbox_indicator import table_view_checkbox_indicator_qss
from components.table.checkbox_column_delegate import CheckboxColumnDelegate
from components.table.theme_aware_table_delegate import ThemeAwareTableDelegate

_TABLE_HEADER_ALIGNMENT = (
    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
)
_TABLE_CHROME_CONFIGURED_PROP = "_table_chrome_configured"


def build_table_view_stylesheet() -> str:
    from utils.theme_palette import is_app_dark, text_header, text_primary

    from utils.design_tokens import color as token_color

    dark = is_app_dark()
    text = text_primary()
    header_text = text_header()
    link_color = token_color("link", dark=dark)
    link_hover = token_color("primary-hover", dark=dark)
    # 表头底部分隔用 border token，避免 Fusion 残留暖色细线
    header_bottom = token_color("border", dark=dark)
    # 列间竖线弱于底边，仅表头可见
    header_vdiv = token_color("border-subtle", dark=dark)
    # 选中行不铺底色（避免主表/固定操作列接缝处色块断裂）
    sel_bg = "transparent"
    if dark:
        table_bg = "transparent"
        header_bg = "rgba(255, 255, 255, 0.06)"
        alternate_bg = "rgba(255, 255, 255, 0.03)"
        edit_row_bg = "rgba(255, 255, 255, 0.05)"
        item_pad = "8px 10px"
    else:
        table_bg = "transparent"
        header_bg = "rgba(0, 0, 0, 0.04)"
        alternate_bg = "rgba(0, 0, 0, 0.022)"
        edit_row_bg = "rgba(0, 0, 0, 0.03)"
        item_pad = "8px 12px"
    return (
        f"""
            QTableView {{
                background: {table_bg};
                border: none;
                color: {text};
                gridline-color: transparent;
                outline: none;
                show-decoration-selected: 0;
                selection-background-color: {sel_bg};
                selection-color: {text};
                alternate-background-color: {alternate_bg};
            }}
            QTableView::item {{
                padding: {item_pad};
                border-left: none;
                border-right: none;
                border-top: none;
                border-bottom: none;
                outline: none;
                min-height: 40px;
            }}
            QTableView::item:selected {{
                background: {sel_bg};
                selection-background-color: {sel_bg};
                outline: none;
            }}
            QTableView::item:focus {{
                background: {sel_bg};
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
                border-right: 1px solid {header_vdiv};
                border-top: none;
                border-bottom: 1px solid {header_bottom};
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


def _ensure_theme_delegate(table: QTableView) -> None:
    """已创建的表格在主题切换时也挂载主题感知委托。"""
    if getattr(table, "_theme_table_delegate", None) is None:
        table._theme_table_delegate = ThemeAwareTableDelegate(table)
        table.setItemDelegate(table._theme_table_delegate)
        checkbox_delegate = getattr(table, "_checkbox_column_delegate", None)
        if checkbox_delegate is None and hasattr(table, "table_core"):
            checkbox_delegate = getattr(table.table_core, "_checkbox_column_delegate", None)
        if checkbox_delegate is not None:
            table.setItemDelegateForColumn(0, checkbox_delegate)


def apply_table_view_chrome(table: QTableView) -> None:
    """统一表格 chrome：Fusion 样式避免 Windows 原生列网格，QSS 去除列竖线。

    Fusion ``setStyle`` 仅在首次配置时调用。对已挂载 CustomScrollBar / ItemDelegate
    的 QTableView 重复 ``setStyle`` 会在 Windows 上触发 0xC0000005 崩溃。
    """
    from utils.theme_palette import text_primary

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
    qss = build_table_view_stylesheet()
    table.setStyleSheet(qss)
    try:
        style = table.style()
        if style is not None:
            style.unpolish(table)
            style.polish(table)
    except Exception:
        pass
    fg = QColor(text_primary())
    palette = table.palette()
    palette.setColor(QPalette.ColorRole.Text, fg)
    palette.setColor(QPalette.ColorRole.WindowText, fg)
    palette.setColor(QPalette.ColorRole.ButtonText, fg)
    palette.setColor(QPalette.ColorRole.Highlight, QColor(0, 0, 0, 0))
    table.setPalette(palette)
    vp = table.viewport()
    if vp is not None:
        vp.setPalette(palette)
        vp.update()
    header = table.horizontalHeader()
    if header is not None:
        header.setPalette(palette)
        header.update()
    _ensure_theme_delegate(table)
    table.update()


def _iter_themed_table_views(root: QWidget):
    """Yield main data tables under *root* (skip fixed action-column clones)."""
    from components.table.fixed_action_column_container import FixedActionColumnContainer

    seen: set[int] = set()

    for container in root.findChildren(FixedActionColumnContainer):
        main = getattr(container, "_main_table", None)
        if main is None:
            continue
        tid = id(main)
        if tid in seen:
            continue
        seen.add(tid)
        yield main

    for table in root.findChildren(QTableView):
        tid = id(table)
        if tid in seen:
            continue
        parent = table.parentWidget()
        if isinstance(parent, FixedActionColumnContainer):
            if table is getattr(parent, "_action_table", None):
                continue
        if not hasattr(table, "table_core"):
            continue
        seen.add(tid)
        yield table


def refresh_table_views_under(root: QWidget | None) -> int:
    """刷新 root 下所有测点/事件/服务列表（每个主表仅一次）。"""
    if root is None:
        return 0

    seen: set[int] = set()
    count = 0
    for table in _iter_themed_table_views(root):
        try:
            tid = id(table)
            if tid in seen:
                continue
            table_core = getattr(table, "table_core", None)
            if table_core is None or not hasattr(table_core, "apply_table_theme"):
                continue
            seen.add(tid)
            table_core.apply_table_theme()
            count += 1
        except RuntimeError:
            continue
    return count


class TableCoreAbstract:
    """表格核心抽象基类，封装表格的核心逻辑"""
    
    def __init__(self, table_widget=None):
        self.table = table_widget

    def apply_table_theme(self) -> None:
        if not self.table:
            return
        if getattr(self.table, "_applying_table_theme", False):
            return
        self.table._applying_table_theme = True
        try:
            apply_table_view_chrome(self.table)
            model = getattr(self.table, "points_model", None)
            if model is not None and hasattr(model, "apply_theme"):
                model.apply_theme()
            sort_ui = getattr(self.table, "sort_ui", None)
            if sort_ui is not None and hasattr(sort_ui, "sync_header_icons_with_sort_state"):
                sort_ui.sync_header_icons_with_sort_state()
            container = getattr(self.table, "_action_column_container", None)
            if container is not None and hasattr(container, "apply_theme"):
                try:
                    container.apply_theme()
                except Exception:
                    pass
            try:
                self.table.viewport().update()
            except Exception:
                pass
        finally:
            self.table._applying_table_theme = False

    def init_table(self, columns_count=7):
        """初始化表格设置"""
        if not self.table:
            return
        
        apply_table_view_chrome(self.table)

        self._theme_table_delegate = ThemeAwareTableDelegate(self.table)
        self.table._theme_table_delegate = self._theme_table_delegate
        self.table.setItemDelegate(self._theme_table_delegate)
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
        from components.common.data_formatter import format_timestamp

        return format_timestamp(timestamp)
    
    def set_column_widths(self, value_col_index, publish_col_index):
        """设置值列和发布值列的宽度约束"""
        if not self.table:
            return
        
        header = self.table.horizontalHeader()
        
        # 全局下限放宽：复选框/序号需紧凑；内容列靠下方 resizeSection 保底
        header.setMinimumSectionSize(28)
        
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
    
    def set_action_column_width(self, width=None):
        """设置操作列固定宽度"""
        if not self.table:
            return
        if width is None:
            from components.table.fixed_action_column_container import ACTION_COLUMN_WIDTH_PX

            width = ACTION_COLUMN_WIDTH_PX

        action_col_index = self.table.columnCount() - 1
        target = self.table._get_action_table() if hasattr(self.table, '_get_action_table') else self.table
        header = target.horizontalHeader()
        header.setSectionResizeMode(action_col_index, header.ResizeMode.Fixed)
        header.resizeSection(action_col_index, width)
    
    def cleanup(self):
        """清理资源"""
        if not self.table:
            return
        
        try:
            # 清空表格
            self.table.clear()
        except Exception:
            pass