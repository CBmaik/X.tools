"""表格数据源同步管理器

负责将最新数据同步到 points_data 数据源，
支持完整版和静默版两种同步模式。
"""
from utils.logger import global_logger, debug_log


class TableDataSyncManager:
    """表格数据源同步管理器

    职责：
    1. 完整版数据同步（包含事件/服务/普通三种类型判断）
    2. 静默版数据同步（仅更新基础字段，不触发UI）
    3. 维护数据一致性（points_data 与 UI显示保持同步）
    """

    def __init__(self, table_ref, key_index_manager):
        """
        Args:
            table_ref: 表格对象引用
            key_index_manager: 键值索引管理器引用（用于O(1)查找）
        """
        self.table = table_ref
        self.key_index_manager = key_index_manager

    def sync_points_data(self, row, key, latest_data):
        """同步更新 points_data 数据源（完整版）

        根据数据类型（事件/服务/普通）智能选择更新的字段。

        原始实现每次UI更新都执行深拷贝 dict(point_data) 同步到original_data，
        在高频场景下会产生大量内存分配。优化后仅更新points_data，
        original_data将在编辑模式启动时按需同步（参见 PointsTableCore.toggle_edit_mode）。

        Args:
            row: 表格显示行号（与 KeyIndexManager.find_row_by_key / 单元格 row 一致）
            key: 测点标识符
            latest_data: 最新数据字典
        """
        try:
            # 检查表格是否有 points_data 属性
            if not hasattr(self.table, 'points_data'):
                return

            is_event_data = getattr(self.table, 'is_event_data', False)
            is_service_data = getattr(self.table, 'is_service_data', False)

            if not isinstance(row, int) or row < 0:
                debug_log(
                    f"TableDataSyncManager.sync: 无效显示行 row={row}"
                )
                return

            if hasattr(self.table, 'utils') and self.table.utils:
                data_idx = self.table.utils._get_safe_data_index(row)
            else:
                data_idx = row if row < len(self.table.points_data) else -1

            if data_idx < 0 or data_idx >= len(self.table.points_data):
                debug_log(
                    f"TableDataSyncManager.sync: 无法映射显示行到 points_data "
                    f"display_row={row}, data_idx={data_idx}, "
                    f"points_data长度={len(self.table.points_data)}"
                )
                return

            point_data = self.table.points_data[data_idx]

            # 根据数据类型更新对应的字段（轻量级操作，无深拷贝）
            if is_event_data:
                # 事件数据：更新 outParams 中的 val
                if 'outParams' in point_data and point_data['outParams']:
                    if 'val' in latest_data:
                        point_data['outParams'][0]['val'] = latest_data['val']
                # 发布列与合并结果一致（重绘 _fill_publish_data 可读行内数据）
                for field in ('publish_val', 'ts'):
                    if field in latest_data:
                        point_data[field] = latest_data[field]
            elif is_service_data:
                for field in ('val', 'publish_val', 'ts'):
                    if field in latest_data:
                        point_data[field] = latest_data[field]
            else:
                # 普通测点数据：更新相关字段
                for field in (
                    'val', 'unit', '_name', 'readWrite', 'publish_val', 'ts'
                ):
                    if field in latest_data:
                        point_data[field] = latest_data[field]

            # 优化移除：不再立即同步original_data（节省深拷贝开销）
            # original_data将在编辑模式启动时按需同步，确保数据一致性
        except Exception as e:
            global_logger.warning(f"同步更新points_data失败: key={key}, 错误: {e}")

    def sync_points_data_silent(self, key, changed_data):
        """静默同步数据（不触发UI更新）

        用于不可见行的数据保持，确保用户滚动到该行时能看到最新值。
        复用 key_index_manager 进行 O(1) 查找，避免遍历整个 points_data。

        Args:
            key: 测点标识符
            changed_data: 变更数据字典
        """
        try:
            if not hasattr(self.table, 'points_data'):
                return

            display_row = self.key_index_manager.find_row_by_key(key)
            if display_row < 0:
                return

            if hasattr(self.table, 'utils') and self.table.utils:
                data_idx = self.table.utils._get_safe_data_index(display_row)
            else:
                data_idx = (
                    display_row if 0 <= display_row < len(self.table.points_data) else -1
                )

            if data_idx < 0 or data_idx >= len(self.table.points_data):
                debug_log(
                    f"TableDataSyncManager.sync_silent: 无法映射显示行 "
                    f"key={key}, display_row={display_row}, data_idx={data_idx}"
                )
                return

            point_data = self.table.points_data[data_idx]

            for field in (
                'val', 'unit', '_name', 'readWrite', 'publish_val', 'ts'
            ):
                if field in changed_data:
                    point_data[field] = changed_data[field]

        except Exception as e:
            debug_log(f"静默同步失败: key={key}, 错误: {e}")

    def cleanup(self):
        """清理资源"""
        pass
