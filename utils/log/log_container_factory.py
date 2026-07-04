from utils.log.display.log_display_manager import LogDisplayManager
from utils.log.update.log_update_manager import LogUpdateManager
from utils.log.event.log_event_manager import LogEventManager
from utils.log.ui.log_container_ui import LogContainerUI


class LogContainerFactory:
    """日志容器工厂，负责协调各模块，创建完整的日志容器"""

    def __init__(self, parent=None):
        self.parent = parent
        self.ui_manager = LogContainerUI()
        self.display_manager = LogDisplayManager()
        self.update_manager = LogUpdateManager(self.display_manager)
        self.event_manager = LogEventManager(
            self.display_manager, parent, log_container_ui=self.ui_manager
        )
        self.display_manager.event_manager = self.event_manager

    def create_log_container(self, tab_container, page_data):
        log_container = self.ui_manager.create_log_container(tab_container, page_data)
        self.update_manager.start_update_timer(log_container, page_data)
        self.event_manager.connect_signals(page_data, log_container)
        return log_container

    def cleanup(self, page_data=None):
        from utils.logger import global_logger

        try:
            global_logger.debug("开始清理日志容器工厂资源")

            if page_data is not None:
                self.update_manager.stop_update_timer(page_data)
                self.event_manager.disconnect_signals(page_data)

                if page_data.get("log_editor") is not None:
                    try:
                        editor = page_data["log_editor"]
                        if hasattr(editor, "cleanup"):
                            editor.cleanup()
                        editor.hide()
                        editor.setParent(None)
                        editor.deleteLater()
                    except (RuntimeError, Exception) as e:
                        global_logger.warning(f"释放日志编辑器失败: {e}")
                    finally:
                        page_data["log_editor"] = None

                if page_data.get("error_recovery_timer") is not None:
                    try:
                        timer = page_data["error_recovery_timer"]
                        timer.stop()
                        try:
                            timer.timeout.disconnect()
                        except (TypeError, RuntimeError):
                            pass
                        timer.deleteLater()
                    except (RuntimeError, Exception) as e:
                        global_logger.warning(f"清理错误恢复定时器失败: {e}")
                    finally:
                        page_data["error_recovery_timer"] = None

                page_data.pop("_json_scroll_connection", None)

                log_related_keys = [
                    "log_container",
                    "toolbar",
                    "log_text_edit",
                    "log_filter_combo",
                    "search_filter_combo",
                    "search_box",
                    "search_clear_btn",
                    "log_count_label",
                    "clear_btn",
                    "log_update_timer",
                    "log_event_filter",
                    "log_editor",
                    "virtual_log_list",
                    "auto_scroll_timer",
                    "unified_scroll_manager",
                    "_log_scroll_value_connection",
                    "_auto_scroll_timeout_connection",
                    "log_container_visibility_hooked",
                    "_log_device_signal_bindings",
                    "_log_device_list_slot",
                ]
                page_data.pop("_search_filter_init_retries", None)
                for key in log_related_keys:
                    if key in page_data:
                        page_data[key] = None

            self.event_manager.cleanup()
            self.display_manager = None
            self.update_manager = None
            self.event_manager = None
            self.ui_manager = None
            self.parent = None

            global_logger.debug("日志容器工厂资源清理完成")
        except Exception as e:
            global_logger.error(f"清理日志容器工厂资源失败: {e}", exc_info=True)

    def _scroll_to_bottom(self, log_text_edit, page_data):
        self.display_manager._scroll_to_bottom(log_text_edit, page_data)
