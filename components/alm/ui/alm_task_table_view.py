from __future__ import annotations

from PyQt6.QtCore import QEvent, QModelIndex, QPoint, Qt, QRect, pyqtSignal
from PyQt6.QtGui import QFontMetrics, QHelpEvent, QPainter, QPalette
from PyQt6.QtWidgets import QHeaderView, QStyleFactory, QTableView, QWidget

from components.alm.support.color_utils import qcolor_from_css, qss_color
from components.alm.theme_bridge import ThemeTokens

from components.alm.ui.alm_table_column_defs import (
    COLUMN_KEY_ACTUAL_STEP_STATS,
    COLUMN_KEY_ASSIGNEE,
    COLUMN_KEY_CREATOR,
    COLUMN_KEY_DEFECT_LEVEL,
    COLUMN_KEY_DEFECT_QUALITY,
    COLUMN_KEY_DEFECT_SOFTWARE_TYPE,
    COLUMN_KEY_DEFECT_SOFTWARE_PROBLEM_CATEGORY,
    COLUMN_KEY_DEFECT_STAGE,
    COLUMN_KEY_NUMBER,
    COLUMN_KEY_PRIMARY,
    COLUMN_KEY_PRIORITY,
    COLUMN_KEY_STATUS,
    COLUMN_KEY_SUB_TASKS,
    DEFAULT_PRIMARY_LABELS,
    TABLE_KEY_DEFECTS,
    TABLE_KEY_TEST_PLANS,
    TABLE_KEY_TEST_PLAN_DETAIL,
    TABLE_KEY_WORK_ITEMS,
)
from components.alm.ui.alm_test_plan_actual_step_stats import (
    actual_step_stats_from_row,
    format_actual_step_stats_tooltip,
    hit_test_actual_step_stats_tooltip,
)
from components.alm.ui.alm_test_plan_tested_cases_cell import (
    format_tested_cases_tooltip,
    hit_test_tested_cases_tooltip,
    tested_cases_summary_from_row,
)
from components.alm.ui.alm_test_plan_case_progress import (
    format_progress_segment_tooltip,
    hit_test_progress_segment,
    decode_test_plan_case_counts,
)
from components.alm.ui.alm_table_column_settings_panel import AlmTableColumnSettingsPanel
from components.alm.ui.alm_task_table_delegates import (
    AlmActualStepStatsDelegate,
    AlmTestPlanTestedCasesDelegate,
    AlmDefectOptionTagColumnDelegate,
    AlmMemberColumnDelegate,
    AlmPriorityColumnDelegate,
    AlmStatusColumnDelegate,
    AlmTestPlanCaseProgressDelegate,
    AlmTestPlanCaseResultDelegate,
    AlmTestPlanDetailClickableColumnDelegate,
    AlmTestPlanPrimaryColumnDelegate,
    AlmTextColumnDelegate,
    AlmWorkItemPrimaryColumnDelegate,
)
from components.alm.ui.alm_task_table_header import AlmTaskTableHeader
from components.alm.ui.alm_task_table_model import AlmTaskTableModel
from components.alm.http.alm_list_styles import ALM_TABLE_ROW_HEIGHT, ALM_TASK_TABLE_STYLE
from components.alm.http.alm_table_layout_store import (
    load_alm_table_column_layout,
    save_alm_table_column_layout,
)
from components.alm.http.alm_table_helpers import (
    format_work_item_rdm_warning_tooltip,
    work_item_rdm_project_needs_warning,
)
from utils.qt_font_utils import ensure_positive_point_size
from components.alm.ui.cursor_helper import POINTER_CURSOR
from components.alm.http.alm_ui_constants import (
    ALM_ROW_DEFECT_LEVEL_BG_INDEX,
    ALM_ROW_DEFECT_LEVEL_FG_INDEX,
    ALM_ROW_DEFECT_LEVEL_VALUE_INDEX,
    ALM_ROW_DEFECT_QUALITY_BG_INDEX,
    ALM_ROW_DEFECT_QUALITY_FG_INDEX,
    ALM_ROW_DEFECT_QUALITY_VALUE_INDEX,
    ALM_ROW_DEFECT_SOFTWARE_TYPE_BG_INDEX,
    ALM_ROW_DEFECT_SOFTWARE_TYPE_FG_INDEX,
    ALM_ROW_DEFECT_SOFTWARE_TYPE_VALUE_INDEX,
    ALM_ROW_DEFECT_SOFTWARE_PROBLEM_CATEGORY_BG_INDEX,
    ALM_ROW_DEFECT_SOFTWARE_PROBLEM_CATEGORY_FG_INDEX,
    ALM_ROW_DEFECT_SOFTWARE_PROBLEM_CATEGORY_VALUE_INDEX,
    ALM_ROW_DEFECT_STAGE_BG_INDEX,
    ALM_ROW_DEFECT_STAGE_FG_INDEX,
    ALM_ROW_DEFECT_STAGE_VALUE_INDEX,
    AlmTaskRow,
)
from components.alm.support.app_tooltip import MEMBER_CELL_TEXT_INSET, TEXT_CELL_INSET, show_elided_cell_tooltip
from components.alm.support.pointed_tooltip import hide_pointed_tooltip, show_pointed_tooltip, show_pointed_tooltip_follow
from components.alm.support.scrollbar_helper import install_custom_scrollbars, suppress_related_scrollbars

_LOGICAL_NO_CELL_TOOLTIP = frozenset({3, 4, 18, 19, 20, 23, 24})


class AlmTableViewport(QWidget):
    """Fusion 样式下视口空白区默认用浅色 QPalette::Base，需自绘表格底色。"""

    def paintEvent(self, event) -> None:  # noqa: N802
        from components.alm.theme_bridge import global_theme_manager

        painter = QPainter(self)
        painter.fillRect(self.rect(), qcolor_from_css(global_theme_manager.tokens.alm_table_bg))
        painter.end()
        super().paintEvent(event)


def apply_alm_table_surface_theme(view: QTableView, tokens: ThemeTokens) -> None:
    """同步表格/视口底色，避免深色模式下未铺满行区域露出白底。"""
    table_bg = qcolor_from_css(tokens.alm_table_bg)
    if not table_bg.isValid():
        return
    palette = view.palette()
    palette.setColor(QPalette.ColorRole.Base, table_bg)
    palette.setColor(QPalette.ColorRole.Window, table_bg)
    palette.setColor(QPalette.ColorRole.AlternateBase, table_bg)
    view.setPalette(palette)
    viewport = view.viewport()
    viewport.setPalette(palette)
    view.setAutoFillBackground(True)
    viewport.setAutoFillBackground(True)
    view.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    viewport.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    qss_bg = qss_color(tokens.alm_table_bg)
    viewport.setStyleSheet(f"background-color: {qss_bg}; border: none;")


def _event_global_point(event) -> QPoint:
    """PyQt6：QMouseEvent 使用 globalPosition，QHelpEvent 仍提供 globalPos。"""
    if hasattr(event, "globalPosition"):
        return event.globalPosition().toPoint()
    return event.globalPos()


class AlmTaskTableView(QTableView):
    """ALM 任务/缺陷虚拟化表格（Model/View，仅绘制可见行）。"""

    ROW_HEIGHT = ALM_TABLE_ROW_HEIGHT
    primary_link_clicked = pyqtSignal(int)
    row_clicked = pyqtSignal(int)
    assignee_clicked = pyqtSignal(int)

    def __init__(self, table_key: str, parent=None) -> None:
        super().__init__(parent)
        if not isinstance(self.viewport(), AlmTableViewport):
            self.setViewport(AlmTableViewport(self))
        self._table_key = table_key
        self._primary_label = DEFAULT_PRIMARY_LABELS.get(table_key, "工作项")
        layout = load_alm_table_column_layout(table_key)

        self._task_model = AlmTaskTableModel(
            table_key,
            column_order=layout["order"],
            hidden_keys=layout["hidden"],
            parent=self,
        )
        self.setModel(self._task_model)

        header = AlmTaskTableHeader(Qt.Orientation.Horizontal, self)
        self.setHorizontalHeader(header)
        header.settings_clicked.connect(self._open_column_settings_panel)
        self._column_settings_panel: AlmTableColumnSettingsPanel | None = None

        fusion = QStyleFactory.create("Fusion")
        if fusion is not None:
            self.setStyle(fusion)
        self.apply_theme()
        self.setWordWrap(False)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self.setShowGrid(False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_MacShowFocusRect, False)
        self.setAlternatingRowColors(False)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(self.ROW_HEIGHT)
        self.horizontalHeader().setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.horizontalHeader().setFixedHeight(34)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.horizontalHeader().setStretchLastSection(False)
        self.setVerticalScrollMode(QTableView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollMode(QTableView.ScrollMode.ScrollPerPixel)

        self._text_delegate = AlmTextColumnDelegate(self)
        self._priority_delegate = AlmPriorityColumnDelegate(self)
        self._status_delegate = AlmStatusColumnDelegate(self)
        if table_key == TABLE_KEY_DEFECTS:
            self._defect_software_type_delegate = AlmDefectOptionTagColumnDelegate(
                ALM_ROW_DEFECT_SOFTWARE_TYPE_VALUE_INDEX,
                ALM_ROW_DEFECT_SOFTWARE_TYPE_BG_INDEX,
                ALM_ROW_DEFECT_SOFTWARE_TYPE_FG_INDEX,
                self,
            )
            self._defect_software_problem_category_delegate = AlmDefectOptionTagColumnDelegate(
                ALM_ROW_DEFECT_SOFTWARE_PROBLEM_CATEGORY_VALUE_INDEX,
                ALM_ROW_DEFECT_SOFTWARE_PROBLEM_CATEGORY_BG_INDEX,
                ALM_ROW_DEFECT_SOFTWARE_PROBLEM_CATEGORY_FG_INDEX,
                self,
            )
            self._defect_stage_delegate = AlmDefectOptionTagColumnDelegate(
                ALM_ROW_DEFECT_STAGE_VALUE_INDEX,
                ALM_ROW_DEFECT_STAGE_BG_INDEX,
                ALM_ROW_DEFECT_STAGE_FG_INDEX,
                self,
            )
            self._defect_level_delegate = AlmDefectOptionTagColumnDelegate(
                ALM_ROW_DEFECT_LEVEL_VALUE_INDEX,
                ALM_ROW_DEFECT_LEVEL_BG_INDEX,
                ALM_ROW_DEFECT_LEVEL_FG_INDEX,
                self,
            )
            self._defect_quality_delegate = AlmDefectOptionTagColumnDelegate(
                ALM_ROW_DEFECT_QUALITY_VALUE_INDEX,
                ALM_ROW_DEFECT_QUALITY_BG_INDEX,
                ALM_ROW_DEFECT_QUALITY_FG_INDEX,
                self,
            )
        else:
            self._defect_software_type_delegate = None
            self._defect_software_problem_category_delegate = None
            self._defect_stage_delegate = None
            self._defect_level_delegate = None
            self._defect_quality_delegate = None
        self._creator_delegate = AlmMemberColumnDelegate(6, self)
        self._assignee_delegate = AlmMemberColumnDelegate(7, self)
        self._work_item_primary_delegate = (
            AlmWorkItemPrimaryColumnDelegate(self)
            if table_key == TABLE_KEY_WORK_ITEMS
            else None
        )
        self._test_plan_primary_delegate = (
            AlmTestPlanPrimaryColumnDelegate(self)
            if table_key == TABLE_KEY_TEST_PLANS
            else None
        )
        self._test_plan_progress_delegate = (
            AlmTestPlanCaseProgressDelegate(self)
            if table_key == TABLE_KEY_TEST_PLANS
            else None
        )
        self._actual_step_stats_delegate = (
            AlmActualStepStatsDelegate(table_key, self)
            if table_key in {TABLE_KEY_TEST_PLANS, TABLE_KEY_TEST_PLAN_DETAIL}
            else None
        )
        self._test_plan_tested_cases_delegate = (
            AlmTestPlanTestedCasesDelegate(self)
            if table_key == TABLE_KEY_TEST_PLANS
            else None
        )
        self._test_plan_detail_result_delegate = (
            AlmTestPlanCaseResultDelegate(self)
            if table_key == TABLE_KEY_TEST_PLAN_DETAIL
            else None
        )
        self._test_plan_detail_clickable_delegate = (
            AlmTestPlanDetailClickableColumnDelegate(self)
            if table_key == TABLE_KEY_TEST_PLAN_DETAIL
            else None
        )
        self.setItemDelegate(self._text_delegate)
        self._apply_column_delegates()
        self.apply_saved_column_widths(layout.get("widths_by_key") or {})

        install_custom_scrollbars(self)
        suppress_related_scrollbars(self)
        self._skip_pointed_tooltip = True
        self.viewport()._skip_pointed_tooltip = True  # noqa: SLF001 — 表格自行处理 ToolTip
        if table_key in {TABLE_KEY_TEST_PLANS, TABLE_KEY_TEST_PLAN_DETAIL}:
            self.viewport().setMouseTracking(True)
        if table_key == TABLE_KEY_WORK_ITEMS:
            self.viewport().setMouseTracking(True)
        self._test_plan_progress_tooltip_active = False
        self._actual_step_stats_tooltip_active = False
        self._tested_cases_tooltip_active = False
        self._test_plan_primary_hover_row: int | None = None
        self._test_plan_detail_hover_row: int | None = None
        self._work_item_assignee_hover_row: int | None = None
        self._work_item_primary_hover_row: int | None = None
        self.viewport().installEventFilter(self)
        self.verticalScrollBar().valueChanged.connect(hide_pointed_tooltip)
        self.horizontalScrollBar().valueChanged.connect(hide_pointed_tooltip)

    @property
    def table_key(self) -> str:
        return self._table_key

    @property
    def task_model(self) -> AlmTaskTableModel:
        return self._task_model

    def _apply_column_delegates(self) -> None:
        """默认文本 delegate 负责斑马纹；特殊列再单独覆盖。"""
        self.setItemDelegate(self._text_delegate)
        for view_col in range(self.columnCount()):
            self.setItemDelegateForColumn(view_col, self._text_delegate)
        for view_col in range(self.columnCount()):
            key = self._task_model.column_key_at(view_col)
            if key == COLUMN_KEY_PRIORITY:
                self.setItemDelegateForColumn(view_col, self._priority_delegate)
            elif key == COLUMN_KEY_STATUS:
                self.setItemDelegateForColumn(view_col, self._status_delegate)
            elif (
                key == COLUMN_KEY_DEFECT_SOFTWARE_TYPE
                and self._defect_software_type_delegate is not None
            ):
                self.setItemDelegateForColumn(view_col, self._defect_software_type_delegate)
            elif (
                key == COLUMN_KEY_DEFECT_SOFTWARE_PROBLEM_CATEGORY
                and self._defect_software_problem_category_delegate is not None
            ):
                self.setItemDelegateForColumn(
                    view_col, self._defect_software_problem_category_delegate
                )
            elif key == COLUMN_KEY_DEFECT_STAGE and self._defect_stage_delegate is not None:
                self.setItemDelegateForColumn(view_col, self._defect_stage_delegate)
            elif key == COLUMN_KEY_DEFECT_LEVEL and self._defect_level_delegate is not None:
                self.setItemDelegateForColumn(view_col, self._defect_level_delegate)
            elif key == COLUMN_KEY_DEFECT_QUALITY and self._defect_quality_delegate is not None:
                self.setItemDelegateForColumn(view_col, self._defect_quality_delegate)
            elif key == COLUMN_KEY_CREATOR:
                self.setItemDelegateForColumn(view_col, self._creator_delegate)
            elif key == COLUMN_KEY_ASSIGNEE:
                self.setItemDelegateForColumn(view_col, self._assignee_delegate)
            elif (
                key == COLUMN_KEY_PRIMARY
                and self._work_item_primary_delegate is not None
            ):
                self.setItemDelegateForColumn(view_col, self._work_item_primary_delegate)
            elif (
                key == COLUMN_KEY_PRIMARY
                and self._test_plan_primary_delegate is not None
            ):
                self.setItemDelegateForColumn(view_col, self._test_plan_primary_delegate)
            elif (
                key == COLUMN_KEY_SUB_TASKS
                and self._table_key == TABLE_KEY_TEST_PLANS
                and self._test_plan_progress_delegate is not None
            ):
                self.setItemDelegateForColumn(view_col, self._test_plan_progress_delegate)
            elif (
                key == COLUMN_KEY_SUB_TASKS
                and self._table_key == TABLE_KEY_TEST_PLAN_DETAIL
                and self._test_plan_detail_result_delegate is not None
            ):
                self.setItemDelegateForColumn(view_col, self._test_plan_detail_result_delegate)
            elif (
                key == COLUMN_KEY_ACTUAL_STEP_STATS
                and self._actual_step_stats_delegate is not None
            ):
                self.setItemDelegateForColumn(view_col, self._actual_step_stats_delegate)
            elif (
                key == COLUMN_KEY_NUMBER
                and self._table_key == TABLE_KEY_TEST_PLANS
                and self._test_plan_tested_cases_delegate is not None
            ):
                self.setItemDelegateForColumn(view_col, self._test_plan_tested_cases_delegate)
            elif (
                self._table_key == TABLE_KEY_TEST_PLAN_DETAIL
                and key in {COLUMN_KEY_PRIMARY, COLUMN_KEY_NUMBER}
                and self._test_plan_detail_clickable_delegate is not None
            ):
                self.setItemDelegateForColumn(view_col, self._test_plan_detail_clickable_delegate)

    def apply_saved_column_widths(self, widths_by_key: dict[str, int]) -> None:
        header = self.horizontalHeader()
        for view_col in range(self.columnCount()):
            key = self._task_model.column_key_at(view_col)
            if not key:
                continue
            width = widths_by_key.get(key)
            if isinstance(width, int) and width > 0:
                header.resizeSection(view_col, width)

    def _open_column_settings_panel(self) -> None:
        if self._column_settings_panel is not None:
            self._column_settings_panel.close()
            self._column_settings_panel.deleteLater()
        panel = AlmTableColumnSettingsPanel(
            table_key=self._table_key,
            primary_label=self._primary_label,
            order=self._task_model.column_order,
            hidden=self._task_model.hidden_keys,
            parent=self.window(),
        )
        panel.layout_applied.connect(self._on_column_layout_applied)
        panel.show_below(self.horizontalHeader())
        self._column_settings_panel = panel

    def _on_column_layout_applied(self, order: list, hidden: list) -> None:
        widths_by_key = self._current_widths_by_key()
        self._task_model.apply_column_layout(order, hidden)
        self._apply_column_delegates()
        self.apply_saved_column_widths(widths_by_key)
        save_alm_table_column_layout(
            self._table_key,
            order=order,
            hidden=hidden,
            widths_by_key=widths_by_key,
        )
        self.horizontalHeader().viewport().update()
        window = self.window()
        if hasattr(window, "_alm_apply_column_widths_debounce"):
            window._alm_column_width_target_table = self
            window._alm_apply_column_widths_debounce.schedule()

    def _current_widths_by_key(self) -> dict[str, int]:
        header = self.horizontalHeader()
        widths: dict[str, int] = {}
        for view_col in range(self.columnCount()):
            key = self._task_model.column_key_at(view_col)
            if key:
                widths[key] = max(40, header.sectionSize(view_col))
        return widths

    def persist_column_widths(self) -> None:
        save_alm_table_column_layout(
            self._table_key,
            order=self._task_model.column_order,
            hidden=self._task_model.hidden_keys,
            widths_by_key=self._current_widths_by_key(),
        )

    def set_rows(self, rows: list[AlmTaskRow]) -> None:
        hide_pointed_tooltip()
        self._task_model.set_rows(rows)

    def replace_rows(self, rows: list[AlmTaskRow]) -> None:
        hide_pointed_tooltip()
        self._task_model.replace_rows(rows)

    def set_primary_column_count(self, count: int) -> None:
        self._task_model.set_primary_column_count(count)

    def append_rows(self, rows: list[AlmTaskRow]) -> None:
        self._task_model.append_rows(rows)

    def setRowCount(self, count: int) -> None:  # noqa: N802 — 兼容旧 QTableWidget 调用
        if count <= 0:
            self.set_rows([])

    def rowCount(self) -> int:  # noqa: N802
        return self._task_model.rowCount()

    def columnCount(self) -> int:  # noqa: N802
        return self._task_model.columnCount()

    def cell_text_for_width(self, row: int, column: int) -> str:
        return self._task_model.cell_text_for_width(row, column)

    def _cell_paint_text(self, index: QModelIndex) -> str:
        if not index.isValid():
            return ""
        row = self._task_model.row_at(index.row())
        if row is None:
            return ""
        logical = self._task_model.logical_column(index.column())
        return self._task_model._column_plain_text(row, logical)

    def _cell_tooltip_text(self, index: QModelIndex) -> str:
        rdm_tooltip = self._work_item_rdm_warning_tooltip_text(index)
        if rdm_tooltip:
            return rdm_tooltip
        extra = index.data(Qt.ItemDataRole.ToolTipRole)
        if extra:
            return str(extra).strip()
        return self._cell_paint_text(index)

    def _work_item_rdm_warning_tooltip_text(self, index: QModelIndex) -> str | None:
        if self._table_key != TABLE_KEY_WORK_ITEMS or not index.isValid():
            return None
        task_row = self._task_model.row_at(index.row())
        if task_row is None:
            return None
        task_name = str(task_row[2] if len(task_row) > 2 else "").strip()
        project_name = str(task_row[6] if len(task_row) > 6 else "").strip()
        rdm_project_number = str(task_row[19] if len(task_row) > 19 else "").strip()
        if not work_item_rdm_project_needs_warning(rdm_project_number, project_name):
            return None
        return format_work_item_rdm_warning_tooltip(
            task_name,
            project_name,
            rdm_project_number,
        )

    def _cell_text_inset(self, view_column: int) -> int:
        logical = self._task_model.logical_column(view_column)
        return MEMBER_CELL_TEXT_INSET if logical in (6, 7) else TEXT_CELL_INSET

    def _is_no_tooltip_column(self, view_column: int) -> bool:
        return self._task_model.logical_column(view_column) in _LOGICAL_NO_CELL_TOOLTIP

    def apply_theme(self) -> None:
        from components.custom_scrollbar import CustomScrollBar
        from components.alm.ui.alm_table_row_paint import refresh_alm_table_row_paint_colors
        from components.alm.ui.alm_test_plan_percent_bar_cell import (
            refresh_test_plan_percent_bar_paint_colors,
        )
        from components.alm.http import alm_list_styles
        from components.alm.theme_bridge import global_theme_manager

        # 确保行底色/进度条跟随当前主题（避免模块默认深色未刷新）
        refresh_alm_table_row_paint_colors()
        refresh_test_plan_percent_bar_paint_colors()
        tokens = global_theme_manager.tokens
        self.setStyleSheet(alm_list_styles.ALM_TASK_TABLE_STYLE)
        apply_alm_table_surface_theme(self, tokens)
        for bar in (self.verticalScrollBar(), self.horizontalScrollBar()):
            if isinstance(bar, CustomScrollBar):
                refresh = getattr(bar, "apply_theme_style", None) or getattr(bar, "apply_theme", None)
                if callable(refresh):
                    refresh()
        suppress_related_scrollbars(self)
        header = self.horizontalHeader()
        if header is not None and hasattr(header, "apply_theme"):
            header.apply_theme()
        else:
            header.viewport().update() if header is not None else None
        self.viewport().update()
        if self._column_settings_panel is not None:
            self._column_settings_panel._apply_theme()

    def _is_test_plan_progress_index(self, index: QModelIndex) -> bool:
        return (
            self._table_key == TABLE_KEY_TEST_PLANS
            and index.isValid()
            and self._task_model.column_key_at(index.column()) == COLUMN_KEY_SUB_TASKS
        )

    def _is_actual_step_stats_index(self, index: QModelIndex) -> bool:
        return (
            self._table_key in {TABLE_KEY_TEST_PLANS, TABLE_KEY_TEST_PLAN_DETAIL}
            and index.isValid()
            and self._task_model.column_key_at(index.column()) == COLUMN_KEY_ACTUAL_STEP_STATS
        )

    def _is_test_plan_tested_cases_index(self, index: QModelIndex) -> bool:
        return (
            self._table_key == TABLE_KEY_TEST_PLANS
            and index.isValid()
            and self._task_model.column_key_at(index.column()) == COLUMN_KEY_NUMBER
        )

    def _is_test_plan_primary_index(self, index: QModelIndex) -> bool:
        return (
            self._table_key == TABLE_KEY_TEST_PLANS
            and index.isValid()
            and self._task_model.column_key_at(index.column()) == COLUMN_KEY_PRIMARY
        )

    def _is_work_item_assignee_index(self, index: QModelIndex) -> bool:
        return (
            self._table_key == TABLE_KEY_WORK_ITEMS
            and index.isValid()
            and self._task_model.column_key_at(index.column()) == COLUMN_KEY_ASSIGNEE
        )

    def _is_work_item_primary_index(self, index: QModelIndex) -> bool:
        return (
            self._table_key == TABLE_KEY_WORK_ITEMS
            and index.isValid()
            and self._task_model.column_key_at(index.column()) == COLUMN_KEY_PRIMARY
        )

    def _update_work_item_assignee_cursor(self, index: QModelIndex | None) -> None:
        if self._table_key != TABLE_KEY_WORK_ITEMS:
            return
        previous_row = self._work_item_assignee_hover_row
        if index is not None and self._is_work_item_assignee_index(index):
            self.viewport().setCursor(POINTER_CURSOR)
            self._work_item_assignee_hover_row = index.row()
        else:
            if (
                self._test_plan_primary_hover_row is None
                and self._test_plan_detail_hover_row is None
                and self._work_item_primary_hover_row is None
            ):
                self.viewport().unsetCursor()
            self._work_item_assignee_hover_row = None
        new_row = self._work_item_assignee_hover_row
        if previous_row != new_row:
            model = self.model()
            if model is not None:
                assignee_col = None
                for view_col in range(self.columnCount()):
                    if self._task_model.column_key_at(view_col) == COLUMN_KEY_ASSIGNEE:
                        assignee_col = view_col
                        break
                if assignee_col is not None:
                    if previous_row is not None:
                        prev_index = model.index(previous_row, assignee_col)
                        if prev_index.isValid():
                            self.update(prev_index)
                    if new_row is not None:
                        next_index = model.index(new_row, assignee_col)
                        if next_index.isValid():
                            self.update(next_index)

    def _update_test_plan_detail_row_cursor(self, index: QModelIndex | None) -> None:
        if self._table_key != TABLE_KEY_TEST_PLAN_DETAIL:
            return
        previous_row = self._test_plan_detail_hover_row
        if index is not None and index.isValid():
            self.viewport().setCursor(POINTER_CURSOR)
            self._test_plan_detail_hover_row = index.row()
        elif (
            self._test_plan_primary_hover_row is None
            and self._work_item_assignee_hover_row is None
            and self._work_item_primary_hover_row is None
        ):
            self.viewport().unsetCursor()
            self._test_plan_detail_hover_row = None
        else:
            self._test_plan_detail_hover_row = None
        new_row = self._test_plan_detail_hover_row
        if previous_row != new_row:
            model = self.model()
            if model is not None:
                clickable_cols = [
                    view_col
                    for view_col in range(self.columnCount())
                    if self._task_model.column_key_at(view_col)
                    in {COLUMN_KEY_PRIMARY, COLUMN_KEY_NUMBER}
                ]
                for row in (previous_row, new_row):
                    if row is None:
                        continue
                    for view_col in clickable_cols:
                        cell_index = model.index(row, view_col)
                        if cell_index.isValid():
                            self.update(cell_index)

    def _update_work_item_primary_cursor(self, index: QModelIndex | None) -> None:
        if self._table_key != TABLE_KEY_WORK_ITEMS:
            return
        previous_row = self._work_item_primary_hover_row
        if index is not None and self._is_work_item_primary_index(index):
            self.viewport().setCursor(POINTER_CURSOR)
            self._work_item_primary_hover_row = index.row()
        else:
            if (
                self._test_plan_primary_hover_row is None
                and self._test_plan_detail_hover_row is None
                and self._work_item_assignee_hover_row is None
            ):
                self.viewport().unsetCursor()
            self._work_item_primary_hover_row = None
        new_row = self._work_item_primary_hover_row
        if previous_row != new_row:
            model = self.model()
            if model is not None:
                primary_col = None
                for view_col in range(self.columnCount()):
                    if self._task_model.column_key_at(view_col) == COLUMN_KEY_PRIMARY:
                        primary_col = view_col
                        break
                if primary_col is not None:
                    for row in (previous_row, new_row):
                        if row is None:
                            continue
                        cell_index = model.index(row, primary_col)
                        if cell_index.isValid():
                            self.update(cell_index)

    def _update_test_plan_primary_cursor(self, index: QModelIndex | None) -> None:
        if self._table_key != TABLE_KEY_TEST_PLANS:
            return
        previous_row = self._test_plan_primary_hover_row
        if index is not None and self._is_test_plan_primary_index(index):
            self.viewport().setCursor(POINTER_CURSOR)
            self._test_plan_primary_hover_row = index.row()
        else:
            if (
                self._work_item_assignee_hover_row is None
                and self._test_plan_detail_hover_row is None
                and self._work_item_primary_hover_row is None
            ):
                self.viewport().unsetCursor()
            self._test_plan_primary_hover_row = None
        new_row = self._test_plan_primary_hover_row
        if previous_row != new_row:
            model = self.model()
            if model is not None:
                primary_col = None
                for view_col in range(self.columnCount()):
                    if self._task_model.column_key_at(view_col) == COLUMN_KEY_PRIMARY:
                        primary_col = view_col
                        break
                if primary_col is not None:
                    for row in (previous_row, new_row):
                        if row is None:
                            continue
                        cell_index = model.index(row, primary_col)
                        if cell_index.isValid():
                            self.update(cell_index)

    def _clear_test_plan_progress_tooltip(self) -> None:
        hide_pointed_tooltip()
        self._test_plan_progress_tooltip_active = False

    def _clear_actual_step_stats_tooltip(self) -> None:
        hide_pointed_tooltip()
        self._actual_step_stats_tooltip_active = False

    def _clear_tested_cases_tooltip(self) -> None:
        hide_pointed_tooltip()
        self._tested_cases_tooltip_active = False

    def _cursor_over_test_plan_progress_cell(self) -> QModelIndex | None:
        from PyQt6.QtGui import QCursor

        local = self.viewport().mapFromGlobal(QCursor.pos())
        if not self.viewport().rect().contains(local):
            return None
        index = self.indexAt(local)
        if self._is_test_plan_progress_index(index):
            return index
        return None

    def _update_test_plan_progress_tooltip(self, global_pos: QPoint, index: QModelIndex) -> bool:
        row = self._task_model.row_at(index.row())
        vp_rect = self.visualRect(index)
        local = self.viewport().mapFromGlobal(global_pos)
        local_x = local.x() - vp_rect.left()
        segment = hit_test_progress_segment(
            row,
            local_x=local_x,
            cell_width=vp_rect.width(),
        )
        if segment is None:
            self._clear_test_plan_progress_tooltip()
            return False

        progress_raw = str(row[14] if row is not None and len(row) > 14 else "").strip()
        counts = decode_test_plan_case_counts(progress_raw)
        text = format_progress_segment_tooltip(segment, counts=counts)
        target = global_pos + QPoint(0, -10)
        show_pointed_tooltip_follow(text, anchor_widget=self, target_global=target)
        self._test_plan_progress_tooltip_active = True
        return True

    def _cursor_over_actual_step_stats_cell(self) -> QModelIndex | None:
        from PyQt6.QtGui import QCursor

        local = self.viewport().mapFromGlobal(QCursor.pos())
        if not self.viewport().rect().contains(local):
            return None
        index = self.indexAt(local)
        if self._is_actual_step_stats_index(index):
            return index
        return None

    def _percent_bar_font_metrics(self) -> QFontMetrics:
        font = ensure_positive_point_size(self.font(), default_pt=13)
        return QFontMetrics(font)

    def _update_actual_step_stats_tooltip(self, global_pos: QPoint, index: QModelIndex) -> bool:
        row = self._task_model.row_at(index.row())
        stats = actual_step_stats_from_row(
            row,
            test_plan_detail=self._table_key == TABLE_KEY_TEST_PLAN_DETAIL,
        )
        vp_rect = self.visualRect(index)
        local = self.viewport().mapFromGlobal(global_pos)
        local_x = local.x() - vp_rect.left()
        local_y = local.y() - vp_rect.top()
        metrics = self._percent_bar_font_metrics()
        if not hit_test_actual_step_stats_tooltip(
            local_x=local_x,
            local_y=local_y,
            cell_width=vp_rect.width(),
            cell_height=vp_rect.height(),
            metrics=metrics,
            stats=stats,
        ):
            self._clear_actual_step_stats_tooltip()
            return False

        text = format_actual_step_stats_tooltip(stats)  # type: ignore[arg-type]
        target = global_pos + QPoint(0, -10)
        show_pointed_tooltip_follow(text, anchor_widget=self, target_global=target)
        self._actual_step_stats_tooltip_active = True
        return True

    def _cursor_over_tested_cases_cell(self) -> QModelIndex | None:
        from PyQt6.QtGui import QCursor

        local = self.viewport().mapFromGlobal(QCursor.pos())
        if not self.viewport().rect().contains(local):
            return None
        index = self.indexAt(local)
        if self._is_test_plan_tested_cases_index(index):
            return index
        return None

    def _update_tested_cases_tooltip(self, global_pos: QPoint, index: QModelIndex) -> bool:
        row = self._task_model.row_at(index.row())
        summary = tested_cases_summary_from_row(row)
        if summary is None:
            self._clear_tested_cases_tooltip()
            return False
        vp_rect = self.visualRect(index)
        local = self.viewport().mapFromGlobal(global_pos)
        local_x = local.x() - vp_rect.left()
        local_y = local.y() - vp_rect.top()
        metrics = self._percent_bar_font_metrics()
        if not hit_test_tested_cases_tooltip(
            local_x=local_x,
            local_y=local_y,
            cell_width=vp_rect.width(),
            cell_height=vp_rect.height(),
            metrics=metrics,
            row=row,
        ):
            self._clear_tested_cases_tooltip()
            return False

        text = format_tested_cases_tooltip(summary)
        target = global_pos + QPoint(0, -10)
        show_pointed_tooltip_follow(text, anchor_widget=self, target_global=target)
        self._tested_cases_tooltip_active = True
        return True

    def eventFilter(self, watched, event):  # noqa: N802
        if watched is self.viewport():
            if event.type() == QEvent.Type.MouseMove:
                index = self.indexAt(event.position().toPoint())
                self._update_test_plan_primary_cursor(index)
                self._update_test_plan_detail_row_cursor(index)
                self._update_work_item_primary_cursor(index)
                self._update_work_item_assignee_cursor(index)
                if self._is_test_plan_progress_index(index):
                    self._update_test_plan_progress_tooltip(
                        _event_global_point(event),
                        index,
                    )
                elif self._test_plan_progress_tooltip_active:
                    hover_index = self._cursor_over_test_plan_progress_cell()
                    if hover_index is None:
                        self._clear_test_plan_progress_tooltip()
                if self._is_actual_step_stats_index(index):
                    self._update_actual_step_stats_tooltip(
                        _event_global_point(event),
                        index,
                    )
                elif self._actual_step_stats_tooltip_active:
                    hover_index = self._cursor_over_actual_step_stats_cell()
                    if hover_index is None:
                        self._clear_actual_step_stats_tooltip()
                if self._is_test_plan_tested_cases_index(index):
                    self._update_tested_cases_tooltip(
                        _event_global_point(event),
                        index,
                    )
                elif self._tested_cases_tooltip_active:
                    hover_index = self._cursor_over_tested_cases_cell()
                    if hover_index is None:
                        self._clear_tested_cases_tooltip()
            elif event.type() == QEvent.Type.MouseButtonRelease:
                if event.button() == Qt.MouseButton.LeftButton:
                    index = self.indexAt(event.position().toPoint())
                    if (
                        self._table_key == TABLE_KEY_TEST_PLAN_DETAIL
                        and index.isValid()
                    ):
                        self.row_clicked.emit(index.row())
                        return True
                    if self._is_test_plan_primary_index(index):
                        self.primary_link_clicked.emit(index.row())
                        return True
                    if self._is_work_item_primary_index(index):
                        self.primary_link_clicked.emit(index.row())
                        return True
                    if self._is_work_item_assignee_index(index):
                        self.assignee_clicked.emit(index.row())
                        return True
            elif event.type() in {
                QEvent.Type.Leave,
                QEvent.Type.Hide,
                QEvent.Type.Wheel,
            }:
                if event.type() == QEvent.Type.Leave:
                    if self._cursor_over_test_plan_progress_cell() is not None:
                        return super().eventFilter(watched, event)
                    if self._cursor_over_actual_step_stats_cell() is not None:
                        return super().eventFilter(watched, event)
                    if self._cursor_over_tested_cases_cell() is not None:
                        return super().eventFilter(watched, event)
                self._update_test_plan_primary_cursor(None)
                self._update_test_plan_detail_row_cursor(None)
                self._update_work_item_primary_cursor(None)
                self._update_work_item_assignee_cursor(None)
                self._clear_test_plan_progress_tooltip()
                self._clear_actual_step_stats_tooltip()
                self._clear_tested_cases_tooltip()
        return super().eventFilter(watched, event)

    def viewportEvent(self, event):  # noqa: N802
        if event.type() == QEvent.Type.ToolTip and isinstance(event, QHelpEvent):
            index = self.indexAt(event.pos())
            if not index.isValid():
                hide_pointed_tooltip()
                return True
            rdm_tooltip = self._work_item_rdm_warning_tooltip_text(index)
            if rdm_tooltip:
                vp_rect = self.visualRect(index)
                table_rect = QRect(
                    self.viewport().mapTo(self, vp_rect.topLeft()),
                    vp_rect.size(),
                )
                global_rect = QRect(
                    self.mapToGlobal(table_rect.topLeft()),
                    table_rect.size(),
                )
                show_pointed_tooltip(
                    rdm_tooltip,
                    anchor_widget=self,
                    anchor_global_rect=global_rect,
                    target_global=_event_global_point(event),
                )
                return True
            if self._is_no_tooltip_column(index.column()):
                hide_pointed_tooltip()
                return True
            if (
                self._table_key == TABLE_KEY_TEST_PLANS
                and self._task_model.column_key_at(index.column()) == COLUMN_KEY_SUB_TASKS
            ):
                return True
            if self._is_actual_step_stats_index(index):
                return True
            if self._is_test_plan_tested_cases_index(index):
                return True
            vp_rect = self.visualRect(index)
            table_rect = QRect(
                self.viewport().mapTo(self, vp_rect.topLeft()),
                vp_rect.size(),
            )
            show_elided_cell_tooltip(
                global_pos=_event_global_point(event),
                paint_text=self._cell_paint_text(index),
                tooltip_text=self._cell_tooltip_text(index),
                metrics=self.fontMetrics(),
                cell_width=vp_rect.width(),
                anchor_widget=self,
                cell_rect=table_rect,
                inset=self._cell_text_inset(index.column()),
            )
            return True
        return super().viewportEvent(event)
