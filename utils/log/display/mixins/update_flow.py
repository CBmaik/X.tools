"""LogDisplayManager mixin: update_flow."""

from __future__ import annotations

from PyQt6.QtGui import QTextCursor
from PyQt6.QtCore import QTimer
from utils.logger import global_logger
import json
import time


class UpdateFlowMixin:
    """Split from log_display_manager for lazy import / maintainability."""

    def _sync_hot_path_filter_cache(
        self,
        page_data,
        raw_count,
        current_version,
        filter_type,
        search_keyword,
        dev_key_filter,
        virtual_list,
    ) -> None:
        """热路径 append 后同步筛选增量缓存，使下帧可走 _try_incremental_filter_merge。"""
        try:
            items = list(virtual_list.items)
        except Exception:
            return
        char_total = sum(
            len(x.get("message", "") or "")
            for x in items
            if isinstance(x.get("message"), str)
        )
        self._seed_log_filter_cache(
            page_data,
            raw_count,
            current_version,
            filter_type,
            search_keyword,
            dev_key_filter,
            items,
            char_total,
        )
        page_data["_vlog_filtered_char_total"] = char_total

    def _try_update_log_display_tail_hot_path(
        self,
        page_data,
        log_container,
        tab_title,
        logs_mgr,
        *,
        current_version,
        raw_count,
    ):
        """backing 纯追加时：尾部持锁拷贝 + 筛选 + VirtualLogList.append_items。

        支持：类型筛选、搜索关键词、devKey（无 structural 变更时走增量）。
        """
        from utils.log.config import config

        if page_data.get('logs_cleared', False):
            return False
        if page_data.get('error_recovery_timer') is not None:
            return False
        if not log_container:
            return False

        LOG_TYPE_ALL = config.LOG_TYPE_ALL
        filter_type = page_data['current_log_type']
        search_keyword = page_data.get('current_search_keyword') or ''
        dev_key_filter = page_data.get('current_search_filter', '全部')
        if filter_type not in (LOG_TYPE_ALL, '发布日志', '订阅日志'):
            return False

        last_raw = page_data.get('last_raw_log_count')
        last_disp = page_data.get('last_log_count', 0)
        if last_raw is None or last_disp <= 0:
            return False
        if raw_count <= last_raw:
            return False

        MAX_LOGS = config.MAX_LOGS
        if raw_count > MAX_LOGS:
            return False

        try:
            self._init_virtual_log_list(page_data, log_container)
        except Exception:
            return False

        virtual_list = page_data.get('virtual_log_list')
        if not virtual_list:
            return False
        try:
            n_items = len(virtual_list.items)
        except Exception:
            return False
        if n_items != last_disp:
            return False

        tail, ver_snap, n_snap = logs_mgr.get_logs_since(tab_title, last_raw)
        if ver_snap != current_version or n_snap != raw_count:
            return False
        if len(tail) != raw_count - last_raw:
            return False

        append_items, tail_char_delta = self._filter_logs_and_message_char_total(
            tail, filter_type, search_keyword, dev_key_filter
        )
        unfiltered_all = (
            filter_type == LOG_TYPE_ALL
            and not search_keyword.strip()
            and dev_key_filter == '全部'
        )
        if not append_items:
            page_data['last_raw_log_count'] = raw_count
            page_data['last_log_version'] = current_version
            self._sync_hot_path_filter_cache(
                page_data,
                raw_count,
                current_version,
                filter_type,
                search_keyword,
                dev_key_filter,
                virtual_list,
            )
            return True

        disp_total = min(last_disp + len(append_items), MAX_LOGS)
        if unfiltered_all:
            expected = min(raw_count, MAX_LOGS)
            if disp_total != expected:
                return False
        elif disp_total <= last_disp:
            return False

        prev_chars = page_data.get('_vlog_filtered_char_total')
        if prev_chars is None:
            if not self._virtual_hot_path_eligible_by_count(disp_total, 0):
                return False
        else:
            if not self._should_use_virtual_scrolling(
                disp_total, int(prev_chars) + int(tail_char_delta)
            ):
                return False

        search_kw = page_data['current_search_keyword']
        try:
            self._update_log_display_virtual(
                page_data,
                [],
                log_container,
                search_kw,
                current_version=ver_snap,
                pending_format_refresh=False,
                saved_scroll_position=None,
                incremental_tail=append_items,
                incremental_display_total=disp_total,
            )
        except Exception:
            return False
        page_data['last_raw_log_count'] = raw_count
        self._sync_hot_path_filter_cache(
            page_data,
            raw_count,
            current_version,
            filter_type,
            search_keyword,
            dev_key_filter,
            virtual_list,
        )
        return True

    def _finalize_successful_log_refresh(self, page_data):
        """成功刷新后拆除恢复定时器，避免常驻引用阻塞空转早退。"""
        ert = page_data.get('error_recovery_timer')
        if ert is not None:
            try:
                ert.stop()
                ert.timeout.disconnect()
                ert.deleteLater()
            except (TypeError, RuntimeError):
                pass
            page_data['error_recovery_timer'] = None
        page_data['error_retry_count'] = 0

    def _log_append_chunk_limit(self, page_data) -> int:
        from utils.log.config import config as _cfg
        from utils.log.log_burst_controller import LogBurstController

        default = max(1, int(getattr(_cfg, "LOG_UI_MAX_APPEND_PER_TICK", 80) or 80))
        try:
            from utils.system_metrics import global_system_metrics

            default = global_system_metrics.ui_log_append_chunk_limit(default)
        except Exception:
            pass
        return LogBurstController.append_chunk_limit(page_data, default)

    def _take_append_chunk(self, page_data, items: list) -> list:
        """单次 UI 刷新最多 append N 条，余量写入 backlog 下一帧 drain。"""
        if not items:
            return []
        limit = self._log_append_chunk_limit(page_data)
        if len(items) <= limit:
            return items
        rest = items[limit:]
        backlog = page_data.get("_log_append_backlog")
        if backlog:
            merged = list(backlog) + rest
        else:
            merged = rest
        from utils.log.config import config as _cfg

        max_backlog = int(getattr(_cfg, "MAX_LOGS", 1000) or 1000)
        if len(merged) > max_backlog:
            merged = merged[-max_backlog:]
        page_data["_log_append_backlog"] = merged
        return items[:limit]

    def _schedule_log_append_backlog_drain(self, page_data) -> None:
        if not page_data.get("_log_append_backlog"):
            return
        if page_data.get("_log_backlog_drain_scheduled"):
            return
        page_data["_log_backlog_drain_scheduled"] = True
        from PyQt6.QtCore import QTimer

        def _drain():
            page_data["_log_backlog_drain_scheduled"] = False
            try:
                self._drain_log_append_backlog(page_data)
            except Exception:
                pass

        QTimer.singleShot(0, _drain)

    def _drain_log_append_backlog(self, page_data) -> None:
        if not page_data.get("is_log_container_visible"):
            page_data.pop("_log_append_backlog", None)
            return
        backlog = page_data.get("_log_append_backlog")
        if not backlog:
            return
        chunk = self._take_append_chunk(page_data, list(backlog))
        if not chunk:
            return
        from utils.mqtt.mqtt_message_handler import global_tab_logs_manager
        from utils.log.config import config as _cfg

        tab_title = page_data.get("title")
        log_container = page_data.get("log_container") or page_data.get("log_container_widget")
        if not tab_title or not log_container:
            return
        ver, raw_count = global_tab_logs_manager.get_version_and_log_count(tab_title)
        disp_total = min(int(raw_count), _cfg.MAX_LOGS)
        search_kw = page_data.get("current_search_keyword", "")
        try:
            self._update_log_display_virtual(
                page_data,
                [],
                log_container,
                search_kw,
                current_version=ver,
                incremental_tail=chunk,
                incremental_display_total=disp_total,
            )
        except Exception:
            undone = chunk + list(page_data.get("_log_append_backlog") or [])
            page_data["_log_append_backlog"] = undone
            return
        if page_data.get("_log_append_backlog"):
            self._schedule_log_append_backlog_drain(page_data)

    def _maybe_schedule_log_backlog(self, page_data) -> None:
        if page_data.get("_log_append_backlog"):
            self._schedule_log_append_backlog_drain(page_data)

    def update_log_display(self, page_data):
        """
        更新日志显示

        Args:
            page_data: 页签数据字典

        Returns:
            bool: 是否执行了完整显示同步（含虚拟路径）；定时器据此决定是否调整 EWMA 间隔。
        """
        try:
            # 检查容器是否显示，只有显示时才执行更新
            if not page_data.get('is_log_container_visible', False):
                return False

            if page_data.get('_log_refresh_inflight'):
                page_data['_log_refresh_pending'] = True
                return False
            page_data['_log_refresh_inflight'] = True

            from utils.mqtt.mqtt_message_handler import global_tab_logs_manager
            from utils.log.config import config
            from utils.log.log_burst_controller import LogBurstController

            tab_title = page_data['title']
            current_version, raw_snapshot_len = global_tab_logs_manager.get_version_and_log_count(
                tab_title
            )
            prev_raw = page_data.get('last_raw_log_count')
            if prev_raw is not None and raw_snapshot_len > prev_raw:
                LogBurstController.note_ingest(
                    tab_title, raw_snapshot_len - prev_raw, page_data
                )

            if self._should_skip_unchanged_log_tick(page_data, tab_title, global_tab_logs_manager):
                return False

            saved_scroll_position = page_data.pop('_saved_scroll_position', None)

            log_container = page_data.get('log_container')
            if not log_container:
                log_container = page_data.get('log_container_widget')
            if not log_container:
                global_logger.warning("[LogDisplayManager] log_container未找到，尝试从page_data推断")
                # 尝试从toolbar的父widget获取
                toolbar = page_data.get('toolbar')
                if toolbar:
                    log_container = toolbar.parent()

            # ✅ 新增：版本号机制（彻底解决增量更新边界Bug）
            last_version = page_data.get('last_log_version', 0)
            version_changed = (current_version != last_version)

            # 无筛选热路径：尾部持锁拷贝 + append_items（失败则全量 get_logs）
            if self._try_update_log_display_tail_hot_path(
                page_data,
                log_container,
                tab_title,
                global_tab_logs_manager,
                current_version=current_version,
                raw_count=raw_snapshot_len,
            ):
                self._finalize_successful_log_refresh(page_data)
                self._maybe_schedule_log_backlog(page_data)
                return True

            if self._structural_filter_dimensions_changed(page_data):
                self._invalidate_log_filter_cache(page_data)

            prev_raw_snapshot = page_data.get('last_raw_log_count')

            # 从页签日志管理器获取当前页签的日志
            logs_full = global_tab_logs_manager.get_logs(tab_title)
            full_len = len(logs_full)
            page_data['last_raw_log_count'] = full_len

            # ✅ 使用配置文件中的最大日志数量限制
            MAX_LOGS = config.MAX_LOGS
            truncated = False
            if full_len > MAX_LOGS:
                logs_to_display = logs_full[-MAX_LOGS:]
                truncated = True
                self._invalidate_log_filter_cache(page_data)
            else:
                logs_to_display = logs_full

            filter_type = page_data['current_log_type']
            search_keyword = page_data['current_search_keyword']
            dev_key_filter = page_data.get('current_search_filter', '全部')  # 🆕 新增：获取devKey筛选条件

            # 全量同步路径：筛选 + 格式化下沉到后台 worker（主线程仅 apply diff）。
            # facade 内部带 stale filter_id 守卫，过期结果自动丢弃。
            virtual_list = page_data.get("virtual_log_list") or page_data.get("log_editor")
            if virtual_list is not None and hasattr(virtual_list, "submit_format_filter"):
                virtual_list.submit_format_filter(
                    logs_full, filter_type, dev_key_filter, search_keyword
                )
                # worker 异步回 apply；不再主线程 filter+set_items
                self._finalize_successful_log_refresh(page_data)
                self._maybe_schedule_log_backlog(page_data)
                return True

            # 回退：worker 不可用时走原主线程 filter+set_items 路径
            inc_merge = self._try_incremental_filter_merge(
                page_data,
                logs_full,
                prev_raw_snapshot,
                truncated,
                filter_type,
                search_keyword,
                dev_key_filter,
                current_version,
                full_len,
            )
            if inc_merge is not None:
                filtered_logs, filtered_char_total = inc_merge
            else:
                filtered_logs, filtered_char_total = self._filter_logs_and_message_char_total(
                    logs_to_display, filter_type, search_keyword, dev_key_filter
                )
                self._seed_log_filter_cache(
                    page_data,
                    full_len,
                    current_version,
                    filter_type,
                    search_keyword,
                    dev_key_filter,
                    filtered_logs,
                    filtered_char_total,
                )

            page_data['_vlog_filtered_char_total'] = filtered_char_total

            self._update_log_display_virtual(
                page_data,
                filtered_logs,
                log_container,
                search_keyword,
                current_version,
                saved_scroll_position=saved_scroll_position,
            )
            self._finalize_successful_log_refresh(page_data)
            self._maybe_schedule_log_backlog(page_data)
            return True
        except Exception as e:
            # ✅ 增强错误处理：记录详细上下文信息
            # 注意：global_logger和QTimer已在文件顶部全局导入，无需局部导入
            from utils.log.config import config

            # 收集错误上下文（便于调试）- 使用安全的变量访问
            error_context = {
                'page_title': page_data.get('title', 'unknown'),
                'log_count_before': len(logs_to_display) if 'logs_to_display' in locals() else 'N/A',
                'filtered_count': len(filtered_logs) if 'filtered_logs' in locals() else 'N/A',
                'filter_type': filter_type if 'filter_type' in locals() else 'N/A',
                'search_keyword': search_keyword if 'search_keyword' in locals() else 'N/A',
                'editor_type': type(log_editor).__name__ if 'log_editor' in locals() and log_editor else 'None'
            }

            global_logger.error(
                f"更新日志显示失败",
                extra=error_context,
                exc_info=True  # 包含完整的堆栈跟踪
            )

            # 显示用户友好错误提示
            self._show_error_to_user(page_data, str(e))

            # ✅ 增强恢复机制：指数退避重试
            retry_count = page_data.get('error_retry_count', 0)
            if retry_count < config.ERROR_MAX_RETRIES:
                delay = config.ERROR_RETRY_BASE_DELAY * (config.ERROR_RETRY_BACKOFF_MULTIPLIER ** retry_count)
                page_data['error_retry_count'] = retry_count + 1

                # 清理之前的恢复定时器（如果有）
                old_timer = page_data.get('error_recovery_timer')
                if old_timer:
                    try:
                        old_timer.stop()
                        old_timer.timeout.disconnect()
                        old_timer.deleteLater()
                    except (TypeError, RuntimeError):
                        pass

                # 创建新的恢复定时器
                recovery_timer = QTimer()
                recovery_timer.setSingleShot(True)
                recovery_timer.setInterval(delay)
                recovery_timer.timeout.connect(lambda: self.update_log_display(page_data))
                recovery_timer.start()

                page_data['error_recovery_timer'] = recovery_timer
                global_logger.info(f"将在{delay}ms后自动重试 (第{retry_count+1}/{config.ERROR_MAX_RETRIES}次)")
            else:
                # 达到最大重试次数，重置计数器等待下次触发
                page_data['error_retry_count'] = 0
                global_logger.warning("已达到最大重试次数(3次)，需要用户干预或下次更新时自动重试")
            return False
        finally:
            if page_data.get('_log_refresh_inflight'):
                page_data['_log_refresh_inflight'] = False
                if page_data.pop('_log_refresh_pending', False):
                    from utils.log.log_refresh_coordinator import schedule_pending_refresh

                    schedule_pending_refresh(page_data, self)
