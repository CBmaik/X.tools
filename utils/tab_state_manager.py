from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QWidget
import os
from utils.async_task import AsyncTaskManager
from utils.folder_manager import global_folder_manager
from utils.mqtt import global_mqtt_manager, MqttConnectionStatus
from utils.logger import global_logger
from utils.path_manager import global_path_manager
from utils.tab_helper import get_tab_title_for_save, resolve_truncated_tab_title

class TabStateManager(QWidget):
    """标签页状态管理器，负责标签页状态的保存、加载和管理"""
    
    def __init__(self, parent=None, page_type='mqtt'):
        super().__init__(parent)
        self.parent = parent
        self.page_type = page_type
        
        # 异步文件I/O相关
        self.async_task_manager = AsyncTaskManager()
        
        # 连接信号
        self.async_task_manager.signal.finished.connect(self.on_save_finished)
        self.async_task_manager.signal.loaded.connect(self.on_load_finished)
        
        # 记录每个页签的最后MQTT状态，用于避免重复显示提示
        self.last_mqtt_status = {}

        # 页签恢复分块进行期间为 True，用于阻止并发信号干扰半构建状态
        self._restoring = False

    def _tabs_config_file(self) -> str:
        return os.path.join(
            global_path_manager.get_config_path(),
            f"{self.page_type}_tabs.yaml",
        )
    
    def save_tab_state(self, tab_labels, active_tab_index, tab_pages):
        """异步保存页签状态到配置文件"""
        try:
            # 构建页签状态数据
            tab_state = {
                'tabs': [
                    get_tab_title_for_save(page, label)
                    for page, label in zip(tab_pages, tab_labels)
                ],
                'active_tab_index': active_tab_index,
                'tab_states': [page_data.get('is_mqtt_config_showing', False) for page_data in tab_pages],
                'current_files': [page_data.get('current_file', '') for page_data in tab_pages],
                'focused_cards': [page_data.get('focused_card', '') for page_data in tab_pages]
            }
            
            # 根据页面类型使用不同的配置文件
            config_file = self._tabs_config_file()
            
            # 创建异步保存任务
            task = self.async_task_manager.create_save_task(config_file, tab_state)
            # 提交任务到线程池
            self.async_task_manager.submit_task(task)
            
            return True
        except Exception as e:
            global_logger.error(f'保存页签状态失败: {e}')
            return False
    
    def on_save_finished(self, success, message):
        """异步保存完成后的回调"""
        if success:
            # 去重：同一消息5秒内不重复打印
            import time
            current_time = time.time()
            last = getattr(self, '_last_save_log', {})
            if (current_time - last.get('time', 0) > 5) or last.get('message') != message:
                global_logger.info(f'页签状态保存成功: {message}')
                self._last_save_log = {'time': current_time, 'message': message}
        else:
            global_logger.error(f'保存页签状态失败: {message}')
    
    def on_load_finished(self, tab_state):
        """异步加载完成后的回调（分块重建，避免长时阻塞 GUI 线程）。"""
        try:
            # 解包DictWrapper（如果传入的是包装对象）
            from utils.async_task import DictWrapper
            if isinstance(tab_state, DictWrapper):
                tab_state = tab_state.data
            elif not isinstance(tab_state, dict):
                global_logger.warning(f'页签状态数据类型异常: {type(tab_state)}，期望dict或DictWrapper')
                tab_state = {}

            # 如果tab_state为空，保留当前标签页状态
            if not tab_state:
                global_logger.info('页签状态文件不存在或加载失败，保留当前页签状态')
                # 如果当前没有标签页，创建默认页签
                if not self.parent.tabs:
                    default_tab_title = "冰魄"
                    self.parent.add_new_tab(default_tab_title)
                    self.parent.tab_page_creator.create_pages_for_tab(0, self.parent)
                    self.parent.tab_page_switcher.show_mqtt_page(self.parent)
                    self.parent.tab_changed.emit(default_tab_title)
                    self.parent.update_tab_style()
                    QTimer.singleShot(0, self.parent.update_tab_style)
                return

            # ===== 段 A：清空旧页签 + 校验新页签列表（同步，快） =====
            # 清除页面布局中的所有页面
            for i in reversed(range(self.parent.page_layout.count())):
                widget = self.parent.page_layout.itemAt(i).widget()
                if widget is not None:
                    widget.hide()
                    self.parent.page_layout.removeWidget(widget)
                    widget.deleteLater()

            # 清除所有相关的数据结构
            for tab in self.parent.tabs:
                tab.hide()
                self.parent.tab_layout.removeWidget(tab)
                tab.deleteLater()

            for separator in getattr(self.parent, "tab_separators", []) or []:
                separator.hide()
                self.parent.tab_layout.removeWidget(separator)
                separator.deleteLater()

            self.parent.tabs.clear()
            self.parent.tab_pages.clear()
            self.parent.close_buttons.clear()
            self.parent.tab_labels.clear()
            if hasattr(self.parent, "tab_separators"):
                self.parent.tab_separators.clear()
            self.parent.status_indicators.clear()

            # 根据保存的状态创建页签
            tabs = tab_state.get('tabs', [])
            if not tabs:
                tabs = ['冰魄']

            # 增强验证：清理无效或重复的页签标题
            config_dir = global_path_manager.get_config_path()
            valid_tabs = []
            seen_titles = set()
            for title in tabs:
                if title and isinstance(title, str) and title.strip():
                    clean_title = resolve_truncated_tab_title(title.strip(), config_dir)
                    if clean_title not in seen_titles:
                        valid_tabs.append(clean_title)
                        seen_titles.add(clean_title)
                    else:
                        global_logger.debug(f'跳过重复的页签标题: {clean_title}')
                else:
                    global_logger.warning(f'跳过无效的页签标题: {title} (类型: {type(title).__name__})')

            if not valid_tabs:
                valid_tabs = ['冰魄']
                global_logger.info('没有有效的页签标题，使用默认值')

            tabs = valid_tabs

            # 限制加载的页签数量不超过上限
            max_tabs = getattr(self.parent.tab_ui_manager, 'max_tabs', 10)
            if len(tabs) > max_tabs:
                global_logger.warning(f'页签数量({len(tabs)})超过上限({max_tabs})，将截断')
                tabs = tabs[:max_tabs]

            # 设置活动页签索引（段 C 使用，此处先校验）
            active_index = tab_state.get('active_tab_index', 0)
            try:
                active_index = int(active_index) if active_index is not None else 0
            except (ValueError, TypeError):
                global_logger.warning(f'活动页签索引无效: {active_index}，使用默认值0')
                active_index = 0

            # 进入分块恢复态：阻止并发信号干扰半构建状态
            self._restoring = True
            self._restore_tabs = tabs
            self._restore_active_index = active_index
            self._restore_tab_state = tab_state
            self._restore_batch_index = 0

            # ===== 段 B：分批 add_new_tab + ensure_messagebody_folder（让出事件循环） =====
            QTimer.singleShot(0, self._restore_add_tabs_batch)
        except Exception as e:
            global_logger.error(f'加载页签状态失败: {e}')
            self._restoring = False
            # 加载失败时，如果当前没有标签页，创建默认页签
            if not self.parent.tabs:
                self.parent.add_new_tab("冰魄")
                self.parent.update_add_tab_button_visibility()
                self.parent.update_tab_style()
                QTimer.singleShot(0, self.parent.update_tab_style)
                prompt = getattr(self.parent, "maybe_prompt_gateway_setup", None)
                if callable(prompt):
                    prompt(delay_ms=200)

    def _restore_add_tabs_batch(self):
        """段 B：每批添加 2 个页签，批次间让出事件循环。"""
        if not getattr(self, '_restoring', False):
            return
        try:
            tabs = self._restore_tabs
            idx = self._restore_batch_index
            batch_end = min(idx + 2, len(tabs))
            for i in range(idx, batch_end):
                tab_title = tabs[i]
                self.parent.add_new_tab(tab_title)
                # 确保页签对应的 MessageBody 文件夹存在（文件系统 I/O，分块主要收益点）
                global_folder_manager.ensure_messagebody_folder(tab_title)
            self._restore_batch_index = batch_end

            if batch_end < len(tabs):
                QTimer.singleShot(0, self._restore_add_tabs_batch)
            else:
                # 段 B 完成，进入段 C
                QTimer.singleShot(0, self._restore_finalize)
        except Exception as e:
            global_logger.error(f'分块添加页签失败: {e}', exc_info=True)
            self._restoring = False

    def _restore_finalize(self):
        """段 C：恢复 per-tab 状态、显示活动页、刷新样式、发出 tab_changed。"""
        if not getattr(self, '_restoring', False):
            return
        try:
            tab_state = self._restore_tab_state
            active_index = self._restore_active_index

            # 确保活动索引在有效范围内（段 B 之后 tabs 已全部添加）
            if not (0 <= active_index < len(self.parent.tabs)):
                if len(self.parent.tabs) > 0:
                    old_index = active_index
                    active_index = min(max(0, active_index), len(self.parent.tabs) - 1)
                    global_logger.warning(f'活动页签索引({old_index})超出范围[0, {len(self.parent.tabs)-1}]，调整为{active_index}')
                else:
                    active_index = 0
            self.parent.active_tab_index = active_index

            # 恢复每个页签的显示状态
            tab_states = tab_state.get('tab_states', [])
            current_files = tab_state.get('current_files', [])
            focused_cards = tab_state.get('focused_cards', [])

            max_tabs_count = len(self.parent.tab_pages)
            if len(tab_states) > max_tabs_count:
                global_logger.warning(f'tab_states长度({len(tab_states)})超过页签数({max_tabs_count})，将截断')
                tab_states = tab_states[:max_tabs_count]
            if len(current_files) > max_tabs_count:
                global_logger.warning(f'current_files长度({len(current_files)})超过页签数({max_tabs_count})，将截断')
                current_files = current_files[:max_tabs_count]
            if len(focused_cards) > max_tabs_count:
                global_logger.warning(f'focused_cards长度({len(focused_cards)})超过页签数({max_tabs_count})，将截断')
                focused_cards = focused_cards[:max_tabs_count]

            for i, is_mqtt_showing in enumerate(tab_states):
                if i < len(self.parent.tab_pages) and isinstance(self.parent.tab_pages[i], dict):
                    self.parent.tab_pages[i]['is_mqtt_config_showing'] = is_mqtt_showing

            for i, current_file in enumerate(current_files):
                if i < len(self.parent.tab_pages) and isinstance(self.parent.tab_pages[i], dict):
                    self.parent.tab_pages[i]['current_file'] = current_file

            for i, focused_card in enumerate(focused_cards):
                if i < len(self.parent.tab_pages) and isinstance(self.parent.tab_pages[i], dict):
                    self.parent.tab_pages[i]['focused_card'] = focused_card

            # 检查每个页签的MQTT连接状态，如果未连接则显示MQTT配置页面
            for i in range(len(self.parent.tab_pages)):
                page_data = self.parent.tab_pages[i]
                mqtt_status = global_mqtt_manager.get_status(page_data['title'])
                if mqtt_status == MqttConnectionStatus.DISCONNECTED:
                    self.parent.tab_pages[i]['is_mqtt_config_showing'] = True

            # 确保有有效的活动页签
            if not self.parent.tab_pages or self.parent.active_tab_index >= len(self.parent.tab_pages):
                global_logger.error('无法恢复页签状态：页签列表为空或活动索引无效')
                self._restoring = False
                return

            new_page_data = self.parent.tab_pages[self.parent.active_tab_index]
            if not isinstance(new_page_data, dict):
                global_logger.error(f'页签数据类型异常: {type(new_page_data)}，期望dict')
                self._restoring = False
                return

            if new_page_data['is_mqtt_config_showing']:
                self.parent.tab_page_switcher.show_mqtt_page(self.parent)
            else:
                self.parent.tab_page_switcher.show_other_page(self.parent)

            self.parent.update_tab_style()
            # 活动索引已落定：按真实 active 重算宽度并对齐滑动胶囊
            update_widths = getattr(self.parent, "update_tab_widths", None)
            if callable(update_widths):
                update_widths()
            else:
                sync_chrome = getattr(self.parent, "sync_tab_slide_chrome", None)
                if callable(sync_chrome):
                    sync_chrome(animated=False)
            QTimer.singleShot(0, self.parent.update_tab_style)
            # 布局完成后再次对齐，避免 init 时 geometry 未稳定导致胶囊偏位
            deferred_sync = getattr(self.parent, "sync_tab_slide_chrome", None)
            if callable(deferred_sync):
                QTimer.singleShot(0, lambda: deferred_sync(animated=False))
            main_window = getattr(self.parent, "main_window", None)
            if main_window is not None:
                ensure_styles = getattr(main_window, "_ensure_tab_styles_applied", None)
                if callable(ensure_styles):
                    QTimer.singleShot(0, ensure_styles)

            self.parent.update_add_tab_button_visibility()

            # 发出页签切换信号（活动页签已就绪）
            self.parent.tab_changed.emit(new_page_data['title'])

            global_logger.info('页签状态加载成功')
            # 启动后活动页签若完全无数据，引导网关注册（每页签仅首次）
            prompt = getattr(self.parent, "maybe_prompt_gateway_setup", None)
            if callable(prompt):
                prompt(delay_ms=200)
        except Exception as e:
            global_logger.error(f'恢复页签状态失败: {e}', exc_info=True)
        finally:
            self._restoring = False
            self._restore_tabs = None
            self._restore_tab_state = None
            self._restore_active_index = 0
            self._restore_batch_index = 0
    
    def load_tab_state(self):
        """异步从配置文件加载页签状态"""
        config_file = self._tabs_config_file()
        
        # 创建异步加载任务
        task = self.async_task_manager.create_load_task(config_file)
        # 提交任务到线程池
        self.async_task_manager.submit_task(task)
        
        return True
    
    def on_mqtt_status_changed(self, tab_title, status, tab_pages, status_indicators):
        """处理MQTT连接状态变化"""
        # 页签恢复分块期间半构建态，跳过避免索引错乱
        if getattr(self, '_restoring', False):
            return
        # 状态中文描述映射
        status_descriptions = {
            MqttConnectionStatus.DISCONNECTED: "未连接",
            MqttConnectionStatus.CONNECTING: "正在连接",
            MqttConnectionStatus.RECONNECTING: "正在重连",
            MqttConnectionStatus.CONNECTED: "已连接",
            MqttConnectionStatus.FAILED: "连接失败"
        }
        
        # 根据状态显示不同的提示消息
        status_messages = {
            MqttConnectionStatus.CONNECTED: ("MQTT连接成功", "success"),
            MqttConnectionStatus.DISCONNECTED: ("MQTT连接断开", "error"),
            MqttConnectionStatus.CONNECTING: ("正在连接MQTT...", "default"),
            MqttConnectionStatus.RECONNECTING: ("正在重新连接MQTT...", "default"),
            MqttConnectionStatus.FAILED: ("MQTT连接失败", "error")
        }
        
        # 查找对应的页签索引
        for idx, page_data in enumerate(tab_pages):
            if page_data['title'] == tab_title:
                # 更新状态指示器样式
                if idx < len(status_indicators):
                    status_indicators[idx].setStyleSheet(
                        self.parent.tab_ui_manager.get_status_style(status)
                    )
                    # 更新tooltip
                    status_indicators[idx].setToolTip(f"MQTT状态：{status_descriptions.get(status, '未知')}")
                
                # 检查状态是否真正变化
                if tab_title in self.last_mqtt_status and self.last_mqtt_status[tab_title] == status:
                    # 状态未变化，不显示提示
                    break
                
                # 更新最后状态记录
                self.last_mqtt_status[tab_title] = status
                
                # 只有当前活动页签才显示状态提示
                if self.parent.active_tab_index == idx:
                    if status in status_messages:
                        msg, msg_status = status_messages[status]
                        if self.parent.tooltip:
                            try:
                                # RECONNECTING 状态使用专用 dedupe_key，合并重复提示避免界面抖动
                                dedupe = "mqtt_reconnecting" if status == MqttConnectionStatus.RECONNECTING else None
                                self.parent.tooltip.show_tooltip(msg, status=msg_status, dedupe_key=dedupe)
                            except Exception as e:
                                global_logger.debug("MQTT status tooltip failed: %s", e)
                break
    
    def cleanup(self):
        try:
            self.async_task_manager.cleanup()
            self.last_mqtt_status.clear()
        except Exception:
            pass
