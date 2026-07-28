# 标准库
import os

# PyQt6
from PyQt6.QtWidgets import QWidget

# 项目组件
from components.confirm_dialog import ConfirmDialog

# 工具模块（按字母顺序）
from utils.async_task import AsyncTask, AsyncTaskFinishedSignal, AsyncTaskManager
from utils.config_manager import global_config_manager
from utils.db_manager import global_db_manager
from utils.folder_manager import global_folder_manager
from utils.logger import global_logger
from utils.tab_helper import get_tab_title
from utils.mqtt import global_mqtt_manager
from utils.mqtt.mqtt_message_handler import global_tab_logs_manager
from utils.tab_page_switcher import TabPageSwitcher


class AsyncCleanupTask(AsyncTask):
    """关闭页签后在后台线程清理配置文件、文件夹、数据库与日志队列。"""

    def __init__(self, tab_title: str, signal: AsyncTaskFinishedSignal):
        super().__init__(signal)
        self.tab_title = tab_title

    def _run(self) -> None:
        errors: list[str] = []

        try:
            config_file = global_config_manager.get_config_path(self.tab_title)
            if os.path.exists(config_file):
                os.remove(config_file)
                global_logger.info(f'删除配置文件成功: {config_file}')
        except Exception as e:
            errors.append(f'配置文件删除失败: {e}')
            global_logger.warning(f'删除配置文件失败（继续清理其他资源）: {e}')

        try:
            global_folder_manager.delete_messagebody_folder(self.tab_title)
        except Exception as e:
            errors.append(f'MessageBody文件夹删除失败: {e}')
            global_logger.warning(f'删除MessageBody文件夹失败（继续清理其他资源）: {e}')

        try:
            from utils.runtime_tuning import publish_tab_db_only_enabled

            if not publish_tab_db_only_enabled():
                global_db_manager.delete_by_tab_title(self.tab_title)
                global_logger.info(f'已删除数据库中对应页签的消息: {self.tab_title}')
        except Exception as e:
            errors.append(f'数据库记录删除失败: {e}')
            global_logger.error(f'数据库清理失败（继续清理日志队列）: {e}')

        try:
            from utils.tab_publish_store import TabPublishStore
            TabPublishStore.drop_tab(self.tab_title)
            global_logger.info(f'已清理页签 {self.tab_title} 的发布存储')
        except Exception as e:
            errors.append(f'发布存储清理失败: {e}')
            global_logger.warning(f'发布存储清理失败: {e}')

        try:
            global_tab_logs_manager.remove_tab_logs(self.tab_title)
        except Exception as e:
            errors.append(f'日志队列移除失败: {e}')
            global_logger.warning(f'日志队列移除失败: {e}')

        try:
            from utils.file_info_cache import global_file_info_cache
            global_file_info_cache.clear_tab_cache(self.tab_title)
            global_logger.info(f'已清除页签 {self.tab_title} 的文件缓存')
        except Exception as e:
            errors.append(f'文件缓存清理失败: {e}')
            global_logger.warning(f'文件缓存清理失败: {e}')

        if errors:
            error_summary = '; '.join(errors)
            global_logger.warning(f"页签 {self.tab_title} 部分资源清理失败: {error_summary}")
            self._safe_emit_finished(False, f"部分清理失败: {error_summary}")
        else:
            global_logger.info(f"页签关闭成功: {self.tab_title}")
            self._safe_emit_finished(True, f"页签 {self.tab_title} 资源清理成功")


class TabCloseHandler(QWidget):
    """标签页关闭：验证、确认、销毁页面实例并异步清理磁盘资源。"""

    RESERVED_FIELDS = frozenset({
        'title', 'is_mqtt_config_showing', 'pages_created',
        'is_loading', 'current_file', 'focused_card', 'is_publishing'
    })

    def __init__(self, parent=None, tooltip=None):
        super().__init__(parent)
        self.parent = parent
        self.tooltip = tooltip
        self.async_task_manager = AsyncTaskManager()

    def on_close_tab_clicked(self, tab_index, parent):
        if not self._validate_close_request(tab_index, parent):
            return

        tab_title = get_tab_title(parent, tab_index) or parent.tab_labels[tab_index].text()
        global_logger.info(f"开始关闭页签: {tab_title}")

        if not self._confirm_tab_closure(tab_title, parent):
            return

        try:
            self._execute_tab_closure(tab_index, tab_title, parent)
        except Exception as e:
            self._handle_close_error(e, parent)

    def _validate_close_request(self, tab_index, parent):
        """验证关闭请求的有效性（前置条件检查）"""
        if len(parent.tabs) <= 1:
            return False

        if tab_index < 0 or tab_index >= len(parent.tabs) or tab_index >= len(parent.tab_labels):
            global_logger.error(f"无效的页签索引: {tab_index}")
            return False

        return True

    def _confirm_tab_closure(self, tab_title, parent):
        """显示确认对话框并返回用户选择"""
        if not ConfirmDialog.show_confirm(
            parent,
            title="确认关闭",
            message=f"您确定要关闭页签 '{tab_title}' 吗？"
        ):
            global_logger.info(f"用户取消关闭页签: {tab_title}")
            return False
        return True

    def _execute_tab_closure(self, tab_index, tab_title, parent):
        """执行标签页关闭的核心逻辑（编排7个子步骤）"""
        self._destroy_page_instances(tab_index, parent)
        self._remove_tab_ui(tab_index, parent)
        self._update_active_index(tab_index, parent)
        self._switch_to_active_tab(parent)
        global_mqtt_manager.disconnect_tab(tab_title)
        self._start_async_cleanup(tab_title, parent)
        parent.update_tab_widths()
        parent.update_add_tab_button_visibility()

    def _destroy_page_instances(self, tab_index, parent):
        if tab_index < 0 or tab_index >= len(parent.tab_pages):
            global_logger.error(
                f"_destroy_page_instances: 无效的索引 {tab_index} "
                f"(有效范围: 0-{len(parent.tab_pages)-1})"
            )
            return

        page_data = parent.tab_pages[tab_index]
        if not page_data.get('pages_created'):
            return

        # 定义需要销毁的可销毁组件列表（支持预处理逻辑）
        destroyable_widgets = [
            ('tab_container', lambda w: (w.hide(), parent.page_layout.removeWidget(w))),
            'mqtt_page',
            'other_page'
        ]

        for widget_key in destroyable_widgets:
            if isinstance(widget_key, tuple):
                key, pre_destroy_fn = widget_key
            else:
                key, pre_destroy_fn = widget_key, None

            widget = page_data.get(key)
            if widget:
                if pre_destroy_fn:
                    pre_destroy_fn(widget)
                widget.deleteLater()
                page_data[key] = None

        # 清理其他非保留字段（使用集合差集操作优化效率）
        keys_to_clear = set(page_data.keys()) - self.RESERVED_FIELDS
        for key in keys_to_clear:
            page_data[key] = None

    def _remove_tab_ui(self, tab_index, parent):
        if tab_index < 0 or tab_index >= len(parent.tabs):
            global_logger.error(
                f"_remove_tab_ui: 无效的索引 {tab_index} "
                f"(有效范围: 0-{len(parent.tabs)-1})"
            )
            return

        tab_to_remove = parent.tabs[tab_index]
        parent.tab_layout.removeWidget(tab_to_remove)

        # 安全移除事件过滤器（仅捕获预期异常类型）
        try:
            tab_to_remove.removeEventFilter(parent)
        except (RuntimeError, TypeError) as e:
            global_logger.debug(f"移除事件过滤器时发生预期异常（可忽略）: {e}")

        # 销毁标签页
        tab_to_remove.deleteLater()

        # 从列表中移除相关元素
        parent.tabs.pop(tab_index)
        parent.tab_pages.pop(tab_index)
        parent.close_buttons.pop(tab_index)
        parent.tab_labels.pop(tab_index)

        separators = getattr(parent, "tab_separators", None)
        if separators is not None and tab_index < len(separators):
            separator = separators.pop(tab_index)
            try:
                separator.deleteLater()
            except RuntimeError:
                pass

        # 安全移除状态指示器
        if parent.status_indicators and tab_index < len(parent.status_indicators):
            parent.status_indicators.pop(tab_index)

    def _update_active_index(self, tab_index, parent):
        """更新活动标签页索引（确保索引始终有效）"""
        if parent.active_tab_index == tab_index:
            parent.active_tab_index = max(0, tab_index - 1)
        elif parent.active_tab_index > tab_index:
            parent.active_tab_index -= 1

        hovered_tab_index = getattr(parent, "hovered_tab_index", -1)
        if hovered_tab_index == tab_index:
            parent.hovered_tab_index = -1
        elif hovered_tab_index > tab_index:
            parent.hovered_tab_index -= 1

        # 确保索引始终有效（防御性保护）
        if parent.active_tab_index >= len(parent.tabs):
            parent.active_tab_index = max(0, len(parent.tabs) - 1)

    def _switch_to_active_tab(self, parent):
        if not parent.tabs or not parent.tab_pages:
            global_logger.warning(
                "_switch_to_active_tab 被调用但标签页列表为空，跳过切换"
            )
            return

        # 安全检查活动索引有效性
        if parent.active_tab_index >= len(parent.tabs):
            global_logger.warning(
                f"活动索引 {parent.active_tab_index} 超出范围 "
                f"[0, {len(parent.tabs)-1}]，调整为最后一个标签页"
            )
            parent.active_tab_index = max(0, len(parent.tabs) - 1)

        from utils.ui_motion import (
            cancel_running,
            note_tab_switch_burst,
            should_animate_tab_present,
        )

        new_page_data = parent.tab_pages[parent.active_tab_index]
        already_created = bool(new_page_data.get('pages_created'))
        cancel_running(parent)
        note_tab_switch_burst()

        parent.update_tab_style()
        sync_chrome = getattr(parent, "sync_tab_slide_chrome", None)
        if callable(sync_chrome):
            sync_chrome(animated=True)

        if parent.tab_page_creator:
            parent.tab_page_creator.create_pages_for_tab(parent.active_tab_index, parent)

        new_page_data = parent.tab_pages[parent.active_tab_index]
        animate = should_animate_tab_present(
            already_created=already_created,
            page_data=new_page_data,
        )
        TabPageSwitcher.apply_mqtt_config_visibility(
            new_page_data, new_page_data.get('is_mqtt_config_showing', False)
        )
        TabPageSwitcher.show_tab_container(
            new_page_data, animate=animate, motion_owner=parent
        )

        tab_title = new_page_data.get('title', '')
        if tab_title:
            parent.tab_changed.emit(tab_title)

    def _start_async_cleanup(self, tab_title, parent):
        parent.save_tab_state()

        # 创建并提交自定义清理任务到线程池（复用QThreadPool，无线程爆炸风险）
        cleanup_task = AsyncCleanupTask(tab_title, self.async_task_manager.signal)
        self.async_task_manager.submit_task(cleanup_task)

    def _handle_close_error(self, error, parent):
        """处理关闭过程中的错误（用户友好的错误提示）"""
        global_logger.error(f'关闭页签时发生错误: {error}', exc_info=True)
        if parent.tooltip:
            parent.tooltip.show_tooltip(f'关闭页签失败: {str(error)}', status="error")

    def cleanup(self):
        try:
            self.async_task_manager.cancel_all_tasks()
            self.async_task_manager.cleanup()

            self.parent = None
            self.tooltip = None
        except Exception as e:
            global_logger.warning(f"TabCloseHandler清理异常: {e}")
