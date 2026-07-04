"""LogDisplayManager mixin: scroll_control."""

from __future__ import annotations

from PyQt6.QtGui import QTextCursor
from PyQt6.QtCore import QTimer
from utils.logger import global_logger
import json
import time


class ScrollControlMixin:
    """Split from log_display_manager for lazy import / maintainability."""

    def _scroll_to_bottom(self, log_text_edit, page_data):
        """
        滚动到日志底部
        
        Args:
            log_text_edit: 日志文本编辑器
            page_data: 页签数据字典
        """
        log_text_edit.verticalScrollBar().setValue(log_text_edit.verticalScrollBar().maximum())
        page_data['is_user_scrolled'] = False

    def _init_scrollbar_management(self, log_container, log_text_edit):
        """
        初始化滚动条管理（增强版：防止重复初始化）

        Args:
            log_container: 日志容器
            log_text_edit: 日志文本编辑器
        """
        # ✅ 检查是否已经初始化过，避免重复绑定事件
        if getattr(log_container, '_scrollbar_initialized', False):
            from utils.logger import global_logger
            global_logger.debug("滚动条管理已初始化，跳过重复初始化")
            return

        from PyQt6.QtCore import QTimer
        
        # 滚动条显隐相关初始化
        log_is_hovered = [False]
        log_auto_hide_timer = QTimer(log_container)
        log_auto_hide_timer.setSingleShot(True)
        log_auto_hide_timer.setInterval(1000)  # 1秒后自动隐藏
        
        # ✅ 保存定时器引用到log_container（便于后续清理）
        log_container._auto_hide_timer = log_auto_hide_timer
        
        # 显示滚动条（鼠标进入时）
        def show_scrollbars():
            try:
                # ✅ 修复：安全访问（不依赖sip模块）
                if log_text_edit is not None:
                    log_text_edit.verticalScrollBar().show()
                    log_text_edit.horizontalScrollBar().show()
            except (RuntimeError, AttributeError, Exception):
                pass  # 对象已删除或类型不匹配，静默忽略
        
        # 隐藏滚动条（如果合适）
        def hide_scrollbars_if_needed():
            if not log_is_hovered[0]:
                try:
                    # ✅ 修复：安全访问（不依赖sip模块，解决ModuleNotFoundError）
                    if log_text_edit is not None:
                        log_text_edit.verticalScrollBar().hide()
                        log_text_edit.horizontalScrollBar().hide()
                except (RuntimeError, AttributeError, Exception):
                    pass  # 对象已删除或类型不匹配，静默忽略
        
        # 保存QWidget类的原始事件处理方法
        original_enter_event = log_container.enterEvent
        original_leave_event = log_container.leaveEvent
        
        # 鼠标进入事件处理 - 绑定到log_container
        def log_enter_event(event):
            log_is_hovered[0] = True
            show_scrollbars()
            # 调用QWidget类的原始事件处理方法
            original_enter_event(event)
        
        # 鼠标离开事件处理 - 绑定到log_container
        def log_leave_event(event):
            log_is_hovered[0] = False
            log_auto_hide_timer.start()  # 启动自动隐藏定时器
            # 调用QWidget类的原始事件处理方法
            original_leave_event(event)
        
        # 自动隐藏定时器处理
        def on_auto_hide_timer_triggered():
            hide_scrollbars_if_needed()
        
        # 替换事件处理方法
        log_container.enterEvent = log_enter_event
        log_container.leaveEvent = log_leave_event
        
        # 连接信号
        log_auto_hide_timer.timeout.connect(on_auto_hide_timer_triggered)

        # 初始隐藏滚动条
        log_text_edit.verticalScrollBar().hide()
        log_text_edit.horizontalScrollBar().hide()

        # ✅ 标记滚动条管理已初始化，防止重复初始化
        log_container._scrollbar_initialized = True

    def _get_current_scroll_position(self, page_data):
        """
        获取当前滚动位置（格式切换后恢复用）。

        虚拟列表优先保存行锚点 (row, offset_px)；legacy 编辑器返回像素值。
        """
        try:
            if 'virtual_log_list' in page_data and page_data['virtual_log_list']:
                vl = page_data['virtual_log_list']
                anchor = vl.capture_scroll_anchor()
                if anchor is not None:
                    page_data['_saved_scroll_anchor'] = anchor
                    return (anchor.row, anchor.offset_px)
                if vl.scroll_area:
                    return vl.scroll_area.verticalScrollBar().value()
            elif 'log_editor' in page_data:
                editor = page_data['log_editor']
                if editor:
                    return editor.verticalScrollBar().value()
            return None
        except Exception as e:
            global_logger.debug(f"[LogDisplayManager] 获取滚动位置失败: {e}")
            return None

    def _restore_scroll_position(self, page_data, position):
        """
        恢复滚动位置（格式切换后调用）。

        position 可为 legacy 像素值，或虚拟列表 (row, offset_px) 元组。
        """
        if position is None:
            return
        try:
            from PyQt6.QtCore import QTimer

            saved_anchor = page_data.pop('_saved_scroll_anchor', None)

            def do_restore():
                try:
                    if 'virtual_log_list' in page_data and page_data.get('virtual_log_list'):
                        vl = page_data['virtual_log_list']
                        anchor = saved_anchor
                        if anchor is None and isinstance(position, (tuple, list)) and len(position) == 2:
                            anchor = position
                        if anchor is not None:
                            vl.restore_scroll_anchor(anchor)
                            return
                        if vl.scroll_area:
                            sb = vl.scroll_area.verticalScrollBar()
                            pixel = position if not isinstance(position, (tuple, list)) else position[0]
                            sb.setValue(min(int(pixel), sb.maximum()))
                            return
                    elif 'log_editor' in page_data:
                        editor = page_data['log_editor']
                        if editor:
                            sb = editor.verticalScrollBar()
                            pixel = position if not isinstance(position, (tuple, list)) else position[0]
                            sb.setValue(min(int(pixel), sb.maximum()))
                except Exception as e:
                    global_logger.debug(f"[LogDisplayManager] 恢复滚动位置执行失败: {e}")

            QTimer.singleShot(50, do_restore)
            if saved_anchor is not None or isinstance(position, (tuple, list)):
                QTimer.singleShot(200, do_restore)

        except Exception as e:
            global_logger.warning(f"[LogDisplayManager] 恢复滚动位置失败: {e}")
