from PyQt6.QtCore import QObject, pyqtSignal
from utils.logger import global_logger


class SearchStateManager(QObject):
    """搜索状态管理器 - 搜索状态的唯一数据源（Single Source of Truth）

    职责：
    - 集中管理所有搜索相关状态
    - 提供统一的状态查询接口
    - 状态变更时发射通知信号

    设计原则：
    - 单一数据源：所有搜索状态只在此处维护
    - 不可变快照：get_state() 返回状态副本，防止外部意外修改
    - 信号驱动：状态变更通过信号通知，支持响应式更新
    """

    state_changed = pyqtSignal(dict)
    search_activated = pyqtSignal()
    search_deactivated = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._is_active = False
        self._keyword = ""
        self._filtered_indices = []
        self._total_count = 0

    def activate_search(self, keyword, filtered_indices, total_count):
        """激活搜索模式，更新所有状态

        Args:
            keyword: 搜索关键词
            filtered_indices: 过滤后的原始索引列表
            total_count: 原始数据总量
        """
        global_logger.debug(
            f"[SearchStateManager] 激活搜索: keyword={repr(keyword)}, "
            f"匹配数量={len(filtered_indices)}, 总量={total_count}"
        )

        self._is_active = True
        self._keyword = keyword
        self._filtered_indices = list(filtered_indices)  # 创建副本，防止外部修改
        self._total_count = total_count

        state_snapshot = self.get_state()
        self.state_changed.emit(state_snapshot)
        self.search_activated.emit()

        global_logger.debug(
            f"[SearchStateManager] 搜索已激活, 状态快照: {state_snapshot}"
        )

    def deactivate_search(self):
        """取消搜索模式，重置所有状态"""
        global_logger.debug(
            f"[SearchStateManager] 取消搜索: 当前状态 active={self._is_active}, "
            f"keyword={repr(self._keyword)}, filtered_count={len(self._filtered_indices)}"
        )

        self._is_active = False
        self._keyword = ""
        self._filtered_indices = []
        self._total_count = 0

        state_snapshot = self.get_state()
        self.state_changed.emit(state_snapshot)
        self.search_deactivated.emit()

        global_logger.debug("[SearchStateManager] 搜索已取消，状态已重置")

    def get_state(self):
        """获取当前状态的不可变快照

        Returns:
            dict: 包含所有状态字段的字典（副本，修改不影响内部状态）
        """
        return {
            'is_active': self._is_active,
            'keyword': self._keyword,
            'filtered_indices': list(self._filtered_indices),
            'filtered_count': len(self._filtered_indices),
            'total_count': self._total_count,
        }

    def is_search_mode(self):
        """是否处于搜索会话（含关键词但零条匹配）

        与 ``is_active()`` 一致：只要用户发起过搜索且未清除，即为 True。
        零条匹配时 ``_filtered_indices`` 为空，但仍属搜索态，供表格行数/索引与 UI 一致。

        Returns:
            bool: 搜索是否激活（含零条结果）
        """
        return self._is_active

    def is_active(self):
        """搜索功能是否激活（可能无结果）

        Returns:
            bool: 是否激活（即使结果为空）
        """
        return self._is_active

    def get_keyword(self):
        """获取当前搜索关键词

        Returns:
            str: 当前关键词
        """
        return self._keyword

    def get_filtered_indices(self):
        """获取过滤索引列表（副本）

        Returns:
            list[int]: 原始数据索引列表的副本
        """
        return self._filtered_indices[:]

    def get_filtered_count(self):
        """获取过滤结果数量

        Returns:
            int: 匹配的数量
        """
        return len(self._filtered_indices)

    def get_total_count(self):
        """获取原始数据总量

        Returns:
            int: 数据总量
        """
        return self._total_count

    def map_display_to_original(self, display_row):
        """显示行号 → 原始数据索引

        Args:
            display_row: 表格显示行索引（用户可见的行号）

        Returns:
            int: 原始数据索引
                 如果未处于搜索模式或索引无效，返回 -1
        """
        if not self._is_active or not self._filtered_indices:
            return -1

        if not isinstance(display_row, int) or display_row < 0:
            return -1

        if display_row >= len(self._filtered_indices):
            return -1

        original_idx = self._filtered_indices[display_row]
        return original_idx

    def map_original_to_display(self, original_idx):
        """原始数据索引 → 显示行号（如果可见）

        Args:
            original_idx: 原始数据索引

        Returns:
            int: 显示行号（如果在当前过滤结果中）
                 如果不在过滤结果中或未搜索，返回 -1
        """
        if not self._is_active or not self._filtered_indices:
            return -1

        try:
            return self._filtered_indices.index(original_idx)
        except ValueError:
            return -1

    def update_filtered_indices(self, new_indices):
        """更新过滤索引列表（用于删除/新增后的同步）

        Args:
            new_indices: 新的过滤索引列表
        """
        old_count = len(self._filtered_indices)
        self._filtered_indices = list(new_indices)

        global_logger.debug(
            f"[SearchStateManager] 过滤索引已更新: {old_count} → {len(self._filtered_indices)}"
        )

        state_snapshot = self.get_state()
        self.state_changed.emit(state_snapshot)

        # 不再在「匹配条数为 0」时自动 deactivate：否则与 execute_search 零结果、
        # fill_data_with_filter 展示空表冲突，并会误清关键词导致崩溃/幽灵添加行。

    def cleanup(self):
        """清理资源"""
        self.deactivate_search()
