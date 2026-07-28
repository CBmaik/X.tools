from PyQt6.QtCore import pyqtSignal, pyqtSlot, QMutexLocker, Qt, QTimer
from PyQt6.QtWidgets import QLabel
from components.virtual_scroll_list import VirtualScrollList
from components.file_card import FileCard
from components.data_manager import DataManager
from components.lazy_load_manager import LazyLoadManager
from components.drag_drop_handler import DragDropHandler
from components.menu_action_handler import MenuActionHandler
from components.card_label_sync_manager import CardLabelSyncManager
from components.card_online_publish_sync import CardOnlinePublishSync
from utils.file_card_styles import FILE_CARD_HEIGHT_PX
from utils.safe_logger import safe_info, safe_debug, safe_warning, safe_error
from utils.data_change_notifier import global_data_change_notifier
from collections import deque
from components.file_handling_abstract import FileHandlingAbstract
import os


class VirtualFileCardList(VirtualScrollList):
    """设备文件卡片虚拟滚动列表（重构版 - 职责单一化）

    核心职责：
    - UI渲染协调与事件分发
    - 组件初始化与组装
    - 公共API代理（保持向后兼容）

    已提取的子模块：
    - DataManager: 数据CRUD操作
    - LazyLoadManager: 懒加载调度
    - DragDropHandler: 拖拽排序
    - MenuActionHandler: 菜单操作
    - CardLabelSyncManager: 标签同步校准
    """

    file_clicked = pyqtSignal(str)
    files_updated = pyqtSignal()

    _sig_rebuild_widget = pyqtSignal(int, object)
    _sig_remove_widget = pyqtSignal(int)

    def __init__(self, parent=None, tab_title=None, main_window=None, tooltip=None):
        super().__init__(parent, item_height=FILE_CARD_HEIGHT_PX, buffer_size=5, item_spacing=8)

        self.parent_ref = parent
        self.main_window = main_window
        self.tooltip = tooltip

        self.current_focused_card = None

        self.data_manager = DataManager(tab_title, self)
        self.lazy_load_manager = LazyLoadManager(tab_title, self.data_manager.thread_pool, self)
        self.drag_handler = DragDropHandler(
            self.scroll_content, FILE_CARD_HEIGHT_PX, 8, self
        )
        self.menu_handler = MenuActionHandler(main_window, tab_title, tooltip, self)
        from utils.runtime_tuning import card_label_sync_debounce_ms

        self.card_label_sync_manager = CardLabelSyncManager(
            self,
            debounce_ms=card_label_sync_debounce_ms(),
        )
        self.online_publish_sync = CardOnlinePublishSync(self)
        # 展开/收起均展示 @online_status 发布时间，列表就绪后常开
        self.online_publish_sync.set_enabled(True)

        self.drag_handler.set_file_handling(self.data_manager.file_handling)

        self._connect_signals()

        self._enable_widget_pool(can_pool=self._can_pool_file_card)

        safe_debug("VirtualFileCardList初始化完成（重构版 + 安全日志）")

        self._setup_mqtt_empty_state_overlay()

    def _setup_mqtt_empty_state_overlay(self):
        """MQTT 模式下无设备文件时，在列表区域居中显示引导文案。"""
        self._mqtt_empty_state_label = QLabel(self)
        self._mqtt_empty_state_label.setText(
            '成功连接MQTT服务\n平台Edge接入"发布配置"获取文件'
        )
        self._mqtt_empty_state_label.setAlignment(
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter
        )
        self._mqtt_empty_state_label.setWordWrap(True)
        self._apply_empty_state_label_theme()
        self._mqtt_empty_state_label.hide()

        self._mqtt_empty_state_stacked_connected = False
        if self.main_window:
            stacked = getattr(self.main_window, "right_stacked_widget", None)
            if stacked is not None:
                stacked.currentChanged.connect(self._refresh_empty_state_overlay)
                self._mqtt_empty_state_stacked_connected = True

        self._refresh_empty_state_overlay()

    def _apply_empty_state_label_theme(self) -> None:
        from utils.theme_palette import text_primary

        if getattr(self, "_mqtt_empty_state_label", None):
            self._mqtt_empty_state_label.setStyleSheet(f"""
                QLabel {{
                    color: {text_primary()};
                    font-size: 14px;
                    font-weight: 500;
                    background: transparent;
                }}
            """)

    def apply_theme(self) -> None:
        """主题切换后刷新设备卡片与空状态样式。"""
        super().apply_theme()
        self._apply_empty_state_label_theme()
        seen = set()
        widgets = list(self.item_widgets.values())
        if self._widget_pool is not None:
            widgets.extend(self._widget_pool.iter_pooled())
        for widget in widgets:
            wid = id(widget)
            if wid in seen:
                continue
            seen.add(wid)
            widget.apply_theme()

    def _should_show_mqtt_empty_hint(self):
        mtx = getattr(self.data_manager, "data_mutex", None)
        if mtx is None:
            return False
        with QMutexLocker(mtx):
            no_files = len(self.data_manager.all_items) == 0
        if not no_files:
            return False
        if not self.main_window:
            return False
        tm = getattr(self.main_window, "mqtt_tab_manager", None)
        return tm is not None and tm.isVisible()

    def _sync_mqtt_empty_state_geometry(self):
        if not getattr(self, "_mqtt_empty_state_label", None):
            return
        self._mqtt_empty_state_label.setGeometry(self.scroll_area.geometry())

    def _refresh_empty_state_overlay(self):
        label = getattr(self, "_mqtt_empty_state_label", None)
        if not label:
            return
        if getattr(self, "_mqtt_empty_overlay_suspended", False):
            label.hide()
            return
        if not self._should_show_mqtt_empty_hint():
            label.hide()
            return
        self._sync_mqtt_empty_state_geometry()
        label.show()
        label.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._sync_mqtt_empty_state_geometry()

    def showEvent(self, event):
        super().showEvent(event)
        self._refresh_empty_state_overlay()

    def _connect_signals(self):
        """连接所有子模块信号（事件总线模式）"""
        self.data_manager.data_changed.connect(self._on_data_changed)
        self.data_manager.items_appended.connect(self._on_items_appended)
        self.data_manager.files_updated.connect(self._on_files_updated)
        self.data_manager.recalibrate_requested.connect(self._on_recalibrate_requested)

        self.lazy_load_manager.ui_update_requested.connect(self._on_lazy_update_ui)
        self.lazy_load_manager.load_completed.connect(self._on_lazy_load_complete)

        self.drag_handler.order_changed.connect(self._on_order_changed)

        self.menu_handler.action_completed.connect(self._on_action_completed)

        self.card_label_sync_manager.set_update_callback(self._on_label_update_requested)

        global_data_change_notifier.file_stats_changed.connect(
            self.card_label_sync_manager.on_stats_changed,
            Qt.ConnectionType.QueuedConnection
        )
        global_data_change_notifier.file_stats_absolute.connect(
            self._on_file_stats_absolute,
            Qt.ConnectionType.QueuedConnection,
        )

        self._sig_rebuild_widget.connect(self._on_rebuild_widget)
        self._sig_remove_widget.connect(self._on_remove_widget)

        self._copy_operation_completed = False  # 复制操作状态跟踪
        self._action_sequence = 0  # 操作序列号（防并发）
        self._copy_pending_info = None  # 待处理的复制操作信息

        self._copy_timeout_timer = QTimer(self)
        self._copy_timeout_timer.setSingleShot(True)
        self._copy_timeout_timer.timeout.connect(self._on_copy_scroll_timeout)

        self._file_to_index_map = {}

    @staticmethod
    def _can_pool_file_card(widget):
        if getattr(widget, "is_dragging", False):
            return False
        if getattr(widget, "_opt3_blink_active", False):
            return False
        return True

    def rebind_item_widget(self, widget, index, item):
        focused = False
        if self.current_focused_card:
            display = os.path.splitext(item[0])[0]
            focused = display == self.current_focused_card
        widget.bind_item_data(
            tab_title=self.data_manager.tab_title,
            item=item,
            focused=focused,
        )
        widget._item_index = index
        self.online_publish_sync.apply_to_card(widget, item[0] if item else None)
        return True

    def _connect_card_signals(self, file_card):
        signal_connections = [
            (
                file_card.clicked,
                lambda _fn, fc=file_card: self.on_file_card_clicked(fc.file_name, fc.full_file_name),
            ),
            (
                file_card.menu_clicked,
                lambda fn, opt, fc=file_card: self.on_menu_clicked(fn, opt, fc.full_file_name),
            ),
            (
                file_card.avatar_clicked,
                lambda _fn, fc=file_card: self.on_avatar_clicked(fc.full_file_name),
            ),
            (file_card.drag_started, lambda pos: self.on_drag_started(file_card, pos)),
            (file_card.drag_moved, lambda pos: self.on_drag_moved(file_card, pos)),
            (file_card.drag_ended, lambda: self.on_drag_ended(file_card)),
        ]
        for signal, slot in signal_connections:
            signal.connect(slot)
        file_card._signal_connections = signal_connections
        return file_card

    def _dispose_item_widget(self, widget):
        """断开信号、cleanup 并销毁单个卡片 widget。"""
        connections = getattr(widget, "_signal_connections", None)
        if connections:
            for signal, slot in connections:
                try:
                    signal.disconnect(slot)
                except Exception:
                    pass
        try:
            widget.cleanup()
        except Exception:
            pass
        widget.hide()
        widget.deleteLater()

    def create_item_widget(self, index, item):
        """创建或复用文件卡片 widget。"""
        file_name, points_count, events_count, services_count, dev_key, dev_sn, is_disabled, opt = item[:8]

        file_name_without_ext = os.path.splitext(file_name)[0]

        gateway_prefix_tag = None
        if self.data_manager.tab_title:
            from utils.gateway_edgesync_format import (
                gateway_prefix_tag_for_tab,
                is_gateway_device_file,
            )

            if is_gateway_device_file(self.data_manager.tab_title, file_name):
                gateway_prefix_tag = gateway_prefix_tag_for_tab(self.data_manager.tab_title)

        file_card = FileCard(
            self.scroll_content,
            file_name_without_ext,
            points_count,
            events_count,
            services_count,
            dev_key,
            dev_sn,
            is_disabled,
            opt,
            tooltip=self.tooltip,
            full_file_name=file_name,
            gateway_prefix_tag=gateway_prefix_tag,
            tab_title=self.data_manager.tab_title,
        )
        file_card._item_index = index

        if self.current_focused_card == file_name_without_ext:
            file_card.set_focused(True)

        self.online_publish_sync.apply_to_card(file_card, file_name)
        return self._connect_card_signals(file_card)

    def set_collapsed_online_publish(self, enabled: bool = True) -> None:
        """兼容旧调用：发布时间同步常开，False 不再关闭。"""
        if enabled:
            self.online_publish_sync.set_enabled(True)

    def on_file_card_clicked(self, filename, full_file_name):
        """文件卡片点击事件处理"""
        self.file_clicked.emit(full_file_name)

    def set_focused_card(self, file_name):
        """设置焦点卡片（V2优化版：扁平化逻辑 + 消除冗余hasattr）"""

        if file_name is None:
            self.clear_focused_card()
            return

        if not file_name:
            safe_debug("set_focused_card 收到空值，跳过")
            return

        self.current_focused_card = file_name

        with QMutexLocker(self.data_manager.data_mutex):
            for index in self.visible_items:
                if index not in self.item_widgets:
                    continue
                    
                file_card = self.item_widgets[index]
                
                if index < len(self.items):
                    file_item = self.items[index]
                    file_name_without_ext = os.path.splitext(file_item[0])[0]
                    file_card.set_focused(file_name_without_ext == file_name)
                else:
                    file_card.set_focused(False)

    def clear_focused_card(self):
        """清除所有卡片的焦点状态"""
        if self.current_focused_card is None:
            return
        
        self.current_focused_card = None
        
        with QMutexLocker(self.data_manager.data_mutex):
            for index in self.visible_items:
                if index not in self.item_widgets:
                    continue
                file_card = self.item_widgets[index]
                file_card.set_focused(False)

    def highlight_card_by_dev_key(self, dev_key, blink_total_ms=10000, blink_phase_ms=500):
        """按 devKey 定位设备卡片：opt=3 为 500ms 亮/500ms 灭闪烁，总时长 blink_total_ms。"""
        if not dev_key or not self.items:
            return
        dev_key = str(dev_key).strip()
        if not dev_key:
            return

        index = -1
        for i, item in enumerate(self.items):
            if len(item) > 4 and item[4] == dev_key:
                index = i
                break

        if index < 0:
            in_all = False
            try:
                with QMutexLocker(self.data_manager.data_mutex):
                    for item in self.data_manager.all_items:
                        if len(item) > 4 and item[4] == dev_key:
                            in_all = True
                            break
            except Exception:
                pass
            if in_all:
                safe_debug(f"opt3 设备高亮: devKey 在列表中但当前被搜索过滤或未显示 {dev_key}")
            else:
                safe_debug(f"opt3 设备高亮: 未找到 devKey 对应设备 {dev_key}")
            return

        self.scroll_to_index(index)

        def _apply_highlight():
            widget = self.item_widgets.get(index)
            if widget is None:
                safe_warning(
                    f"opt3 设备高亮: 卡片未就绪 index={index}, devKey={dev_key}"
                )
                return
            widget.highlight_opt3_blink(
                total_ms=blink_total_ms,
                phase_ms=blink_phase_ms,
                restart_if_active=True,
            )

        widget = self.item_widgets.get(index)
        if widget is not None:
            _apply_highlight()
        else:
            QTimer.singleShot(0, _apply_highlight)

    def get_file_count(self):
        """获取当前文件数量"""
        return len(self.items)

    def _update_visible_items(self):
        """更新可见项目（单 DB 列表已含统计，不再触发懒加载）。"""
        super()._update_visible_items()
        self.card_label_sync_manager.set_context(
            self.data_manager.tab_title,
            self.items,
            self.item_widgets,
            self.data_manager.build_path,
        )

    # === 信号槽处理方法 ===

    def _on_data_changed(self, items):
        """数据变化信号处理（优化版：智能判断全量/增量更新 + 防御性边界检查）"""
        old_len = len(self.items)
        new_len = len(items)
        # 纯尾部追加：走与 opt=8 相同的轻量路径
        if (
            new_len > old_len
            and old_len > 0
            and all(
                i < len(self.items) and items[i][0] == self.items[i][0]
                for i in range(old_len)
            )
        ):
            with QMutexLocker(self.data_manager.data_mutex):
                self.items = list(items)
            self._build_file_index_map()
            self._update_scroll_content_height()
            self._update_visible_items()
            self._refresh_empty_state_overlay()
            return

        if new_len != old_len:
            self.set_items(items)
            self._build_file_index_map()
        else:
            with QMutexLocker(self.data_manager.data_mutex):
                old_items = self.items
                self.items = items
            self._build_file_index_map()

            content_changed_count = sum(
                1 for i in range(len(items)) if i < len(old_items) and items[i][0] != old_items[i][0]
            )
            if len(items) > 0 and content_changed_count > len(items) * 0.5:
                safe_debug("检测到大量内容变化，执行全量重建")
                self.set_items(items)
                self._build_file_index_map()
            else:
                self._update_scroll_content_height()
                self._refresh_visible_widgets_data()

        self._refresh_empty_state_overlay()

    def _refresh_visible_widgets_data(self):
        """刷新可见 widget 的数据（不销毁重建）。"""
        tab_title = self.data_manager.tab_title
        for index in list(self.visible_items):
            if index in self.item_widgets and index < len(self.items):
                widget = self.item_widgets[index]
                item = self.items[index]
                if getattr(widget, "full_file_name", None) != item[0]:
                    self._sig_rebuild_widget.emit(index, item)
                    continue
                focused = False
                if self.current_focused_card:
                    display = os.path.splitext(item[0])[0]
                    focused = display == self.current_focused_card
                widget.bind_item_data(tab_title=tab_title, item=item, focused=focused)

    def _on_items_appended(self, new_items):
        """opt=8 增量同步：仅追加尾部新卡片，避免全量 set_items。"""
        if not new_items:
            return
        with QMutexLocker(self.data_manager.data_mutex):
            self.items = list(self.data_manager.items)
        self._build_file_index_map()
        self._update_scroll_content_height()
        self._update_visible_items()
        self._refresh_empty_state_overlay()

    def _on_files_updated(self):
        """文件更新信号处理"""
        self.files_updated.emit()

    @pyqtSlot(str, int, int, int, str, str)
    def _on_lazy_update_ui(self, file_name, points_count, events_count, services_count, dev_key, dev_sn):
        """懒加载UI更新信号处理（优化版：O(1)哈希查找）"""
        try:
            idx = self._find_item_index(file_name)
            if idx >= 0:
                self.items[idx] = (file_name, points_count, events_count, services_count,
                    dev_key, dev_sn, self.items[idx][6], self.items[idx][7], *self.items[idx][8:])
                if idx in self.item_widgets:
                    file_card = self.item_widgets[idx]
                    file_card.set_tag(points_count, events_count, services_count)
                    file_card.set_dev_key(dev_key)
                    file_card.set_dev_sn(dev_sn)
        except Exception as e:
            safe_error(f"更新卡片UI失败: {file_name}, 错误: {e}")

    @pyqtSlot(str, int, int, int)
    def _on_file_stats_absolute(self, file_path, points_count, events_count, services_count):
        """opt=8 A2 绝对计数回填：仅更新内存元组与可见标签，不读库。"""
        try:
            file_name = os.path.basename(file_path or "")
            if not file_name:
                return
            points_count = max(0, int(points_count or 0))
            events_count = max(0, int(events_count or 0))
            services_count = max(0, int(services_count or 0))

            with QMutexLocker(self.data_manager.data_mutex):
                idx = self._find_item_index(file_name)
                if idx < 0:
                    return
                item = self.items[idx]
                self.items[idx] = (
                    file_name,
                    points_count,
                    events_count,
                    services_count,
                    item[4],
                    item[5],
                    item[6],
                    item[7],
                    *item[8:],
                )
                # 同步 all_items，避免过滤/全量视图仍为 0
                all_items = self.data_manager.all_items
                for i, all_item in enumerate(all_items):
                    if all_item[0] == file_name:
                        all_items[i] = (
                            file_name,
                            points_count,
                            events_count,
                            services_count,
                            all_item[4],
                            all_item[5],
                            all_item[6],
                            all_item[7],
                            *all_item[8:],
                        )
                        break
                if self.items is not self.data_manager.items:
                    dm_items = self.data_manager.items
                    for i, dm_item in enumerate(dm_items):
                        if dm_item[0] == file_name:
                            dm_items[i] = self.items[idx]
                            break
                else:
                    self.data_manager.items = self.items

            if idx in self.item_widgets:
                self.item_widgets[idx].set_tag(
                    points_count, events_count, services_count
                )
            self.card_label_sync_manager.sync_cache(
                file_path, points_count, events_count, services_count
            )
        except Exception as e:
            safe_error(f"绝对统计回填卡片标签失败: {e}")

    @pyqtSlot(str, bool)
    def _on_lazy_load_complete(self, file_name, success):
        """懒加载完成信号处理（优化版：O(1)哈希查找）"""
        try:
            idx = self._find_item_index(file_name)
            if idx >= 0:
                self.lazy_load_manager.mark_loading_complete(idx)

                if success and self.lazy_load_manager.loading_count < self.lazy_load_manager.max_concurrent_loads:
                    self.lazy_load_manager.schedule_next(self.visible_items, self.items)
        except Exception as e:
            safe_error(f"处理懒加载完成失败: {file_name}, 错误: {e}")

    def _on_order_changed(self, items):
        """排序变化信号处理"""
        pass  # 排序已在拖拽处理器中完成

    def _refresh_card_avatar(self, full_file_name: str) -> None:
        """刷新指定设备卡片头像（更换图标后）。"""
        if not full_file_name:
            return
        try:
            for widget in getattr(self, "item_widgets", {}).values():
                if getattr(widget, "full_file_name", None) == full_file_name:
                    if hasattr(widget, "refresh_avatar"):
                        widget.refresh_avatar()
                    return
        except Exception:
            pass

    @pyqtSlot(str, str, str)
    def _on_action_completed(self, action_type, file_name, new_file_name=""):
        """菜单操作完成信号处理 - 实现完整逻辑闭环（增强版：防并发）"""
        self._action_sequence += 1
        current_sequence = self._action_sequence

        if action_type == "delete":
            self._handle_delete_completed(file_name, current_sequence)
        elif action_type == "copy":
            self._handle_copy_completed(file_name, current_sequence, new_file_name)
        elif action_type == "edit":
            self._handle_edit_completed(current_sequence, file_name, new_file_name)
        elif action_type == "toggle_disable":
            self._handle_toggle_disable_completed(file_name, new_file_name, current_sequence)
        elif action_type == "avatar":
            self._refresh_card_avatar(file_name)

    def _handle_delete_completed(self, file_name, sequence_id):
        """删除操作完成后的联动处理 - 确保逻辑闭环（增强版：清理焦点+防并发+搜索框同步）"""
        try:
            if sequence_id != self._action_sequence:
                safe_debug(f"[逻辑闭环] 跳过过期的删除操作: 序列号={sequence_id}, 当前={self._action_sequence}")
                return

            file_name_without_ext = os.path.splitext(file_name)[0]

            if self.current_focused_card == file_name_without_ext:
                self.current_focused_card = None
                safe_debug(f"[逻辑闭环] 已清理被删除文件的焦点状态: {file_name}")

            self.remove_single_file(file_name)
            self._sync_file_count()

            lcm = self._left_container_manager()
            if lcm is not None:
                lcm.update_file_count_indicator()

            safe_info(f"[逻辑闭环] 删除操作完成: {file_name}, UI已同步更新 (序列号={sequence_id})")
        except Exception as e:
            safe_error(f"[逻辑闭环] 删除后联动处理失败: {e}")

    @staticmethod
    def _candidate_copy_names(original_file_name, new_file_name=""):
        """复制后的候选文件名：优先真实新名，再回退常见命名猜测。"""
        names = []
        if new_file_name:
            names.append(new_file_name)
        base_name = os.path.splitext(original_file_name or "")[0]
        if base_name:
            for suffix in ("-副本", "-副本(1)", "-副本(2)", "-副本(3)", "-副本(4)"):
                candidate = f"{base_name}{suffix}.db"
                if candidate not in names:
                    names.append(candidate)
        return names

    def _handle_copy_completed(self, original_file_name, sequence_id, new_file_name=""):
        """复制操作完成后的联动处理 - 基于事件的智能定位（解决竞态条件）"""
        try:
            if sequence_id != self._action_sequence:
                safe_debug(f"[逻辑闭环] 跳过过期的复制操作: 序列号={sequence_id}, 当前={self._action_sequence}")
                return

            if not self.data_manager or not self.data_manager.tab_title:
                safe_warning("[逻辑闭环] 复制操作失败: data_manager或tab_title为空")
                return

            self._copy_operation_completed = False

            self._copy_pending_info = {
                'original_file_name': original_file_name,
                'new_file_name': new_file_name or "",
                'sequence_id': sequence_id,
                'attempts': 0,
                'max_attempts': 5
            }

            self.data_manager.data_changed.connect(
                self._on_data_ready_for_copy_scroll,
                Qt.ConnectionType.SingleShotConnection
            )

            self._copy_timeout_timer.start(3000)

            self.update_files(self.data_manager.tab_title)

            safe_info(
                f"[逻辑闭环] 复制操作完成: {original_file_name} -> {new_file_name or '?'}, "
                f"已注册智能滚动监听 (序列号={sequence_id})"
            )
        except Exception as e:
            safe_error(f"[逻辑闭环] 复制后联动处理失败: {e}")

    def _on_data_ready_for_copy_scroll(self, items):
        """数据就绪回调 - 在widget创建完成后执行滚动"""
        try:
            pending = getattr(self, '_copy_pending_info', None)
            if not pending:
                return

            if pending['sequence_id'] != self._action_sequence:
                self._copy_pending_info = None
                return

            QTimer.singleShot(50, lambda: self._execute_copy_scroll(pending))
        except Exception as e:
            safe_error(f"[逻辑闭环] 数据就绪回调失败: {e}")

    def _execute_copy_scroll(self, pending):
        """执行实际的滚动和高亮操作（带指数退避重试）"""
        try:
            if self._copy_operation_completed:
                return

            original_file_name = pending['original_file_name']
            new_file_name = pending.get('new_file_name') or ""
            sequence_id = pending['sequence_id']

            if sequence_id != self._action_sequence:
                self._copy_operation_completed = True
                self._copy_pending_info = None
                return

            possible_names = self._candidate_copy_names(original_file_name, new_file_name)

            found_index = -1
            for name in possible_names:
                found_index = self._find_item_index(name)
                if found_index >= 0:
                    break

            if found_index >= 0:
                # 虚拟列表：先滚动创建 widget，再高亮（勿要求 widget 已存在）
                self.scroll_to_index(found_index)
                widget = self.item_widgets.get(found_index)
                if widget is not None:
                    self._copy_operation_completed = True
                    self._copy_pending_info = None
                    self._copy_timeout_timer.stop()
                    widget.highlight_temporarily()
                    safe_info(f"[逻辑闭环] 已滚动到复制的文件: 索引={found_index} (智能定位) ✅")
                    return
                # 已找到索引但 widget 尚未就绪，继续短重试
                if pending['attempts'] < pending['max_attempts']:
                    pending['attempts'] += 1
                    delay = min(50 * (2 ** (pending['attempts'] - 1)), 400)
                    QTimer.singleShot(delay, lambda: self._execute_copy_scroll(pending))
                    safe_debug(
                        f"[逻辑闭环] 已定位索引={found_index}，等待卡片创建后高亮 "
                        f"(第{pending['attempts']}次, {delay}ms)"
                    )
                    return
                self._copy_operation_completed = True
                self._copy_pending_info = None
                self._copy_timeout_timer.stop()
                safe_info(f"[逻辑闭环] 已定位复制文件索引={found_index}（未能高亮）")
            elif pending['attempts'] < pending['max_attempts']:
                pending['attempts'] += 1
                delay = min(100 * (2 ** (pending['attempts'] - 1)), 800)
                QTimer.singleShot(delay, lambda: self._execute_copy_scroll(pending))
                safe_debug(f"[逻辑闭环] 第{pending['attempts']}次未找到，{delay}ms后重试...")
            else:
                self._copy_operation_completed = True
                self._copy_pending_info = None
                self._copy_timeout_timer.stop()
                safe_warning(
                    f"[逻辑闭环] 多次尝试后仍未找到复制的文件，原始文件: {original_file_name}, "
                    f"期望: {new_file_name or possible_names}"
                )
        except Exception as e:
            safe_error(f"[逻辑闭环] 执行复制滚动失败: {e}")

    def _on_copy_scroll_timeout(self):
        """复制滚动超时保护（2秒后强制执行最后一次尝试）"""
        try:
            pending = getattr(self, '_copy_pending_info', None)
            if pending and not self._copy_operation_completed:
                safe_warning(f"[逻辑闭环] 复制文件定位超时，执行强制查找")
                self._execute_copy_scroll({**pending, 'attempts': pending['max_attempts']})
        except Exception as e:
            safe_error(f"[逻辑闭环] 复制滚动超时处理失败: {e}")

    def _handle_edit_completed(self, sequence_id, old_full_name, new_full_name):
        """编辑操作完成后的联动处理 - 全量刷新（增强版：边界检查+防并发）"""
        try:
            if sequence_id != self._action_sequence:
                safe_debug(f"[逻辑闭环] 跳过过期的编辑操作: 序列号={sequence_id}, 当前={self._action_sequence}")
                return

            if not self.data_manager or not self.data_manager.tab_title:
                safe_warning("[逻辑闭环] 编辑操作失败: data_manager或tab_title为空")
                return

            if new_full_name and new_full_name != old_full_name:
                old_base = os.path.splitext(old_full_name)[0]
                new_base = os.path.splitext(new_full_name)[0]
                if self.current_focused_card == old_base:
                    self.current_focused_card = new_base

            self.update_files(self.data_manager.tab_title)
            safe_info(f"[逻辑闭环] 编辑操作完成, 已全量刷新文件列表 (序列号={sequence_id})")
        except Exception as e:
            safe_error(f"[逻辑闭环] 编辑后联动处理失败: {e}")

    def _handle_toggle_disable_completed(self, file_name, disabled_flag, sequence_id):
        """禁用/启用操作完成后的联动处理 - 同步 DataManager 与卡片 UI。"""
        try:
            if sequence_id != self._action_sequence:
                safe_debug(f"[逻辑闭环] 跳过过期的禁用操作: 序列号={sequence_id}, 当前={self._action_sequence}")
                return

            if not self.data_manager or not self.data_manager.tab_title:
                safe_warning("[逻辑闭环] 禁用状态切换失败: data_manager或tab_title为空")
                return

            if disabled_flag in ("0", "1"):
                is_disabled = disabled_flag == "1"
            else:
                from utils.disabled_files_store import is_file_disabled

                is_disabled = is_file_disabled(self.data_manager.tab_title, file_name)

            if not self.data_manager.apply_file_disabled_state(file_name, is_disabled):
                safe_warning(f"[逻辑闭环] 未找到文件: {file_name}, 可能需要刷新列表")
                return

            with QMutexLocker(self.data_manager.data_mutex):
                self.items = list(self.data_manager.items)

            self._build_file_index_map()
            index = self._find_item_index(file_name)

            if index >= 0 and index in self.item_widgets:
                self.item_widgets[index].set_disabled(is_disabled)

            safe_info(f"[逻辑闭环] 禁用状态切换完成: {file_name}, 状态={is_disabled} (序列号={sequence_id})")
        except Exception as e:
            safe_error(f"[逻辑闭环] 禁用状态切换后联动处理失败: {e}")

    def _left_container_manager(self):
        mw = self.main_window
        if mw is None:
            return None
        return getattr(mw, "left_container_manager", None)

    def _sync_file_count(self):
        """同步文件数量到 FileListContainer"""
        try:
            lcm = self._left_container_manager()
            container = getattr(lcm, "file_list_container", None) if lcm else None
            if container is not None:
                container.update_file_count(self.get_file_count())
        except Exception as e:
            safe_error(f"同步文件数量失败: {e}")

    def _on_recalibrate_requested(self):
        """校准请求信号处理"""
        self.card_label_sync_manager.recalibrate(data_mutex=self.data_manager.data_mutex)

    def _on_label_update_requested(self, file_path, delta_points, delta_events, delta_services):
        """标签更新回调（由CardLabelSyncManager调用）（优化版：O(1)哈希查找）"""
        try:
            file_name = os.path.basename(file_path)

            with QMutexLocker(self.data_manager.data_mutex):
                index = self._find_item_index(file_name)
                if index >= 0:
                    item = self.items[index]
                    current_points, current_events, current_services = item[1], item[2], item[3]
                    new_points = max(0, current_points + delta_points)
                    new_events = max(0, current_events + delta_events)
                    new_services = max(0, current_services + delta_services)

                    self.items[index] = (
                        file_name,
                        new_points,
                        new_events,
                        new_services,
                        item[4],
                        item[5],
                        item[6],
                        item[7],
                        *item[8:],
                    )

                    if index in self.item_widgets:
                        self.item_widgets[index].set_tag(
                            new_points, new_events, new_services
                        )

                    self.card_label_sync_manager.sync_cache(
                        file_path, new_points, new_events, new_services
                    )

                    safe_debug(
                        f"[卡片标签同步] 已更新: {file_name}, "
                        f"测点{current_points}→{new_points}, "
                        f"事件{current_events}→{new_events}, "
                        f"服务{current_services}→{new_services}"
                    )

        except Exception as e:
            safe_error(f"更新卡片标签UI失败: {e}")

    @pyqtSlot(int, object)
    def _on_rebuild_widget(self, index, new_item):
        """重建单个widget信号处理 - 增强版：断开旧widget信号"""
        try:
            if 0 <= index < len(self.items) and index in self.item_widgets:
                old_widget = self.item_widgets[index]
                self._dispose_item_widget(old_widget)
                del self.item_widgets[index]

                new_widget = self.create_item_widget(index, new_item)
                if new_widget:
                    item_start = index * (self.item_height + self.item_spacing)
                    new_widget.setGeometry(0, item_start, self.scroll_content.width(), self.item_height)
                    new_widget.setFixedWidth(self.scroll_content.width())
                    new_widget.setParent(self.scroll_content)
                    new_widget.show()
                    self.item_widgets[index] = new_widget
        except Exception as e:
            safe_error(f"重建单个widget失败: index={index}, 错误: {e}")

    @pyqtSlot(int)
    def _on_remove_widget(self, index):
        """移除单个widget信号处理 - 增强版：完整清理（与_rebuild一致）"""
        try:
            if index in self.item_widgets:
                widget = self.item_widgets[index]
                self._dispose_item_widget(widget)
                del self.item_widgets[index]
        except Exception as e:
            safe_error(f"移除widget失败: index={index}, 错误: {e}")

    # === 公共API代理层（保持向后兼容）===

    def set_tab_title(self, tab_title):
        """
        统一设置页签标题并同步到所有子组件

        Args:
            tab_title: 页签标题（如 "冰箱"、"空调" 等）
        """
        if not tab_title:
            safe_warning("[VirtualFileCardList] 尝试设置空的tab_title")
            return

        safe_debug(f"[VirtualFileCardList] 同步tab_title到所有子组件: {tab_title}")

        self.data_manager.tab_title = tab_title
        if not self.data_manager.file_handling:
            self.data_manager.file_handling = FileHandlingAbstract(tab_title)
        else:
            self.data_manager.file_handling.tab_title = tab_title

        self.drag_handler.set_file_handling(self.data_manager.file_handling)
        self.menu_handler.set_tab_title(tab_title)
        self.lazy_load_manager.tab_title = tab_title

        safe_debug(f"[VirtualFileCardList] tab_title已同步完成: {tab_title}")

    def update_files(self, tab_title):
        """更新文件列表（代理到DataManager + 同步tab_title）"""
        # 先同步 tab_title 到所有子组件（包括 MenuActionHandler）- 核心修复！
        self.set_tab_title(tab_title)

        # 再加载数据
        self.data_manager.load_files(tab_title)

        safe_debug(f"[VirtualFileCardList] 文件列表已更新，tab_title={tab_title}")

    def reset_for_tab_switch(self, tab_title=None):
        """Clear visible cards immediately while a new tab's device list is loading."""
        try:
            self.lazy_load_manager.cancel_all()
        except Exception:
            pass
        try:
            self.data_manager.cancel_pending_tasks()
        except Exception:
            pass
        self.data_manager._current_request_id = None

        if tab_title:
            self.set_tab_title(tab_title)

        with QMutexLocker(self.data_manager.data_mutex):
            self.data_manager.items = []
            self.data_manager.all_items = []
            self.data_manager._build_file_index_map()
            self.items = []

        self.current_focused_card = None
        self._file_to_index_map = {}
        self.online_publish_sync.clear_cache()
        self._clear_visible_items()
        self.clear_widget_pool()
        self._update_scroll_content_height()
        self.scroll_area.verticalScrollBar().setValue(0)
        self._refresh_empty_state_overlay()
        if self.online_publish_sync.enabled:
            self.online_publish_sync.hydrate_all_items()
            self.online_publish_sync.refresh_visible_cards()

    def remove_single_file(self, full_file_name):
        """移除单个文件（代理到DataManager）"""
        success = self.data_manager.remove_single(full_file_name)
        if success:
            self._sig_remove_widget.emit(self._find_item_index(full_file_name))
        return success

    def filter_files(self, search_text):
        """过滤文件（代理到DataManager）"""
        self.data_manager.filter_items(search_text)

    def clear_items(self):
        """清空文件列表（代理到DataManager）"""
        self.data_manager.clear()

    def on_data_imported(self, file_path=None):
        """数据导入后刷新（代理到CardLabelSyncManager）"""
        self.card_label_sync_manager.on_data_imported(file_path)

    def save_card_order(self):
        """保存卡片排序（始终按全量 all_items 写入配置）。"""
        with QMutexLocker(self.data_manager.data_mutex):
            src = list(self.data_manager.all_items)
        self.drag_handler.save_order(src, self.data_manager.tab_title)

    def on_avatar_clicked(self, full_file_name):
        """点击卡片头像 → 更换图标。"""
        if not full_file_name:
            return
        self.menu_handler.handle_action("", "更换图标", full_file_name)

    def on_menu_clicked(self, display_name, option, full_file_name):
        """菜单点击事件（代理到MenuActionHandler）"""
        if option in ("禁用", "启用"):
            index = self._find_item_index(full_file_name)
            if index >= 0 and index in self.item_widgets:
                self.item_widgets[index].set_disabled(option == "禁用")
        self.menu_handler.handle_action(display_name, option, full_file_name)

    def on_drag_started(self, card, pos):
        """拖拽开始事件（代理到DragDropHandler）"""
        self.drag_handler.on_drag_start(card, pos, self.items)

    def on_drag_moved(self, card, pos):
        """拖拽移动事件（代理到DragDropHandler）"""
        self.drag_handler.on_drag_move(card, pos, self.items)

    @staticmethod
    def _merge_visible_reorder(all_items, new_visible_order):
        """搜索过滤下：在全量列表中仅重排当前可见子序列，保持非可见项相对位置。"""
        visible_set = {t[0] for t in new_visible_order}
        dq = deque(new_visible_order)
        out = []
        for x in all_items:
            if x[0] in visible_set:
                if dq:
                    out.append(dq.popleft())
            else:
                out.append(x)
        while dq:
            out.append(dq.popleft())
        return out

    def on_drag_ended(self, card):
        """拖拽结束：合并全量顺序、重新应用过滤、持久化 card_order。"""
        result_items = self.drag_handler.on_drag_end(
            card, list(self.items), self.data_manager.tab_title, self.tooltip
        )
        if result_items is None:
            return

        with QMutexLocker(self.data_manager.data_mutex):
            full_all = self.data_manager.all_items
            if len(result_items) == len(full_all):
                merged = list(result_items)
            else:
                merged = self._merge_visible_reorder(list(full_all), result_items)
            self.data_manager.all_items = merged

        self.data_manager.filter_items(self.data_manager.get_last_filter_text())

        self._build_file_index_map()

        with QMutexLocker(self.data_manager.data_mutex):
            order_src = list(self.data_manager.all_items)
        self.drag_handler.save_order(order_src, self.data_manager.tab_title)

        self._clear_visible_items()
        self._update_visible_items()

    # === 辅助方法 ===

    def _build_file_index_map(self):
        """O(n) 构建文件名→索引的哈希映射（仅在数据变更时调用一次）"""
        self._file_to_index_map = {item[0]: idx for idx, item in enumerate(self.items)}

    def _find_item_index(self, file_name):
        """O(1) 哈希查找项目索引（优化版）"""
        return self._file_to_index_map.get(file_name, -1)

    def add_item(self, item):
        super().add_item(item)
        self._build_file_index_map()

    def remove_item(self, index):
        super().remove_item(index)
        self._build_file_index_map()

    def cleanup(self):
        """清理所有资源"""
        try:
            if getattr(self, "_mqtt_empty_state_stacked_connected", False) and self.main_window:
                stacked = getattr(self.main_window, "right_stacked_widget", None)
                if stacked is not None:
                    try:
                        stacked.currentChanged.disconnect(self._refresh_empty_state_overlay)
                    except TypeError:
                        pass
                self._mqtt_empty_state_stacked_connected = False

            if getattr(self, "_mqtt_empty_state_label", None):
                self._mqtt_empty_state_label.hide()

            self._mqtt_empty_overlay_suspended = True
            self.data_manager.cleanup()
            self.lazy_load_manager.cancel_all()
            self.drag_handler.cleanup()
            self.menu_handler.cleanup()
            self.card_label_sync_manager.cleanup()
            self.online_publish_sync.disconnect_notifier()
            self.online_publish_sync.clear_cache()
            safe_debug("VirtualFileCardList资源清理完成")
        except Exception as e:
            safe_error(f"VirtualFileCardList资源清理失败: {e}")
