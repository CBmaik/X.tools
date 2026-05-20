class SortStateManager:
    """排序状态管理器

    管理表格的排序状态，支持：
    - 单列排序（测点名称 / 标识符）
    - 升序/降序切换（仅两种状态）
    - 与搜索过滤协同工作

    状态转换规则：
    - 首次点击某列 → 升序（ASC）
    - 再次点击同列 → 切换为降序（DESC）
    - 再次点击同列 → 切换回升序（ASC）
    - 点击不同列 → 切换到该列的升序（ASC）
    """

    SORT_ASC = 1
    SORT_DESC = 2

    def __init__(self):
        self._sort_column = -1
        self._sort_order = None
        self._sort_key_extractor = None

    def set_sort(self, column, order, key_extractor=None):
        self._sort_column = column
        self._sort_order = order
        self._sort_key_extractor = key_extractor

    def get_sort_state(self):
        return (self._sort_column, self._sort_order, self._sort_key_extractor)

    def is_sorted(self):
        return self._sort_column >= 0 and self._sort_order is not None

    def toggle_sort_order(self):
        if self._sort_order == self.SORT_ASC:
            self._sort_order = self.SORT_DESC
        else:
            self._sort_order = self.SORT_ASC
        return self._sort_order

    def apply_sort_to_data(self, data):
        if not self.is_sorted() or not self._sort_key_extractor:
            return data[:], {i: i for i in range(len(data))}

        indexed_data = list(enumerate(data))
        reverse = (self._sort_order == self.SORT_DESC)
        sorted_indexed = sorted(
            indexed_data,
            key=lambda x: self._sort_key_extractor(x[1]),
            reverse=reverse
        )

        sorted_data = [item[1] for item in sorted_indexed]
        index_mapping = {new_idx: old_idx for new_idx, (old_idx, _) in enumerate(sorted_indexed)}

        return sorted_data, index_mapping

    def apply_sort_with_filter(self, data, filtered_indices):
        """结合过滤和排序（带完整文档说明）

        处理排序与搜索过滤的协同逻辑：
        - 如果有排序状态：先对完整数据排序，再在排序结果中过滤（保持排序顺序）
        - 如果无排序状态：直接返回过滤结果

        ⚠️ 重要提示：
        - data 参数应该是**原始未排序**的数据列表
        - 如果传入已排序的数据，可能会导致意外的双重排序行为
        - 通常应该传入 self.original_data 或初始加载时的数据副本
        - 推荐在 PointsTableCore.fill_data_with_filter() 中使用原始数据调用

        Args:
            data: 完整的原始数据列表（**未排序**）
            filtered_indices: 过滤后的原始索引列表（原始数据的索引）

        Returns:
            tuple: (final_data, final_index_mapping)
                   - final_data: 过滤并排序后的数据
                   - final_index_mapping: 最终索引映射 {新位置: 原始位置}

        算法流程：
        1. 检查是否有排序状态
        2. 如果有排序：对完整数据排序 → 构建反向映射 → 过滤结果保持排序顺序
        3. 如果无排序：直接返回过滤结果

        性能复杂度：
        - 时间：O(N log N) + O(M) （N=总数据量, M=过滤后数量）
        - 空间：O(N) （用于存储排序映射和反向映射）
        """
        if not self.is_sorted():
            # 无排序，直接返回过滤结果
            filtered_data = [data[i] for i in filtered_indices if i < len(data)]
            return filtered_data, {i: idx for i, idx in enumerate(filtered_indices)}

        # 先对完整数据排序，获取排序映射 {新索引: 旧索引}
        sorted_data, sort_mapping = self.apply_sort_to_data(data)

        # 构建反向映射：{旧索引: 新索引}，用于快速查找排序后的位置
        reverse_sort_map = {v: k for k, v in sort_mapping.items()}

        # 将 filtered_indices（原始索引）转换为排序后的索引集合（使用集合推导式优化）
        sorted_filtered_indices = {
            reverse_sort_map[original_idx]
            for original_idx in filtered_indices
            if original_idx in reverse_sort_map
        }

        # 按排序后的顺序提取过滤结果（保持排序顺序）
        final_data = []
        final_index_mapping = {}
        output_pos = 0
        for sorted_idx in range(len(sorted_data)):
            if sorted_idx in sorted_filtered_indices:
                final_data.append(sorted_data[sorted_idx])
                # 记录最终映射：输出位置 → 原始数据位置
                original_idx = sort_mapping[sorted_idx]
                final_index_mapping[output_pos] = original_idx
                output_pos += 1

        return final_data, final_index_mapping
