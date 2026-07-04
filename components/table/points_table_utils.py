import time
from PyQt6.QtCore import Qt
from utils.logger import global_logger

class PointsTableUtils:
    """测点列表工具类，负责工具方法和辅助函数"""

    def __init__(self, table):
        self.table = table

    def cleanup(self):
        """清理资源（仅负责 PointsTableCore.cleanup 未覆盖的部分）"""
        try:
            global_logger.debug("开始清理PointsTable资源")

            eh = getattr(self.table, "event_handler", None)
            if eh is not None:
                try:
                    eh.cleanup()
                except Exception:
                    pass
            else:
                try:
                    self.table.cellClicked.disconnect()
                except TypeError:
                    pass

            search_manager = getattr(self.table, "search_manager", None)
            if search_manager is not None:
                try:
                    search_manager.cleanup()
                except Exception as e:
                    global_logger.debug(f"清理search_manager失败: {e}")
                finally:
                    self.table.search_manager = None

            self.table.data_validator = None
            self.table.data_formatter = None

            self.table.parent = None
            self.table.tooltip = None

            global_logger.debug("PointsTable资源清理完成")
        except Exception as e:
            global_logger.debug(f"清理PointsTable资源时发生异常: {e}")

    def _create_hyperlink_item(self, text):
        """创建超链接表格项"""
        from components.hyperlink_table_item import HyperlinkTableItem
        return HyperlinkTableItem(text)

    def format_timestamp(self, timestamp):
        """格式化时间戳（支持 int/float/str；毫秒先换算为秒，与 DataFormatter 一致）。"""
        if timestamp is None or timestamp == '':
            return ''
        try:
            if isinstance(timestamp, str):
                ts = float(timestamp.strip())
            else:
                ts = float(timestamp)
            if ts > 10**12:
                ts = ts / 1000.0
            return time.strftime('%m-%d %H:%M:%S', time.localtime(ts))
        except (ValueError, TypeError, OSError, OverflowError):
            return ''

    def _is_object_alive(self):
        """检查 PyQt6 C++ 底层对象是否仍然存活"""
        if getattr(self.table, '_cleaned', False):
            return False
        try:
            # 尝试访问一个轻量级属性，检查C++对象是否存在
            # 使用 sip 模块进行精确检查（如果可用）
            try:
                from sip import isdeleted
                return not isdeleted(self.table)
            except ImportError:
                # sip 不可用，使用备用方案：尝试调用一个安全的方法
                self.table.testAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
                return True
        except (RuntimeError, AttributeError):
            # RuntimeError: C++ 对象已被删除
            # AttributeError: Python包装器已损坏
            return False

    def _safe_enable_updates(self):
        """安全地启用UI更新（带异常保护 + 对象存活检查）"""
        # 首先检查对象是否仍然存活
        if not self._is_object_alive():
            from utils.logger import global_logger
            global_logger.warning("_safe_enable_updates: PointsTable 对象已销毁，仅重置状态标志")
            self.table._is_rendering = False
            return

        try:
            if not self.table.updatesEnabled():
                self.table.setUpdatesEnabled(True)
        except Exception as e:
            from utils.logger import global_logger
            global_logger.warning(f"恢复UI更新状态失败: {e}")
        finally:
            # 无论成功与否，都重置渲染状态标志
            self.table._is_rendering = False

    def _get_safe_data_index(self, physical_row):
        """安全获取数据索引（统一入口，处理搜索模式映射）

        将表格显示的物理行号转换为安全的数据访问索引，
        通过 IndexMapper 自动处理搜索模式下的映射关系。

        Args:
            physical_row: 表格显示的物理行号（用户可见的行号）

        Returns:
            int: 安全的数据索引（可直接用于 points_data[index]）
                 如果无效则返回 -1

        使用示例:
            >>> data_index = self.table.utils._get_safe_data_index(5)
            >>> if data_index >= 0:
            ...     point_data = self.table.points_data[data_index]
        """
        try:
            # 基础检查
            if not self.table.points_data:
                return -1

            if not isinstance(physical_row, int) or physical_row < 0:
                return -1

            # 使用 IndexMapper（必需组件）
            if self.table.index_mapper:
                return self.table.index_mapper.get_safe_data_index(
                    physical_row,
                    self.table.points_data
                )

            # IndexMapper 不可用时的降级处理（非搜索模式直接返回）
            if physical_row < len(self.table.points_data):
                return physical_row
            else:
                return -1

        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f"_get_safe_data_index 异常: physical_row={physical_row}, 错误={e}")
            return -1

    def _get_complete_data_source(self):
        """安全获取完整的数据源（优先返回原始完整数据）

        在搜索模式下，points_data 可能被临时替换为过滤后的子集。
        此方法始终返回完整的原始数据，用于需要访问全部记录的场景。

        Returns:
            list: 完整的测点数据列表（original_data 或 points_data）

        使用场景:
            - 显示历史记录
            - 导出数据
            - 需要遍历所有测点的操作
        """
        # 优先返回 original_data（完整的原始备份）
        if self.table.original_data is not None:
            return self.table.original_data

        if self.table.points_data is not None:
            return self.table.points_data

        # 兜底：返回空列表
        return []