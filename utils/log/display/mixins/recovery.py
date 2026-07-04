"""LogDisplayManager mixin: recovery."""

from __future__ import annotations

from PyQt6.QtGui import QTextCursor
from PyQt6.QtCore import QTimer
from utils.logger import global_logger
import json
import time


class RecoveryMixin:
    """Split from log_display_manager for lazy import / maintainability."""

    def _show_error_to_user(self, page_data, error_msg):
        """
        显示错误信息给用户

        Args:
            page_data: 页签数据字典
            error_msg: 错误消息
        """
        log_editor = page_data.get('log_editor')
        if not log_editor:
            return

        from components.log.qt_virtual_log_list import VirtualLogList

        if isinstance(log_editor, VirtualLogList):
            global_logger.error(
                f"日志显示异常（VirtualLogList 无法内嵌错误文案）: {error_msg}"
            )
            return

        user_msg = f"⚠️ 日志显示异常: {error_msg}\n💡 提示：尝试切换格式或清除日志"

        try:
            if hasattr(log_editor, 'set_text') and callable(log_editor.set_text):
                log_editor.set_text(user_msg)
            else:
                from utils.theme_palette import surface_primary
                error_html = (
                    f"<html><body style='color: #ff6b6b; font-family: Consolas; "
                    f"padding: 8px; background: {surface_primary()};'>{user_msg}</body></html>"
                )
                log_editor.setHtml(error_html)
        except Exception as display_error:
            global_logger.warning(f"显示错误信息失败: {display_error}")

    def _show_fatal_error(self, page_data, error_msg):
        """
        ✅ 新增：显示致命错误信息（最终保底措施）

        Args:
            page_data: 页签数据字典
            error_msg: 错误消息
        """
        try:
            log_editor = page_data.get('log_editor')
            if not log_editor:
                return

            from components.log.qt_virtual_log_list import VirtualLogList

            if isinstance(log_editor, VirtualLogList):
                global_logger.error(
                    f"[LogDisplayManager] 致命错误（VirtualLogList 无法展示）: {error_msg}"
                )
                return

            from utils.log.config import config
            from utils.theme_palette import surface_primary

            bg = surface_primary()
            muted = config.log_timestamp_color()
            body_text = config.color_text()
            fatal_html = f"""
            <html>
            <body style='color: #ff6b6b; font-family: Consolas; padding: 16px;
                       background: {bg}; text-align: center;'>
                <h2>⚠️ 日志显示系统异常</h2>
                <p>{error_msg}</p>
                <p style='color: {muted}; margin-top: 20px;'>建议操作：</p>
                <ul style='color: {body_text}; text-align: left;'>
                    <li>点击"🗑️"按钮清除所有日志</li>
                    <li>切换Plaintext/JSON格式</li>
                    <li>关闭当前页签后重新打开</li>
                    <li>如果问题持续存在，请重启应用</li>
                </ul>
            </body>
            </html>
            """

            if hasattr(log_editor, 'set_text') and callable(log_editor.set_text):
                log_editor.set_text(error_msg)  # 简化模式
            else:
                log_editor.setHtml(fatal_html)

        except Exception as e:
            global_logger.error(f"[LogDisplayManager] 显示致命错误失败: {e}")

    def _safe_release_editor(self, editor, page_data):
        """
        安全释放编辑器资源（完整流程）

        Args:
            editor: 要释放的编辑器对象
            page_data: 页签数据字典
        """
        from utils.logger import global_logger

        try:
            # 0. ✅ 新增：清理自动隐藏滚动条定时器（防止访问已删除的editor）
            log_container = page_data.get('log_container')
            if log_container and hasattr(log_container, '_scrollbar_initialized'):
                try:
                    # 尝试获取并停止自动隐藏定时器
                    auto_hide_timer = getattr(log_container, '_auto_hide_timer', None)
                    if auto_hide_timer:
                        try:
                            auto_hide_timer.stop()
                            auto_hide_timer.timeout.disconnect()
                        except (TypeError, RuntimeError):
                            pass  # 定时器可能已被删除或断开
                    # 清除初始化标记，允许后续重新初始化
                    if hasattr(log_container, '_scrollbar_initialized'):
                        delattr(log_container, '_scrollbar_initialized')
                except Exception as timer_error:
                    global_logger.debug(f"[LogDisplayManager] 清理滚动条定时器失败: {timer_error}")

            # 1. 清理统一滚动管理器
            if 'unified_scroll_manager' in page_data and page_data['unified_scroll_manager']:
                try:
                    page_data['unified_scroll_manager'].cleanup()
                except Exception:
                    pass
                page_data['unified_scroll_manager'] = None

            # 2. 拆除本页 LogEventManager 挂载的滚动条监听与自动滚动定时器（精确断开，避免误伤 VirtualScrollList 内部 valueChanged）
            if getattr(self, 'event_manager', None):
                self.event_manager.teardown_scrollbar_events(page_data)

            # 3. 清理 JSON 编辑器滚动连接引用
            if '_json_scroll_connection' in page_data:
                page_data['_json_scroll_connection'] = None

            # 4. 其余滚动相关连接交由 Qt 随 editor 销毁清理，不在此对 VirtualLogList.scroll_area 做无参 disconnect

            # 5. 隐藏编辑器
            editor.hide()

            # 6. 断开父对象关系
            editor.setParent(None)

            # 7. 标记延迟删除（Qt会在适当时机安全删除）
            editor.deleteLater()

        except Exception as e:
            global_logger.warning(f"释放旧编辑器失败: {e}")
