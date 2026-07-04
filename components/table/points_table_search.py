from PyQt6.QtCore import QObject, pyqtSignal
from utils.logger import global_logger


class PointsTableSearch(QObject):
    """测点表格搜索功能类（纯委托层 - 优化后）

    职责：
    - 作为 UI 层与 SearchLifecycleManager 之间的桥梁
    - 管理搜索相关的信号（search_completed, search_cleared）
    - 委托所有核心逻辑给 SearchLifecycleManager 和 SearchStateManager

    设计原则：
    - 纯委托：不包含任何业务逻辑和本地状态，仅做转发和信号发射
    - 轻量级：所有状态从 SearchStateManager 实时获取
    - 明确依赖：必需组件不可用时抛出明确异常
    - 单一入口：统一通过 SearchLifecycleManager 执行搜索操作
    """

    search_completed = pyqtSignal(list)
    search_cleared = pyqtSignal()

    def __init__(self, table):
        """初始化搜索功能

        Args:
            table: PointsTable 实例
        """
        super().__init__()
        self.table = table

    def search(self, keyword):
        """执行搜索操作（委托给 SearchLifecycleManager）

        根据关键词过滤测点数据，支持按测点名称和标识符进行模糊匹配（大小写不敏感）

        Args:
            keyword: 搜索关键词

        Raises:
            RuntimeError: 当 SearchLifecycleManager 未初始化时
        """
        global_logger.debug(f"[测点搜索] 开始执行搜索，关键词: {repr(keyword)}")

        if not keyword or not keyword.strip():
            global_logger.debug(f"[测点搜索] 空关键词，调用clear_search")
            self.clear_search()
            return

        if not hasattr(self.table, 'search_lifecycle_mgr') or not self.table.search_lifecycle_mgr:
            raise RuntimeError("SearchLifecycleManager 未初始化，无法执行搜索")

        try:
            self.table.search_lifecycle_mgr.execute_search(keyword)
            filtered_indices = self.get_filtered_indices()

            if isinstance(filtered_indices, list):
                self.search_completed.emit(filtered_indices)
            else:
                self.search_completed.emit([])

            global_logger.debug(f"[测点搜索] 搜索完成，匹配数量: {self.get_filtered_count()}")
        except Exception as e:
            global_logger.error(f"[测点搜索] 搜索执行失败: {e}", exc_info=True)
            raise

    def clear_search(self):
        """清除搜索状态，恢复显示全部数据（委托给 SearchLifecycleManager）

        防御性编程：添加重入保护（互斥锁），防止意外循环调用导致栈溢出。
        """
        global_logger.debug("[测点搜索] 执行clear_search")

        if getattr(self, '_is_clearing', False):
            global_logger.warning("[测点搜索] 检测到重入调用，已忽略（防止无限递归）")
            return

        self._is_clearing = True

        try:
            if hasattr(self.table, 'search_lifecycle_mgr') and self.table.search_lifecycle_mgr:
                self.table.search_lifecycle_mgr.clear_search()

            self.search_cleared.emit()
            global_logger.debug("[测点搜索] clear_search完成")
        finally:
            self._is_clearing = False

    def get_filtered_indices(self):
        """获取过滤后的索引列表（委托给 SearchStateManager）

        Returns:
            list: 原始数据索引列表
        """
        if hasattr(self.table, 'search_state_manager') and self.table.search_state_manager:
            return self.table.search_state_manager.get_filtered_indices()
        return []

    def get_filtered_count(self):
        """获取过滤结果数量（委托给 SearchStateManager）

        Returns:
            int: 匹配的数量
        """
        if hasattr(self.table, 'search_state_manager') and self.table.search_state_manager:
            return self.table.search_state_manager.get_filtered_count()
        return 0

    def cleanup(self):
        """清理资源"""
        self.clear_search()

    def __del__(self):
        """析构函数"""
        try:
            self.cleanup()
        except Exception:
            pass
