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
