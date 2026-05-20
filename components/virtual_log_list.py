import bisect
import json
import re
import time

from PyQt6.QtWidgets import QLabel
from PyQt6.QtCore import Qt, QTimer

from components.virtual_scroll_list import VirtualScrollList
from components.log_line_widget import LogLineWidget  # ✅ 减法优化：移至顶部，避免运行时导入
from utils.logger import global_logger
from utils.log.config import config


class VirtualLogList(VirtualScrollList):
    """虚拟滚动日志列表组件（支持不等高日志行）

    核心特性：
    - 继承VirtualScrollList基类，复用虚拟滚动基础设施
    - 支持动态高度的日志行（与 LogLineWidget 同配置的 QLabel 测高，与实绘一致）
    - 双缓冲区渲染（上下各5行预渲染）
    - 智能高度缓存（避免重复计算）
    - 格式化结果缓存（Plaintext/JSON双模式）

    性能优化：
    - 仅渲染可见区域+缓冲区的日志行
    - 缓存格式化后的HTML/文本，避免重复处理
    - 增量更新：新日志追加时只创建新的widget
    """

    MAX_JSON_DEPTH = 50  # 最大JSON递归深度（防止栈溢出）
    # 单条日志行高上限（像素），避免极端 payload 撑爆布局
    MAX_ROW_HEIGHT_PX = 3200
    # LogLineWidget：左右 layout 8+8；纵向 layout 上下 2+2（与 log_line_widget 一致）
    _MEASURE_WIDTH_MARGIN = 16
    _MEASURE_HEIGHT_CHROME = 4

    def __init__(self, parent=None, buffer_size=None):
        """
        初始化虚拟日志列表

        Args:
            parent: 父窗口
            buffer_size: 可见区域外的缓冲区大小（上下各buffer_size行）；None 时用 LogConfig
        """
        if buffer_size is None:
            buffer_size = int(getattr(config, "VIRTUAL_LOG_LIST_BUFFER_SIZE", 3) or 3)
        super().__init__(
            parent,
            item_height=60,  # 默认单行高度（会动态调整）
            buffer_size=buffer_size,
            item_spacing=0  # 条间仅靠行底边框；单条 HTML 不再尾随 <br/>，避免 QLabel 多占一行
        )

        # QScrollArea 默认可 resize 时会把内容区高度拉向视口，与 setFixedHeight(prefix_y) +
        # 绝对定位子控件冲突，>200 条常见症状为上方空白、仅底部一条。日志列表单独关闭。
        self.scroll_area.setWidgetResizable(False)
        self.scroll_area.setAlignment(
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft
        )
        # 避免首条日志紧贴视口上沿、与工具栏视觉上「压线」裁切
        self.scroll_area.setViewportMargins(0, 6, 0, 0)
        # 与日志容器背景一致，避免透明底在滚动时闪烁
        self.scroll_content.setStyleSheet("background-color: #222427;")

        self.parent = parent

        self._line_height_cache = {}  # {log_index: height} 高度缓存
        self._formatted_cache = {}     # {log_index: html_text} 格式化缓存
        self._current_format = "Plaintext"  # 当前显示格式
        self._search_keyword = ""  # 当前搜索关键词

        self._max_cache_size = 10000  # 最大缓存条目数
        self._cache_cleanup_threshold = 15000  # 触发清理的阈值
        # 不等高虚拟列表：prefix_y[i] 为第 i 条顶部 Y，prefix_y[n] 为内容总高度
        self._prefix_y = [0]

        # ✅ 减法优化：只保留核心缓存，移除次要缓存
        # 已删除：_keyword_pattern_cache（re.compile内部已有缓存）
        # 已删除：_keyword_index（实时日志场景O(n)搜索足够）
        # 已删除：_render_stats（生产环境不需要如此细粒度监控）

        # 与 LogLineWidget.content_label 同配置，用于行高测量（避免 QTextDocument 与 QLabel 实绘高度偏差）
        self._row_height_probe = QLabel(self.scroll_content)
        self._row_height_probe.hide()
        self._row_height_probe.setTextFormat(Qt.TextFormat.RichText)
        self._row_height_probe.setWordWrap(True)
        self._row_height_probe.setStyleSheet(
            "QLabel { background-color: transparent; color: #c7c7c7; "
            "font-family: 'Consolas', 'Monaco', monospace; font-size: 12px; line-height: 1.3; padding: 2px 0; }"
        )

        # 滚动条 valueChanged 合帧：合并同一事件循环内多次触发，降低主线程占用
        self._vlog_scroll_coalesce_scheduled = False

        self._vlog_perf = {
            'append_calls': 0,
            'append_rows': 0,
            'run_visible_calls': 0,
            'run_visible_wall_ms': 0.0,
            'qlabel_measures': 0,
            'prefix_full': 0,
            'prefix_suffix': 0,
        }

    def get_perf_metrics(self):
        """VLOG_PERF_METRICS_ENABLED 时由内部累计；供验收脚本与 py-spy 对照读取。"""
        return dict(self._vlog_perf)

    def _vlog_perf_enabled(self) -> bool:
        return bool(getattr(config, 'VLOG_PERF_METRICS_ENABLED', False))

    def _vlog_perf_add(self, key: str, delta: float = 1.0):
        if not self._vlog_perf_enabled():
            return
        if key in self._vlog_perf:
            self._vlog_perf[key] = self._vlog_perf[key] + delta

    def _measure_width_px(self):
        """与 LogLineWidget 内容区宽度对齐（减去左右 layout margins）。"""
        inner = int(self.scroll_content.width())
        if inner <= 1:
            inner = max(int(self.scroll_area.viewport().width()), 200)
        return max(200, inner - self._MEASURE_WIDTH_MARGIN)

    def _measure_richtext_height(self, html: str, width_px: int) -> int:
        """用与 LogLineWidget 一致的 QLabel 测高，保证与实绘换行高度一致（多行 JSON 时避免条间空白带）。"""
        try:
            lbl = self._row_height_probe
            w = int(max(40, width_px))
            lbl.setFixedWidth(w)
            lbl.setText(html)
            h = int(lbl.sizeHint().height())
            if h < 1:
                h = int(lbl.heightForWidth(w))
            self._vlog_perf_add('qlabel_measures', 1)
            return max(1, h)
        except Exception as e:
            global_logger.warning(f"[VirtualLogList] 测量 RichText 高度失败: {e}")
            return 60

    def _height_for_formatted_html(self, html: str, width_px=None):
        """格式化 HTML 对应的行高（含边距补偿与上限）。"""
        w = width_px if width_px is not None else self._measure_width_px()
        raw = self._measure_richtext_height(html, w) + self._MEASURE_HEIGHT_CHROME
        return max(28, min(raw, self.MAX_ROW_HEIGHT_PX))

    def _lazy_geometry_enabled(self) -> bool:
        return bool(getattr(config, "VLOG_LAZY_GEOMETRY_ENABLED", True))

    def _estimate_row_height(self, log_data, width_px: int) -> int:
        """未精测前的保守行高上界（略高估），避免 prefix 总长过短导致滚动/可见区错位。"""
        msg = log_data.get("message", "")
        if not isinstance(msg, str):
            msg = "" if msg is None else str(msg)
        n = len(msg)
        factor = 2.3 if self._current_format == "JSON" else 1.0
        eff = int(n * factor)
        w = int(max(200, width_px))
        cpl = max(24, w // 7)
        lines = max(1, (eff + cpl - 1) // cpl)
        line_px = 18
        chrome = 40
        est = chrome + lines * line_px
        return max(40, min(int(est), self.MAX_ROW_HEIGHT_PX))

    def _materialize_row_heights_range(self, start: int, end: int) -> None:
        """将 [start, end] 行格式化为 HTML 并 QLabel 精测高度（用于 scroll_to_* 与 prefix 对齐）。"""
        if not self.items:
            return
        n = len(self.items)
        lo = max(0, min(start, n - 1))
        hi = max(0, min(end, n - 1))
        if lo > hi:
            lo, hi = hi, lo
        mw = self._measure_width_px()
        for i in range(lo, hi + 1):
            fmt = self._format_log_content(self.items[i])
            self._formatted_cache[i] = fmt
            self._line_height_cache[i] = self._height_for_formatted_html(fmt, mw)

    def _materialize_all_row_heights(self) -> None:
        if self.items:
            self._materialize_row_heights_range(0, len(self.items) - 1)

    def _batch_update_widget_widths(self):
        """宽度变化后按同一 HTML 重新测量行高，消除换行重排导致的 prefix_y 错位。"""
        super()._batch_update_widget_widths()
        if not self.items:
            return
        mw = self._measure_width_px()
        n = len(self.items)
        old_heights = {
            i: self._line_height_cache.get(i, self.item_height) for i in range(n)
        }
        min_changed = None

        extra = int(getattr(config, 'VLOG_RESIZE_REMEASURE_EXTRA_BUFFER', 2) or 2)
        buf = self.buffer_size + max(0, extra)
        base = set(self.visible_items or []) | set(self.item_widgets.keys())
        if not base and n > 0:
            try:
                sv = int(self.scroll_area.verticalScrollBar().value())
                vh = int(self.scroll_area.viewport().height())
                mid = bisect.bisect_left(self._prefix_y, sv + vh // 2, 0, n) - 1
                mid = max(0, min(n - 1, mid))
                base = {mid}
            except Exception:
                base = {0}

        remeasure = set()
        for idx in base:
            for j in range(idx - buf, idx + buf + 1):
                if 0 <= j < n:
                    remeasure.add(j)

        for i in range(n):
            if self._lazy_geometry_enabled():
                if i in remeasure:
                    fmt = self._formatted_cache.get(i)
                    if fmt is not None:
                        new_h = self._height_for_formatted_html(fmt, mw)
                    else:
                        new_h = self._estimate_row_height(self.items[i], mw)
                else:
                    new_h = self._estimate_row_height(self.items[i], mw)
            else:
                fmt = self._formatted_cache.get(i)
                if fmt is None:
                    fmt = self._format_log_content(self.items[i])
                    self._formatted_cache[i] = fmt
                new_h = self._height_for_formatted_html(fmt, mw)
            self._line_height_cache[i] = new_h
            if new_h != old_heights.get(i, self.item_height):
                min_changed = i if min_changed is None else min(min_changed, i)

        if min_changed is not None and len(self._prefix_y) == n + 1:
            self._rebuild_prefix_y_from(min_changed)
        elif min_changed is not None or len(self._prefix_y) != n + 1:
            self._rebuild_prefix_y()
        total = self._prefix_y[-1] if self._prefix_y else 0
        self.scroll_content.setFixedHeight(total)
        self._reposition_visible_widgets()
        self._run_update_visible_items()

    def set_display_format(self, format_type):
        """
        设置显示格式（Plaintext/JSON）

        Args:
            format_type: 格式类型（"Plaintext" 或 "JSON"）
        """
        if format_type != self._current_format:
            self._current_format = format_type
            self._formatted_cache.clear()  # 清空格式化缓存，强制重新生成
            self._line_height_cache.clear()
            global_logger.debug(f"[VirtualLogList] 显示格式切换为: {format_type}")

    def set_search_keyword(self, keyword):
        """
        设置搜索关键词

        Args:
            keyword: 搜索关键词
        """
        if keyword != self._search_keyword:
            self._search_keyword = keyword or ""
            self._formatted_cache.clear()  # 清空缓存以应用新的搜索高亮
            global_logger.debug(f"[VirtualLogList] 搜索关键词更新: '{keyword}'")

    def create_item_widget(self, index, log_data):
        """
        创建单行日志widget（核心方法，由基类调用）

        ✅ 减法优化：使用统一的LogLineWidget类（已移除子类）

        Args:
            index: 日志索引
            log_data: 日志数据字典（包含time, type, message等字段）

        Returns:
            LogLineWidget: 日志行widget实例
        """
        try:
            cached_content = self._get_cached_content(index, log_data)
            line_height = self._height_for_formatted_html(cached_content)
            self._line_height_cache[index] = line_height

            widget = LogLineWidget(
                self.scroll_content,
                log_data,
                cached_content,
                format_type=self._current_format,
            )
            return widget

        except Exception as e:
            global_logger.error(f"[VirtualLogList] 创建日志行widget失败 (index={index}): {e}")
            error_label = QLabel(self.scroll_content)
            error_label.setText(f"⚠️ 渲染失败: {str(e)[:50]}")
            error_label.setStyleSheet("color: #ff6b6b; padding: 8px; font-size: 12px;")
            error_label.setFixedHeight(48)
            self._line_height_cache[index] = 48
            return error_label

    def _row_height(self, index):
        """第 index 条日志的像素高度（来自缓存或默认值）。"""
        if 0 <= index < len(self.items):
            return int(self._line_height_cache.get(index, self.item_height))
        return int(self.item_height)

    def _rebuild_prefix_y(self):
        """根据 _line_height_cache 重建前缀和 Y，prefix_y[n] 为滚动内容总高度。"""
        n = len(self.items)
        prefix = [0] * (n + 1)
        y = 0
        for i in range(n):
            prefix[i] = y
            y += self._row_height(i)
            if i < n - 1:
                y += self.item_spacing
        prefix[n] = y
        self._prefix_y = prefix
        self._bump_vlog_prefix_metric('full')
        self._vlog_perf_add('prefix_full', 1)

    def _rebuild_prefix_y_from(self, start: int):
        """从第 start 行起重算 prefix_y[start..n]（O(n-start)）；0..start-1 保持不变。

        前提：0..start-1 行高度未变且当前 self._prefix_y 长度已为 n+1；否则回退全量重建。
        """
        n = len(self.items)
        if n <= 0:
            self._prefix_y = [0]
            return
        if start <= 0:
            self._rebuild_prefix_y()
            return
        if start >= n:
            self._rebuild_prefix_y()
            return
        if len(self._prefix_y) != n + 1:
            self._rebuild_prefix_y()
            return

        prefix = list(self._prefix_y)
        y = prefix[start]
        for i in range(start, n):
            prefix[i] = y
            y += self._row_height(i)
            if i < n - 1:
                y += self.item_spacing
        prefix[n] = y
        self._prefix_y = prefix
        self._bump_vlog_prefix_metric('suffix')
        self._vlog_perf_add('prefix_suffix', 1)

    def _bump_vlog_prefix_metric(self, kind):
        """在 VLOG_PREFIX_METRICS_ENABLED 时累计全量/后缀 prefix 重建次数。"""
        if not getattr(config, 'VLOG_PREFIX_METRICS_ENABLED', False):
            return
        if kind == 'full':
            self._vlog_prefix_full_count = getattr(self, '_vlog_prefix_full_count', 0) + 1
        elif kind == 'suffix':
            self._vlog_prefix_suffix_count = getattr(self, '_vlog_prefix_suffix_count', 0) + 1

    def _bisect_right_row_bottoms(self, scroll_value, n):
        """与 bisect.bisect_right(row_bottoms, scroll_value) 等价，O(log n)，避免整表 row_bottoms 分配。

        row_bottoms[i] = _prefix_y[i] + _row_height(i)（第 i 行底边 Y）。
        """
        if n <= 0:
            return 0
        lo_b, hi_b = 0, n - 1
        ans = n
        sv = int(scroll_value)
        while lo_b <= hi_b:
            mid = (lo_b + hi_b) // 2
            bottom = self._prefix_y[mid] + self._row_height(mid)
            if bottom > sv:
                ans = mid
                hi_b = mid - 1
            else:
                lo_b = mid + 1
        return ans

    def _update_scroll_content_height(self):
        """不等高：总高度 = prefix_y[-1]。"""
        try:
            self._rebuild_prefix_y()
            total = self._prefix_y[-1] if self._prefix_y else 0
            self.scroll_content.setFixedHeight(total)
        except Exception as e:
            global_logger.error(f"[VirtualLogList] 更新滚动内容高度失败: {e}")
            super()._update_scroll_content_height()

    def _reposition_visible_widgets(self):
        """前缀变化后，修正当前已创建 widget 的几何。"""
        w = self.scroll_content.width()
        for idx in list(self.item_widgets.keys()):
            if 0 <= idx < len(self.items):
                widget = self.item_widgets[idx]
                y = self._prefix_y[idx]
                h = self._row_height(idx)
                widget.setGeometry(0, y, w, h)
                widget.setFixedWidth(w)

    def _update_visible_items(self):
        """由滚动条驱动：合帧合并 valueChanged 风暴（延迟见 LogConfig.VLOG_SCROLL_COALESCE_MS）。"""
        if getattr(self, '_vlog_scroll_coalesce_scheduled', False):
            return
        self._vlog_scroll_coalesce_scheduled = True
        ms = int(getattr(config, 'VLOG_SCROLL_COALESCE_MS', 0) or 0)
        if ms < 0:
            ms = 0
        QTimer.singleShot(ms, self._run_update_visible_items)

    def _run_update_visible_items(self):
        """不等高虚拟列表：按 prefix_y 二分可见区，再创建/销毁 widget（须同步调用）。"""
        self._vlog_scroll_coalesce_scheduled = False

        t_wall0 = time.perf_counter()
        vbar = self.scroll_area.verticalScrollBar()
        block = bool(getattr(config, 'VLOG_BLOCK_SCROLL_SIGNALS_DURING_VISIBLE_UPDATE', True))
        if block:
            vbar.blockSignals(True)
        try:
            if not self.items:
                self._clear_visible_items()
                return

            # 纯滚动不重建 prefix_y：set_items/append/resize 已维护；避免 O(n) 与 setFixedHeight 触发二次 valueChanged
            n = len(self.items)
            scroll_value = int(vbar.value())
            viewport_height = int(self.scroll_area.viewport().height())
            buf = self.buffer_size

            lo_raw = self._bisect_right_row_bottoms(scroll_value, n)
            lo = max(0, min(lo_raw, n - 1))
            start_index = max(0, lo - buf)

            scroll_end = scroll_value + viewport_height
            hi = bisect.bisect_left(self._prefix_y, scroll_end, 0, n) - 1
            if hi < 0:
                hi = 0
            hi = min(n - 1, hi + buf)
            end_index = hi
            if start_index > end_index:
                end_index = min(n - 1, start_index + 2 * buf + 5)

            new_visible_items = list(range(start_index, end_index + 1))

            items_to_remove = [index for index in self.visible_items if index not in new_visible_items]
            for index in items_to_remove:
                self._remove_item_widget(index)

            items_to_add = [index for index in new_visible_items if index not in self.visible_items]

            before_heights = None
            if items_to_add:
                before_heights = {
                    idx: self._line_height_cache.get(idx, self.item_height)
                    for idx in items_to_add
                }

            for index in items_to_add:
                self._add_item_widget(index)

            self.visible_items = new_visible_items

            # 新建 widget 后测高可能改变行高：仅对后缀重算 prefix（O(n-min)），避免每次全表 O(n)
            if items_to_add and before_heights is not None:
                min_changed = None
                for idx in items_to_add:
                    h_new = self._line_height_cache.get(idx, self.item_height)
                    if h_new != before_heights[idx]:
                        min_changed = idx if min_changed is None else min(min_changed, idx)
                if min_changed is not None:
                    self._rebuild_prefix_y_from(min_changed)
                else:
                    nh_chk = int(self._prefix_y[-1]) if self._prefix_y else 0
                    if nh_chk != self.scroll_content.height():
                        self._rebuild_prefix_y()

            nh = int(self._prefix_y[-1]) if self._prefix_y else 0
            if self.scroll_content.height() != nh:
                self.scroll_content.setFixedHeight(nh)
            self._reposition_visible_widgets()
        finally:
            if block:
                vbar.blockSignals(False)

        if self._vlog_perf_enabled():
            self._vlog_perf['run_visible_calls'] += 1
            self._vlog_perf['run_visible_wall_ms'] += (time.perf_counter() - t_wall0) * 1000.0

    def _add_item_widget(self, index):
        """按 prefix_y 放置不等高日志行。"""
        if 0 <= index < len(self.items):
            item_widget = self.create_item_widget(index, self.items[index])
            if item_widget:
                y = self._prefix_y[index]
                h = self._row_height(index)
                cw = self.scroll_content.width()
                item_widget.setGeometry(0, y, cw, h)
                item_widget.setFixedWidth(cw)
                item_widget.setParent(self.scroll_content)
                item_widget.show()
                self.item_widgets[index] = item_widget

    def scroll_to_index(self, index):
        """滚动到第 index 条顶部（尽量靠上且不超过 Qt 滚动条最大范围）。"""
        if not self.items or not (0 <= index < len(self.items)):
            return
        if self._lazy_geometry_enabled():
            self._materialize_row_heights_range(0, index)
        self._rebuild_prefix_y()
        nh = int(self._prefix_y[-1]) if self._prefix_y else 0
        self.scroll_content.setFixedHeight(nh)
        target = int(self._prefix_y[index])
        sb = self.scroll_area.verticalScrollBar()

        def _apply():
            sb.setValue(min(target, sb.maximum()))
            self._run_update_visible_items()

        QTimer.singleShot(0, _apply)

    def scroll_to_bottom(self):
        """滚动到底部（与 QTextEdit 路径一致：使用 verticalScrollBar().maximum()）。"""
        if not self.items:
            return
        if self._lazy_geometry_enabled():
            # 仅精测尾部若干行，修正估算导致的总长/scrollbar.maximum 偏差（避免每次贴底 O(n)）
            n = len(self.items)
            tail = int(getattr(config, "VLOG_SCROLL_BOTTOM_MATERIALIZE_TAIL", 320) or 320)
            lo = max(0, n - max(40, tail))
            self._materialize_row_heights_range(lo, n - 1)
        self._rebuild_prefix_y()
        nh = int(self._prefix_y[-1]) if self._prefix_y else 0
        self.scroll_content.setFixedHeight(nh)
        sb = self.scroll_area.verticalScrollBar()

        def _apply():
            sb.setValue(sb.maximum())
            self._run_update_visible_items()

        QTimer.singleShot(0, _apply)

    def scroll_to_bottom_light(self):
        """append_items 已更新 prefix_y 与内容高度时，仅将滚条置底并刷新可见行；不做尾部精测与重复 rebuild。"""
        if not self.items:
            return
        sb = self.scroll_area.verticalScrollBar()

        def _apply():
            sb.setValue(sb.maximum())
            self._run_update_visible_items()

        QTimer.singleShot(0, _apply)

    def _get_cached_content(self, index, log_data):
        """
        获取缓存的格式化内容（带LRU清理机制）

        Args:
            index: 日志索引
            log_data: 日志数据字典

        Returns:
            str: 格式化后的HTML/文本内容
        """
        if index in self._formatted_cache:
            return self._formatted_cache[index]

        formatted = self._format_log_content(log_data)
        self._formatted_cache[index] = formatted

        if len(self._formatted_cache) > self._cache_cleanup_threshold:
            self._cleanup_cache()

        return formatted

    def _format_log_content(self, log_data):
        """
        格式化单条日志内容（根据当前显示模式）

        Args:
            log_data: 日志数据字典

        Returns:
            str: 格式化后的内容（HTML或纯文本）
        """
        try:
            from utils.mqtt.mqtt_message_handler import global_log_types

            log_time = log_data.get('time', '')
            log_type = log_data.get('type', 'publish')
            log_message = log_data.get('message', '')

            log_type_text = global_log_types.get(log_type, log_type)

            if self._current_format == "JSON":
                return self._format_as_json_html(log_time, log_type_text, log_message, log_type, config)
            else:
                return self._format_as_plaintext_html(log_time, log_type_text, log_message, log_type, config)

        except Exception as e:
            global_logger.error(f"[VirtualLogList] 格式化日志失败: {e}")
            return f"{log_data.get('time', '')} {log_data.get('message', '')}"

    def _format_as_plaintext_html(self, log_time, log_type_text, log_message, log_type, config):
        """
        格式化为Plaintext模式的HTML

        ✅ 修复：统一转义时机，避免双重转义

        Args:
            log_time: 日志时间
            log_type_text: 类型文本（发布/订阅）
            log_message: 日志消息
            log_type: 日志类型（publish/subscribe）
            config: 配置对象

        Returns:
            str: HTML字符串
        """
        if not isinstance(log_message, str):
            log_message = "" if log_message is None else str(log_message)
        # 与 LogDisplayManager._build_log_html 一致：短 JSON 仅 compact dumps，不用 indent（避免 200 条后多行「行距过大」）
        display_body = log_message
        lm = log_message.strip()
        if (
            isinstance(log_message, str)
            and len(log_message) <= config.LEGACY_HTML_JSON_PRETTY_MAX_CHARS
            and len(lm) > 1
            and lm[0] in "{["
            and lm[-1] in "}]"
        ):
            try:
                display_body = json.dumps(
                    json.loads(log_message), ensure_ascii=False
                )
            except (json.JSONDecodeError, TypeError, ValueError):
                display_body = log_message

        time_display = log_time if (log_time and str(log_time).strip()) else "--:--:--"
        # ✅ 第一步：先统一转义所有原始文本（只转义一次）
        escaped_time = self._escape_html(time_display)
        escaped_type = self._escape_html(log_type_text)
        escaped_message = self._escape_html(display_body)

        # ✅ 第二步：再应用搜索高亮（对已转义的文本操作，不再重复转义）
        if self._search_keyword:
            escaped_message = self._apply_highlight_to_escaped(escaped_message, self._search_keyword)
            escaped_time = self._apply_highlight_to_escaped(escaped_time, self._search_keyword)
            escaped_type = self._apply_highlight_to_escaped(escaped_type, self._search_keyword)

        color = config.COLOR_PUBLISH if log_type == 'publish' else config.COLOR_SUBSCRIBE
        lh = "1.3"
        # 与 Legacy 同构；独立 QLabel 时末尾不再加 <br/>（否则会多占一行空白，条距大于 QTextEdit 连续文档）
        return (
            f"<span style='color:#8a8a8a;font-family:Consolas,monospace;font-size:12px;line-height:{lh}'>"
            f"{escaped_time}</span> "
            f"<span style='color:{color};font-weight:bold;font-family:Consolas,monospace;font-size:12px;"
            f"line-height:{lh}'>{escaped_type}：</span><br/>"
            f"<span style='white-space:pre-wrap;word-break:break-all;overflow-wrap:anywhere;"
            f"font-family:Consolas,monospace;font-size:12px;line-height:{lh};color:#c7c7c7'>"
            f"{escaped_message}</span>"
        )

    def _format_as_json_html(self, log_time, log_type_text, log_message, log_type, config):
        """
        格式化为JSON模式的HTML（使用预渲染的高亮HTML）

        ✅ 修复：统一转义时机，避免双重转义

        Args:
            log_time: 日志时间
            log_type_text: 类型文本
            log_message: JSON格式的日志消息
            log_type: 日志类型
            config: 配置对象

        Returns:
            str: 带语法高亮的HTML字符串
        """
        if not isinstance(log_message, str):
            log_message = "" if log_message is None else str(log_message)
        max_raw = int(getattr(config, "VLOG_JSON_HTML_MAX_MESSAGE_CHARS", 65536) or 65536)
        if len(log_message) > max_raw:
            # 超大 payload：跳过 json.loads 与递归着色，避免主线程长时间阻塞；数据层 message 未改，复制原始消息闭环不变
            head = self._escape_html(log_message[:max_raw])
            colored_json = (
                f"{head}<br/><span style='color:#8a8a8a;font-size:11px'>"
                f"… 展示已截断（前 {max_raw} 字符），右键「复制原始消息」可获取全文</span>"
            )
        else:
            try:
                parsed_json = json.loads(log_message)
                colored_json = self._json_to_colored_html(parsed_json)
            except (json.JSONDecodeError, Exception):
                colored_json = self._escape_html(log_message)

        # ✅ 统一转义：先转义，再高亮
        time_display = log_time if (log_time and str(log_time).strip()) else "--:--:--"
        escaped_time = self._escape_html(time_display)
        escaped_type = self._escape_html(log_type_text)

        if self._search_keyword:
            escaped_time = self._apply_highlight_to_escaped(escaped_time, self._search_keyword)
            escaped_type = self._apply_highlight_to_escaped(escaped_type, self._search_keyword)

        color = config.COLOR_PUBLISH if log_type == 'publish' else config.COLOR_SUBSCRIBE
        lh = "1.3"
        return (
            f"<span style='color:#8a8a8a;font-family:Consolas,monospace;font-size:12px;line-height:{lh}'>"
            f"{escaped_time}</span> "
            f"<span style='color:{color};font-weight:bold;font-family:Consolas,monospace;font-size:12px;"
            f"line-height:{lh}'>{escaped_type}：</span><br/>"
            f"<pre style='margin:0;margin-left:16px;padding:0;line-height:{lh};white-space:pre-wrap;"
            f"word-break:break-all;font-family:Consolas,monospace;font-size:12px;color:#c7c7c7'>"
            f"{colored_json}</pre>"
        )

    def _json_to_colored_html(self, obj, indent_level=0):
        """
        将Python对象转换为带语法高亮的HTML（递归实现）

        ✅ 修复：改为实例方法 + 添加递归深度保护

        颜色方案与JsonHighlighter保持一致：
        - 键名: CornflowerBlue (#6495ED)
        - 字符串值: LightGreen (#90EE90)
        - 数字: Orange (#FFA500)
        - 布尔值: Violet (#EE82EE)
        - null: LightGray (#D3D3D3)
        - 标点符号: White (#FFFFFF)

        Args:
            obj: Python对象（dict/list/str/int/float/bool/None）
            indent_level: 当前缩进级别

        Returns:
            str: HTML字符串
        """
        # ✅ 新增：递归深度保护（防止深层嵌套JSON导致栈溢出）
        if indent_level > self.MAX_JSON_DEPTH:
            return f"{self._escape_html(str(obj))} <span style='color: #ff6b6b;'>(深度超限)</span>"

        indent = "&nbsp;" * (indent_level * 4)

        if isinstance(obj, dict):
            if not obj:
                return f"{indent}<span style='color: #D3D3D3'>{{}}</span>"

            parts = [f"{indent}<span style='color: #FFFFFF'>{{</span>"]
            for i, (key, value) in enumerate(obj.items()):
                comma = "," if i < len(obj) - 1 else ""
                key_html = f"<span style='color: #6495ED'>\"{self._escape_html(str(key))}\"</span>"
                value_html = self._json_to_colored_html(value, indent_level + 1)
                parts.append(f"{indent}&nbsp;&nbsp;&nbsp;&nbsp;{key_html}<span style='color: #FFFFFF'>:</span>&nbsp;{value_html}{comma}")
            parts.append(f"{indent}<span style='color: #FFFFFF'>}}</span>")
            return "<br/>".join(parts)

        elif isinstance(obj, list):
            if not obj:
                return f"{indent}<span style='color: #D3D3D3'>[]</span>"

            parts = [f"{indent}<span style='color: #FFFFFF'>[</span>"]
            for i, item in enumerate(obj):
                comma = "," if i < len(obj) - 1 else ""
                item_html = self._json_to_colored_html(item, indent_level + 1)
                parts.append(f"{indent}&nbsp;&nbsp;&nbsp;&nbsp;{item_html}{comma}")
            parts.append(f"{indent}<span style='color: #FFFFFF'>]</span>")
            return "<br/>".join(parts)

        elif isinstance(obj, str):
            return f"<span style='color: #90EE90'>\"{self._escape_html(obj)}\"</span>"

        elif isinstance(obj, bool):
            return f"<span style='color: #EE82EE'>{str(obj)}</span>"

        elif obj is None:
            return f"<span style='color: #D3D3D3'>null</span>"

        elif isinstance(obj, (int, float)):
            return f"<span style='color: #FFA500'>{obj}</span>"

        else:
            return f"{self._escape_html(str(obj))}"

    def _highlight_keyword_in_html(self, text, keyword):
        """
        在文本中高亮搜索关键词（返回HTML）

        ⚠️ 注意：此方法会对原始文本先转义再高亮
        对于已转义的文本，请使用 _apply_highlight_to_escaped 方法

        Args:
            text: 原始文本
            keyword: 搜索关键词

        Returns:
            str: 带高亮标记的HTML
        """
        if not keyword or not text:
            return self._escape_html(text)

        escaped_text = self._escape_html(text)
        return self._apply_highlight_to_escaped(escaped_text, keyword)

    def _apply_highlight_to_escaped(self, escaped_text, keyword):
        """
        对已转义的文本应用搜索高亮（避免双重转义）

        Args:
            escaped_text: 已经过HTML转义的文本
            keyword: 搜索关键词

        Returns:
            str: 带高亮标记的HTML
        """
        if not keyword or not escaped_text:
            return escaped_text

        # ✅ 减法优化：直接使用re.compile（Python内部已有缓存）
        # 移除了自定义的_keyword_pattern_cache，减少一层管理开销
        pattern = re.compile(re.escape(keyword), re.IGNORECASE)

        highlighted = pattern.sub(
            lambda m: f"<span style='background-color: #ffff00; color: #000000;'>{m.group()}</span>",
            escaped_text
        )
        return highlighted

    @staticmethod
    def _escape_html(text):
        """
        转义HTML特殊字符

        Args:
            text: 原始文本

        Returns:
            str: 转义后的安全HTML文本
        """
        if not text:
            return ""
        return (text
                .replace('&', '&amp;')
                .replace('<', '&lt;')
                .replace('>', '&gt;')
                .replace('"', '&quot;'))

    def _cleanup_cache(self):
        """
        ✅ 优化：智能缓存清理策略（保护可见区域，避免体验突变）

        当缓存超过阈值时调用，防止内存泄漏
        改进点：
        - 只清理不可见区域的旧缓存
        - 同步清理高度缓存，保持一致性
        - 清理1/3而非1/2，减少突变感
        """
        try:
            if len(self._formatted_cache) <= self._max_cache_size:
                return

            # ✅ 获取当前可见范围，保护这些缓存不被清理
            try:
                visible_start, visible_end = self.get_visible_log_range()
                safe_range = set(range(
                    max(0, visible_start - self.buffer_size),
                    min(len(self.items), visible_end + self.buffer_size + 1)
                ))
            except Exception:
                safe_range = set()

            # ✅ 只清理不在安全范围内的缓存项
            keys_to_remove = [
                key for key in self._formatted_cache.keys()
                if key not in safe_range
            ][:len(self._formatted_cache) // 3]  # 只清理1/3

            for key in keys_to_remove:
                self._formatted_cache.pop(key, None)
                self._line_height_cache.pop(key, None)

            if not keys_to_remove:
                return

            mw = self._measure_width_px()
            for key in keys_to_remove:
                if key < 0 or key >= len(self.items):
                    continue
                item = self.items[key]
                if self._lazy_geometry_enabled():
                    self._line_height_cache[key] = self._estimate_row_height(item, mw)
                else:
                    fmt = self._format_log_content(item)
                    self._formatted_cache[key] = fmt
                    self._line_height_cache[key] = self._height_for_formatted_html(fmt, mw)

            n = len(self.items)
            min_k = min(keys_to_remove)
            if n > 0 and len(self._prefix_y) == n + 1 and min_k < n:
                self._rebuild_prefix_y_from(min_k)
            else:
                self._rebuild_prefix_y()
            self.scroll_content.setFixedHeight(self._prefix_y[-1] if self._prefix_y else 0)

            global_logger.debug(
                f"[VirtualLogList] 缓存清理完成: 移除{len(keys_to_remove)}条, "
                f"格式化缓存剩余{len(self._formatted_cache)}条, "
                f"高度缓存剩余{len(self._line_height_cache)}条"
            )

        except Exception as e:
            global_logger.warning(f"[VirtualLogList] 缓存清理失败: {e}")

    def set_items(self, items):
        """
        设置日志项列表（全量更新）

        不等高路径：禁止直接 super().set_items，须先预填行高再算 prefix_y。
        """
        self._clear_visible_items()
        self.items = list(items) if items is not None else []
        self._formatted_cache.clear()
        self._line_height_cache.clear()
        mw = self._measure_width_px()
        if self._lazy_geometry_enabled():
            for i, item in enumerate(self.items):
                self._line_height_cache[i] = self._estimate_row_height(item, mw)
        else:
            for i, item in enumerate(self.items):
                formatted = self._format_log_content(item)
                self._formatted_cache[i] = formatted
                self._line_height_cache[i] = self._height_for_formatted_html(formatted, mw)
        self._rebuild_prefix_y()
        self.scroll_content.setFixedHeight(self._prefix_y[-1] if self._prefix_y else 0)
        self._run_update_visible_items()

    def append_items(self, new_items):
        """
        批量追加日志项（增量更新优化）

        与set_items不同，此方法只添加新数据而不重建所有widget，
        适用于实时日志追加场景。

        Args:
            new_items: 新增的日志项列表
        """
        if not new_items:
            return
        try:
            self._vlog_perf_add('append_calls', 1)
            self._vlog_perf_add('append_rows', float(len(new_items)))
            start_index = len(self.items)
            old_prefix_len = len(self._prefix_y)
            self.items.extend(new_items)
            mw = self._measure_width_px()
            for i, item in enumerate(new_items):
                actual_index = start_index + i
                if self._lazy_geometry_enabled():
                    self._line_height_cache[actual_index] = self._estimate_row_height(item, mw)
                else:
                    formatted = self._format_log_content(item)
                    self._formatted_cache[actual_index] = formatted
                    self._line_height_cache[actual_index] = self._height_for_formatted_html(
                        formatted, mw
                    )
            n = len(self.items)
            if old_prefix_len == start_index + 1 and start_index < n:
                self._rebuild_prefix_y_from(start_index)
            else:
                self._rebuild_prefix_y()
            self.scroll_content.setFixedHeight(self._prefix_y[-1] if self._prefix_y else 0)
            self._run_update_visible_items()
            global_logger.debug(
                f"[VirtualLogList] 追加{len(new_items)}条日志, 总计{len(self.items)}条"
            )
        except Exception as e:
            global_logger.error(f"[VirtualLogList] 追加日志项失败: {e}")

    def clear_items(self):
        """清空数据与几何状态（与基类行为对齐，供外部调用）。"""
        self._clear_visible_items()
        self.items.clear()
        self._line_height_cache.clear()
        self._formatted_cache.clear()
        self._prefix_y = [0]
        self.scroll_content.setFixedHeight(0)

    def clear_all_caches(self):
        """
        清空所有缓存（用于格式切换或强制刷新场景）
        """
        self._formatted_cache.clear()
        self._line_height_cache.clear()
        self._prefix_y = [0]
        global_logger.debug("[VirtualLogList] 所有缓存已清空")

    def scroll_to_first_match(self, keyword):
        """
        滚动到第一条包含指定关键词的日志

        ✅ 减法优化：简化为纯线性搜索（移除倒排索引）

        对于实时日志场景，O(n)线性搜索足够快（<10ms for 10000条）

        Args:
            keyword: 搜索关键词

        Returns:
            bool: 是否成功定位到匹配项
        """
        if not keyword or not self.items:
            return False

        keyword_lower = keyword.lower()

        # ✅ 简单的线性搜索（代码清晰，维护成本低）
        for index, log_data in enumerate(self.items):
            message = log_data.get('message', '')
            time_str = log_data.get('time', '')

            if keyword_lower in message.lower() or keyword_lower in time_str.lower():
                self.scroll_to_index(index)
                global_logger.debug(
                    f"[VirtualLogList] 搜索定位: 关键词'{keyword}' → 第{index}条日志"
                )
                return True

        global_logger.debug(f"[VirtualLogList] 未找到包含关键词'{keyword}'的日志")
        return False

    def get_visible_log_range(self):
        """
        获取当前可见区域的日志索引范围

        Returns:
            tuple: (start_index, end_index) 可见区域的起始和结束索引
        """
        if not self.visible_items:
            return (0, 0)
        return (min(self.visible_items), max(self.visible_items))

    def cleanup(self):
        """
        清理资源（在销毁前调用）
        """
        try:
            self.clear_all_caches()
            self._clear_visible_items()
            global_logger.debug("[VirtualLogList] 资源清理完成")
        except Exception as e:
            global_logger.error(f"[VirtualLogList] 清理资源失败: {e}")
