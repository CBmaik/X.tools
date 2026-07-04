from PyQt6.QtWidgets import QPushButton
from PyQt6.QtCore import Qt, QTimer

from utils.theme_styles import apply_themed_style


class TableButtonManager:
    """表格按钮管理器，负责创建和管理表格操作列的按钮"""
    
    def __init__(self, table):
        """初始化表格按钮管理器
        
        参数:
        table: 表格实例，用于访问表格属性
        """
        self.table = table

    def _dialog_parent_widget(self):
        """弹窗挂到顶层窗口，避免保存后刷新表格单元格时影响对话框层级与关闭动画。"""
        if self.table is not None:
            win = self.table.window()
            if win is not None:
                return win
        return self.table

    def _schedule_persist(self, persist_fn, saved_data):
        """保存回调延后到下一事件循环，避免与弹窗关闭动画争抢主线程。"""
        data_copy = saved_data.copy() if isinstance(saved_data, dict) else saved_data
        QTimer.singleShot(0, lambda: persist_fn(data_copy))
    
    def create_buttons(self, row, button_container, button_layout, mode='view'):
        """创建按钮
        
        参数:
        row: 行索引
        button_container: 按钮容器
        button_layout: 按钮布局
        mode: 模式，'view' 或 'edit'
        """
        if mode == 'view':
            self._create_view_mode_buttons(row, button_container, button_layout)
        elif mode == 'edit':
            self._create_edit_mode_buttons(row, button_container, button_layout)
    
    def _create_view_mode_buttons(self, row, button_container, button_layout):
        """创建查看模式的按钮"""
        self._clear_layout(button_layout)
        
        # 创建查看按钮（线性眼睛图标）
        from components.common.icon_button import IconButton
        
        view_btn = IconButton(icon_type=IconButton.ICON_EYE, parent=self.table)
        view_btn.setProperty("_theme_style_key", "table_action_icon")
        view_btn.apply_theme()
        button_layout.addWidget(view_btn)
        
        # 查看按钮点击事件 - 根据数据类型显示对应的详情弹窗
        def show_detail():
            try:
                data_index = row
                if hasattr(self.table, 'get_display_row_to_original_index'):
                    data_index = self.table.get_display_row_to_original_index(row)
                if (
                    not hasattr(self.table, 'points_data')
                    or not (0 <= data_index < len(self.table.points_data))
                ):
                    return

                point_data = self.table.points_data[data_index]
                is_event = getattr(self.table, 'is_event_data', False)
                is_service = getattr(self.table, 'is_service_data', False)

                parent = self._dialog_parent_widget()
                if is_event:
                    from components.dialogs.event_detail_dialog import EventDetailDialog
                    dialog = EventDetailDialog(parent, point_data)

                    def on_data_saved(saved_data):
                        """处理弹窗保存的事件数据"""
                        self._schedule_persist(
                            lambda d: self._persist_event_data(row, d), saved_data
                        )

                    dialog.data_saved.connect(on_data_saved)
                    dialog.exec()
                elif is_service:
                    from components.dialogs.service_detail_dialog import ServiceDetailDialog
                    dialog = ServiceDetailDialog(
                        parent, point_data.copy(), data_row_index=data_index
                    )
                    dialog._table = self.table

                    def on_data_saved(saved_data):
                        self._schedule_persist(
                            lambda d: self._persist_service_data(row, d), saved_data
                        )

                    dialog.data_saved.connect(on_data_saved)
                    dialog.exec()
                else:
                    from components.dialogs.point_detail_dialog import PointDetailDialog
                    dialog = PointDetailDialog(parent, point_data)

                    def on_data_saved(saved_data):
                        """处理弹窗保存的数据"""
                        self._schedule_persist(
                            lambda d: self._persist_point_data(row, d), saved_data
                        )

                    dialog.data_saved.connect(on_data_saved)
                    dialog.exec()

            except Exception as e:
                print(f"显示详情失败: {e}")
        
        view_btn.clicked.connect(show_detail)
        
        # 创建编辑按钮
        edit_btn = self._create_button('编辑', 'table_action_link')
        button_layout.addWidget(edit_btn)
        
        # 编辑按钮点击事件
        def start_edit():
            data_index = row
            if hasattr(self.table, 'get_display_row_to_original_index'):
                data_index = self.table.get_display_row_to_original_index(row)
            if (
                not hasattr(self.table, 'points_data')
                or not (0 <= data_index < len(self.table.points_data))
            ):
                return

            is_event = getattr(self.table, 'is_event_data', False)
            is_service = getattr(self.table, 'is_service_data', False)

            parent = self._dialog_parent_widget()
            if is_event:
                point_data = self.table.points_data[data_index]
                from components.dialogs.event_detail_dialog import EventDetailDialog
                dialog = EventDetailDialog(parent, point_data)

                def on_data_saved(saved_data):
                    self._schedule_persist(
                        lambda d: self._persist_event_data(row, d), saved_data
                    )

                dialog.data_saved.connect(on_data_saved)
                dialog._enter_edit_mode()
                dialog.exec()
            elif is_service:
                point_data = self.table.points_data[data_index]
                from components.dialogs.service_detail_dialog import ServiceDetailDialog
                dialog = ServiceDetailDialog(
                    parent, point_data.copy(), data_row_index=data_index
                )
                dialog._table = self.table

                def on_data_saved(saved_data):
                    self._schedule_persist(
                        lambda d: self._persist_service_data(row, d), saved_data
                    )

                dialog.data_saved.connect(on_data_saved)
                dialog._enter_edit_mode()
                dialog.exec()
            else:
                if hasattr(self.table, 'toggle_edit_mode'):
                    if hasattr(self.table, 'total_rows') and row < self.table.total_rows:
                        self.table.toggle_edit_mode(row, True)
        
        edit_btn.clicked.connect(start_edit)
        
        # 设置操作列固定宽度
        self._set_action_column_width()
    
    def _create_edit_mode_buttons(self, row, button_container, button_layout):
        """创建编辑模式的按钮"""
        self._clear_layout(button_layout)

        button_layout.setContentsMargins(0, 0, 0, 0)
        button_layout.setSpacing(6)

        save_btn = self._create_button('保存', 'table_action_primary')
        delete_btn = self._create_button('删除', 'table_action_danger')
        cancel_btn = self._create_button('取消', 'table_action_neutral')
        for btn in (save_btn, delete_btn, cancel_btn):
            btn.setFixedHeight(24)

        button_layout.addWidget(save_btn)
        button_layout.addWidget(delete_btn)
        button_layout.addWidget(cancel_btn)
        
        # 保存按钮点击事件
        def save_changes():
            if hasattr(self.table, 'save_changes'):
                self.table.save_changes(row)
        
        save_btn.clicked.connect(save_changes)
        
        # 删除按钮点击事件
        def delete_row():
            if hasattr(self.table, 'delete_row'):
                self.table.delete_row(row)
        
        delete_btn.clicked.connect(delete_row)
        
        # 取消按钮点击事件
        def cancel_edit():
            if hasattr(self.table, 'cancel_edit'):
                self.table.cancel_edit(row)
        
        cancel_btn.clicked.connect(cancel_edit)
        
        # 设置操作列固定宽度
        self._set_action_column_width()
    
    def _create_button(self, text, style_key):
        """创建按钮
        
        参数:
        text: 按钮文本
        style_key: theme_styles 中的样式键
        
        返回:
        QPushButton: 创建的按钮实例
        """
        button = QPushButton(text)
        apply_themed_style(button, style_key)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        return button
    
    def _clear_layout(self, layout):
        """清空布局"""
        while layout.count() > 0:
            item = layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
    
    def _set_action_column_width(self):
        """设置操作列固定宽度"""
        if hasattr(self.table, 'is_event_data'):
            action_col_index = 9 if self.table.is_event_data else (8 if getattr(self.table, 'is_service_data', False) else 7)
            if hasattr(self.table, 'horizontalHeader'):
                header = self.table.horizontalHeader()
                if header:
                    header.setSectionResizeMode(action_col_index, header.ResizeMode.Fixed)
                    header.resizeSection(action_col_index, 170)

    def update_buttons_to_edit_mode(self, row):
        """更新按钮为编辑模式"""
        if hasattr(self.table, 'is_event_data'):
            action_col_index = 9 if self.table.is_event_data else (8 if getattr(self.table, 'is_service_data', False) else 7)
            button_container = self.table.cellWidget(row, action_col_index)
            if button_container:
                button_layout = button_container.layout().itemAt(0).layout()
                if button_layout:
                    self.create_buttons(row, button_container, button_layout, 'edit')

    def update_buttons_to_view_mode(self, row):
        """更新按钮为查看模式"""
        if hasattr(self.table, 'is_event_data'):
            action_col_index = 9 if self.table.is_event_data else (8 if getattr(self.table, 'is_service_data', False) else 7)
            button_container = self.table.cellWidget(row, action_col_index)
            if button_container:
                button_layout = button_container.layout().itemAt(0).layout()
                if button_layout:
                    self.create_buttons(row, button_container, button_layout, 'view')
    
    def _persist_point_data(self, row, saved_data):
        """
        将弹窗编辑保存的数据持久化到数据库
        
        参数:
            row: 行索引
            saved_data: 从弹窗获取的已保存数据
        """
        try:
            from utils.file_save_manager import global_file_save_manager
            
            # 获取正确的原始数据索引（处理搜索筛选状态）
            original_index = row
            if hasattr(self.table, 'get_display_row_to_original_index'):
                original_index = self.table.get_display_row_to_original_index(row)
            
            # 1. 更新内存中的测点数据
            if original_index >= 0 and original_index < len(self.table.points_data):
                self.table.points_data[original_index] = saved_data
            
            # 2. 同步原始数据备份（用于筛选状态下的正确保存）
            if hasattr(self.table, 'original_data') and self.table.original_data:
                key = saved_data.get('key', '')
                for idx, item in enumerate(self.table.original_data):
                    if isinstance(item, dict) and item.get('key') == key:
                        self.table.original_data[idx] = saved_data.copy()
                        break
            
            # 3. 构建文件路径并保存到数据库
            if (hasattr(self.table, 'tab_title') and 
                hasattr(self.table, 'file_name') and 
                hasattr(self.table, 'messagebody_dir') and 
                self.table.tab_title and 
                self.table.file_name):
                
                file_path = (
                    f"{self.table.messagebody_dir}/"
                    f"{self.table.tab_title}/"
                    f"{self.table.file_name}"
                )
                
                # 4. 调用单行保存方法写入数据库
                success = global_file_save_manager.queue_single_save(
                    file_path, 
                    saved_data
                )
                
                if success:
                    # 5. 显示成功提示
                    if hasattr(self.table, 'tooltip') and self.table.tooltip:
                        self.table.tooltip.show_tooltip(
                            "测点数据已保存！", 
                            status="success"
                        )
                    
                    # 6. 刷新表格行显示
                    self._refresh_table_row(row, saved_data)
                    
                    print(f"[测点详情] 数据持久化成功: {saved_data.get('key', 'unknown')}")
                else:
                    if hasattr(self.table, 'tooltip') and self.table.tooltip:
                        self.table.tooltip.show_tooltip(
                            "数据保存失败！", 
                            status="error"
                        )
                    print(f"[测点详情] 数据持久化失败: {file_path}")
        
        except ImportError as ie:
            print(f"[测点详情] 导入模块失败: {ie}")
        except Exception as e:
            print(f"[测点详情] 持久化数据失败: {e}")

    def _persist_service_data(self, row, saved_data):
        """将弹窗保存的服务数据写入 points_data、original_data 并落盘。"""
        try:
            from utils.file_save_manager import global_file_save_manager

            data_index = row
            if hasattr(self.table, 'get_display_row_to_original_index'):
                data_index = self.table.get_display_row_to_original_index(row)

            if 0 <= data_index < len(self.table.points_data):
                self.table.points_data[data_index] = saved_data

            if hasattr(self.table, 'data_manager') and self.table.data_manager:
                self.table.data_manager._sync_to_original_data(data_index)

            if (
                hasattr(self.table, 'tab_title')
                and hasattr(self.table, 'file_name')
                and hasattr(self.table, 'messagebody_dir')
                and self.table.tab_title
                and self.table.file_name
            ):
                file_path = (
                    f"{self.table.messagebody_dir}/"
                    f"{self.table.tab_title}/"
                    f"{self.table.file_name}"
                )

                success = global_file_save_manager.queue_single_save(file_path, saved_data)

                if success:
                    if hasattr(self.table, 'tooltip') and self.table.tooltip:
                        self.table.tooltip.show_tooltip(
                            "服务数据已保存！",
                            status="success",
                        )

                    self._refresh_table_row(row, saved_data)

                    if hasattr(self.table, "_schedule_index_rebuild"):
                        self.table._schedule_index_rebuild()

                    print(
                        f"[服务详情] 数据持久化成功: {saved_data.get('identifier', 'unknown')}"
                    )
                else:
                    if hasattr(self.table, 'tooltip') and self.table.tooltip:
                        self.table.tooltip.show_tooltip(
                            "数据保存失败！",
                            status="error",
                        )
                    print(f"[服务详情] 数据持久化失败: {file_path}")

        except ImportError as ie:
            print(f"[服务详情] 导入模块失败: {ie}")
        except Exception as e:
            print(f"[服务详情] 持久化数据失败: {e}")

    def _persist_event_data(self, row, saved_data):
        """
        将弹窗编辑保存的事件数据持久化到数据库
        
        参数:
            row: 行索引
            saved_data: 从弹窗获取的已保存事件数据
        """
        try:
            from utils.file_save_manager import global_file_save_manager
            
            # 获取正确的原始数据索引（处理搜索筛选状态）
            original_index = row
            if hasattr(self.table, 'get_display_row_to_original_index'):
                original_index = self.table.get_display_row_to_original_index(row)
            
            # 1. 更新内存中的事件数据
            if original_index >= 0 and original_index < len(self.table.points_data):
                self.table.points_data[original_index] = saved_data
            
            # 2. 同步原始数据备份（用于筛选状态下的正确保存）
            if hasattr(self.table, 'original_data') and self.table.original_data:
                code = saved_data.get('code', '')
                for idx, item in enumerate(self.table.original_data):
                    if isinstance(item, dict) and item.get('code') == code:
                        self.table.original_data[idx] = saved_data.copy()
                        break
            
            # 3. 构建文件路径并保存到数据库
            if (hasattr(self.table, 'tab_title') and 
                hasattr(self.table, 'file_name') and 
                hasattr(self.table, 'messagebody_dir') and 
                self.table.tab_title and 
                self.table.file_name):
                
                file_path = (
                    f"{self.table.messagebody_dir}/"
                    f"{self.table.tab_title}/"
                    f"{self.table.file_name}"
                )
                
                # 4. 调用单行保存方法写入数据库
                success = global_file_save_manager.queue_single_save(
                    file_path, 
                    saved_data
                )
                
                if success:
                    # 5. 显示成功提示
                    if hasattr(self.table, 'tooltip') and self.table.tooltip:
                        self.table.tooltip.show_tooltip(
                            "事件数据已保存！", 
                            status="success"
                        )
                    
                    # 6. 刷新表格行显示
                    self._refresh_table_row(row, saved_data)
                    
                    print(f"[事件详情] 数据持久化成功: {saved_data.get('code', 'unknown')}")
                else:
                    if hasattr(self.table, 'tooltip') and self.table.tooltip:
                        self.table.tooltip.show_tooltip(
                            "数据保存失败！", 
                            status="error"
                        )
                    print(f"[事件详情] 数据持久化失败: {file_path}")
        
        except ImportError as ie:
            print(f"[事件详情] 导入模块失败: {ie}")
        except Exception as e:
            print(f"[事件详情] 持久化数据失败: {e}")
    
    def _refresh_table_row(self, row, new_data):
        """
        刷新指定行的数据显示
        
        参数:
            row: 行索引
            new_data: 新的测点数据
        """
        try:
            model = getattr(self.table, 'points_model', None)
            if model is not None:
                updates = {}
                if getattr(self.table, 'is_service_data', False):
                    from components.common.service_input_keys import format_service_input_keys_for_table

                    val = new_data.get('val', '')
                    if val is None or val == 'None':
                        display_text = ''
                    else:
                        display_text = format_service_input_keys_for_table(val)
                    updates = {
                        '_name': str(new_data.get('ServiceName', '')),
                        'identifier': str(new_data.get('identifier', '')),
                        'key': format_service_input_keys_for_table(new_data.get('key', '')),
                        'val': display_text,
                    }
                else:
                    display_value = new_data.get('val', '')
                    if hasattr(self.table, '_get_display_text'):
                        display_value = self.table._get_display_text(display_value)
                    unit = new_data.get('unit', '')
                    if unit and unit != 'None':
                        display_value = f"{display_value}  {unit}"
                    updates = {
                        '_name': str(new_data.get('_name', '')),
                        'key': str(new_data.get('key', '')),
                        'val': display_value,
                    }
                model.apply_realtime_updates(row, updates)
                if hasattr(self.table, 'update_cell_widgets'):
                    self.table.update_cell_widgets(row)
                return

            from PyQt6.QtWidgets import QTableWidgetItem

            if getattr(self.table, 'is_service_data', False):
                return

            # 更新各列的显示值
            col_mapping = {
                2: ('_name', new_data.get('_name', '')),
                3: ('key', new_data.get('key', '')),
                4: ('val', new_data.get('val', '')),
            }

            for col_idx, (field, value) in col_mapping.items():
                if col_idx < self.table.columnCount():
                    display_value = value

                    if field == 'val':
                        if hasattr(self.table, '_get_display_text'):
                            display_value = self.table._get_display_text(value)
                        unit = new_data.get('unit', '')
                        if unit and unit != 'None':
                            display_value = f"{display_value}  {unit}"

                    self.table.setItem(row, col_idx, QTableWidgetItem(str(display_value)))
            
            # 触发按钮重新渲染（如果存在该方法）
            if hasattr(self.table, 'update_cell_widgets'):
                self.table.update_cell_widgets(row)
                
        except Exception as e:
            print(f"[测点详情] 刷新表格行失败: {e}")
