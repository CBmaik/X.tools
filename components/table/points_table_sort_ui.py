from PyQt6.QtCore import Qt
from PyQt6.QtGui import QBrush, QColor
from components.table.sort_state_manager import SortStateManager


class PointsTableSortUI:
    """排序 UI：在可排序列表头文字右侧显示排序示意/状态图标。"""

    # 后缀在文字后（右侧）：↑↓ 可排序；↑ / ↓ 当前升/降序（统一为箭头，与旧版三角/⇅ 剥离兼容）
    SORT_ICON_HINT = " ↑↓"
    SORT_ICON_ASC = " ↑"
    SORT_ICON_DESC = " ↓"
    # 旧版后缀，仅用于 _strip_sort_markers 兼容剥离
    _LEGACY_SORT_ICON_HINT_SUFFIX = " ⇅"
    _LEGACY_TRI_ASC_SUFFIX = " ▲"
    _LEGACY_TRI_DESC_SUFFIX = " ▼"
    # 先匹配较长后缀「 ↑↓」，再匹配 2 字符（旧三角、单箭头、旧 ⇅）
    _SUFFIXES = (
        SORT_ICON_HINT,
        _LEGACY_TRI_DESC_SUFFIX,
        _LEGACY_TRI_ASC_SUFFIX,
        SORT_ICON_DESC,
        SORT_ICON_ASC,
        _LEGACY_SORT_ICON_HINT_SUFFIX,
    )
    # 历史：图标曾在左侧（升级后剥离，避免重复）
    _LEGACY_PREFIX_HINT = "⇅ "
    _LEGACY_PREFIX_ASC = "▲ "
    _LEGACY_PREFIX_DESC = "▼ "

    def __init__(self, table):
        self.table = table

    @staticmethod
    def _sort_header_default_fg() -> QBrush:
        from utils.theme_palette import is_app_dark

        color = QColor("#ffffff") if is_app_dark() else QColor("#262626")
        return QBrush(color)

    @staticmethod
    def _sort_header_active_fg() -> QBrush:
        from utils.theme_palette import is_app_dark

        color = QColor("#6ed4ff") if is_app_dark() else QColor("#005a9e")
        return QBrush(color)

    def _strip_sort_markers(self, text):
        if text is None:
            return ""
        if not isinstance(text, str):
            text = str(text)
        s = text
        while True:
            stripped = False
            for suf in self._SUFFIXES:
                if s.endswith(suf):
                    s = s[: -len(suf)]
                    stripped = True
                    break
            if stripped:
                continue
            for p in (
                self._LEGACY_PREFIX_DESC,
                self._LEGACY_PREFIX_ASC,
                self._LEGACY_PREFIX_HINT,
            ):
                if s.startswith(p):
                    s = s[len(p) :]
                    stripped = True
                    break
            if stripped:
                continue
            break
        return s

    def _sortable_columns(self):
        if hasattr(self.table, "sort_events") and self.table.sort_events:
            return self.table.sort_events._get_sortable_columns()
        from components.table.points_table_sort_events import PointsTableSortEvents

        return (
            PointsTableSortEvents.SORTABLE_COLUMNS_EVENT
            if getattr(self.table, "is_event_data", False)
            else PointsTableSortEvents.SORTABLE_COLUMNS_DEFAULT
        )

    def _header_text(self, col):
        m = self.table.model()
        if m is None:
            return ""
        t = m.headerData(col, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole)
        return t if isinstance(t, str) else (str(t) if t is not None else "")

    def _set_header_text(self, col, text):
        m = self.table.model()
        if m is None:
            return
        m.setHeaderData(col, Qt.Orientation.Horizontal, text, Qt.ItemDataRole.DisplayRole)

    def _apply_header_foregrounds(self, active_column, active_order):
        """按排序状态设置表头前景色，避免仅箭头变色时整列残留高亮。"""
        default_brush = self._sort_header_default_fg()
        active_brush = self._sort_header_active_fg()
        active_ok = (
            active_column is not None
            and active_column >= 0
            and active_order is not None
        )
        for col in range(self.table.columnCount()):
            if active_ok and col == active_column:
                brush = active_brush
            else:
                brush = default_brush
            model = getattr(self.table, 'points_model', None)
            if model is not None and hasattr(model, 'set_header_foreground'):
                model.set_header_foreground(col, brush)
                continue
            item = self.table.horizontalHeaderItem(col)
            if item is None:
                continue
            item.setForeground(brush)

    def sync_header_icons_with_sort_state(self):
        """按 SortStateManager 当前状态刷新全部可排序列表头图标。"""
        col, order, _ = (-1, None, None)
        if hasattr(self.table, "sort_state_manager") and self.table.sort_state_manager:
            col, order, _ = self.table.sort_state_manager.get_sort_state()
        self.apply_header_sort_icons(col, order)

    def apply_header_sort_icons(self, active_column, active_order):
        try:
            if self.table.model() is None:
                return
            sortable = self._sortable_columns()
            for col in range(self.table.columnCount()):
                base = self._strip_sort_markers(self._header_text(col))
                if col in sortable:
                    if (
                        active_column == col
                        and active_order is not None
                        and active_order == SortStateManager.SORT_ASC
                    ):
                        suffix = self.SORT_ICON_ASC
                    elif (
                        active_column == col
                        and active_order is not None
                        and active_order == SortStateManager.SORT_DESC
                    ):
                        suffix = self.SORT_ICON_DESC
                    else:
                        suffix = self.SORT_ICON_HINT
                    self._set_header_text(col, f"{base}{suffix}")
                else:
                    self._set_header_text(col, base)

            self._apply_header_foregrounds(active_column, active_order)

        except Exception as e:
            from utils.logger import global_logger

            global_logger.error(f"更新排序指示器失败: {e}")

    def update_sort_indicator(self, column, order):
        """排序完成后由 SortManager 调用。"""
        self.apply_header_sort_icons(column, order)
