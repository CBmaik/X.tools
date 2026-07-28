
from PyQt6.QtWidgets import QWidget


class TabPageSwitcher(QWidget):
    """标签页页面切换器，负责标签页切换逻辑和 MQTT 页面显示/隐藏控制"""

    def __init__(self, parent=None, tab_page_creator=None):
        super().__init__(parent)
        self.tab_page_creator = tab_page_creator

    @staticmethod
    def apply_mqtt_config_visibility(page_data, show_mqtt_config: bool):
        """按 MQTT 配置页是否显示，同步 mqtt_page / other_page 可见性。"""
        mqtt_page = page_data.get('mqtt_page')
        other_page = page_data.get('other_page')
        if mqtt_page:
            mqtt_page.show() if show_mqtt_config else mqtt_page.hide()
        if other_page:
            other_page.hide() if show_mqtt_config else other_page.show()

    @staticmethod
    def show_tab_container(page_data, *, animate: bool = False, motion_owner=None):
        """显示页签容器；可选壳层短淡入（结束后移除 opacity effect）。"""
        tab_container = page_data.get('tab_container')
        if not tab_container:
            return
        if animate:
            from utils.ui_motion import fade_in_widget

            tab_container.show()
            fade_in_widget(tab_container, owner=motion_owner)
            return
        from utils.ui_motion import clear_shell_opacity

        clear_shell_opacity(tab_container)
        tab_container.show()

    @staticmethod
    def restore_current_file_view(page_data, parent):
        """若页签曾打开设备文件，在 other_page 上恢复对应列表视图（异步加载）。"""
        current_file = page_data.get('current_file')
        other_page = page_data.get('other_page')
        if not current_file or not other_page:
            return
        try:
            tab_title = page_data['title']
            from utils.file_operation_manager import FileOperationManager
            file_op_manager = FileOperationManager(parent.parent, None, parent)
            file_path = file_op_manager.get_file_path(tab_title, current_file)
            from utils.tab_device_listing import device_path_exists
            if not device_path_exists(file_path):
                other_page.show_default_icon()
                return

            # 先显示 loading 占位，重 I/O 下沉到后台线程
            other_page.show_points_loading(current_file)

            from utils.stability_tasks import FileViewLoadSignal, FileViewLoadTask
            from utils.async_task import global_task_manager, DictWrapper
            from utils.main_thread_guard import next_request_id

            signal = FileViewLoadSignal()
            request_id = next_request_id()
            # 挂在 page_data 上防止信号被 GC，并便于后续按需取消
            page_data['_restore_signal'] = signal
            page_data['_restore_request_id'] = request_id

            def _on_loaded(wrapped):
                from PyQt6 import sip
                data = wrapped.data if isinstance(wrapped, DictWrapper) else wrapped
                if not isinstance(data, dict):
                    return
                # other_page 可能已被销毁（页签关闭/切换重建）
                try:
                    if sip.isdeleted(other_page):
                        return
                except Exception:
                    return
                if data.get('request_id') != page_data.get('_restore_request_id'):
                    return
                if data.get('error'):
                    other_page.show_default_icon()
                    return
                view_kind = data.get('view_kind', 'points')
                file_name = data.get('file_name', current_file)
                payload = data.get('data', [])
                if view_kind == 'events':
                    other_page.show_events_list(file_name, payload)
                else:
                    other_page.show_points_list(file_name, payload)

            signal.loaded.connect(_on_loaded)

            task = FileViewLoadTask(signal, file_path, current_file, request_id)
            global_task_manager.submit_task(task)
        except Exception:
            try:
                other_page.show_default_icon()
            except Exception:
                pass

    def _save_departing_tab(self, parent, tab_index):
        """离开页签前隐藏容器并从布局移除（避免多页签堆叠触发布局重算）。"""
        if not (0 <= tab_index < len(parent.tab_pages)):
            return
        page_data = parent.tab_pages[tab_index]
        if not page_data.get('pages_created'):
            return

        tab_container = page_data.get('tab_container')
        if tab_container:
            from utils.ui_motion import clear_shell_opacity

            clear_shell_opacity(tab_container)
            tab_container.hide()
            if page_data.get('tab_container_in_layout'):
                parent.page_layout.removeWidget(tab_container)
                page_data['tab_container_in_layout'] = False

    def on_tab_clicked(self, tab_index, parent):
        """标签页点击：切换 MQTT 工作区页签（同步路径仅做可见性切换）。"""
        if not parent.tab_pages:
            return
        if tab_index == parent.active_tab_index or not (0 <= tab_index < len(parent.tab_pages)):
            return

        from utils.ui_motion import (
            cancel_running,
            note_tab_switch_burst,
            should_animate_tab_present,
        )

        previous_index = parent.active_tab_index
        new_page_data = parent.tab_pages[tab_index]
        already_created = bool(new_page_data.get('pages_created'))

        cancel_running(parent)
        note_tab_switch_burst()
        self._save_departing_tab(parent, previous_index)
        parent.active_tab_index = tab_index

        self.tab_page_creator.create_pages_for_tab(tab_index, parent)
        parent.update_tab_style(previous_index=previous_index)

        new_page_data = parent.tab_pages[tab_index]
        animate = should_animate_tab_present(
            already_created=already_created,
            page_data=new_page_data,
        )

        sync_chrome = getattr(parent, "sync_tab_slide_chrome", None)
        if callable(sync_chrome):
            sync_chrome(animated=True)

        if 'mqtt_page' in new_page_data:
            self.apply_mqtt_config_visibility(
                new_page_data, new_page_data.get('is_mqtt_config_showing')
            )
        self.show_tab_container(
            new_page_data, animate=animate, motion_owner=parent
        )

        parent.update_add_tab_button_visibility()
        tab_title = new_page_data.get('title', '') or ''
        self._sync_file_list_for_tab(parent, tab_title)
        parent.tab_changed.emit(tab_title)

        from utils.qt_main_thread import defer_on_main_thread
        from utils.tab_device_migrator import schedule_tab_migrate

        schedule_tab_migrate(tab_title)

        def _deferred_tab_storage_sync() -> None:
            from utils.db_manager import global_db_manager

            global_db_manager.reload_storage_config(tab_title)
            parent.save_tab_state()

        defer_on_main_thread(_deferred_tab_storage_sync)

    @staticmethod
    def _sync_file_list_for_tab(parent, tab_title: str) -> None:
        """页签切换时同步刷新左侧设备列表（不依赖 tab_changed 信号是否被拦截）。"""
        if not tab_title:
            return
        main_window = getattr(parent, "main_window", None)
        if main_window is None:
            return
        lcm = getattr(main_window, "left_container_manager", None)
        if lcm is None:
            return
        lcm.update_files_on_tab_change(tab_title, page_type="mqtt", immediate=True)

    def show_mqtt_page(self, parent):
        """显示当前活动标签页的 MQTT 页面"""
        if not parent.tab_pages or not (0 <= parent.active_tab_index < len(parent.tab_pages)):
            return

        self.tab_page_creator.create_pages_for_tab(parent.active_tab_index, parent)

        page_data = parent.tab_pages[parent.active_tab_index]
        if 'mqtt_page' in page_data and 'other_page' in page_data:
            self.apply_mqtt_config_visibility(page_data, page_data['is_mqtt_config_showing'])
            self.restore_current_file_view(page_data, parent)

        self.show_tab_container(page_data)

        if page_data.get('is_mqtt_config_showing', False):
            self._sync_focus_state(parent, clear_focus=True)

        from utils.log.update.log_update_manager import LogUpdateManager
        from utils.mqtt.mqtt_status_manager import MqttStatusManager
        from utils.tab_device_migrator import schedule_tab_migrate

        main_window = getattr(parent, "main_window", None)
        if main_window is not None:
            LogUpdateManager.sync_from_main_window(main_window)
            MqttStatusManager.sync_from_main_window(main_window)
        else:
            LogUpdateManager.sync_tab_log_timers(
                parent.tab_pages,
                parent.active_tab_index,
                workspace_visible=True,
            )

        # 后台按需迁移，避免页签切换主线程卡住
        page_data = parent.tab_pages[parent.active_tab_index] if parent.tab_pages else None
        if page_data:
            schedule_tab_migrate(page_data.get("title") or "")

        self._wire_add_tab_button(parent)

    def _wire_add_tab_button(self, parent):
        """MQTT 工作区：恢复「+」页签按钮与新建页签点击绑定。"""
        btn = getattr(parent, 'add_tab_btn', None)
        on_add = getattr(parent, 'on_add_tab_clicked', None)
        if not btn or not on_add:
            return
        try:
            btn.clicked.disconnect()
        except TypeError:
            pass
        btn.clicked.connect(on_add)

    def show_other_page(self, parent):
        """显示当前活动标签页的其他页面"""
        if not parent.tab_pages or not (0 <= parent.active_tab_index < len(parent.tab_pages)):
            return

        self.tab_page_creator.create_pages_for_tab(parent.active_tab_index, parent)

        page_data = parent.tab_pages[parent.active_tab_index]
        page_data['is_mqtt_config_showing'] = False
        self.apply_mqtt_config_visibility(page_data, False)

        self._sync_focus_state(parent, clear_focus=False)

        self.show_tab_container(page_data)

    def toggle_mqtt_config(self, parent):
        """切换当前活动标签页的 MQTT 配置页面的显示/隐藏"""
        if not parent.tab_pages or not (0 <= parent.active_tab_index < len(parent.tab_pages)):
            return

        self.tab_page_creator.create_pages_for_tab(parent.active_tab_index, parent)

        page_data = parent.tab_pages[parent.active_tab_index]
        if 'mqtt_page' in page_data and 'other_page' in page_data:
            show_mqtt_config = not page_data['is_mqtt_config_showing']
            page_data['is_mqtt_config_showing'] = show_mqtt_config
            self.apply_mqtt_config_visibility(page_data, show_mqtt_config)
            self._sync_focus_state(parent, clear_focus=show_mqtt_config)

        self.show_tab_container(page_data)

        parent.save_tab_state()

    def _sync_focus_state(self, parent, clear_focus=False):
        main_window = getattr(parent, "main_window", None)
        if main_window is None:
            w = parent
            while w is not None:
                if getattr(w, "left_container_manager", None) is not None:
                    main_window = w
                    break
                w = w.parent()
        left_mgr = getattr(main_window, "left_container_manager", None) if main_window else None
        flm = getattr(left_mgr, "file_list_manager", None) if left_mgr else None
        if not flm:
            return
        if clear_focus:
            flm.clear_focused_card()
            return
        page_data = parent.tab_pages[parent.active_tab_index]
        focused_card = page_data.get("focused_card")
        if focused_card:
            flm.set_focused_card(focused_card)

    def cleanup(self):
        self.tab_page_creator = None
