from utils.logger import global_logger


class IndexMapper:
    """索引映射器 - 统一管理显示行与原始数据索引的映射关系

    职责：
    - 提供显示行号 → 原始数据索引的转换（display_to_data）
    - 边界检查和安全验证
    - 消除多处重复的索引映射逻辑

    设计原则：
    - 安全优先：所有方法都有完善的边界检查和异常保护
    - 统一入口：所有索引转换都通过此类完成，避免分散实现
    - 语义清晰：方法名明确表达转换方向
    """

    def __init__(self, state_manager):
        """初始化索引映射器

        Args:
            state_manager: SearchStateManager 实例（用于获取搜索状态）
        """
        self.state_manager = state_manager
        self._sort_mapping = None           # 正向映射 {新位置: 原始位置}
        self._reverse_sort_mapping = None   # 反向映射 {原始位置: 新位置}（用于O(1)查找）

    def update_sort_mapping(self, sort_index_mapping):
        """更新排序索引映射（同时构建正向和反向映射）

        Args:
            sort_index_mapping: 排序映射字典 {新位置: 原始位置}

        性能优化：
        - 正向映射用于 display_to_data()：O(1) 字典查找
        - 反向映射用于 O(1) 查找（update_sort_mapping 时同步构建）
        - 两者自动同步，确保数据一致性
        """
        try:
            self._sort_mapping = sort_index_mapping if sort_index_mapping else None

            # 构建反向映射 {原始位置: 新位置}（用于 O(1) 反向查找）
            if sort_index_mapping:
                self._reverse_sort_mapping = {
                    v: k for k, v in sort_index_mapping.items()
                }
            else:
                self._reverse_sort_mapping = None

            global_logger.debug(
                f"[IndexMapper] 排序映射已更新，共 "
                f"{len(sort_index_mapping) if sort_index_mapping else 0} 条记录"
            )
        except Exception as e:
            global_logger.error(f"[IndexMapper] update_sort_mapping 失败: {e}")

    def clear_sort_mapping(self):
        """清除排序映射（取消排序时调用）

        同时清除正向映射和反向映射，确保数据一致性
        """
        self._sort_mapping = None
        self._reverse_sort_mapping = None  # 同时清除反向映射
        global_logger.debug("[IndexMapper] 排序映射已清除")

    def display_to_data(self, display_row, data_length):
        """显示行号 → 数据索引

        将用户可见的表格行号转换为可安全用于 points_data[index] 的索引。
        自动处理搜索模式下的 _filtered_indices 映射关系和排序后的映射关系。

        Args:
            display_row: 用户可见的表格行号（物理行）
            data_length: 当前 ``points_data`` 的长度。搜索渲染窗口期内可能为过滤子集长度，
                与全量 ``total_count`` 不同；本方法据此区分子集布局与全量布局。

        Returns:
            int: 可安全用于 points_data[index] 的索引
                 如果无效则返回 -1

        使用示例:
            >>> data_idx = index_mapper.display_to_data(5, len(table.points_data))
            >>> if data_idx >= 0:
            ...     point = table.points_data[data_idx]
        """
        try:
            if not isinstance(display_row, int) or display_row < 0:
                return -1

            if not isinstance(data_length, int) or data_length < 0:
                return -1

            # 优先使用排序映射（如果有）
            if self._sort_mapping:
                if display_row in self._sort_mapping:
                    original_idx = self._sort_mapping[display_row]
                    if 0 <= original_idx < data_length:
                        return original_idx
                    else:
                        global_logger.warning(
                            f"[IndexMapper] 排序映射越界 - "
                            f"显示行={display_row}, 原始索引={original_idx}, "
                            f"数据长度={data_length}"
                        )
                        return -1
                else:
                    global_logger.warning(
                        f"[IndexMapper] 排序映射未找到 - 显示行={display_row}"
                    )
                    return -1

            # 搜索过滤：须区分「过滤子集 points_data」与「已恢复全量 points_data」
            if self.state_manager.is_search_mode():
                original_idx = self.state_manager.map_display_to_original(display_row)

                if original_idx < 0:
                    return -1

                total = self.state_manager.get_total_count()
                fc = self.state_manager.get_filtered_count()

                # 渲染窗口期：fill_data_with_filter 将 points_data 换为子集，行号与下标一致
                if (
                    total > 0
                    and fc > 0
                    and data_length == fc
                    and data_length < total
                ):
                    if 0 <= display_row < data_length:
                        return display_row
                    return -1

                # 全量备份：display_row 经 filtered_indices 映射到全量下标
                if original_idx >= total:
                    global_logger.warning(
                        f"[IndexMapper] 搜索模式映射越界 - "
                        f"显示行={display_row}, 原始索引={original_idx}, "
                        f"全量长度={total}"
                    )
                    return -1

                if data_length < total:
                    # 子集长度与 filtered 条数不一致，避免用全量下标索引子集
                    global_logger.warning(
                        f"[IndexMapper] 搜索模式数据长度异常 - "
                        f"显示行={display_row}, 原始索引={original_idx}, "
                        f"data_length={data_length}, total={total}, fc={fc}"
                    )
                    return -1

                if original_idx >= data_length:
                    global_logger.warning(
                        f"[IndexMapper] 搜索模式映射越界 - "
                        f"显示行={display_row}, 原始索引={original_idx}, "
                        f"数据长度={data_length}"
                    )
                    return -1

                return original_idx
            else:
                if display_row >= data_length:
                    return -1

                return display_row

        except Exception as e:
            global_logger.error(
                f"[IndexMapper] display_to_data 异常: "
                f"display_row={display_row}, data_length={data_length}, 错误={e}"
            )
            return -1

    def get_safe_data_index(self, display_row, data_source):
        """安全获取数据索引（兼容旧接口）

        这是 display_to_data 的便捷封装，自动从数据源获取长度。

        Args:
            display_row: 显示行号
            data_source: 数据源列表（points_data 或 original_data）

        Returns:
            int: 安全的数据索引，无效时返回 -1
        """
        try:
            if data_source is None:
                return -1

            data_length = len(data_source)
            return self.display_to_data(display_row, data_length)

        except Exception as e:
            global_logger.error(
                f"[IndexMapper] get_safe_data_index 异常: "
                f"display_row={display_row}, 错误={e}"
            )
            return -1
