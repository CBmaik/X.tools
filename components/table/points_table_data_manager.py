from PyQt6.QtWidgets import QMessageBox
from utils.file_save_manager import global_file_save_manager
from utils.timestamp_cache import global_timestamp_cache


class PointsTableDataManager:
    """测点表格数据管理类，负责数据的基本管理

    v6.2优化：集成TimestampCache，减少time.time()系统调用
    """

    def __init__(self, table):
        """初始化数据管理类"""
        self.table = table

        # ✅ v6.2新增：时间戳缓存器
        self._ts_cache = global_timestamp_cache
    
    def save_changes(self, row):
        """保存修改（增强日志：显示索引映射详情）"""
        from utils.logger import global_logger

        # ✅ 修复#3: 统一使用安全的数据索引获取方法（防止搜索模式下索引不一致）
        data_row_index = self.table.utils._get_safe_data_index(row)
        if data_row_index < 0 or data_row_index >= len(self.table.points_data):
            self._show_error_message("无效的行索引！")
            return

        # 延迟深拷贝策略：仅在保存时才进行深拷贝，避免初始化时的性能开销
        if self.table.original_data is self.table.points_data:
            self.table.original_data = [dict(point) for point in self.table.points_data]

        # 获取当前状态信息用于日志记录
        is_search_mode = getattr(self.table, '_is_search_mode', False)
        original_data_len = len(self.table.original_data)
        points_data_len = len(self.table.points_data) if hasattr(self.table, 'points_data') else 0

        # 记录索引日志（包含映射关系）
        global_logger.debug(
            f"[测点保存] 开始保存修改，物理行: {row}, 数据索引: {data_row_index}, 搜索模式: {is_search_mode}, "
            f"原始数据长度: {original_data_len}, 当前显示数据长度: {points_data_len}"
        )

        # 判断是否为新建数据（通过比较数据索引与原始数据长度）
        is_new = data_row_index >= original_data_len

        global_logger.debug(
            f"[测点保存] 是否为新建数据: {is_new}, 数据索引: {data_row_index}, 原始数据长度: {original_data_len}"
        )

        # 验证数据
        data_type = 'event' if self.table.is_event_data else 'point'
        validation_passed, error_message = self.table.data_validator.validate_data(row, self.table, data_type, is_new)

        if validation_passed:
            # 保存数据
            if self.table.is_event_data:
                validation_passed, error_message = self._save_event_data(row)
            else:
                validation_passed, error_message = self._save_point_data(row)

        # 显示错误提示
        if not validation_passed:
            if self.table.tooltip:
                self.table.tooltip.show_tooltip(error_message, status="error")
            return

        # 保存到文件
        if self.table.tab_title and self.table.file_name:
            file_path = self.table.messagebody_dir + '/' + self.table.tab_title + '/' + self.table.file_name

            # ✅ 修复#3续: 使用安全的数据索引获取当前修改的行数据
            current_row_data = self.table.points_data[data_row_index]

            # 使用单行更新，而不是批量保存整个列表
            success = global_file_save_manager.queue_single_save(file_path, current_row_data)

            global_logger.debug(
                f"[测点保存] 保存到文件成功，文件路径: {file_path}, "
                f"数据索引: {data_row_index}, 单行更新: {success}"
            )

            # 显示保存结果提示
            if self.table.tooltip:
                self.table.tooltip.show_tooltip("保存成功！", status="success")
        else:
            global_logger.debug(
                f"[测点保存] 跳过文件保存，tab_title: {self.table.tab_title}, "
                f"file_name: {self.table.file_name}"
            )

        # 切换回非编辑模式
        self.table.toggle_edit_mode(row, False)

        global_logger.debug(f"[测点保存] 保存完成，数据索引: {data_row_index}, 已退出编辑模式")

        # ✅ 关键新增：保存成功后立即强制刷新该行UI
        # 解决搜索模式下 RealtimeUpdater 因竞态条件跳过更新的问题
        self._force_refresh_ui_after_save(row)

    def _get_data_row_index(self, row, context="通用"):
        """
        统一的搜索模式索引映射方法

        将物理行号转换为正确的数据索引，通过 IndexMapper 自动处理搜索模式下的映射关系。
        此方法提取自 _save_event_data、_save_point_data、_force_refresh_ui_after_save 的共同逻辑。

        Args:
            row: 物理行号
            context: 调用上下文（用于日志）

        Returns:
            int: 数据索引
        """
        from utils.logger import global_logger

        # 使用 IndexMapper（必需组件）
        if hasattr(self.table, 'index_mapper') and self.table.index_mapper:
            pdata_len = (
                len(self.table.points_data)
                if hasattr(self.table, 'points_data') and self.table.points_data
                else 0
            )
            data_row_index = self.table.index_mapper.display_to_data(row, pdata_len)
            if data_row_index >= 0:
                global_logger.debug(
                    f"[测点保存] {context}索引映射: "
                    f"物理行{row} → 数据索引{data_row_index}"
                )
                return data_row_index

            global_logger.warning(
                f"[测点保存] {context}索引无效: 物理行={row}"
            )
            # 仅过滤子集布局下，行号与 points_data 下标一致；全量下禁止误用 row
            sm = getattr(self.table, 'search_state_manager', None)
            if sm and sm.is_search_mode():
                total = sm.get_total_count()
                fc = sm.get_filtered_count()
                if (
                    total > 0
                    and fc > 0
                    and pdata_len == fc
                    and pdata_len < total
                    and 0 <= row < pdata_len
                ):
                    return row
            return -1

        # IndexMapper 不可用时的降级处理
        global_logger.warning(f"[测点保存] IndexMapper 不可用，使用物理行索引")
        return row

    def _get_value_from_widget(self, row, val_col_index):
        """从编辑组件获取值"""
        mapped_value = ''
        if self.table.cellWidget(row, val_col_index):
            value_widget = self.table.cellWidget(row, val_col_index)
            # 检查是否为服务数据的输入框
            if self.table.is_service_data and hasattr(value_widget, 'text'):
                mapped_value = value_widget.text().strip()
            elif hasattr(value_widget, 'get_value'):
                # 普通测点数据的自定义编辑组件
                mapped_value = value_widget.get_value()
        return mapped_value
    
    def _save_event_data(self, row):
        """保存事件数据（修复搜索模式下行索引映射问题）

        ✅ 关键修复：
        - 与 _save_point_data 相同的索引映射逻辑
        - 确保搜索模式下使用正确的原始索引
        """
        validation_passed = True
        error_message = ""

        # 获取单元格文本值（这部分不变）
        event_type_display = self.table.get_cell_text(row, 2)
        event_code = self.table.get_cell_text(row, 3)
        point_key = self.table.get_cell_text(row, 4)
        expression = self.table.get_cell_text(row, 5)
        mapped_value = self.table.get_cell_text(row, 6)

        # 转换为后端值
        event_type = self.table.data_formatter.get_event_type_backend(event_type_display)

        # ✅ 关键修复：使用统一的索引映射方法（消除重复代码）
        data_row_index = self._get_data_row_index(row, "事件数据")

        # ✅ 使用正确的索引更新数据（拒绝 -1，避免 Python 负下标误写）
        if 0 <= data_row_index < len(self.table.points_data):
            try:
                # 更新事件数据
                self.table.points_data[data_row_index]['type'] = event_type
                self.table.points_data[data_row_index]['code'] = event_code
                self.table.points_data[data_row_index]['expression'] = expression

                # 确保outParams数组存在
                if 'outParams' not in self.table.points_data[data_row_index]:
                    self.table.points_data[data_row_index]['outParams'] = []

                # 确保outParams数组中有至少一个元素
                if not self.table.points_data[data_row_index]['outParams']:
                    self.table.points_data[data_row_index]['outParams'].append({})

                # 更新outParams中的key和val
                self.table.points_data[data_row_index]['outParams'][0]['key'] = point_key
                self.table.points_data[data_row_index]['outParams'][0]['val'] = mapped_value

                # 同步到原始数据备份（使用相同的正确索引）
                self._sync_to_original_data(data_row_index)
            except Exception as e:
                from utils.logger import global_logger
                global_logger.error(f"更新event points_data[{data_row_index}]失败: {e}")
                validation_passed = False
                error_message = str(e)
        else:
            from utils.logger import global_logger
            global_logger.error(
                f"[测点保存] 数据索引越界(事件数据): data_row_index={data_row_index}, "
                f"points_data长度={len(self.table.points_data)}"
            )
            validation_passed = False
            error_message = f"数据索引越界: {data_row_index}"

        return validation_passed, error_message
    
    def _save_point_data(self, row):
        """保存测点数据（修复搜索模式下行索引映射问题）

        ✅ 关键修复：
        - 搜索模式下，物理行索引 ≠ 原始数据索引
        - 必须通过 _filtered_indices 映射到正确的原始索引
        - 避免竞态条件导致的数据位置错误
        """
        validation_passed = True
        error_message = ""

        # 获取当前行数据
        # 使用通用方法从单元格获取文本值 ✨
        if self.table.is_service_data:
            service_name = self.table.get_cell_text(row, 2)
            identifier = self.table.get_cell_text(row, 3)
        else:
            name = self.table.get_cell_text(row, 2)
        key_col_index = 4 if self.table.is_service_data else 3
        key_widget = self.table.cellWidget(row, key_col_index) if hasattr(self.table, 'cellWidget') else None
        if self.table.is_service_data and key_widget is not None and hasattr(key_widget, 'get_value'):
            key = key_widget.get_value().strip()
        else:
            key = self.table.get_cell_text(row, key_col_index)

        # 获取值配置
        val_col_index = 6 if self.table.is_event_data else (5 if self.table.is_service_data else 4)
        mapped_value = self._get_value_from_widget(row, val_col_index)

        # ✅ 关键修复：使用统一的索引映射方法（消除重复代码）
        data_row_index = self._get_data_row_index(row, "测点数据")

        # ✅ 使用正确的索引更新数据（拒绝 -1，避免 Python 负下标误写）
        if 0 <= data_row_index < len(self.table.points_data):
            # 更新数据
            if self.table.is_service_data:
                # 服务数据：第 2 列服务名称，第 3 列标识符
                self.table.points_data[data_row_index]['identifier'] = identifier
                self.table.points_data[data_row_index]['ServiceName'] = service_name
                self.table.points_data[data_row_index]['key'] = key
                self.table.points_data[data_row_index]['val'] = mapped_value
                from components.common.service_input_keys import parse_service_input_keys

                in_keys = parse_service_input_keys(key)
                self.table.points_data[data_row_index]['inputParams'] = [
                    {'pointKey': k} for k in in_keys
                ]
                out_keys = parse_service_input_keys(mapped_value)
                self.table.points_data[data_row_index]['outputParams'] = [
                    {'pointKey': k} for k in out_keys
                ]
            else:
                # 普通测点数据
                self.table.points_data[data_row_index]['_name'] = name
                self.table.points_data[data_row_index]['key'] = key
                self.table.points_data[data_row_index]['val'] = mapped_value

                # 保留readWrite字段（如果存在）
                if 'readWrite' not in self.table.points_data[data_row_index]:
                    self.table.points_data[data_row_index]['readWrite'] = 'r'  # 默认值为只读

                # 移除value_type字段（如果存在）
                if 'value_type' in self.table.points_data[data_row_index]:
                    del self.table.points_data[data_row_index]['value_type']

            # 同步更新原始数据备份（使用相同的正确索引）
            self._sync_to_original_data(data_row_index)
        else:
            from utils.logger import global_logger
            global_logger.error(
                f"[测点保存] 数据索引越界: data_row_index={data_row_index}, "
                f"points_data长度={len(self.table.points_data)}"
            )
            validation_passed = False
            error_message = f"数据索引越界: {data_row_index}"

        return validation_passed, error_message
    
    def delete_row(self, row, skip_confirm=False):
        """删除行
        
        参数:
        row: 行索引
        skip_confirm: 是否跳过确认对话框，用于批量删除
        """
        # 防止重复调用
        if hasattr(self, '_is_deleting') and self._is_deleting:
            return
        
        # 设置删除操作标志
        self._is_deleting = True
        
        # 创建数据备份，用于事务回滚
        backup_data = None
        backup_original_data = None
        operation_success = False  # ✅ 新增：标记操作是否真正成功（用于控制通知时机）
        
        try:
            # 延迟深拷贝策略：仅在删除时才进行深拷贝，避免初始化时的性能开销
            if self.table.original_data is self.table.points_data:
                self.table.original_data = [dict(point) for point in self.table.points_data]

            # 索引边界检查
            if not hasattr(self.table, 'points_data') or not self.table.points_data:
                self._show_error_message("没有数据可删除！")
                return

            if row < 0 or row >= len(self.table.points_data):
                self._show_error_message("无效的行索引！")
                return

            # 二次确认（批量删除时跳过）
            from components.confirm_dialog import ConfirmDialog
            if not skip_confirm and not ConfirmDialog.show_confirm(self.table, title="确认删除", message="您确定要删除这一行吗？"):
                return
            
            # 记录删除前的数据长度
            before_length = len(self.table.points_data)
            
            # 创建数据备份
            backup_data = [dict(point) for point in self.table.points_data]
            backup_original_data = [dict(point) for point in self.table.original_data]
            
            # 清理行相关的资源
            self._cleanup_row_resources(row)

            # 获取原始数据索引（不再支持筛选模式，索引一一对应）
            original_index = row

            # 通知搜索生命周期管理器
            if hasattr(self.table, 'search_lifecycle_mgr') and self.table.search_lifecycle_mgr:
                try:
                    self.table.search_lifecycle_mgr.on_data_deleted(original_index)
                except Exception as e:
                    from utils.logger import global_logger
                    global_logger.debug(f"通知搜索生命周期管理器删除事件失败: {e}")

            # 从数据列表中删除行
            points_data_deleted = False
            if 0 <= row < len(self.table.points_data):
                self.table.points_data.pop(row)
                points_data_deleted = True

            # 记录删除后的数据长度
            after_length = len(self.table.points_data)

            # 验证只删除了一行
            if after_length != before_length - 1:
                # 回滚数据
                if backup_data and backup_original_data:
                    self._rollback_data(backup_data, backup_original_data)
                self._show_error_message(f"删除操作异常：期望删除1行，实际删除{before_length - after_length}行")
                return  # ✅ 不设置 operation_success，finally 中不会发送错误通知

            # ✅ 新增：标记操作完全成功（只有到这里才说明操作真正完成）
            operation_success = True

            # 从原始数据中删除对应记录
            if points_data_deleted:
                # 直接从 original_data 中删除指定索引的记录
                if 0 <= original_index < len(self.table.original_data):
                    self.table.original_data.pop(original_index)
            
            # 更新总行数
            self.table.total_rows = len(self.table.points_data)
            
            # 确保索引与数据的一致性
            self._ensure_index_consistency()
            
            # 保存到文件
            if self.table.tab_title and self.table.file_name:
                file_path = self.table.messagebody_dir + '/' + self.table.tab_title + '/' + self.table.file_name
                # 使用original_data保存（问题#7修复：确保数据一致性）
                global_file_save_manager.queue_save(file_path, self.table.original_data)
                
                # 显示删除结果提示
                if self.table.tooltip:
                    self.table.tooltip.show_tooltip("删除成功！", status="success")
            
            # 优化：只删除表格中的对应行，而不是重新填充整个表格
            # 这样可以提高性能，特别是对于大量数据
            if row < self.table.rowCount():
                # 保存当前表格行数
                current_row_count = self.table.rowCount()
                
                # 删除行
                self.table.removeRow(row)
                
                # 计算删除后的表格行数
                new_row_count = current_row_count - 1
                
                # 更新删除行之后的所有行的序号和按钮
                for i in range(row, new_row_count - 1):  # 减1是因为最后一行是添加按钮
                    # 检查索引是否有效
                    if i < self.table.rowCount():
                        # 更新序号列
                        index_item = self.table.item(i, 1)
                        if index_item:
                            index_item.setText(str(i + 1))
                        
                        # 重新创建操作列按钮，确保事件绑定到正确的行索引
                        if hasattr(self.table.ui_manager, '_create_action_buttons'):
                            self.table.ui_manager._create_action_buttons(i)
                
                # 更新添加按钮行位置
                if hasattr(self.table.ui_manager, '_update_add_button_row'):
                    self.table.ui_manager._update_add_button_row()
                
                # 更新行高
                if hasattr(self.table.ui_manager, '_set_row_heights'):
                    self.table.ui_manager._set_row_heights()
            else:
                # 如果行索引无效，才重新填充整个表格
                self.table.fill_data()
        except Exception as e:
            # 捕获并处理异常，回滚数据
            if backup_data and backup_original_data:
                self._rollback_data(backup_data, backup_original_data)
                self.table.total_rows = len(self.table.points_data)
                self._ensure_index_consistency()
            
            # 显示错误提示
            error_message = f"删除操作失败：{str(e)}"
            self._show_error_message(error_message)
            
            # 记录异常
            from utils.logger import global_logger
            global_logger.error(f"删除行时发生异常: {str(e)}")
            
            # 重新填充数据，确保界面显示正确
            self.table.fill_data()
        finally:
            # 重置删除操作标志
            self._is_deleting = False

            # ✅ 改进：仅当操作完全成功时才通知标签更新（防止回滚后发送错误通知）
            if operation_success and 'before_length' in dir() and 'after_length' in dir():
                actual_delta = after_length - before_length
                if actual_delta != 0:
                    self._notify_card_label_update(delta=actual_delta)
    
    def _notify_card_label_update(self, delta=0):
        """通知文件卡片标签更新（带防抖机制）

        Args:
            delta: 数量变化量 (+1 添加, -1 删除)
        """
        try:
            from utils.data_change_notifier import global_data_change_notifier
            from utils.logger import debug_log

            # ✅ 增强：验证数据源有效性（防止无效路径构建）
            file_name = getattr(self.table, 'file_name', None)
            tab_title = getattr(self.table, 'tab_title', None)
            messagebody_dir = getattr(self.table, 'messagebody_dir', None)

            if not all([file_name, tab_title, messagebody_dir]):
                debug_log(
                    f"卡片标签同步跳过：数据源不完整 "
                    f"(file={file_name}, tab={tab_title}, dir={messagebody_dir})"
                )
                return

            # 构建文件路径
            file_path = f"{messagebody_dir}/{tab_title}/{file_name}"

            # 根据数据类型确定变更类型
            if self.table.is_event_data:
                data_type = 'event'
                delta_events = delta
                delta_points = 0
                delta_services = 0
            elif self.table.is_service_data:
                data_type = 'service'
                delta_services = delta
                delta_points = 0
                delta_events = 0
            else:
                data_type = 'point'
                delta_points = delta
                delta_events = 0
                delta_services = 0

            # 发射通知信号
            global_data_change_notifier.notify_file_stats_changed(
                file_path=file_path,
                data_type=data_type,
                delta_points=delta_points,
                delta_events=delta_events,
                delta_services=delta_services
            )

        except Exception as e:
            from utils.logger import global_logger
            global_logger.debug(f"通知卡片标签更新失败: {e}")

    def _show_error_message(self, message):
        """显示错误信息"""
        if self.table.tooltip:
            self.table.tooltip.show_tooltip(message, status="error")
        else:
            QMessageBox.warning(self.table, "删除失败", message)
    
    def _rollback_data(self, backup_data, backup_original_data):
        """回滚数据到备份状态"""
        try:
            # 恢复数据
            self.table.points_data = backup_data
            self.table.original_data = backup_original_data
            
            # 记录回滚操作
            from utils.logger import global_logger
            global_logger.debug("删除操作失败，数据已回滚到备份状态")
        except Exception as e:
            # 记录回滚异常
            from utils.logger import global_logger
            global_logger.error(f"数据回滚失败: {str(e)}")
    
    def _ensure_index_consistency(self):
        """确保索引与数据的一致性"""
        try:
            # 确保 points_data 和 original_data 长度一致
            if hasattr(self.table, 'points_data') and hasattr(self.table, 'original_data'):
                if len(self.table.points_data) != len(self.table.original_data):
                    # 调整 original_data 长度以匹配 points_data
                    self.table.original_data = self.table.original_data[:len(self.table.points_data)]
                    
            # 确保 total_rows 与实际数据长度一致
            if hasattr(self.table, 'points_data'):
                self.table.total_rows = len(self.table.points_data)
            
            # 记录索引一致性检查
            from utils.logger import global_logger
            global_logger.debug(f"索引一致性检查完成，数据长度: {len(self.table.points_data) if hasattr(self.table, 'points_data') else 0}")
        except Exception as e:
            # 记录一致性检查异常
            from utils.logger import global_logger
            global_logger.error(f"索引一致性检查失败: {str(e)}")
    
    def _cleanup_row_resources(self, row):
        """清理行相关的资源"""
        try:
            # 优先使用UI管理器的组件回收方法（性能优化：复用组件）
            if hasattr(self.table, 'ui_manager') and hasattr(self.table.ui_manager, '_cleanup_row_ui'):
                self.table.ui_manager._cleanup_row_ui(row)
            else:
                # 降级处理：直接删除所有单元格组件
                for col in range(self.table.columnCount()):
                    widget = self.table.cellWidget(row, col)
                    if widget:
                        widget.deleteLater()
            
            # 清理编辑模式状态
            if hasattr(self.table, 'editing_rows') and row in self.table.editing_rows:
                self.table.editing_rows.remove(row)
            
            # 清理实时更新中的数据
            # 清理实时更新数据和数据缓存（使用统一的辅助方法，消除重复代码）
            key = self._get_point_key_from_row(row)

            if hasattr(self.table, 'realtime_updater') and hasattr(self.table.realtime_updater, 'last_update_data'):
                self._safe_delete_from_dict(
                    self.table.realtime_updater.last_update_data,
                    key,
                    "清理实时更新数据"
                )

            if hasattr(self.table, 'data_cache'):
                self._safe_delete_from_dict(
                    self.table.data_cache,
                    key,
                    "清理数据缓存"
                )
        except Exception as e:
            # 记录异常但不影响主流程
            from utils.logger import global_logger
            global_logger.error(f"清理行资源时发生异常: {str(e)}")

    def _get_point_key_from_row(self, row):
        """
        从指定行获取测点key（统一的事件/测点数据key提取逻辑）

        Args:
            row: 行索引

        Returns:
            str: 测点key，如果无效则返回空字符串
        """
        try:
            if not hasattr(self.table, 'points_data') or not 0 <= row < len(self.table.points_data):
                return ''

            if self.table.is_event_data:
                out_params = self.table.points_data[row].get('outParams', [{}])
                return out_params[0].get('key', '') if out_params else ''
            else:
                return self.table.points_data[row].get('key', '')
        except Exception:
            return ''

    def _safe_delete_from_dict(self, target_dict, key, error_context=""):
        """
        安全地从字典中删除条目（带异常保护和日志）

        Args:
            target_dict: 目标字典
            key: 要删除的键
            error_context: 错误上下文描述（用于日志）
        """
        try:
            if key and key in target_dict:
                del target_dict[key]
        except Exception as e:
            from utils.logger import global_logger
            global_logger.debug(f"{error_context}时发生异常: {str(e)}")

    def cancel_edit(self, row):
        """取消编辑"""
        # 获取正确的原始数据索引（直接使用当前行索引）
        original_index = row

        # 检查索引是否有效
        if not self.table.original_data or original_index >= len(self.table.original_data):
            return

        original_point = self.table.original_data[original_index]
        # 判断是否为新增数据
        is_new_data = False
        if self.table.is_event_data:
            # 事件数据：检查outParams中的key是否为空
            out_params = original_point.get('outParams', [{}])
            key_val = out_params[0].get('key', '') if out_params else ''
            is_new_data = not key_val.strip()
        else:
            # 测点数据：检查key是否为空
            is_new_data = not original_point.get('key', '').strip()

        if is_new_data:
            # ✅ 新增：记录取消前的数据长度（用于计算实际变化量）
            before_cancel_length = len(self.table.points_data)

            # 新增数据，删除该行
            # 从 points_data 中删除行
            if row < len(self.table.points_data):
                self.table.points_data.pop(row)

            # 从 original_data 中删除行（使用原始索引）
            if original_index < len(self.table.original_data):
                self.table.original_data.pop(original_index)

            # ✅ 新增：计算实际变化量并通知标签更新
            after_cancel_length = len(self.table.points_data)
            actual_delta = after_cancel_length - before_cancel_length

            if actual_delta != 0:
                self._notify_card_label_update(delta=actual_delta)

            # 重新创建表格
            self.table.parent.clear_content()
            if self.table.is_event_data:
                self.table.parent.show_events_list(self.table.file_name, self.table.points_data)
            else:
                # 传递data_type参数，保持当前tab页选中状态
                data_type = 'service' if self.table.is_service_data else None
                self.table.parent.show_points_list(self.table.file_name, self.table.points_data, data_type=data_type)
        else:
            # 已有数据，恢复原始数据
            if self.table.is_event_data:
                # 恢复事件数据
                self._restore_event_data(row, original_point)
            else:
                # 恢复测点数据
                self._restore_point_data(row, original_point)

            # 切换回非编辑模式
            self.table.toggle_edit_mode(row, False)

    def add_new_point(self):
        """添加新的数据点

        该方法负责创建一个新的数据点，并将其添加到表格中。添加后，新行将自动进入编辑模式，并滚动到可见区域。
        """
        # 检查是否正在执行添加操作，防止重复调用
        if hasattr(self.table, '_is_adding_point') and self.table._is_adding_point:
            return

        # 设置添加操作标志
        self.table._is_adding_point = True

        try:
            # 获取当前时间戳，用于新数据点
            # ✅ v6.2优化：使用强制刷新保证时间戳精度
            current_ts = int(self._ts_cache.get_now(force_refresh=True) * 1000)

            # 根据数据类型创建新的数据点
            new_point = self._create_new_point(current_ts)

            # 将新数据添加到数据列表中
            self.table.points_data.append(new_point)

            # 确保original_data是points_data的深拷贝
            self.table.original_data = [dict(point) for point in self.table.points_data]

            # 更新总行数，确保新增按钮始终在表格末尾
            self.table.total_rows = len(self.table.points_data)

            # 计算新添加行的索引
            new_row_index = len(self.table.points_data) - 1

            # 通知搜索生命周期管理器
            if hasattr(self.table, 'search_lifecycle_mgr') and self.table.search_lifecycle_mgr:
                try:
                    self.table.search_lifecycle_mgr.on_data_added(new_row_index)
                except Exception as e:
                    from utils.logger import global_logger
                    global_logger.debug(f"通知搜索生命周期管理器新增事件失败: {e}")

            # 直接添加新行到表格
            self.table.insertRow(new_row_index)

            # 填充新行数据
            self.table.ui_manager._fill_row_data(new_row_index, new_point)

            # 更新添加按钮行位置
            self.table.ui_manager._update_add_button_row()

            # 确保新行存在且可见
            if new_row_index < self.table.total_rows:
                # 设置新行为编辑状态，方便用户输入数据
                self.table.toggle_edit_mode(new_row_index, True)

                # 初始化新行的复选框状态（问题#9修复：确保checkbox_states完整）
                self.table.checkbox_states[new_row_index] = False

                # 更新所有行的行高，确保新行能正确显示
                self.table.ui_manager._set_row_heights()

                # 滚动到新行，确保用户可以看到并编辑新添加的行
                if self.table.item(new_row_index, 0):
                    self.table.scrollToItem(self.table.item(new_row_index, 0))
        finally:
            # 重置添加操作标志
            self.table._is_adding_point = False

            # ✅ 新增：通知文件卡片标签需要更新
            self._notify_card_label_update(delta=+1)

    def _create_new_point(self, current_ts):
        """创建新的数据点，根据数据类型返回不同的结构"""
        if self.table.is_event_data:
            # 创建新的事件数据，包含默认值
            return {
                'type': '',
                'code': '',
                'expression': '',
                'outParams': [
                    {
                        'key': '',
                        'val': ''
                    }
                ]
            }
        else:
            if self.table.is_service_data:
                return {
                    'identifier': '',
                    'ServiceName': '',
                    'key': '',
                    'val': '',
                    'ts': current_ts,
                    'inputParams': [],
                    'outputParams': [],
                }
            # 创建新的测点数据，包含默认值
            return {
                '_name': '',
                'key': '',
                'val': '',
                'unit': ''
            }
    
    def _restore_event_data(self, row, original_point):
        """恢复事件数据"""
        # 恢复事件类型
        original_type = original_point.get('type', '')
        display_type = self.table.data_formatter.get_event_type_display(original_type)
        self.table.item(row, 2).setText(display_type)
        
        # 恢复事件标识符
        self.table.item(row, 3).setText(str(original_point.get('code', '')))
        
        # 恢复测点标识符
        out_params = original_point.get('outParams', [{}])
        key_val = out_params[0].get('key', '') if out_params else ''
        self.table.item(row, 4).setText(str(key_val))
        
        # 恢复输出条件
        self.table.item(row, 5).setText(str(original_point.get('expression', '')))
        
        # 恢复值
        val_val = out_params[0].get('val', '') if out_params else ''
        display_text = self.table._get_display_text(val_val)
        self.table.item(row, 6).setText(display_text)
    
    def _restore_point_data(self, row, original_point):
        """恢复测点数据"""
        if self.table.is_service_data:
            # 恢复服务数据（列顺序：服务名称、标识符、入参、出参）
            from components.common.service_input_keys import format_service_input_keys_for_table

            self.table.item(row, 2).setText(str(original_point.get('ServiceName', '')))
            self.table.item(row, 3).setText(str(original_point.get('identifier', '')))
            self.table.item(row, 4).setText(
                format_service_input_keys_for_table(original_point.get('key', ''))
            )

            val = original_point.get('val', '')
            display_text = format_service_input_keys_for_table(val)
            self.table.item(row, 5).setText(display_text)
        else:
            # 恢复普通测点数据
            self.table.item(row, 2).setText(str(original_point.get('_name', '')))
            self.table.item(row, 3).setText(str(original_point.get('key', '')))
            
            # 恢复值列，使用_get_display_text方法解析前端显示文本
            val = original_point.get('val', '')
            unit = original_point.get('unit', '')
            display_text = self.table._get_display_text(val)
            if unit and unit != 'None':
                display_text = f"{display_text}  {unit}"
            self.table.item(row, 4).setText(display_text)
            
            # 更新points_data中的值类型
            if 'value_type' in original_point:
                self.table.points_data[row]['value_type'] = original_point['value_type']
    
    def _points_data_index_to_original_index(self, data_idx):
        """将 ``points_data`` 下标映射到 ``original_data`` 下标。

        入参是 **数据数组下标**（保存路径里已是 ``display_to_data`` 的结果），与
        ``get_display_row_to_original_index`` 的「表格显示行」语义不同。全量搜索列表下
        该下标即为全量坐标，不可再按显示行去查 ``filtered_indices``。
        """
        if not isinstance(data_idx, int) or data_idx < 0:
            return -1
        if not hasattr(self.table, 'points_data') or not self.table.points_data:
            return -1
        if data_idx >= len(self.table.points_data):
            return -1
        od = getattr(self.table, 'original_data', None)
        if not od:
            return data_idx

        sm = getattr(self.table, 'search_state_manager', None)
        if sm and sm.is_search_mode():
            pdata_len = len(self.table.points_data)
            total = sm.get_total_count()
            fc = sm.get_filtered_count()
            if (
                total > 0
                and fc > 0
                and pdata_len == fc
                and pdata_len < total
            ):
                filtered = sm.get_filtered_indices()
                if data_idx < len(filtered):
                    return filtered[data_idx]
                return -1
            return data_idx if data_idx < len(od) else -1

        return data_idx if data_idx < len(od) else -1

    def _sync_to_original_data(self, row):
        """将当前行的修改同步到原始数据

        在筛选状态下编辑保存时，需要确保修改被正确地同步到完整的原始数据中，
        而不是只更新筛选后的子集数据。

        Args:
            row: ``points_data`` 数组下标（由保存/批量保存的索引映射得到）
        """
        if row >= len(self.table.points_data):
            return

        current_point = self.table.points_data[row]

        original_index = self._points_data_index_to_original_index(row)

        if original_index >= 0 and original_index < len(self.table.original_data):
            # 使用正确的原始索引更新数据
            self.table.original_data[original_index] = dict(current_point)
        else:
            # 边界保护：回退到唯一标识符查找
            from utils.logger import global_logger
            global_logger.warning(
                f"_sync_to_original_index: 索引{original_index}越界，"
                f"回退到标识符查找"
            )
            identifier = self._get_unique_identifier(current_point)
            for i, orig_point in enumerate(self.table.original_data):
                if self._get_unique_identifier(orig_point) == identifier:
                    self.table.original_data[i] = dict(current_point)
                    break
    
    def _get_unique_identifier(self, point):
        """获取数据点的唯一标识符
        
        用于在筛选状态下定位原始数据中对应的记录。
        
        Args:
            point: 数据点字典
            
        Returns:
            str: 唯一标识符字符串
        """
        if self.table.is_event_data:
            # 事件数据：使用 code 作为主标识符，如果为空则使用 type+code 组合
            code = point.get('code', '')
            if code:
                return str(code)
            else:
                return f"{point.get('type', '')}"
        elif self.table.is_service_data:
            # 服务数据：使用 identifier 作为标识符
            return str(point.get('identifier', ''))
        else:
            # 普通测点数据：使用 key 作为标识符
            return str(point.get('key', ''))

    def _force_refresh_ui_after_save(self, row):
        """保存成功后强制刷新该行UI（解决搜索模式下不刷新的问题）

        原因分析：
        1. RealtimeUpdater 可能因编辑状态检查跳过更新（竞态条件）
        2. 搜索模式下 _key_row_map 可能不准确（points_data 临时替换）
        3. 异步 DB_WRITE 事件可能有延迟或被合并

        解决方案：
        直接读取最新的 points_data 数据，立即调用 RealtimeUpdater 更新 UI 单元格，
        绕过所有异步机制和状态检查，确保用户立即可见新值。
        """
        from utils.logger import global_logger

        try:
            # 确定正确的数据索引（考虑搜索模式下的索引映射）
            getattr(self.table, '_is_search_mode', False)

            # ✅ 优化：使用统一的索引映射方法（消除重复代码）
            data_row_index = self._get_data_row_index(row, "强制刷新UI")

            # 检查索引有效性（含 -1）
            if data_row_index < 0 or data_row_index >= len(self.table.points_data):
                global_logger.warning(
                    f"[测点保存] 强制刷新UI失败: 数据索引无效 "
                    f"data_row_index={data_row_index}, points_data长度={len(self.table.points_data)}"
                )
                return

            # 获取最新保存的数据
            latest_point = self.table.points_data[data_row_index]
            key = latest_point.get('key', '')

            if not key:
                global_logger.debug(
                    f"[测点保存] 强制刷新UI跳过: 行{row}的key为空"
                )
                return

            global_logger.debug(
                f"[测点保存] 强制刷新UI: 物理行={row}, 数据索引={data_row_index}, key={key}"
            )

            # 检查 RealtimeUpdater 是否可用
            if not hasattr(self.table, 'realtime_updater') or not self.table.realtime_updater:
                global_logger.debug(
                    f"[测点保存] 强制刷新UI跳过: RealtimeUpdater不可用"
                )
                return

            # 构造变更数据字典（包含所有需要更新的字段）
            changed_data = {
                'val': latest_point.get('val', ''),
                'unit': latest_point.get('unit', ''),
                '_name': latest_point.get('_name', ''),
                'key': key,
                'ts': latest_point.get('ts', 0),
                '_source': 'file_save',  # 标记来源，用于绕过编辑状态检查
            }

            # 直接调用 RealtimeUpdater 的底层更新方法（绕过编辑状态检查）
            self.table.realtime_updater._execute_single_update(key, {
                'row': row,
                'data': changed_data,
            })

            global_logger.debug(
                f"[测点保存] 强制刷新UI完成: key={key}, 新值={changed_data.get('val', '')}"
            )

            # ✅ v2.0新增：使RealtimeUpdater的格式化缓存失效（保证数据一致性）
            if hasattr(self.table, 'realtime_updater') and self.table.realtime_updater:
                self.table.realtime_updater.invalidate_format_cache()

        except Exception as e:
            global_logger.warning(f"[测点保存] 强制刷新UI失败: {e}")
