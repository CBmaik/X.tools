import time


class PointsTableSortEvents:
    """排序事件处理器

    负责：
    - 监听表头点击事件
    - 判断是否为可排序列（根据数据类型动态调整）
    - 触发排序操作
    - 防抖控制

    性能优化：
    - 可排序列配置在初始化时缓存（避免每次点击都判断）
    - 300ms 节流控制（防止快速连续点击）
    """

    # 可排序列根据数据类型静态定义
    SORTABLE_COLUMNS_DEFAULT = {2, 3}       # 默认：测点名称、标识符
    SORTABLE_COLUMNS_EVENT = {2, 3, 4}      # 事件数据：事件类型、事件标识符、测点标识符

    def __init__(self, table):
        from utils.runtime_tuning import table_sort_click_throttle_ms

        self.table = table
        self._last_click_time = 0
        self._click_throttle_ms = table_sort_click_throttle_ms()

        # 初始化时确定并缓存可排序列集合（性能优化）
        # 前提条件：数据类型在初始化后不会动态变化
        self._sortable_columns = (
            self.SORTABLE_COLUMNS_EVENT
            if table.is_event_data
            else self.SORTABLE_COLUMNS_DEFAULT
        )

    def setup_header_click_handler(self):
        """设置表头点击事件监听

        连接QHeaderView的sectionClicked信号
        """
        header = self.table.horizontalHeader()
        header.sectionClicked.connect(self._on_header_clicked)

    def _get_sortable_columns(self):
        """返回缓存的可排序列集合

        Returns:
            set: 当前数据类型对应的可排序列索引集合
        """
        return self._sortable_columns

    def _on_header_clicked(self, logical_index):
        """表头点击事件处理

        Args:
            logical_index: 点击的列的逻辑索引
        """
        # 使用缓存的可排序列集合（避免重复判断）
        if logical_index not in self._sortable_columns:
            return

        # 节流控制
        current_time = time.time() * 1000
        if current_time - self._last_click_time < self._click_throttle_ms:
            return
        self._last_click_time = current_time

        # 触发排序
        if hasattr(self.table, 'sort_manager') and self.table.sort_manager:
            from utils.logger import global_logger
            global_logger.debug(
                f"触发排序: 列{logical_index}, "
                f"数据类型={'事件' if self.table.is_event_data else ('服务' if self.table.is_service_data else '测点')}"
            )
            self.table.sort_manager.sort_by_column(logical_index)
