from PyQt6.QtCore import QObject, QEvent, Qt, QTimer
from utils.log.config import config  # ✅ 新增：导入配置（如果还没有的话）


class LogEventManager:
    """日志事件管理器，负责事件处理和信号连接"""

    def __init__(self, display_manager, parent=None, log_container_ui=None):
        """
        初始化事件管理器

        Args:
            display_manager: 日志显示管理器
            parent: 父对象
            log_container_ui: 可选，与工厂共用的 LogContainerUI（避免重复构造与设备下拉逻辑分叉）
        """
        self.display_manager = display_manager
        self.parent = parent
        self.log_container_ui = log_container_ui
        self.auto_scroll_timer = None
        self._json_scroll_connection = None  # 追踪JSON编辑器的滚动连接
        self._search_debounce_timer = None  # ✅ 新增：搜索防抖定时器

    def _log_ui(self):
        """设备下拉等方法所用的 UI 管理器（无注入时退回无状态实例）。"""
        if self.log_container_ui is not None:
            return self.log_container_ui
        from utils.log.ui.log_container_ui import LogContainerUI
        return LogContainerUI()

    def _disconnect_device_list_signals(self, page_data):
        """拆除本页签在 file_card_list 上挂载的设备列表更新槽（可重入）。"""
        bindings = page_data.pop('_log_device_signal_bindings', None)
        if not bindings:
            return
        for sig_obj, slot in bindings:
            try:
                sig_obj.disconnect(slot)
            except (TypeError, RuntimeError):
                pass
    
    def connect_signals(self, page_data, log_container):
        """
        连接所有信号
        
        Args:
            page_data: 页签数据字典
            log_container: 日志容器
        """
        # 连接过滤器下拉框信号
        if 'log_filter_combo' in page_data:
            page_data['log_filter_combo'].currentIndexChanged.connect(
                lambda index: self._on_log_filter_changed(page_data)
            )

        # 连接搜索框信号
        if 'search_box' in page_data:
            page_data['search_box'].textChanged.connect(
                lambda text: self._on_search_text_changed(text, page_data)
            )
        
        # 连接搜索清除按钮信号
        if 'search_clear_btn' in page_data:
            page_data['search_clear_btn'].clicked.connect(
                lambda: self._on_search_clear_btn_clicked(page_data)
            )
        
        # 连接清除日志按钮信号
        if 'clear_btn' in page_data:
            page_data['clear_btn'].clicked.connect(
                lambda: self._on_clear_btn_clicked(page_data)
            )
        
        # 连接滚动条信号和事件过滤器
        if 'log_text_edit' in page_data:
            self._setup_scrollbar_events(page_data, log_container)

        # 🆕 新增：连接设备列表变化信号到下拉菜单更新（逻辑闭环）
        self._connect_device_list_update_signal(page_data)

        # 🆕 新增：连接搜索过滤器下拉框变化信号
        if 'search_filter_combo' in page_data and page_data['search_filter_combo']:
            page_data['search_filter_combo'].currentIndexChanged.connect(
                lambda index: self._on_search_filter_changed(page_data)
            )

        if 'search_filter_reset_btn' in page_data and page_data['search_filter_reset_btn']:
            page_data['search_filter_reset_btn'].clicked.connect(
                lambda: self._on_search_filter_reset_clicked(page_data)
            )

        # 🆕 新增：延迟初始化下拉菜单（确保设备列表已加载完成）
        QTimer.singleShot(1000, lambda: self._initialize_search_filter_options(page_data))

        # 事件驱动刷新：TabLogsManager 写入后 emit → 主线程刷新当前页签（与 watchdog 定时器互补）
        from utils.log.log_refresh_bridge import (
            dispatch_log_refresh,
            ensure_log_refresh_bridge,
            is_global_bridge_connected,
            mark_global_bridge_connected,
            register_log_page_refresh,
        )

        bridge = ensure_log_refresh_bridge(log_container)
        if not is_global_bridge_connected():
            bridge.logs_changed.connect(
                dispatch_log_refresh,
                Qt.ConnectionType.QueuedConnection,
            )
            mark_global_bridge_connected()

        tab_title = page_data.get('title') or ''
        if tab_title:

            def _signal_refresh():
                if 'title' not in page_data:
                    return
                if not page_data.get('is_log_container_visible', False):
                    return
                if page_data.get('is_logging_paused'):
                    return
                try:
                    self.display_manager.update_log_display(page_data)
                except Exception:
                    pass

            register_log_page_refresh(tab_title, _signal_refresh)
            page_data['_log_refresh_bridge_title'] = tab_title

    def _connect_device_list_update_signal(self, page_data):
        """
        连接设备列表更新信号到搜索过滤器下拉菜单（完整版）

        当设备列表发生变化时，自动更新下拉菜单的devKey选项

        Args:
            page_data: 页签数据字典
        """
        self._disconnect_device_list_signals(page_data)
        try:
            from utils.logger import global_logger, debug_log
            main_window = page_data.get('main_window')

            if not main_window or not hasattr(main_window, 'left_container_manager'):
                debug_log("_connect_device_list_update_signal: main_window或left_container_manager不存在")
                return

            left_container_mgr = main_window.left_container_manager
            file_card_list = getattr(left_container_mgr, 'file_card_list', None)

            if not file_card_list:
                debug_log("_connect_device_list_update_signal: file_card_list为None")
                return

            # 单一槽引用，忽略各信号不同参数，便于 disconnect 对称
            if '_log_device_list_slot' not in page_data:
                pd = page_data

                def _device_list_slot(*_args, **_kwargs):
                    self._on_device_list_changed(pd)

                page_data['_log_device_list_slot'] = _device_list_slot
            slot = page_data['_log_device_list_slot']
            bindings = []

            if hasattr(file_card_list, 'data_changed'):
                file_card_list.data_changed.connect(slot)
                bindings.append((file_card_list.data_changed, slot))
                debug_log("✅ 已连接data_changed信号")

            if hasattr(file_card_list, 'files_updated'):
                file_card_list.files_updated.connect(slot)
                bindings.append((file_card_list.files_updated, slot))
                debug_log("✅ 已连接files_updated信号")

            if hasattr(file_card_list, 'file_clicked'):
                file_card_list.file_clicked.connect(slot)
                bindings.append((file_card_list.file_clicked, slot))
                debug_log("✅ 已连接file_clicked信号")

            if bindings:
                page_data['_log_device_signal_bindings'] = bindings

        except Exception as e:
            from utils.logger import global_logger
            global_logger.warning(f"连接设备列表更新信号失败: {e}")

    def _initialize_search_filter_options(self, page_data):
        """
        延迟初始化搜索过滤器选项

        在设备列表加载完成后更新下拉菜单，确保数据完整性

        Args:
            page_data: 页签数据字典
        """
        try:
            from utils.logger import debug_log

            if not page_data.get('search_filter_combo'):
                return

            ui_manager = self._log_ui()

            # 获取当前设备列表
            dev_keys = ui_manager._get_device_dev_keys(page_data)

            if dev_keys:
                # 有设备数据，更新下拉菜单
                ui_manager.update_search_filter_options(page_data)
                debug_log(f"✅ 下拉菜单初始化完成: {len(dev_keys)}个设备")
            else:
                # 无设备数据，按页签重试（最多3次），避免多页签共享 self 计数
                retries = page_data.get('_search_filter_init_retries') or 0
                if retries < 3:
                    retries += 1
                    page_data['_search_filter_init_retries'] = retries
                    QTimer.singleShot(
                        1000 * retries,
                        lambda: self._initialize_search_filter_options(page_data),
                    )
                    debug_log(f"下拉菜单初始化延迟: 第{retries}次重试")
                else:
                    # 无设备时下拉为空为正常情况，不再输出 WARNING
                    pass

        except Exception as e:
            from utils.logger import global_logger
            global_logger.warning(f"初始化搜索过滤器失败: {e}")

    def _on_search_filter_changed(self, page_data):
        """
        搜索过滤器（设备筛选）变化处理

        当用户在下拉菜单中选择不同设备时触发

        Args:
            page_data: 页签数据字典
        """
        try:
            search_filter_combo = page_data.get('search_filter_combo')
            if not search_filter_combo:
                return

            selected_text = search_filter_combo.currentText()

            # 获取显示文本常量
            from utils.log.ui.log_container_ui import LogContainerUI
            display_all_text = LogContainerUI.DISPLAY_ALL_DEVICES_TEXT

            if selected_text == display_all_text:
                page_data['current_search_filter'] = "全部"  # 内部值保持不变
            else:
                # 通过映射字典将设备名称转换为devKey（后端继续使用devKey）
                name_to_devkey = page_data.get('device_name_to_devkey', {})
                dev_key = name_to_devkey.get(selected_text, selected_text)  # 兜底：如果找不到则使用原文
                page_data['current_search_filter'] = dev_key

            from utils.logger import debug_log
            debug_log(f"🔍 设备筛选器变更: {selected_text} → {page_data['current_search_filter']}")

            # 触发日志显示更新（重新应用筛选条件）
            self.display_manager.update_log_display(page_data)

            self._log_ui().update_search_filter_reset_btn_visibility(page_data)

        except Exception as e:
            from utils.logger import global_logger
            global_logger.warning(f"处理设备筛选器变化失败: {e}")

    def _on_search_filter_reset_clicked(self, page_data):
        """设备筛选重置为「全部设备」，复用下拉 currentIndexChanged 逻辑。"""
        try:
            combo = page_data.get('search_filter_combo')
            if not combo:
                return
            display_all = self._log_ui().DISPLAY_ALL_DEVICES_TEXT
            if combo.currentText() == display_all:
                return
            combo.setCurrentIndex(0)
        except Exception as e:
            from utils.logger import global_logger
            global_logger.warning(f"重置设备筛选失败: {e}")

    def _on_device_list_changed(self, page_data):
        """
        设备列表变化回调处理

        Args:
            page_data: 页签数据字典
        """
        try:
            self._log_ui().update_search_filter_options(page_data)
        except Exception as e:
            from utils.logger import global_logger
            global_logger.warning(f"处理设备列表变化失败: {e}")

    def disconnect_signals(self, page_data):
        """
        断开所有信号（✅ 增强版：覆盖所有可能的信号连接）
        
        Args:
            page_data: 页签数据字典
        """
        if 'log_filter_combo' in page_data and page_data['log_filter_combo'] is not None:
            try:
                page_data['log_filter_combo'].currentIndexChanged.disconnect()
            except TypeError:
                pass
        
        if 'search_box' in page_data and page_data['search_box'] is not None:
            try:
                page_data['search_box'].textChanged.disconnect()
            except TypeError:
                pass
        
        if 'search_clear_btn' in page_data and page_data['search_clear_btn'] is not None:
            try:
                page_data['search_clear_btn'].clicked.disconnect()
            except TypeError:
                pass
        
        if 'clear_btn' in page_data and page_data['clear_btn'] is not None:
            try:
                page_data['clear_btn'].clicked.disconnect()
            except TypeError:
                pass

        if 'search_filter_combo' in page_data and page_data['search_filter_combo'] is not None:
            try:
                page_data['search_filter_combo'].currentIndexChanged.disconnect()
            except TypeError:
                pass

        if 'search_filter_reset_btn' in page_data and page_data['search_filter_reset_btn'] is not None:
            try:
                page_data['search_filter_reset_btn'].clicked.disconnect()
            except TypeError:
                pass

        self._disconnect_device_list_signals(page_data)
        page_data.pop('_log_device_list_slot', None)

        self.teardown_scrollbar_events(page_data)

        # ✅ 新增：断开JSON编辑器的特殊信号（防止内存泄漏）
        log_editor = page_data.get('log_editor')
        if log_editor and hasattr(log_editor, 'json_editor'):
            try:
                # 断开textChanged信号（JsonEditorWidget内部连接）
                log_editor.json_editor.textChanged.disconnect()
            except (TypeError, RuntimeError):
                pass
            try:
                # 断开滚动条valueChanged信号
                log_editor.json_editor.verticalScrollBar().valueChanged.disconnect()
            except (TypeError, RuntimeError):
                pass
            try:
                # 断开水平滚动条信号
                log_editor.json_editor.horizontalScrollBar().valueChanged.disconnect()
            except (TypeError, RuntimeError):
                pass
        
        # ✅ 新增：清理统一滚动管理器
        if 'unified_scroll_manager' in page_data and page_data['unified_scroll_manager']:
            try:
                page_data['unified_scroll_manager'].stop()
            except Exception:
                pass

        try:
            from utils.log.log_refresh_bridge import unregister_log_page_refresh

            t = page_data.pop('_log_refresh_bridge_title', None) or page_data.get('title')
            if t:
                unregister_log_page_refresh(t)
        except Exception:
            pass

    def _on_log_filter_changed(self, page_data):
        """
        日志类型过滤器变化处理
        
        Args:
            page_data: 页签数据字典
        """
        if 'log_filter_combo' in page_data:
            page_data['current_log_type'] = page_data['log_filter_combo'].currentText()
            self.display_manager.update_log_display(page_data)
    
    def _on_search_text_changed(self, text, page_data):
        """
        搜索框文本变化处理（✅ 性能优化：添加300ms防抖机制）

        Args:
            text: 搜索文本
            page_data: 页签数据字典
        """
        page_data['current_search_keyword'] = text.lower()

        # 显示/隐藏搜索清除按钮
        search_clear_btn = page_data.get('search_clear_btn')
        if search_clear_btn:
            search_clear_btn.setVisible(bool(text.strip()))

        # ✅ 性能优化：防抖（间隔与 JSON 搜索高亮共用配置）
        if self._search_debounce_timer:
            self._search_debounce_timer.stop()
        else:
            self._search_debounce_timer = QTimer()
            self._search_debounce_timer.setSingleShot(True)
            self._search_debounce_timer.setInterval(config.SEARCH_DEBOUNCE_MS)

        # 断旧连新（避免重复连接）
        try:
            self._search_debounce_timer.timeout.disconnect()
        except (TypeError, RuntimeError):
            pass  # 可能尚未连接或已断开

        self._search_debounce_timer.timeout.connect(
            lambda: self.display_manager.update_log_display(page_data)
        )
        self._search_debounce_timer.start()
    
    def _on_search_clear_btn_clicked(self, page_data):
        """
        搜索清除按钮点击处理
        
        Args:
            page_data: 页签数据字典
        """
        try:
            # 清空搜索框
            search_box = page_data.get('search_box')
            if search_box:
                search_box.clear()
            
            # 隐藏搜索清除按钮
            search_clear_btn = page_data.get('search_clear_btn')
            if search_clear_btn:
                search_clear_btn.setVisible(False)
            
            # 重置搜索关键词并触发日志更新
            page_data['current_search_keyword'] = ""

            virtual_list = page_data.get('virtual_log_list')
            if virtual_list is not None and hasattr(virtual_list, 'set_search_keyword'):
                virtual_list.set_search_keyword("")
            else:
                log_editor = page_data.get('log_editor')
                if log_editor and hasattr(log_editor, 'highlighter') and log_editor.highlighter:
                    log_editor.highlighter.set_search_keyword("")

            self.display_manager.update_log_display(page_data)
            
            # 记录操作日志
            from utils.logger import global_logger
            global_logger.info(f"清空日志搜索: {page_data.get('title', 'Unknown')}")
        except Exception as e:
            # 记录错误日志
            from utils.logger import global_logger
            global_logger.error(f"执行清空搜索操作失败: {e}", exc_info=True)
            # 显示错误提示
            if hasattr(self.parent, 'tooltip') and self.parent.tooltip:
                self.parent.tooltip.show_tooltip(f"执行清空搜索操作失败: {str(e)}", status="error")
    
    def _on_clear_btn_clicked(self, page_data):
        """
        清除日志按钮点击处理
        
        Args:
            page_data: 页签数据字典
        """
        try:
            # 获取当前页签标题
            tab_title = page_data['title']

            # 清除当前页签的日志
            from utils.mqtt.mqtt_message_handler import global_tab_logs_manager
            global_tab_logs_manager.clear_logs(tab_title)

            # 设置日志清除标志，触发下次全量更新
            page_data['logs_cleared'] = True

            self.display_manager.update_log_display(page_data)

            # 重置日志清除标志（避免持续触发全量更新）
            page_data['logs_cleared'] = False
            
            # ✅ 更新日志数量标签为0
            log_count_label = page_data.get('log_count_label')
            if log_count_label:
                log_count_label.setText("日志: 0条")
            
            # 记录操作日志
            from utils.logger import global_logger
            global_logger.info(f"清除日志: {tab_title}")
        except Exception as e:
            # 记录错误日志
            from utils.logger import global_logger
            global_logger.error(f"执行清空日志操作失败: {e}", exc_info=True)
            # 显示错误提示
            if hasattr(self.parent, 'tooltip') and self.parent.tooltip:
                self.parent.tooltip.show_tooltip(f"执行清空日志操作失败: {str(e)}", status="error")

    def teardown_scrollbar_events(self, page_data):
        """拆除本页签的滚动条监听、事件过滤与自动滚动定时器（精确断开，避免误伤其他槽函数）。"""
        conn = page_data.pop('_log_scroll_value_connection', None)
        if conn is not None:
            try:
                QObject.disconnect(conn)
            except (TypeError, RuntimeError):
                pass
        conn_a = page_data.pop('_log_scroll_action_connection', None)
        if conn_a is not None:
            try:
                QObject.disconnect(conn_a)
            except (TypeError, RuntimeError):
                pass
        conn_t = page_data.pop('_auto_scroll_timeout_connection', None)
        if conn_t is not None:
            try:
                QObject.disconnect(conn_t)
            except (TypeError, RuntimeError):
                pass

        t = page_data.get('auto_scroll_timer')
        if t is not None:
            try:
                t.stop()
            except RuntimeError:
                pass
            try:
                t.deleteLater()
            except RuntimeError:
                pass
            page_data['auto_scroll_timer'] = None
            if getattr(self, 'auto_scroll_timer', None) is t:
                self.auto_scroll_timer = None

        surface = page_data.get('log_text_edit')
        flt = page_data.get('log_event_filter')
        if surface is not None and flt is not None:
            try:
                surface.removeEventFilter(flt)
            except Exception:
                pass
        page_data['log_event_filter'] = None

    def _setup_scrollbar_events(self, page_data, log_container):
        """
        设置滚动条事件
        
        Args:
            page_data: 页签数据字典
            log_container: 日志容器
        """
        self.teardown_scrollbar_events(page_data)

        log_surface = page_data.get('log_text_edit')
        if not log_surface or not hasattr(log_surface, 'verticalScrollBar'):
            return

        auto_scroll_timer = QTimer(log_container)
        auto_scroll_timer.setSingleShot(True)
        auto_scroll_timer.setInterval(config.AUTO_SCROLL_DELAY)
        page_data['auto_scroll_timer'] = auto_scroll_timer
        self.auto_scroll_timer = auto_scroll_timer  # 兼容仅调用 cleanup() 的旧路径

        def on_scroll_value_changed(value):
            if page_data.get("_log_scroll_programmatic"):
                return
            max_value = log_surface.verticalScrollBar().maximum()
            slack = getattr(config, "SCROLL_BOTTOM_SLACK_PX", 5)
            if value < max_value - slack:
                page_data["is_user_scrolled"] = True
                timer = page_data.get("auto_scroll_timer")
                if timer:
                    try:
                        timer.stop()
                    except RuntimeError:
                        pass
            else:
                page_data["is_user_scrolled"] = False
                if not page_data["is_log_focused"]:
                    timer = page_data.get("auto_scroll_timer")
                    if timer:
                        try:
                            timer.start()
                        except RuntimeError:
                            pass

        def on_scrollbar_action_triggered(_action):
            """用户拖动滚动条时取消日志高亮合帧，优先保证滚动响应。"""
            if page_data.get("_log_scroll_programmatic"):
                return
            virtual_list = page_data.get("virtual_log_list")
            if virtual_list is not None and hasattr(virtual_list, "_hl_scheduler"):
                try:
                    virtual_list._hl_scheduler.cancel()
                except RuntimeError:
                    pass

        def on_auto_scroll_timer_triggered():
            try:
                log_surface.verticalScrollBar().setValue(
                    log_surface.verticalScrollBar().maximum()
                )
                page_data['is_user_scrolled'] = False
            except RuntimeError:
                pass

        page_data['_log_scroll_value_connection'] = (
            log_surface.verticalScrollBar().valueChanged.connect(on_scroll_value_changed)
        )
        page_data['_log_scroll_action_connection'] = (
            log_surface.verticalScrollBar().actionTriggered.connect(on_scrollbar_action_triggered)
        )
        page_data['_auto_scroll_timeout_connection'] = auto_scroll_timer.timeout.connect(
            on_auto_scroll_timer_triggered
        )

        class LogEventFilter(QObject):
            def __init__(self, page_data_ref):
                super().__init__()
                self.page_data = page_data_ref

            def _timer(self):
                return self.page_data.get('auto_scroll_timer')

            def eventFilter(self, obj, event):
                timer = self._timer()
                if event.type() == QEvent.Type.FocusIn:
                    if timer:
                        try:
                            timer.stop()
                        except RuntimeError:
                            pass
                    self.page_data['is_log_focused'] = True
                elif event.type() == QEvent.Type.FocusOut:
                    if timer:
                        try:
                            timer.start()
                        except RuntimeError:
                            pass
                    self.page_data['is_log_focused'] = False
                return False

        log_event_filter = LogEventFilter(page_data)
        log_surface.installEventFilter(log_event_filter)
        page_data['log_event_filter'] = log_event_filter
    
    def cleanup(self):
        """
        清理资源（增强版，防止内存泄漏）
        """
        from utils.logger import global_logger

        try:
            global_logger.debug("开始清理日志事件管理器资源")

            # 清理自动滚动定时器
            if self.auto_scroll_timer:
                try:
                    self.auto_scroll_timer.stop()
                    try:
                        self.auto_scroll_timer.timeout.disconnect()
                    except (TypeError, RuntimeError):
                        pass  # 可能已经断开或已销毁
                except (RuntimeError, Exception) as e:
                    global_logger.warning(f"停止自动滚动定时器失败: {e}")
                finally:
                    try:
                        self.auto_scroll_timer.deleteLater()
                    except (RuntimeError, Exception):
                        pass  # 对象可能已被GC
                self.auto_scroll_timer = None

            # ✅ 清理JSON编辑器的滚动连接（新增）
            if self._json_scroll_connection:
                try:
                    self._json_scroll_connection.disconnect()
                except (TypeError, RuntimeError):
                    pass  # 可能已经断开或已销毁
                self._json_scroll_connection = None

            # ✅ 清理搜索防抖定时器（新增）
            if self._search_debounce_timer:
                try:
                    self._search_debounce_timer.stop()
                    try:
                        self._search_debounce_timer.timeout.disconnect()
                    except (TypeError, RuntimeError):
                        pass  # 可能已经断开或已销毁
                except (RuntimeError, Exception) as e:
                    global_logger.warning(f"停止搜索防抖定时器失败: {e}")
                finally:
                    try:
                        self._search_debounce_timer.deleteLater()
                    except (RuntimeError, Exception):
                        pass  # 对象可能已被GC
                    self._search_debounce_timer = None

            # 清理事件过滤器引用
            if hasattr(self, '_event_filter'):
                self._event_filter = None

            # 断开对其他管理器的引用（避免循环引用）
            if self.display_manager:
                self.display_manager = None

            if self.parent:
                self.parent = None

            global_logger.debug("日志事件管理器资源清理完成")
        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f"清理日志事件管理器资源时发生异常: {e}", exc_info=True)