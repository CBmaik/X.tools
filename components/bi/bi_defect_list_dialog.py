"""BI 指标下钻：按当前筛选展示缺陷列表弹窗。"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import QObject, Qt, QRunnable, QThreadPool, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from components.bi.bi_metric_defect_scope import bi_metric_defect_scope_query_kwargs
from components.alm.ui.alm_table_column_defs import TABLE_KEY_DEFECTS
from components.alm.ui.alm_task_table_view import AlmTaskTableView
from components.alm.ui.cursor_helper import apply_pointer_cursor
from components.dialogs.base_dialog import ModalDialog
from components.alm.http.alm_surface_styles import alm_page_header_label_style, alm_page_header_style
from components.alm.http.alm_ui_constants import AlmTaskRow
from utils.style_manager import global_style_manager
from components.alm.theme_bridge import global_theme_manager
from components.alm.theme_bridge.component_styles import dialog_stylesheet


class _BiDefectRowsLoadSignals(QObject):
    finished = pyqtSignal(int, list)
    error = pyqtSignal(int, str)


class _BiDefectRowsLoadTask(QRunnable):
    """后台加载 BI 下钻缺陷列表，避免阻塞 UI 线程。"""

    def __init__(self, generation: int, scope_kwargs: dict[str, Any] | None) -> None:
        super().__init__()
        self.generation = int(generation)
        self.scope_kwargs = dict(scope_kwargs or {}) if scope_kwargs is not None else None
        self.signals = _BiDefectRowsLoadSignals()

    def run(self) -> None:
        try:
            if self.scope_kwargs is None:
                rows: list[AlmTaskRow] = []
            else:
                from components.alm.http.alm_task_db_load import load_bi_scope_defect_table_rows

                rows = load_bi_scope_defect_table_rows(**self.scope_kwargs)
            self.signals.finished.emit(self.generation, rows)
        except Exception as exc:
            self.signals.error.emit(self.generation, str(exc))


class BiDefectListDialog(ModalDialog):
    _PREFERRED_WIDTH = 1120
    _PREFERRED_HEIGHT = 640

    def __init__(
        self,
        parent: QWidget | None,
        *,
        metric_key: str,
        metric_title: str,
        filters: dict[str, Any],
    ) -> None:
        super().__init__(parent)
        self.setObjectName("BiDefectListDialog")
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.close_on_overlay_click = True
        self._metric_key = str(metric_key or "").strip()
        self._metric_title = str(metric_title or "").strip() or self._metric_key
        self._filters = dict(filters or {})
        self._load_generation = 0
        self._pool = QThreadPool.globalInstance()

        self.setMinimumSize(880, 480)
        self.resize(self._PREFERRED_WIDTH, self._PREFERRED_HEIGHT)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QWidget(self)
        header.setObjectName("BiDefectListDialogHeader")
        header_row = QHBoxLayout(header)
        header_row.setContentsMargins(16, 10, 12, 10)
        header_row.setSpacing(8)

        self._title_label = QLabel(self._metric_title, header)
        self._title_label.setObjectName("BiDefectListDialogTitle")
        header_row.addWidget(self._title_label, 1)

        self._count_label = QLabel("加载中...", header)
        self._count_label.setObjectName("BiDefectListDialogCount")
        header_row.addWidget(self._count_label, 0, Qt.AlignmentFlag.AlignVCenter)

        close_btn = QPushButton("关闭", header)
        close_btn.setObjectName("BiDefectListDialogClose")
        apply_pointer_cursor(close_btn)
        close_btn.clicked.connect(self.accept)
        header_row.addWidget(close_btn, 0)
        root.addWidget(header)

        self._table = AlmTaskTableView(TABLE_KEY_DEFECTS, self)
        root.addWidget(self._table, 1)

        self._start_load_rows()
        global_theme_manager.theme_changed.connect(self._apply_theme)
        self.destroyed.connect(self._restore_row_paint_colors)
        self._apply_theme()

    def _apply_theme(self, _theme: str = "") -> None:
        from components.alm.ui.alm_task_table_view import apply_alm_table_surface_theme
        from components.alm.ui.alm_table_row_paint import refresh_alm_table_row_paint_colors
        from components.alm.http.alm_list_styles import _build_task_table_style

        self.setStyleSheet(dialog_stylesheet())
        header = self.findChild(QWidget, "BiDefectListDialogHeader")
        if header is not None:
            header.setStyleSheet(alm_page_header_style())
        if self._title_label is not None:
            self._title_label.setStyleSheet(alm_page_header_label_style())
        count = self.findChild(QLabel, "BiDefectListDialogCount")
        t = global_theme_manager.tokens
        if count is not None:
            count.setStyleSheet(
                f"color: {t.alm_filter_hint}; font-size: 13px; background: transparent; border: none;"
            )
        close_btn = self.findChild(QPushButton, "BiDefectListDialogClose")
        if close_btn is not None:
            close_btn.setStyleSheet(
                f"QPushButton {{ color: {t.text_primary}; background: transparent; "
                f"border: 1px solid {t.popup_border}; border-radius: 6px; padding: 4px 12px; }}"
                f"QPushButton:hover {{ background: {t.popup_item_hover}; }}"
            )

        # 下钻列表跟随应用当前主题（深/浅一致）
        self._table.setStyleSheet(_build_task_table_style(t))
        apply_alm_table_surface_theme(self._table, t)
        refresh_alm_table_row_paint_colors()
        self._table.viewport().update()

    @staticmethod
    def _restore_row_paint_colors(*_args) -> None:
        from components.alm.ui.alm_table_row_paint import refresh_alm_table_row_paint_colors

        refresh_alm_table_row_paint_colors()

    def _start_load_rows(self) -> None:
        self._load_generation += 1
        generation = self._load_generation
        scope_kwargs = bi_metric_defect_scope_query_kwargs(self._metric_key, self._filters)
        task = _BiDefectRowsLoadTask(generation, scope_kwargs)
        task.signals.finished.connect(self._on_rows_loaded)
        task.signals.error.connect(self._on_rows_load_error)
        self._pool.start(task)

    def _on_rows_loaded(self, generation: int, rows: list) -> None:
        if generation != self._load_generation:
            return
        self._table.set_rows(rows)
        self._count_label.setText(f"共 {len(rows)} 条")

    def _on_rows_load_error(self, generation: int, message: str) -> None:
        if generation != self._load_generation:
            return
        self._table.set_rows([])
        self._count_label.setText(f"加载失败：{message}")


def open_bi_metric_defect_list_dialog(
    parent: QWidget | None,
    *,
    metric_key: str,
    metric_title: str,
    filters: dict[str, Any],
) -> None:
    dialog = BiDefectListDialog(
        parent,
        metric_key=metric_key,
        metric_title=metric_title,
        filters=filters,
    )
    dialog.exec()
