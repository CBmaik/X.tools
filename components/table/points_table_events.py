from PyQt6.QtCore import Qt
from utils.timestamp_cache import global_timestamp_cache
from utils.logger import global_logger


class PointsTableEvents:
    """测点列表事件处理器，负责事件处理和用户交互"""

    def __init__(self, table):
        self.table = table

        # 时间戳缓存器
        self._ts_cache = global_timestamp_cache
        self._viewport_sync_timer = None
        self._scroll_idle_timer = None
        self._last_backfill_time = 0.0

    def _viewport_buffer(self) -> int:
        from utils.runtime_tuning import viewport_backfill_buffer

        return viewport_backfill_buffer()

    def _schedule_viewport_sync(self) -> None:
        """滚动合帧：布局稳定后再同步视口发布列与操作按钮。"""
        if getattr(self.table, '_cleaned', False):
            return
        if self._viewport_sync_timer is None:
            from PyQt6.QtCore import QTimer
            self._viewport_sync_timer = QTimer(self.table)
            self._viewport_sync_timer.setSingleShot(True)
            self._viewport_sync_timer.timeout.connect(self._flush_viewport_sync)
        self._viewport_sync_timer.start(16)

    def _schedule_scroll_idle_backfill(self) -> None:
        """滚动停止后强制视口同步 + 脏行回填，避免节流导致末次滚动未处理。"""
        if getattr(self.table, '_cleaned', False):
            return
        if self._scroll_idle_timer is None:
            from PyQt6.QtCore import QTimer
            from utils.runtime_tuning import scroll_idle_backfill_ms

            self._scroll_idle_timer = QTimer(self.table)
            self._scroll_idle_timer.setSingleShot(True)
            self._scroll_idle_timer.timeout.connect(self._on_scroll_idle)
            self._scroll_idle_ms = scroll_idle_backfill_ms()
        self._scroll_idle_timer.start(self._scroll_idle_ms)

    def _on_scroll_idle(self) -> None:
        if getattr(self.table, '_cleaned', False):
            return
        try:
            self._backfill_dirty_rows(force=True)
            self.table.sync_viewport_content(
                buffer=self._viewport_buffer(),
                force_actions=False,
                force=True,
            )
        except Exception as e:
            global_logger.warning(f"滚动 idle 回填失败: {e}")

    def _flush_viewport_sync(self) -> None:
        if getattr(self.table, '_cleaned', False):
            return
        if getattr(self.table, '_is_rendering', False):
            self._schedule_viewport_sync()
            return
        try:
            self.table.sync_viewport_content(
                buffer=self._viewport_buffer(),
                force_actions=False,
            )
        except Exception as e:
            global_logger.warning(f"视口同步失败: {e}")

    def _resolve_service_history_key(self, point_data, *, io_column: int) -> str:
        """服务历史查询 key：`{identifier}:{param}`；优先有快照的 param，否则首个。"""
        from components.common.service_input_keys import parse_service_input_keys
        from utils.service_publish_keys import make_service_publish_key

        if not isinstance(point_data, dict):
            return ""
        sid = str(point_data.get("identifier", "") or "").strip()
        raw = point_data.get("key") if io_column == 5 else point_data.get("val")
        param_keys = parse_service_input_keys(raw)
        if not sid or not param_keys:
            return ""
        store = getattr(self.table, "publish_snapshot_store", None)
        for pk in param_keys:
            composite = make_service_publish_key(sid, pk)
            if not composite:
                continue
            if store is not None and store.get(composite) is not None:
                return composite
        return make_service_publish_key(sid, param_keys[0]) or ""

    def _cell_is_hyperlink(self, row: int, column: int) -> bool:
        model = getattr(self.table, "points_model", None)
        if model is not None:
            try:
                idx = model.index(row, column)
                if idx.isValid():
                    return model.data(idx, Qt.ItemDataRole.UserRole) == "hyperlink"
            except Exception:
                pass
        item = self.table.item(row, column) if hasattr(self.table, "item") else None
        if item is not None:
            return item.data(Qt.ItemDataRole.UserRole) == "hyperlink"
        return False

    def _open_service_io_history(self, row: int, column: int) -> None:
        """服务入参值/出参值 → HistoryDrawer（data_type=service）。"""
        if not self._cell_is_hyperlink(row, column):
            return
        data_index = self.table.utils._get_safe_data_index(row)
        if data_index < 0 or data_index >= len(self.table.points_data):
            return
        point_data = self.table.points_data[data_index]
        key = self._resolve_service_history_key(point_data, io_column=column)
        if not key:
            return
        point_name = (
            str(point_data.get("ServiceName", "") or "").strip()
            or str(point_data.get("identifier", "") or "").strip()
            or key
        )
        show_history = getattr(self.table.parent, "show_point_history", None)
        if not show_history:
            return
        complete_data = self.table.utils._get_complete_data_source()
        show_history(
            self.table.file_name,
            complete_data,
            key,
            point_name,
            data_type="service",
        )

    def on_cell_clicked(self, row, column):
        """单元格点击事件处理：事件输出测点跳转 / 发布值历史抽屉"""
        # 事件「输出测点」→ 测点 Tab 对应行编辑态
        if self.table.is_event_data and column == 6:
            data_index = self.table.utils._get_safe_data_index(row)
            if data_index < 0 or data_index >= len(self.table.points_data):
                return
            point_data = self.table.points_data[data_index]
            from components.table.points_table_model import PointsTableModel

            target_key = PointsTableModel._event_output_point_nav_key(point_data)
            if not target_key:
                return
            from utils.pages.points_page_creator import PointsPageCreator

            PointsPageCreator.navigate_to_point_edit(self.table.parent, target_key)
            return

        # 服务入参值(5) / 出参值(8)：复合 key + data_type=service 打开历史抽屉
        if getattr(self.table, "is_service_data", False) and column in (5, 8):
            self._open_service_io_history(row, column)
            return

        # 确定发布值列的索引：事件数据为第7列，测点数据为第5列
        publish_col_index = 7 if self.table.is_event_data else (10 if self.table.is_service_data else 5)

        # 检查是否点击了发布值列
        if column == publish_col_index:
            # 获取点击的单元格
            item = self.table.item(row, column)
            if item:
                # 检查是否为超链接项
                if item.data(Qt.ItemDataRole.UserRole) == "hyperlink":
                    # 使用统一的安全索引获取方法（防止搜索模式下越界）
                    data_index = self.table.utils._get_safe_data_index(row)
                    if data_index < 0 or data_index >= len(self.table.points_data):
                        from utils.logger import global_logger
                        global_logger.warning(
                            f"on_cell_clicked: 无效的数据索引 - "
                            f"物理行={row}, 数据索引={data_index}, points_data长度={len(self.table.points_data)}"
                        )
                        return

                    # 获取当前行的数据（使用安全的数据索引）
                    point_data = self.table.points_data[data_index]

                    # 获取测点key和名称
                    if self.table.is_event_data:
                        # 事件数据
                        key = point_data.get('outParams', [{}])[0].get('key', '') if point_data.get('outParams') else ''
                        point_name = point_data.get('code', '')
                        history_dtype = "event"
                    elif self.table.is_service_data:
                        key = self._resolve_service_history_key(point_data, io_column=5)
                        point_name = (
                            point_data.get("ServiceName", "")
                            or point_data.get("identifier", "")
                            or key
                        )
                        history_dtype = "service"
                    else:
                        # 测点数据
                        key = point_data.get('key', '')
                        point_name = point_data.get('_name', '')
                        history_dtype = "point"

                    if not key:
                        return

                    # 调用父组件的show_point_history方法显示历史数据
                    show_history = getattr(self.table.parent, 'show_point_history', None)
                    if show_history:
                        complete_data = self.table.utils._get_complete_data_source()
                        show_history(
                            self.table.file_name,
                            complete_data,
                            key,
                            point_name,
                            data_type=history_dtype,
                        )

    def on_scroll(self, value):
        """滚动事件：视口同步始终合帧调度；脏行回填单独节流 + idle 兜底。"""
        if getattr(self.table, '_cleaned', False):
            return
        if self.table._is_rendering:
            self._schedule_viewport_sync()
            self._schedule_scroll_idle_backfill()
            return

        # 视口发布列同步不受 scroll_throttle 影响（避免末次滚动被吞）
        self._schedule_viewport_sync()
        self._schedule_scroll_idle_backfill()

        current_time = self._ts_cache.get_now() * 1000
        from utils.runtime_tuning import table_scroll_throttle_ms

        throttle_ms = float(table_scroll_throttle_ms())
        if current_time - self.table.last_scroll_time < throttle_ms:
            return

        self.table.last_scroll_time = current_time

        try:
            self._backfill_dirty_rows()
        except Exception as e:
            global_logger.warning(f"on_scroll 处理失败: {e}")

    def _backfill_dirty_rows(self, *, force: bool = False):
        """回填脏行（简化版）"""
        if not self.table.realtime_updater:
            return

        if not force:
            from utils.runtime_tuning import scroll_backfill_debounce_ms

            now = self._ts_cache.get_now() * 1000
            debounce_ms = scroll_backfill_debounce_ms()
            if debounce_ms > 0 and (now - self._last_backfill_time) < debounce_ms:
                return
            self._last_backfill_time = now

        try:
            if self.table.visible_region_mgr:
                self.table.visible_region_mgr.update_and_backfill(
                    buffer=self._viewport_buffer(),
                    skip_debounce=force,
                )
        except Exception:
            pass

    def _add_header_checkbox(self):
        """添加表头复选框（挂在 header.viewport，随横向滚动用 sectionViewportPosition 同步）。"""
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QCheckBox, QWidget, QHBoxLayout, QTableWidgetItem
        from components.table.points_table_ui import CHECKBOX_STYLE

        # 避免重复安装叠多个复选框
        old = getattr(self.table, "_header_checkbox_widget", None)
        if old is not None:
            try:
                old.hide()
                old.setParent(None)
                old.deleteLater()
            except RuntimeError:
                pass
            self.table._header_checkbox_widget = None

        header_checkbox = QCheckBox()
        header_checkbox.setObjectName("PointsTableHeaderCheckbox")
        header_checkbox.setStyleSheet(CHECKBOX_STYLE)
        header_checkbox.setCursor(Qt.CursorShape.PointingHandCursor)
        header_checkbox.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        header_checkbox.stateChanged.connect(
            lambda state: self._toggle_all_checkboxes(state == 2)
        )

        checkbox_widget = QWidget()
        checkbox_widget.setObjectName("PointsTableHeaderCheckboxHost")
        checkbox_widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        checkbox_widget.setStyleSheet("background: transparent; border: none;")
        layout = QHBoxLayout(checkbox_widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(header_checkbox)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, header.ResizeMode.Fixed)
        header.resizeSection(0, 36)
        header.setMinimumHeight(40)

        self.table.header_checkbox = header_checkbox
        placeholder_item = QTableWidgetItem()
        self.table.setHorizontalHeaderItem(0, placeholder_item)

        # 必须挂在 viewport：坐标与 sectionViewportPosition 一致，且不会被表头绘制盖住
        vp = header.viewport()
        checkbox_widget.setParent(vp if vp is not None else header)
        checkbox_widget.show()
        checkbox_widget.raise_()
        self.table._header_checkbox_widget = checkbox_widget

        connect_scroll = getattr(self.table, "_connect_header_checkbox_scroll_signals", None)
        if callable(connect_scroll):
            connect_scroll()
        update = getattr(self.table, "_update_header_checkbox_position", None)
        if callable(update):
            update()

    def _toggle_all_checkboxes(self, checked):
        """切换所有复选框状态（性能优化：批量更新UI）

        分两阶段更新，减少UI重绘次数：
        - 阶段1：批量更新数据层（checkbox_states字典）
        - 阶段2：批量更新UI层（禁用重绘后统一更新）
        """
        # 使用表格的实际显示行数（排除添加按钮行）
        display_row_count = self.table.rowCount() - 1  # -1 排除添加按钮行

        # 阶段1：先批量更新数据层（快速，无UI操作）
        checked_count = 0
        for display_row in range(display_row_count):
            # 转换为原始数据索引（处理搜索模式）
            original_idx = self.table.get_display_row_to_original_index(display_row)
            if original_idx >= 0:
                # 更新状态字典
                self.table.checkbox_states[original_idx] = checked
                checked_count += 1

        # 阶段2：再批量更新UI层（减少重绘次数）
        model = getattr(self.table, 'points_model', None)
        self.table.setUpdatesEnabled(False)
        try:
            if model is not None:
                from PyQt6.QtCore import Qt
                for display_row in range(display_row_count):
                    self.table.checkbox_states[display_row] = checked
                if display_row_count > 0:
                    model.dataChanged.emit(
                        model.index(0, 0),
                        model.index(display_row_count - 1, 0),
                        [Qt.ItemDataRole.CheckStateRole],
                    )
            else:
                for display_row in range(display_row_count):
                    widget = self.get_widget_safe(display_row, 0)
                    if widget:
                        if hasattr(widget, 'children'):
                            for child in widget.children():
                                if hasattr(child, 'setChecked'):
                                    child.setChecked(checked)
                                    break
                        elif hasattr(widget, 'setChecked'):
                            widget.setChecked(checked)
        finally:
            self.table.setUpdatesEnabled(True)

        # 使用实际计数的选中数量
        self.table._checked_count = checked_count if checked else 0
        self.table.checkbox_state_changed.emit(checked)

        # 发射带计数的信号
        self.table.checkbox_count_changed.emit(self.table._checked_count)

    def get_selected_rows(self):
        """获取所有选中行的原始索引列表

        Returns:
            list: 选中的行索引列表（已转换为原始数据索引）
        """
        selected_rows = []
        use_model = getattr(self.table, 'points_model', None) is not None
        for row in range(self.table.rowCount() - 1):
            is_checked = False
            if use_model:
                is_checked = bool(self.table.checkbox_states.get(row, False))
            else:
                widget = self.get_widget_safe(row, 0)
                if widget:
                    checkbox = None
                    if hasattr(widget, 'children'):
                        for child in widget.children():
                            if hasattr(child, 'isChecked'):
                                checkbox = child
                                break
                    elif hasattr(widget, 'isChecked'):
                        checkbox = widget
                    if checkbox:
                        is_checked = checkbox.isChecked()
            if is_checked:
                original_idx = self.table.get_display_row_to_original_index(row)
                selected_rows.append(original_idx)
        return selected_rows

    def clear_all_checkboxes(self):
        """清除所有复选框的勾选状态"""
        display_row_count = max(0, self.table.rowCount() - 1)
        for row in list(self.table.checkbox_states.keys()):
            self.table.checkbox_states[row] = False
        for row in range(display_row_count):
            self.table.checkbox_states[row] = False

        model = getattr(self.table, 'points_model', None)
        if model is not None:
            if display_row_count > 0:
                model.dataChanged.emit(
                    model.index(0, 0),
                    model.index(display_row_count - 1, 0),
                    [Qt.ItemDataRole.CheckStateRole],
                )
        else:
            for row in range(len(self.table.points_data)):
                widget = self.get_widget_safe(row, 0)
                if widget:
                    if hasattr(widget, 'children'):
                        for child in widget.children():
                            if hasattr(child, 'setChecked'):
                                child.setChecked(False)
                                break
                    elif hasattr(widget, 'setChecked'):
                        widget.setChecked(False)

        if self.table.header_checkbox:
            self.table.header_checkbox.setChecked(False)

        self.table._checked_count = 0
        self.table.checkbox_state_changed.emit(False)

        # 发射带计数的信号（清除后计数为0）
        self.table.checkbox_count_changed.emit(0)

    def recalculate_checked_count(self):
        """根据checkbox_states重新计算_checked_count

        在搜索模式切换、数据刷新等场景下调用，确保计数器准确。
        """
        count = sum(1 for checked in self.table.checkbox_states.values() if checked)
        self.table._checked_count = count
        self.table.checkbox_state_changed.emit(count > 0)
        self.table.checkbox_count_changed.emit(count)
        return count

    def get_widget_safe(self, logical_row, col):
        """安全获取单元格widget（自动进行物理/逻辑转换）"""
        physical_row = self.table.logical_to_physical(logical_row)
        if not self.table.is_valid_physical(physical_row):
            return None
        return self.table.cellWidget(physical_row, col)
