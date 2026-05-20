"""键值索引管理器

提供 O(1) 的 key→row 查找能力，支持搜索模式与全量列表布局。
"""
from utils.logger import debug_log, global_logger
import time  # 统一导入（移除函数内的重复导入）


class KeyIndexManager:
    """键值索引管理器（O(1)查找）

    职责：
    1. 构建 key→row 映射表
    2. 提供 O(1) 的行查找能力
    3. 支持搜索模式（显示行 ↔ 过滤子集）
    """

    def __init__(self, table_ref):
        """
        Args:
            table_ref: 表格对象引用
        """
        self.table = table_ref
        self._key_row_map = {}  # key→row 映射表
        self._row_key_map = {}  # row→key 反向映射表（用于O(1)反向查找）

        # 索引重建防抖机制（防止高频场景下频繁重建）
        self._last_rebuild_time = 0.0  # 上次重建时间戳
        self._REBUILD_DEBOUNCE_MS = 500  # 防抖窗口：500ms内最多重建1次
        self._skipped_rebuild_count = 0  # 被防抖跳过的重建次数（统计用）

        # 连续查找失败计数器（用于触发强制重建）
        self._consecutive_failures = 0

    def build_index(self):
        """构建 key→row 映射表（O(1)查找的基础）

        完整支持搜索模式；全量布局下 UI 行号与 points_data 下标一致（经 IndexMapper 与渲染路径对齐）。
        遍历 points_data，建立 key 到物理行号（UI行号）的映射关系。
        支持普通测点、事件数据、服务数据三种类型。

        同时构建双向映射表（_key_row_map + _row_key_map）
        """
        self._key_row_map.clear()
        self._row_key_map.clear()  # 清理反向映射表

        if not hasattr(self.table, 'points_data'):
            return

        is_event_data = getattr(self.table, 'is_event_data', False)
        is_service_data = getattr(self.table, 'is_service_data', False)
        # 检测是否处于搜索模式
        is_search_mode = getattr(self.table, '_is_search_mode', False)

        if is_search_mode and hasattr(self.table, '_filtered_indices'):
            # 搜索模式：遍历显示行，通过 filtered_indices 映射到原始数据
            for display_row in range(self.table.rowCount()):
                try:
                    # 边界检查
                    if display_row >= len(self.table._filtered_indices):
                        continue

                    original_idx = self.table._filtered_indices[display_row]

                    # 二次验证原始索引有效性
                    if original_idx < 0 or original_idx >= len(self.table.points_data):
                        continue

                    point = self.table.points_data[original_idx]
                    key = self._extract_key_from_point(point, is_event_data, is_service_data)

                    if key:
                        # 搜索模式下，physical_row 就是 display_row（UI显示的行号）
                        self._key_row_map[key] = display_row
                        self._row_key_map[display_row] = key  # 维护反向映射
                except Exception as e:
                    global_logger.warning(f"构建键值索引失败（搜索模式）: display_row={display_row}, 错误: {e}")
        else:
            # 非搜索模式：直接遍历 points_data
            for logical_row, point in enumerate(self.table.points_data):
                try:
                    key = self._extract_key_from_point(point, is_event_data, is_service_data)

                    if not key:
                        continue

                    physical_row = logical_row

                    # 边界检查：确保物理行在有效范围内
                    if physical_row >= 0 and physical_row < self.table.rowCount():
                        self._key_row_map[key] = physical_row
                        self._row_key_map[physical_row] = key  # 维护反向映射
                except Exception as e:
                    global_logger.warning(f"构建键值索引失败（跳过该行）: row={logical_row}, 错误: {e}")

        debug_log(
            f"键值索引构建完成: {len(self._key_row_map)} 条记录 "
            f"(search_mode={is_search_mode})"
        )

        # 更新重建时间戳（重置防抖计时器）
        self._last_rebuild_time = time.time()
        self._skipped_rebuild_count = 0  # 重置跳过计数器

    def _extract_key_from_point(self, point, is_event_data, is_service_data):
        """从测点数据中提取key

        Args:
            point: 测点数据字典
            is_event_data: 是否为事件数据
            is_service_data: 是否为服务数据

        Returns:
            str or None: 测点的key标识符
        """
        try:
            if is_event_data:
                out_params = point.get('outParams', [])
                if isinstance(out_params, list):
                    for param in out_params:
                        if isinstance(param, dict) and 'key' in param:
                            return param['key']
            elif is_service_data:
                return point.get('identifier') or point.get('key', '')
            else:
                return point.get('key', '')
        except Exception:
            pass
        return None

    def find_row_by_key(self, key):
        """O(1)查找：通过key定位物理行号

        引入渐进式重建 + 失败计数器机制：
        - 连续失败达到阈值时自动触发强制重建
        - 记录失败次数用于智能诊断

        Returns:
            int: 表格显示行号（与 QTableWidget 行一致），未找到返回 -1
        """
        if not key:
            return -1

        # 优先从缓存查找
        if key in self._key_row_map:
            return self._key_row_map[key]

        # 检查是否处于"索引失效"状态(连续失败超过阈值)
        current_time = time.time()
        consecutive_failures = getattr(self, '_consecutive_failures', 0)

        if consecutive_failures >= 5:
            # 连续5次查找失败,强制重建(忽略防抖)
            debug_log(
                f"[KeyIndexManager] 连续{consecutive_failures}次查找失败, "
                f"强制重建索引: key={key}"
            )
            self.build_index()
            self._consecutive_failures = 0  # 重置计数器
            self._last_rebuild_time = current_time
            return self._key_row_map.get(key, -1)

        # 原有的防抖逻辑(保留但增强失败追踪)
        time_since_last_rebuild = (current_time - self._last_rebuild_time) * 1000  # 转换为毫秒

        if time_since_last_rebuild < self._REBUILD_DEBOUNCE_MS:
            # 记录失败但不立即放弃(用于渐进式重建判断)
            self._consecutive_failures = consecutive_failures + 1
            self._skipped_rebuild_count += 1

            if self._skipped_rebuild_count <= 3:  # 只输出前3次警告，避免刷屏
                debug_log(
                    f"[KeyIndexManager] 索引重建被防抖跳过: "
                    f"key={key}, 距上次重建={time_since_last_rebuild:.0f}ms "
                    f"(<{self._REBUILD_DEBOUNCE_MS}ms), "
                    f"连续失败={self._consecutive_failures}"
                )
            return -1  # 直接返回未找到，避免频繁重建

        # 超过防抖窗口，执行重建
        debug_log(f"[KeyIndexManager] 键值索引未命中: {key}, 执行索引重建")
        self.build_index()
        self._last_rebuild_time = current_time
        self._consecutive_failures = 0  # 成功重建，重置计数器
        self._skipped_rebuild_count = 0

        return self._key_row_map.get(key, -1)

    def find_key_by_row(self, row):
        """O(1)反向查找：通过物理行号定位key

        支持预取功能的高效行号→key映射
        用于 RealtimeUpdater._get_keys_in_direction() 的智能预取算法。

        Args:
            row: 物理行号（UI显示的行号）

        Returns:
            str or None: 对应的测点key，未找到返回None
        """
        return self._row_key_map.get(row)

    def rebuild_index(self):
        """重建键值索引（当数据发生变化时调用）"""
        self.build_index()
        debug_log("键值索引已重建")

    def get_index_size(self):
        """获取索引大小"""
        return len(self._key_row_map)

    def cleanup(self):
        """清理资源"""
        self._key_row_map.clear()
        self._row_key_map.clear()  # 清理反向映射表
