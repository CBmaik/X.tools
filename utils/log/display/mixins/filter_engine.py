"""LogDisplayManager mixin: filter_engine."""

from __future__ import annotations

from PyQt6.QtGui import QTextCursor
from PyQt6.QtCore import QTimer
from utils.logger import global_logger
import json
import time


class FilterEngineMixin:
    """Split from log_display_manager for lazy import / maintainability."""

    def _should_use_virtual_scrolling(self, log_count, total_chars=0):
        """Tab 日志区始终使用 VirtualLogList。"""
        from utils.log.config import config

        return bool(getattr(config, "ALWAYS_VIRTUAL_TAB_LOG", True))

    def _structural_filter_dimensions_changed(self, page_data):
        """筛选维度变化（尚未知新条数时用于使筛选增量缓存失效）。"""
        return (
            page_data['current_log_type'] != page_data.get('last_log_type')
            or page_data['current_search_keyword'] != page_data.get('last_search_keyword')
            or page_data.get('current_search_filter', '全部') != page_data.get('last_dev_key_filter', '全部')
            or page_data.get('logs_cleared', False)
        )

    def _structural_log_state_changed(self, page_data, current_log_count):
        """与 backing version 无关、须全量重绑 UI 数据的条件。"""
        return (
            current_log_count < page_data.get('last_log_count', 0)
            or page_data['current_log_type'] != page_data.get('last_log_type')
            or page_data['current_search_keyword'] != page_data.get('last_search_keyword')
            or page_data.get('current_search_filter', '全部') != page_data.get('last_dev_key_filter', '全部')
            or page_data.get('last_log_count', 0) == 0
            or page_data.get('logs_cleared', False)
        )

    def _virtual_list_needs_full_set_items(
        self, page_data, version_changed, current_log_count, last_log_count, pending_format_refresh=False
    ):
        """虚拟列表：区分「须 set_items」与「仅版本递增 + 筛选结果条数增加 → append」。"""
        if page_data.get("_log_force_resync"):
            return True
        structural = self._structural_log_state_changed(page_data, current_log_count)
        append_by_version = (
            version_changed
            and not structural
            and current_log_count > last_log_count
        )
        if append_by_version:
            return False
        return version_changed or structural

    def _filter_logs_and_message_char_total(
        self, logs, filter_type, search_keyword, dev_key_filter='全部'
    ):
        """
        单次遍历：类型 / 关键词 / devKey 筛选，并累计筛选结果的 message 字符数（供虚拟阈值判断）。

        关键词匹配优先使用 log['message_lower']（入队时写入），缺失时回退并回填以降低后续刷新成本。
        """
        if not logs:
            return [], 0

        search_lower = search_keyword.lower() if search_keyword else ''
        filtered = []
        char_total = 0

        for log in logs:
            if filter_type == "发布日志" and log['type'] != 'publish':
                continue
            if filter_type == "订阅日志" and log['type'] != 'subscribe':
                continue

            if search_lower:
                ml = log.get('message_lower')
                if ml is None:
                    msg = log.get('message', '')
                    ml = (
                        msg.lower()
                        if isinstance(msg, str)
                        else (str(msg).lower() if msg is not None else '')
                    )
                    log['message_lower'] = ml
                if search_lower not in ml:
                    continue

            if dev_key_filter != '全部':
                log_dev_key = self._extract_dev_key_from_log(log)
                if log_dev_key != dev_key_filter:
                    continue

            filtered.append(log)
            msg = log.get('message', '')
            if isinstance(msg, str):
                char_total += len(msg)

        return filtered, char_total

    def _extract_dev_key_from_log(self, log):
        """
        从日志消息中提取devKey

        Args:
            log: 日志字典，包含'message'字段（JSON字符串）

        Returns:
            str: 提取到的devKey值，如果未找到则返回空字符串
        """
        if 'dev_key_cached' in log:
            return log['dev_key_cached']

        out = ''
        try:
            import json

            message = log.get('message', '')
            if not message or not isinstance(message, str):
                log['dev_key_cached'] = ''
                return ''

            # 尝试解析JSON
            try:
                parsed_msg = json.loads(message)

                # 直接查找devKey字段
                if isinstance(parsed_msg, dict) and 'devKey' in parsed_msg:
                    out = str(parsed_msg['devKey'])
                else:
                    # 嵌套查找（兼容不同消息格式）
                    def find_dev_key(obj):
                        if isinstance(obj, dict):
                            if 'devKey' in obj:
                                return str(obj['devKey'])
                            # 查找data.devs数组中的devKey
                            if 'data' in obj and isinstance(obj['data'], dict):
                                data = obj['data']
                                if 'devs' in data and isinstance(data['devs'], list) and len(data['devs']) > 0:
                                    first_dev = data['devs'][0]
                                    if isinstance(first_dev, dict) and 'devKey' in first_dev:
                                        return str(first_dev['devKey'])
                            # 递归查找（限制深度防止栈溢出）
                            for value in obj.values():
                                result = find_dev_key(value)
                                if result:
                                    return result
                        elif isinstance(obj, list) and len(obj) > 0:
                            return find_dev_key(obj[0])
                        return None

                    result = find_dev_key(parsed_msg)
                    out = result if result else ''

            except json.JSONDecodeError:
                # JSON解析失败，尝试正则匹配
                import re
                match = re.search(r'"devKey"\s*:\s*"([^"]+)"', message)
                if match:
                    out = match.group(1)
                else:
                    match = re.search(r'"devKey"\s*:\s*([^\s,}\]]+)', message)
                    if match:
                        out = match.group(1)

        except Exception as e:
            from utils.logger import global_logger
            global_logger.debug(f"提取devKey失败: {e}")
            out = ''

        log['dev_key_cached'] = out
        return out

    def _should_skip_unchanged_log_tick(self, page_data, tab_title, logs_manager):
        """定时器空转：数据版本、条数、筛选与待刷新标志均未变时不拉取日志副本。"""
        if page_data.get('_pending_format_refresh'):
            return False
        if page_data.get('_log_force_resync'):
            return False
        if page_data.get('logs_cleared', False):
            return False
        if page_data.get('error_recovery_timer') is not None:
            return False
        current_version, raw_count = logs_manager.get_version_and_log_count(tab_title)
        filter_type = page_data['current_log_type']
        search_keyword = page_data['current_search_keyword']
        dev_key_filter = page_data.get('current_search_filter', '全部')
        if current_version != page_data.get('last_log_version', 0):
            return False
        if raw_count != page_data.get('last_raw_log_count'):
            return False
        if filter_type != page_data.get('last_log_type'):
            return False
        if search_keyword != page_data.get('last_search_keyword'):
            return False
        if dev_key_filter != page_data.get('last_dev_key_filter', '全部'):
            return False
        return True

    def _virtual_hot_path_eligible_by_count(self, log_count, total_chars=0):
        """无全量列表时仅凭条数/体量判断是否走虚拟列表（与 _should_use_virtual_scrolling 对齐，缺省 total_chars=0）。"""
        return self._should_use_virtual_scrolling(log_count, total_chars)

    def _invalidate_log_filter_cache(self, page_data):
        page_data['_log_filter_incremental_cache'] = None

    def _try_incremental_filter_merge(
        self,
        page_data,
        logs_full,
        prev_raw_snapshot,
        truncated,
        filter_type,
        search_keyword,
        dev_key_filter,
        current_version,
        full_len,
    ):
        """backing 纯追加且本帧未截断时，仅对尾部切片做筛选并与缓存拼接。"""
        if truncated or prev_raw_snapshot is None:
            return None
        cache = page_data.get('_log_filter_incremental_cache')
        if not cache:
            return None
        if cache.get('filter_key') != (filter_type, search_keyword, dev_key_filter):
            return None
        if full_len < int(cache.get('raw_len', 0)):
            self._invalidate_log_filter_cache(page_data)
            return None
        if int(cache.get('raw_len', 0)) != prev_raw_snapshot:
            return None
        if full_len <= prev_raw_snapshot:
            return None
        tail = logs_full[prev_raw_snapshot:]
        if len(tail) != full_len - prev_raw_snapshot:
            return None
        new_filtered, new_chars = self._filter_logs_and_message_char_total(
            tail, filter_type, search_keyword, dev_key_filter
        )
        merged = list(cache['filtered']) + new_filtered
        from utils.log.config import config as log_config

        max_logs = int(getattr(log_config, "MAX_LOGS", 1000) or 1000)
        if len(merged) > max_logs:
            merged = merged[-max_logs:]
            char_total = sum(
                len(x.get("message", "") or "")
                for x in merged
                if isinstance(x.get("message"), str)
            )
        else:
            char_total = int(cache.get('char_total', 0)) + new_chars
        cache['raw_len'] = full_len
        cache['version'] = current_version
        cache['filtered'] = merged
        cache['char_total'] = char_total
        return merged, char_total

    def _seed_log_filter_cache(
        self,
        page_data,
        full_len,
        current_version,
        filter_type,
        search_keyword,
        dev_key_filter,
        filtered_logs,
        char_total,
    ):
        from utils.log.config import config as log_config

        max_logs = int(getattr(log_config, "MAX_LOGS", 1000) or 1000)
        trimmed = (
            filtered_logs[-max_logs:] if len(filtered_logs) > max_logs else filtered_logs
        )
        if len(trimmed) != len(filtered_logs):
            char_total = sum(
                len(x.get("message", "") or "")
                for x in trimmed
                if isinstance(x.get("message"), str)
            )
        page_data['_log_filter_incremental_cache'] = {
            'raw_len': full_len,
            'version': current_version,
            'filter_key': (filter_type, search_keyword, dev_key_filter),
            'filtered': trimmed,
            'char_total': int(char_total),
        }
