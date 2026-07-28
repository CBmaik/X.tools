import os

from utils.file_operation_manager import FileOperationManager
from utils.file_card_manager import FileCardManager
from utils.logger import global_logger
from utils.main_thread_guard import next_request_id, is_request_stale


class FileListManager:
    """
    文件列表管理器，负责文件列表和文件卡片管理
    - 管理文件卡片的创建和更新
    - 处理文件操作相关的事件
    - 协调文件操作管理器和文件卡片管理器
    """
    
    def __init__(self, container_manager, main_window, tooltip, tab_manager):
        self.container_manager = container_manager
        self.main_window = main_window
        self.tooltip = tooltip
        self.tab_manager = tab_manager
        
        # 初始化文件操作管理器
        self.file_operation_manager = FileOperationManager(main_window, tooltip, tab_manager)
        
        # 初始化文件卡片管理器
        self.file_card_manager = FileCardManager(container_manager.left_container, container_manager, main_window, tooltip=tooltip)
        self._file_load_request_id = 0
        self._file_load_signal = None
        self._pending_file_path = None
        # 非 .db / 视图统一异步加载（FileViewLoadTask）
        self._file_view_load_signal = None
        self._file_view_load_request_id = 0
        self._pending_view_file_path = None
    
    def _ensure_file_load_signal(self):
        if self._file_load_signal is None:
            from utils.stability_tasks import FileCardLoadSignal
            from PyQt6.QtCore import Qt

            self._file_load_signal = FileCardLoadSignal()
            self._file_load_signal.loaded.connect(
                self._on_file_card_loaded, Qt.ConnectionType.QueuedConnection
            )

    def _ensure_file_view_load_signal(self):
        if self._file_view_load_signal is None:
            from utils.stability_tasks import FileViewLoadSignal
            from PyQt6.QtCore import Qt

            self._file_view_load_signal = FileViewLoadSignal()
            self._file_view_load_signal.loaded.connect(
                self._on_file_view_loaded, Qt.ConnectionType.QueuedConnection
            )
    
    def _on_file_card_loaded(self, wrapped_data):
        from utils.async_task import DictWrapper

        data = wrapped_data.data if isinstance(wrapped_data, DictWrapper) else wrapped_data
        if not isinstance(data, dict):
            return
        if is_request_stale(data.get("request_id", -1), self._file_load_request_id):
            return

        file_name = data.get("file_name", "")
        file_path = data.get("file_path", "")
        if self._pending_file_path and file_path != self._pending_file_path:
            return

        current_tab_index = self.tab_manager.active_tab_index
        if not (0 <= current_tab_index < len(self.tab_manager.tab_pages)):
            return
        current_tab_data = self.tab_manager.tab_pages[current_tab_index]
        if "other_page" not in current_tab_data:
            return
        other_page = current_tab_data["other_page"]

        if data.get("error"):
            other_page.clear_content()
            if self.tooltip:
                self.tooltip.show_tooltip(
                    f"读取文件失败: {data['error']}", status="error", duration=3000
                )
            current_tab_data["current_file"] = None
            current_tab_data["focused_card"] = None
            return

        points_data = data.get("points_data") or []
        changed_count = data.get("changed_count") or 0
        if changed_count and self.tooltip:
            self.tooltip.show_tooltip(
                f"已为 {changed_count} 个测点添加默认上报策略",
                status="success",
                duration=3000,
            )
        other_page.show_points_list(file_name, points_data)

        import os
        file_name_without_ext = os.path.splitext(file_name)[0]
        self.file_card_manager.set_focused_card(file_name_without_ext)
        current_tab_data["current_file"] = file_name
        current_tab_data["focused_card"] = file_name_without_ext
        self._pending_file_path = None

    def _on_file_view_loaded(self, wrapped_data):
        """FileViewLoadTask 完成回调：按 view_kind 分发测点/事件列表（.db 与非 .db 统一）。"""
        from utils.async_task import DictWrapper

        data = wrapped_data.data if isinstance(wrapped_data, DictWrapper) else wrapped_data
        if not isinstance(data, dict):
            return
        if is_request_stale(data.get("request_id", -1), self._file_view_load_request_id):
            return

        file_name = data.get("file_name", "")
        file_path = data.get("file_path", "")
        if self._pending_view_file_path and file_path != self._pending_view_file_path:
            return

        current_tab_index = self.tab_manager.active_tab_index
        if not (0 <= current_tab_index < len(self.tab_manager.tab_pages)):
            return
        current_tab_data = self.tab_manager.tab_pages[current_tab_index]
        if "other_page" not in current_tab_data:
            return
        other_page = current_tab_data["other_page"]

        if data.get("error"):
            other_page.clear_content()
            if self.tooltip:
                self.tooltip.show_tooltip(
                    f"读取文件失败: {data['error']}", status="error", duration=3000
                )
            current_tab_data["current_file"] = None
            current_tab_data["focused_card"] = None
            self._pending_view_file_path = None
            return

        view_kind = data.get("view_kind", "points")
        payload = data.get("data") or []
        if view_kind == "events":
            other_page.show_events_list(file_name, payload)
        else:
            changed_count = data.get("changed_count") or 0
            if changed_count and self.tooltip:
                self.tooltip.show_tooltip(
                    f"已为 {changed_count} 个测点添加默认上报策略",
                    status="success",
                    duration=3000,
                )
            other_page.show_points_list(file_name, payload)

        import os
        file_name_without_ext = os.path.splitext(file_name)[0]
        self.file_card_manager.set_focused_card(file_name_without_ext)
        current_tab_data["current_file"] = file_name
        current_tab_data["focused_card"] = file_name_without_ext
        self._pending_view_file_path = None
    
    def get_file_card_list(self):
        """获取文件卡片列表"""
        return self.file_card_manager.get_file_card_list()
    
    def set_file_clicked_callback(self, callback):
        """设置文件点击回调"""
        self.file_card_manager.set_file_clicked_callback(callback)
    
    def handle_add_device_clicked(self):
        """处理新增设备按钮点击事件"""
        try:
            def _on_created(success, current_tab_title):
                if success and current_tab_title:
                    self.update_files(current_tab_title)
                    self.container_manager.update_file_count_indicator()

            self.file_operation_manager.handle_add_excel_device(on_done=_on_created)
        except Exception as e:
            global_logger.error(f"新建设备未捕获异常: {e}", exc_info=True)
            try:
                from utils.app_tooltip import notify_error
                notify_error(f"新建设备失败: {e}")
            except Exception:
                pass
            return
    
    def handle_file_card_clicked(self, file_name):
        """处理文件卡片点击事件"""
        try:
            # 获取当前活动页签
            current_tab_index = self.tab_manager.active_tab_index
            if 0 <= current_tab_index < len(self.tab_manager.tab_pages):
                current_tab_data = self.tab_manager.tab_pages[current_tab_index]
                
                from utils.tab_helper import get_tab_title

                current_tab_title = get_tab_title(self.tab_manager, current_tab_index)
                if not current_tab_title:
                    return

                # 构建文件路径
                file_path = self.file_operation_manager.get_file_path(current_tab_title, file_name)

                # 检查文件是否存在
                from utils.tab_device_listing import device_path_exists

                if not device_path_exists(file_path):
                    # 文件不存在，显示错误提示并切换到默认页面
                    if self.tooltip:
                        self.tooltip.show_tooltip(f"文件不存在: {file_name}", status="error", duration=3000)

                    # 清除当前文件状态
                    current_tab_data['current_file'] = None
                    current_tab_data['focused_card'] = None

                    # 切换到默认页面
                    if 'other_page' in current_tab_data:
                        other_page = current_tab_data['other_page']
                        other_page.show_default_icon()
                        # 确保切换到其他页面
                        self.tab_manager.tab_page_switcher.show_other_page(self.tab_manager)

                        # 更新焦点状态
                        self.file_card_manager.set_focused_card(None)
                    return

                # 检查文件类型
                ext = os.path.splitext(file_name)[1].lower()

                # 切换到其他页面
                self.tab_manager.tab_page_switcher.show_other_page(self.tab_manager)

                # 根据文件类型显示不同的列表
                if 'other_page' in current_tab_data:
                    other_page = current_tab_data['other_page']

                    try:
                        if ext == '.db':
                            file_name_without_ext = os.path.splitext(file_name)[0]
                            self.file_card_manager.set_focused_card(file_name_without_ext)
                            current_tab_data['current_file'] = file_name
                            current_tab_data['focused_card'] = file_name_without_ext

                            self._ensure_file_load_signal()
                            self._file_load_request_id = next_request_id()
                            self._pending_file_path = file_path
                            other_page.show_points_loading(file_name)
                            from PyQt6.QtCore import QEventLoop
                            from PyQt6.QtWidgets import QApplication

                            app = QApplication.instance()
                            if app is not None:
                                app.processEvents(
                                    QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents
                                )
                            from utils.stability_tasks import FileCardLoadTask
                            from utils.async_task import global_task_manager

                            task = FileCardLoadTask(
                                self._file_load_signal,
                                file_path,
                                file_name,
                                self._file_load_request_id,
                            )
                            global_task_manager.submit_task(task)
                        else:
                            # 非 .db（JSON 测点/事件文件）：与 .db 统一走异步路径，
                            # 主线程只设焦点态 + loading 占位，重 I/O 下沉到 FileViewLoadTask。
                            file_name_without_ext = os.path.splitext(file_name)[0]
                            self.file_card_manager.set_focused_card(file_name_without_ext)
                            current_tab_data['current_file'] = file_name
                            current_tab_data['focused_card'] = file_name_without_ext

                            self._ensure_file_view_load_signal()
                            self._file_view_load_request_id = next_request_id()
                            self._pending_view_file_path = file_path
                            other_page.show_points_loading(file_name)
                            from PyQt6.QtCore import QEventLoop
                            from PyQt6.QtWidgets import QApplication

                            app = QApplication.instance()
                            if app is not None:
                                app.processEvents(
                                    QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents
                                )
                            from utils.stability_tasks import FileViewLoadTask
                            from utils.async_task import global_task_manager

                            view_task = FileViewLoadTask(
                                self._file_view_load_signal,
                                file_path,
                                file_name,
                                self._file_view_load_request_id,
                            )
                            global_task_manager.submit_task(view_task)
                    except Exception as e:
                        global_logger.error(f'读取或解析文件失败: {e}')
                        # 如果失败，显示错误信息并提示用户
                        other_page.clear_content()

                        if self.tooltip:
                            self.tooltip.show_tooltip(
                                f'读取文件失败: {str(e)}',
                                status="error",
                                duration=3000
                            )

                        # 清除当前文件状态
                        current_tab_data['current_file'] = None
                        current_tab_data['focused_card'] = None
        except Exception as e:
            global_logger.error(f'文件卡片点击处理失败: {e}')
            # 向用户显示错误提示
            if self.tooltip:
                self.tooltip.show_tooltip(
                    '处理文件时发生错误，请重试',
                    status="error",
                    duration=2000
                )
    
    def update_files(self, tab_title):
        """更新文件列表"""
        self.file_card_manager.update_files(tab_title)
    
    def set_focused_card(self, focused_card):
        """设置焦点卡片"""
        self.file_card_manager.set_focused_card(focused_card)

    def clear_focused_card(self):
        """清除焦点卡片（仅清除UI状态，保留数据状态用于恢复）"""
        self.file_card_manager.clear_focused_card()

    def highlight_device_card_by_dev_key(self, dev_key, blink_total_ms=10000, blink_phase_ms=500):
        """按 devKey 高亮设备卡片（opt=3 闪烁）。"""
        self.file_card_manager.highlight_card_by_dev_key(
            dev_key, blink_total_ms=blink_total_ms, blink_phase_ms=blink_phase_ms
        )
    
    def get_file_count(self):
        """获取文件数量"""
        return self.file_card_manager.get_file_count()
    
    def _cleanup_manager(self, attr: str, label: str) -> None:
        manager = getattr(self, attr, None)
        if not manager:
            return
        try:
            manager.cleanup()
        except Exception as e:
            global_logger.error(f"清理{label}失败: {e}")
        finally:
            setattr(self, attr, None)

    def cleanup(self):
        """清理资源"""
        try:
            for attr, label in (
                ("file_operation_manager", "FileOperationManager"),
                ("file_card_manager", "FileCardManager"),
            ):
                self._cleanup_manager(attr, label)

            self.container_manager = None
            self.main_window = None
            self.tooltip = None
            self.tab_manager = None
        except Exception as e:
            global_logger.error(f"清理FileListManager资源失败: {e}")
