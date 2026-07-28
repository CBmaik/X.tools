"""Dual-table container: main data table + fixed action column on the right.

Industry-standard frozen-column pattern (Excel/WPS/Qt Frozen Column Example):
- Main table shows all data columns (action column hidden)
- Action column table shows only the action column (all other columns hidden)
- Both tables share the same PointsTableModel
- Vertical scrolling is synchronized via signal connections + event filter
- Row heights, header height, and viewport offset are kept in sync
- Uses CustomScrollBar for consistent look & feel
- Left-edge elevation shadow marks the action column as floating above
  horizontally scrolling content
"""
from __future__ import annotations

from PyQt6.QtCore import QEvent, QPoint, QRectF, QTimer, Qt
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPaintEvent
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QHBoxLayout,
    QTableView,
    QWidget,
)

from components.custom_scrollbar import CustomScrollBar
from components.table_core_abstract import apply_table_view_chrome

_HEADER_MIN_HEIGHT = 40
ACTION_COLUMN_WIDTH_PX = 170
# 双表最后可见列最小宽（保底可读，超出视口则横向滚动）
_MIN_PUBLISH_TIME_PX = 140
_MIN_STRATEGY_PX = 120
_MIN_STRETCH_FALLBACK_PX = 100
# 最大化/连续 resize 合并几何同步（约一帧）
_GEOMETRY_SYNC_DEBOUNCE_MS = 16
# 操作列左侧 elevation 阴影宽度（叠在主表右缘，不占布局）
ACTION_COLUMN_EDGE_SHADOW_WIDTH_PX = 10


class _ActionColumnEdgeShadow(QWidget):
    """操作列左侧软阴影：向左渐隐，提示下方内容可横向滚动。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("FixedActionColumnEdgeShadow")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedWidth(ACTION_COLUMN_EDGE_SHADOW_WIDTH_PX)

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        w = self.width()
        h = self.height()
        if w <= 0 or h <= 0:
            return
        try:
            from utils.theme_palette import is_app_dark

            dark = is_app_dark()
        except Exception:
            dark = True
        # Dimensional layering：深色略强、浅色克制，避免压过表格内容
        peak = 72 if dark else 38
        mid = 28 if dark else 14

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        grad = QLinearGradient(0.0, 0.0, float(w), 0.0)
        grad.setColorAt(0.0, QColor(0, 0, 0, 0))
        grad.setColorAt(0.45, QColor(0, 0, 0, mid))
        grad.setColorAt(1.0, QColor(0, 0, 0, peak))
        painter.fillRect(QRectF(0.0, 0.0, float(w), float(h)), grad)


class FixedActionColumnContainer(QWidget):
    """Container that combines the main data table with a fixed action column table."""

    def __init__(self, main_table, parent=None):
        super().__init__(parent)
        self._main_table = main_table
        self._action_table: QTableView | None = None
        self._edge_shadow: _ActionColumnEdgeShadow | None = None
        self._custom_vbar: CustomScrollBar | None = None
        self._syncing_scroll = False
        self._aligning_viewports = False
        self._viewport_scrollbar_hover_filter = True
        self._stretch_col = -1
        self._ensuring_stretch = False
        self._resyncing = False
        self._pending_rebuild_actions = False
        self._geometry_sync_timer = QTimer(self)
        self._geometry_sync_timer.setSingleShot(True)
        self._geometry_sync_timer.timeout.connect(self._flush_scheduled_resync)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._create_action_table()
        self._hide_action_column_in_main_table()
        self._stretch_last_visible_column()
        self._setup_action_table_columns()

        # 先入布局完成 reparent，再做依赖父子层级的几何同步（避免 mapTo 警告）
        layout.addWidget(self._main_table, 1)
        layout.addWidget(self._action_table)
        self._edge_shadow = _ActionColumnEdgeShadow(self)
        self._edge_shadow.hide()

        # Fusion chrome must run before CustomScrollBar (setStyle after scrollbar → Win AV)
        self._apply_chrome_to_action_table()
        self._install_action_scrollbar()
        self._sync_vertical_scroll()
        self._sync_row_heights()
        self._share_selection_model()
        self._sync_header_height_signal()
        self._connect_section_resized()
        self._install_event_filter()
        self._connect_model_reset()

        self._main_table._action_table = self._action_table

        # Initial sync after layout is established
        QTimer.singleShot(0, self._deferred_initial_sync)

    # ------------------------------------------------------------------ setup
    def _create_action_table(self):
        self._action_table = QTableView(self)
        self._action_table.setModel(self._main_table.points_model)

        # Hide scrollbar on main table; show on action table (rightmost position)
        self._main_table.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self._action_table.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self._action_table.setShowGrid(False)
        self._action_table.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        self._action_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._action_table.setSelectionMode(QTableView.SelectionMode.NoSelection)
        self._action_table.verticalHeader().setVisible(False)

        # Width = action column content; CustomScrollBar overlays on top
        self._action_table.setFixedWidth(ACTION_COLUMN_WIDTH_PX)

        self._mirror_main_geometry_settings()

        # Fix #3: setUniformRowHeights for non-event data (performance + alignment)
        if not getattr(self._main_table, 'is_event_data', False):
            if hasattr(self._action_table, 'setUniformRowHeights'):
                self._action_table.setUniformRowHeights(True)

    def _install_action_scrollbar(self):
        """Install overlay CustomScrollBar after Fusion chrome is applied."""
        if self._action_table is None:
            return
        self._custom_vbar = CustomScrollBar(Qt.Orientation.Vertical, self._action_table)
        self._action_table.setVerticalScrollBar(self._custom_vbar)
        self._action_table.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOn
        )

    def _mirror_main_geometry_settings(self):
        """Mirror geometry-critical settings so rows share the same horizontal baseline."""
        if self._action_table is None:
            return
        main = self._main_table
        action = self._action_table

        # Prefer ScrollPerPixel on both to avoid item-based scroll pixel drift
        pixel = QAbstractItemView.ScrollMode.ScrollPerPixel
        try:
            main.setVerticalScrollMode(pixel)
            main.setHorizontalScrollMode(pixel)
        except RuntimeError:
            pass
        try:
            action.setVerticalScrollMode(pixel)
            action.setHorizontalScrollMode(pixel)
        except RuntimeError:
            pass

        try:
            action.setWordWrap(main.wordWrap())
        except RuntimeError:
            pass

        try:
            main_default = main.verticalHeader().defaultSectionSize()
            if main_default <= 0:
                main_default = int(getattr(main, "ROW_HEIGHT", 50) or 50)
            action.verticalHeader().setDefaultSectionSize(main_default)
        except RuntimeError:
            action.verticalHeader().setDefaultSectionSize(50)

        try:
            main_header = main.horizontalHeader()
            action_header = action.horizontalHeader()
            action_header.setDefaultAlignment(main_header.defaultAlignment())
            min_h = max(main_header.minimumHeight(), _HEADER_MIN_HEIGHT)
            action_header.setMinimumHeight(min_h)
        except RuntimeError:
            pass

    def _action_column_index(self) -> int:
        """Delegate to main table; keep local fallback if API missing."""
        fn = getattr(self._main_table, "_action_column_index", None)
        if callable(fn):
            return int(fn())
        if getattr(self._main_table, "is_event_data", False):
            return 10
        if getattr(self._main_table, "is_service_data", False):
            return 12
        return 9

    def _hide_action_column_in_main_table(self):
        col = self._action_column_index()
        self._main_table.setColumnHidden(col, True)

    def _last_visible_data_column(self) -> int:
        """操作列隐藏后，主表上最后一个可见数据列索引。"""
        action_col = self._action_column_index()
        try:
            col_count = self._main_table.columnCount()
        except RuntimeError:
            return -1
        for col in range(col_count - 1, -1, -1):
            if col == action_col:
                continue
            try:
                if self._main_table.isColumnHidden(col):
                    continue
            except RuntimeError:
                continue
            return col
        return -1

    def _min_width_for_stretch_column(self, col: int) -> int:
        """按列语义给最后可见数据列下限，防止挤没「发布时间/上报策略」。"""
        main = self._main_table
        if getattr(main, "is_event_data", False):
            # 事件：最后可见多为发布时间 (8)
            if col == 8:
                return _MIN_PUBLISH_TIME_PX
            return _MIN_STRETCH_FALLBACK_PX
        if getattr(main, "is_service_data", False):
            # 服务：最后可见多为出参时间 (9)
            return _MIN_STRETCH_FALLBACK_PX
        # 测点：上报策略 (7)
        if col == 7:
            return _MIN_STRATEGY_PX
        if col == 6:
            return _MIN_PUBLISH_TIME_PX
        return _MIN_STRETCH_FALLBACK_PX

    def _stretch_last_visible_column(self) -> None:
        """保证最后可见数据列可读：有余量则铺满，否则保底宽度并启用横向滚动。

        不再使用 Stretch 模式：Viewport 不够时 Stretch 会把「上报策略」等列挤扁，
        且总宽被压进视口后横向滚动条也不会出现。
        """
        if self._ensuring_stretch:
            return
        col = self._last_visible_data_column()
        self._stretch_col = col
        if col < 0:
            return
        self._ensuring_stretch = True
        try:
            header = self._main_table.horizontalHeader()
            header.setStretchLastSection(False)
            min_w = self._min_width_for_stretch_column(col)
            try:
                # 勿抬到 48+：会把复选框/序号紧凑列一起撑开
                header.setMinimumSectionSize(max(header.minimumSectionSize(), 28))
            except RuntimeError:
                pass
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
            try:
                self._main_table.setHorizontalScrollBarPolicy(
                    Qt.ScrollBarPolicy.ScrollBarAsNeeded
                )
            except RuntimeError:
                pass

            other = 0
            for c in range(header.count()):
                if c == col:
                    continue
                try:
                    if self._main_table.isColumnHidden(c):
                        continue
                except RuntimeError:
                    continue
                other += int(header.sectionSize(c) or 0)

            viewport_w = 0
            try:
                viewport_w = int(self._main_table.viewport().width() or 0)
            except RuntimeError:
                viewport_w = 0

            if viewport_w > 0 and (viewport_w - other) >= min_w:
                # 有余量：铺满操作列前空白
                header.resizeSection(col, viewport_w - other)
            else:
                # 不够：保底可读宽度，总宽超出时出现横向滚动
                header.resizeSection(col, max(int(header.sectionSize(col) or 0), min_w))
        except RuntimeError:
            pass
        finally:
            self._ensuring_stretch = False

    def ensure_stretch(self) -> None:
        """供列宽初始化 / 尺寸变化后调用：重算最后一列宽度。"""
        self._stretch_last_visible_column()

    def _connect_section_resized(self) -> None:
        try:
            self._main_table.horizontalHeader().sectionResized.connect(
                self._on_main_section_resized,
                Qt.ConnectionType.UniqueConnection,
            )
        except (TypeError, RuntimeError):
            pass

    def _on_main_section_resized(self, logical_index: int, _old: int, _new: int) -> None:
        if self._ensuring_stretch or self._resyncing or self._stretch_col < 0:
            return
        # 用户拖的是最后一列本身时，不强制回写，避免抢交互
        if logical_index == self._stretch_col:
            return
        try:
            self.ensure_stretch()
        except RuntimeError:
            pass

    def _setup_action_table_columns(self):
        action_col = self._action_column_index()
        header = self._action_table.horizontalHeader()
        col_count = self._main_table.columnCount()

        for col in range(col_count):
            if col == action_col:
                self._action_table.setColumnHidden(col, False)
                header.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
                header.resizeSection(col, ACTION_COLUMN_WIDTH_PX)
            else:
                self._action_table.setColumnHidden(col, True)

        header.setHighlightSections(False)
        header.setSectionsClickable(False)
        header.setStretchLastSection(False)

        self._sync_header_height()

        from utils.qt_font_utils import bold_header_font_for_widget
        header.setFont(bold_header_font_for_widget(self._action_table))

    # ------------------------------------------------------------------ scroll sync
    def _sync_vertical_scroll(self):
        main_vsb = self._main_table.verticalScrollBar()
        action_vsb = self._action_table.verticalScrollBar()

        # Main → Action: sync when main scrolls programmatically
        main_vsb.valueChanged.connect(self._on_main_scroll)
        main_vsb.rangeChanged.connect(self._on_scroll_range_changed)

        # Action → Main: user drags scrollbar on action table
        action_vsb.valueChanged.connect(self._on_action_scroll)

    def _on_main_scroll(self, value):
        if self._syncing_scroll:
            return
        self._syncing_scroll = True
        try:
            # Main is source of truth; expand action range so bottom scroll cannot clamp/drift.
            self._force_action_scroll_to(value)
        except RuntimeError:
            pass
        finally:
            self._syncing_scroll = False

    def _on_action_scroll(self, value):
        """Forward action table scrollbar changes to main table."""
        if self._syncing_scroll:
            return
        self._syncing_scroll = True
        try:
            self._main_table.verticalScrollBar().setValue(value)
        except RuntimeError:
            pass
        finally:
            self._syncing_scroll = False

    def _on_scroll_range_changed(self, min_val, max_val):
        try:
            self._action_table.verticalScrollBar().setRange(min_val, max_val)
            self.sync_viewport()
        except RuntimeError:
            pass

    def _force_action_scroll_to(self, value: int) -> None:
        """Set action vertical scroll to value, matching main range first if needed."""
        if self._action_table is None:
            return
        main_vsb = self._main_table.verticalScrollBar()
        action_vsb = self._action_table.verticalScrollBar()
        mn = main_vsb.minimum()
        mx = main_vsb.maximum()
        if action_vsb.minimum() != mn or action_vsb.maximum() != mx:
            action_vsb.setRange(mn, mx)
        # Keep page/single step aligned so wheel/key scrolling stays in lockstep
        if action_vsb.pageStep() != main_vsb.pageStep():
            action_vsb.setPageStep(main_vsb.pageStep())
        if action_vsb.singleStep() != main_vsb.singleStep():
            action_vsb.setSingleStep(main_vsb.singleStep())
        if action_vsb.value() != value:
            action_vsb.setValue(value)

    # Fix #2: event filter to catch programmatic scrolls + scrollbar hover
    def _install_event_filter(self):
        self._main_table.viewport().installEventFilter(self)
        self._main_table.verticalScrollBar().installEventFilter(self)
        self._action_table.viewport().installEventFilter(self)

    def eventFilter(self, obj, event):
        if self._action_table is None:
            return super().eventFilter(obj, event)
        etype = event.type()

        # CustomScrollBar visibility (same pattern as log_list_view._ScrollbarVisibilityFilter)
        if self._viewport_scrollbar_hover_filter and self._custom_vbar is not None:
            if obj is self._action_table.viewport() or obj is self._main_table.viewport():
                if etype == QEvent.Type.Enter:
                    self._custom_vbar.set_container_has_cursor(True)
                    self._custom_vbar._show_scrollbar()
                elif etype == QEvent.Type.Leave:
                    self._custom_vbar.set_container_has_cursor(False)
                    if self._custom_vbar.auto_hide_timer:
                        self._custom_vbar.auto_hide_timer.start()
            if obj is self._main_table.viewport() and etype == QEvent.Type.Wheel:
                self._custom_vbar._show_scrollbar()
                if self._custom_vbar.auto_hide_timer and not self._custom_vbar.container_has_cursor:
                    self._custom_vbar.auto_hide_timer.start()

        # Scroll：轻量对齐滚动值；Resize：并入防抖全量 sync，避免最大化每帧 align
        if etype == QEvent.Type.Scroll:
            if self._resyncing:
                return super().eventFilter(obj, event)
            try:
                self.sync_viewport()
            except RuntimeError:
                pass
        elif etype == QEvent.Type.Resize:
            if not self._resyncing:
                self.schedule_resync(rebuild_actions=False)
        return super().eventFilter(obj, event)

    def schedule_resync(self, *, rebuild_actions: bool = False) -> None:
        """合并连续 resize 的几何同步；rebuild_actions 在 flush 时生效。"""
        if rebuild_actions:
            self._pending_rebuild_actions = True
        if self._action_table is None:
            return
        self._geometry_sync_timer.start(_GEOMETRY_SYNC_DEBOUNCE_MS)

    def _flush_scheduled_resync(self) -> None:
        rebuild = self._pending_rebuild_actions
        self._pending_rebuild_actions = False
        self.resync_geometry(rebuild_actions=rebuild)

    # ------------------------------------------------------------------ row height sync
    def _sync_row_heights(self):
        self._main_table.verticalHeader().sectionResized.connect(
            self._on_main_row_resized
        )

    def _on_main_row_resized(self, logical_index, _old_size, new_size):
        try:
            self._action_table.setRowHeight(logical_index, new_size)
        except RuntimeError:
            pass

    # Fix #4: initial bulk row height sync
    def _sync_all_row_heights(self):
        """Sync row heights from main table to action table.

        Uniform-height tables only sync default size + visible rows (O(viewport)).
        Event tables keep full sync for dynamic heights.
        """
        if self._action_table is None:
            return
        try:
            vh_main = self._main_table.verticalHeader()
            vh_action = self._action_table.verticalHeader()
            default_h = vh_main.defaultSectionSize()
            if default_h > 0:
                vh_action.setDefaultSectionSize(default_h)

            is_event = bool(getattr(self._main_table, "is_event_data", False))
            count = vh_main.count()
            if count <= 0:
                return

            if not is_event:
                # 测点/服务固定行高：只同步可视区，避免最大化时全表 O(n)
                vp = self._main_table.viewport()
                if vp is None:
                    return
                top = self._main_table.rowAt(0)
                bottom = self._main_table.rowAt(max(0, vp.height() - 1))
                if top < 0:
                    top = 0
                if bottom < 0:
                    bottom = min(count - 1, 32)
                top = max(0, top - 2)
                bottom = min(count - 1, bottom + 2)
                for row in range(top, bottom + 1):
                    try:
                        h = vh_main.sectionSize(row)
                        if self._action_table.rowHeight(row) != h:
                            self._action_table.setRowHeight(row, h)
                    except RuntimeError:
                        break
                return

            for row in range(count):
                try:
                    h = vh_main.sectionSize(row)
                    self._action_table.setRowHeight(row, h)
                except RuntimeError:
                    break
        except RuntimeError:
            pass

    # ------------------------------------------------------------------ header height sync
    # Fix #6: dynamic header height sync
    def _sync_header_height_signal(self):
        try:
            self._main_table.horizontalHeader().geometriesChanged.connect(
                self._on_main_header_geometries_changed
            )
        except RuntimeError:
            pass

    def _on_main_header_geometries_changed(self):
        if self._resyncing or self._ensuring_stretch:
            return
        self.schedule_resync(rebuild_actions=False)

    def _main_header_height(self) -> int:
        """Resolve a positive main-header height (layout may report 0 early)."""
        try:
            header = self._main_table.horizontalHeader()
            h = header.height()
            if h <= 0:
                h = header.sizeHint().height()
            if h <= 0:
                h = max(header.minimumHeight(), _HEADER_MIN_HEIGHT)
            return max(h, _HEADER_MIN_HEIGHT)
        except RuntimeError:
            return _HEADER_MIN_HEIGHT

    def _sync_header_height(self):
        if self._action_table is None:
            return
        try:
            h = self._main_header_height()
            action_header = self._action_table.horizontalHeader()
            min_h = max(
                self._main_table.horizontalHeader().minimumHeight(),
                _HEADER_MIN_HEIGHT,
            )
            action_header.setMinimumHeight(min_h)
            action_header.setFixedHeight(h)
        except RuntimeError:
            pass

    def _viewport_origin_y(self, table) -> int:
        """Container-local Y of table viewport top-left."""
        vp = table.viewport()
        if vp is None:
            return 0
        try:
            # 不依赖父子层级：避免 main_table 尚未 reparent 时 mapTo(self) 报警
            return self.mapFromGlobal(vp.mapToGlobal(QPoint(0, 0))).y()
        except RuntimeError:
            return 0

    def _align_viewport_origins(self):
        """Close the loop: make action viewport top Y match main viewport top Y.

        Adjusts action header fixed height by the measured delta so rows share
        the same horizontal baseline after chrome/layout.
        """
        if self._action_table is None or self._aligning_viewports:
            return
        self._aligning_viewports = True
        try:
            main_vp = self._main_table.viewport()
            action_vp = self._action_table.viewport()
            if main_vp is None or action_vp is None:
                return
            main_y = self._viewport_origin_y(self._main_table)
            action_y = self._viewport_origin_y(self._action_table)
            delta = main_y - action_y
            if abs(delta) < 1:
                return
            action_header = self._action_table.horizontalHeader()
            new_h = max(action_header.height() + delta, _HEADER_MIN_HEIGHT)
            action_header.setFixedHeight(new_h)
        except RuntimeError:
            pass
        finally:
            self._aligning_viewports = False

    # ------------------------------------------------------------------ model reset sync
    # Fix #5: re-sync after model reset
    def _connect_model_reset(self):
        model = self._main_table.model()
        if model is not None:
            try:
                model.modelReset.connect(self._on_model_reset)
            except RuntimeError:
                pass

    def _on_model_reset(self):
        QTimer.singleShot(0, self._deferred_sync_after_reset)

    def _deferred_sync_after_reset(self):
        self.resync_geometry(rebuild_actions=True)

    # ------------------------------------------------------------------ selection
    def _share_selection_model(self):
        if self._main_table.selectionModel() is not None:
            self._action_table.setSelectionModel(
                self._main_table.selectionModel()
            )

    def _apply_chrome_to_action_table(self):
        apply_table_view_chrome(self._action_table)
        # 接缝：去掉操作表左侧描边，避免与主表头底边叠成双线
        try:
            self._action_table.setObjectName("FixedActionColumnTable")
            base = self._action_table.styleSheet() or ""
            seam = """
                QTableView#FixedActionColumnTable {
                    border-left: none;
                }
                QTableView#FixedActionColumnTable QHeaderView::section {
                    border-left: none;
                    border-right: none;
                }
            """
            if "FixedActionColumnTable" not in base:
                self._action_table.setStyleSheet(base + seam)
        except RuntimeError:
            pass
        self._sync_header_height()
        self._align_viewport_origins()

    def showEvent(self, event):
        super().showEvent(event)
        self.schedule_resync(rebuild_actions=False)
        self._position_edge_shadow()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_edge_shadow()
        if self._ensuring_stretch or self._resyncing:
            return
        try:
            # 防抖全量 sync（内含最后一列重算），避免 resize↔scrollbar 重入
            self.schedule_resync(rebuild_actions=False)
        except RuntimeError:
            pass

    def _position_edge_shadow(self) -> None:
        """将软阴影贴在操作列左缘外侧，叠在主表可横向滚动区域之上。"""
        shadow = self._edge_shadow
        action = self._action_table
        if shadow is None or action is None:
            return
        try:
            ax = action.x()
            if ax <= 0 or self.height() <= 0:
                shadow.hide()
                return
            width = min(ACTION_COLUMN_EDGE_SHADOW_WIDTH_PX, ax)
            shadow.setGeometry(ax - width, 0, width, self.height())
            shadow.show()
            shadow.raise_()
            # 操作列与滚动条仍在阴影之上，保证点击命中
            action.raise_()
        except RuntimeError:
            pass

    # ------------------------------------------------------------------ deferred initial sync
    def _deferred_initial_sync(self):
        """Sync everything after the container is fully laid out."""
        try:
            if self._action_table is None:
                return
            self._cleanup_main_table_action_widgets()
            self.resync_geometry(rebuild_actions=True)
            # cleanup 会清掉主表上的「+」；rebuild 只覆盖数据行，这里强制重建添加行
            ui = getattr(self._main_table, "ui_manager", None)
            ensure = getattr(ui, "ensure_add_button_row", None) if ui is not None else None
            if callable(ensure):
                try:
                    # 强制重建：cleanup 后缓存可能仍指向已失效引用
                    if hasattr(ui, "_update_add_button_row"):
                        ui._update_add_button_row()
                    else:
                        ensure()
                except RuntimeError:
                    pass
            self._position_edge_shadow()
        except RuntimeError:
            pass

    def _cleanup_main_table_action_widgets(self):
        """Remove action column widgets from main table placed before _action_table existed."""
        action_col = self._action_column_index()
        main_model = self._main_table.points_model
        if main_model is None:
            return
        row_count = main_model.rowCount()
        for row in range(row_count):
            idx = main_model.index(row, action_col)
            if idx.isValid():
                try:
                    self._main_table.setIndexWidget(idx, None)
                except RuntimeError:
                    pass
        self._main_table._cell_widgets = {
            k: v for k, v in self._main_table._cell_widgets.items()
            if k[1] != action_col
        }

    # ------------------------------------------------------------------ public
    def action_table(self) -> QTableView | None:
        return self._action_table

    def resync_geometry(self, *, rebuild_actions: bool = False) -> None:
        """Unified geometry sync for dual-table layout (external callers use this)."""
        if self._action_table is None or self._resyncing:
            return
        self._resyncing = True
        try:
            self._stretch_last_visible_column()
            self._sync_all_row_heights()
            self._sync_header_height()
            self._align_viewport_origins()
            self.sync_viewport()
            if rebuild_actions and hasattr(
                self._main_table, "sync_visible_action_widgets"
            ):
                try:
                    self._main_table.sync_visible_action_widgets(force=True)
                except RuntimeError:
                    pass
            else:
                # 即便不重建可视行动作列，也要兜底恢复末尾「+」
                ui = getattr(self._main_table, "ui_manager", None)
                ensure = getattr(ui, "ensure_add_button_row", None) if ui is not None else None
                if callable(ensure):
                    try:
                        ensure()
                    except RuntimeError:
                        pass
            self._position_edge_shadow()
        except RuntimeError:
            pass
        finally:
            self._resyncing = False

    def sync_viewport(self):
        """Force-sync action table scroll position to match main table."""
        if self._action_table is None:
            return
        try:
            if self._syncing_scroll:
                return
            self._syncing_scroll = True
            try:
                target = self._main_table.verticalScrollBar().value()
                self._force_action_scroll_to(target)
            finally:
                self._syncing_scroll = False
        except RuntimeError:
            pass

    def apply_theme(self):
        """Re-apply action-column chrome after theme switch (main table via table_core)."""
        if self._action_table is None:
            return
        try:
            apply_table_view_chrome(self._action_table)
            self.resync_geometry()
            if self._custom_vbar is not None:
                self._custom_vbar.apply_theme()
            self._action_table.viewport().update()
            if self._edge_shadow is not None:
                self._edge_shadow.update()
                self._position_edge_shadow()
        except RuntimeError:
            pass

    def cleanup(self):
        try:
            self._geometry_sync_timer.stop()
        except RuntimeError:
            pass
        self._pending_rebuild_actions = False
        if self._edge_shadow is not None:
            try:
                self._edge_shadow.hide()
                self._edge_shadow.setParent(None)
                self._edge_shadow.deleteLater()
            except RuntimeError:
                pass
            self._edge_shadow = None
        if self._action_table is not None:
            # Disconnect signals and event filters before cleanup
            self._viewport_scrollbar_hover_filter = False
            try:
                self._main_table.viewport().removeEventFilter(self)
            except RuntimeError:
                pass
            try:
                self._main_table.verticalScrollBar().removeEventFilter(self)
            except RuntimeError:
                pass
            try:
                self._action_table.viewport().removeEventFilter(self)
            except RuntimeError:
                pass
            try:
                model = self._main_table.model()
                if model is not None:
                    model.modelReset.disconnect(self._on_model_reset)
            except (RuntimeError, TypeError):
                pass
            # Cleanup CustomScrollBar
            if self._custom_vbar is not None:
                try:
                    self._custom_vbar.cleanup()
                except Exception:
                    pass
                self._custom_vbar = None
            try:
                self._action_table.setModel(None)
            except RuntimeError:
                pass
            try:
                self._action_table.deleteLater()
            except RuntimeError:
                pass
            self._action_table = None
