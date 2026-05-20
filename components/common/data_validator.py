# 与设备模型 / 网关默认测点一致：DB 未带 data_type 时用于「固定」值校验推断
_MODEL_STRING_POINT_KEYS = frozenset(
    {
        "Software",
        "Firmware",
        "Hardware",
        "ServerCard",
        "CellularNumber",
        "CellularSpec",
        "WifiStaSsid",
        "WifiApPwd",
        "DNS",
        "EthMac",
        "EdgeIP",
        "CPUProcessTop10",
        "WifiApSsid",
        "WifiSpec",
    }
)
_MODEL_ENUM_POINT_KEYS = frozenset({"@online_status"})


def _infer_model_point_data_type_from_key(key: str) -> str:
    k = (key or "").strip()
    if not k:
        return ""
    if k in _MODEL_STRING_POINT_KEYS:
        return "STRING"
    if k in _MODEL_ENUM_POINT_KEYS:
        return "ENUM"
    return "INT"


class DataValidator:
    """通用数据验证器，提供各种数据验证功能"""
    
    def __init__(self):
        """初始化数据验证器"""
        pass
    
    def validate_required(self, value, field_name):
        """验证必填字段
        
        参数:
        value: 要验证的值
        field_name: 字段名称
        
        返回:
        tuple: (是否通过验证, 错误信息)
        """
        if not value or (isinstance(value, str) and not value.strip()):
            return False, f"{field_name}不能为空"
        return True, ""
    
    def validate_unique(self, value, items, key_field, current_index=None):
        """验证唯一性
        
        参数:
        value: 要验证的值
        items: 数据项列表
        key_field: 键字段名
        current_index: 当前索引（用于排除自身）
        
        返回:
        tuple: (是否通过验证, 错误信息)
        """
        if not value:
            return True, ""
        
        for i, item in enumerate(items):
            if i == current_index:
                continue
            if item.get(key_field) == value:
                return False, f"值 '{value}' 已存在，请使用唯一值"
        
        return True, ""
    
    def validate_unique_across_files(self, value, exclude_file_path=None):
        """验证跨文件的唯一性
        
        参数:
        value: 要验证的值
        exclude_file_path: 排除的文件路径
        
        返回:
        tuple: (是否通过验证, 错误信息)
        """
        if not value:
            return True, ""
        
        try:
            from utils.file_handler import global_file_handler
            if not global_file_handler.check_point_key_unique(value, exclude_file_path=exclude_file_path):
                return False, f"标识符 '{value}' 已在其他文件中存在，请使用唯一标识符"
        except ImportError:
            # 如果导入失败，默认通过验证
            pass
        
        return True, ""
    
    def validate_value_config(self, value_widget):
        """验证值配置
        
        参数:
        value_widget: 值编辑组件
        
        返回:
        tuple: (是否通过验证, 错误信息)
        """
        if value_widget and hasattr(value_widget, 'validate'):
            if not value_widget.validate():
                return False, "需要填写参数的值类型下，区间或参数不能为空，或格式不正确"
        return True, ""
    
    def validate_event_data(self, row, table, is_new=False):
        """验证事件数据
        
        参数:
        row: 行索引
        table: 表格实例
        is_new: 是否为新建数据（默认False，即更新操作）
        
        返回:
        tuple: (是否通过验证, 错误信息)
        """
        if not hasattr(table, 'points_data'):
            return True, ""
        
        # 验证输出测点值
        if hasattr(table, 'cellWidget'):
            value_edit = table.cellWidget(row, 5)  # 事件数据的输出测点列索引为5
            if value_edit:
                if hasattr(value_edit, 'toPlainText'):
                    # QTextEdit
                    input_value = value_edit.toPlainText().strip()
                else:
                    # QLineEdit
                    input_value = value_edit.text().strip()
                valid, error = self.validate_required(input_value, "输出测点值")
                if not valid:
                    return valid, error
        elif hasattr(table, 'item'):
            val_item = table.item(row, 5)
            if val_item:
                input_value = val_item.text().strip()
                valid, error = self.validate_required(input_value, "输出测点值")
                if not valid:
                    return valid, error
        
        # 验证事件标识符不为空
        event_code = ""
        if hasattr(table, 'cellWidget'):
            # 首先尝试从编辑组件中获取
            event_code_edit = table.cellWidget(row, 2)
            if event_code_edit:
                if hasattr(event_code_edit, 'toPlainText'):
                    # QTextEdit
                    event_code = event_code_edit.toPlainText().strip()
                else:
                    # QLineEdit
                    event_code = event_code_edit.text().strip()
        if not event_code and hasattr(table, 'item'):
            # 如果编辑组件中没有值，从表格项中获取
            event_code_item = table.item(row, 2)  # 事件标识符列索引为2
            if event_code_item:
                event_code = event_code_item.text().strip()
        # 验证事件标识符
        valid, error = self.validate_required(event_code, "事件标识符")
        if not valid:
            return valid, error
        
        # 验证测点标识符不为空
        point_key = ""
        if hasattr(table, 'cellWidget'):
            # 首先尝试从编辑组件中获取
            point_key_edit = table.cellWidget(row, 3)
            if point_key_edit:
                if hasattr(point_key_edit, 'toPlainText'):
                    # QTextEdit
                    point_key = point_key_edit.toPlainText().strip()
                else:
                    # QLineEdit
                    point_key = point_key_edit.text().strip()
        if not point_key and hasattr(table, 'item'):
            # 如果编辑组件中没有值，从表格项中获取
            point_key_item = table.item(row, 3)  # 测点标识符列索引为3
            if point_key_item:
                point_key = point_key_item.text().strip()
        # 验证测点标识符
        valid, error = self.validate_required(point_key, "测点标识符")
        if not valid:
            return valid, error
        
        # 验证输出条件不为空
        expression = ""
        if hasattr(table, 'cellWidget'):
            # 首先尝试从编辑组件中获取
            expression_edit = table.cellWidget(row, 4)
            if expression_edit:
                if hasattr(expression_edit, 'toPlainText'):
                    # QTextEdit
                    expression = expression_edit.toPlainText().strip()
                else:
                    # QLineEdit
                    expression = expression_edit.text().strip()
        if not expression and hasattr(table, 'item'):
            # 如果编辑组件中没有值，从表格项中获取
            expression_item = table.item(row, 4)  # 输出条件列索引为4
            if expression_item:
                expression = expression_item.text().strip()
        # 验证输出条件
        valid, error = self.validate_required(expression, "输出条件")
        if not valid:
            return valid, error

        # 验证事件标识符唯一性（仅在新建数据时检查）
        if is_new and event_code and hasattr(table, 'points_data'):
            valid, error = self.validate_unique(event_code, table.points_data, 'code', current_index=row)
            if not valid:
                return valid, error

        # 验证测点标识符唯一性（仅在新建数据时检查）
        if is_new and point_key and hasattr(table, 'points_data'):
            # 提取所有事件的测点标识符进行唯一性检查
            event_keys = []
            for i, event in enumerate(table.points_data):
                if i == row:
                    continue
                out_params = event.get('outParams', [{}])
                event_key = out_params[0].get('key', '') if out_params else ''
                event_keys.append(event_key)
            if point_key in event_keys:
                return False, f"测点标识符 '{point_key}' 已存在，请使用唯一值"

        return True, ""
    
    def validate_point_data(self, row, table, is_new=False):
        """验证测点数据
        
        参数:
        row: 行索引
        table: 表格实例
        is_new: 是否为新建数据（默认False，即更新操作）
        
        返回:
        tuple: (是否通过验证, 错误信息)
        """
        if not hasattr(table, 'points_data'):
            return True, ""

        if getattr(table, 'is_service_data', False):
            return self.validate_service_point_data(row, table, is_new)

        # 验证值配置（列索引与 edit_mode_manager._enter_point_edit_mode 一致：0 勾选，1 序号，2 名称，3 标识符，4 值）
        if hasattr(table, 'cellWidget'):
            value_widget = table.cellWidget(row, 4)
            # 进入编辑时 ValueEditWidget 的 data_type 可能来自旧快照；保存前用当前行 points_data 再同步一次
            if value_widget is not None and hasattr(value_widget, 'set_data_type'):
                try:
                    utils = getattr(table, 'utils', None)
                    if utils and hasattr(utils, '_get_safe_data_index'):
                        di = utils._get_safe_data_index(row)
                    elif hasattr(table, 'get_display_row_to_original_index'):
                        di = table.get_display_row_to_original_index(row)
                    else:
                        di = row
                    if isinstance(di, int) and 0 <= di < len(table.points_data):
                        pt = table.points_data[di]
                        dt = (pt.get('dataType') or pt.get('modelPointDataType') or '').strip()
                        if not dt:
                            dt = _infer_model_point_data_type_from_key(
                                str(pt.get('key', '') or '')
                            )
                        value_widget.set_data_type(dt)
                except Exception:
                    pass
            valid, error = self.validate_value_config(value_widget)
            if not valid:
                return valid, error
        
        # 验证测点名称不为空
        name = ""
        if hasattr(table, 'cellWidget'):
            # 首先尝试从编辑组件中获取
            name_edit = table.cellWidget(row, 2)
            if name_edit and hasattr(name_edit, 'text'):
                name = name_edit.text().strip()
        if not name and hasattr(table, 'item'):
            # 如果编辑组件中没有值，从表格项中获取
            name_item = table.item(row, 2)
            if name_item:
                name = name_item.text().strip()
        # 验证测点名称
        valid, error = self.validate_required(name, "测点名称")
        if not valid:
            return valid, error
        
        # 验证标识符不为空
        key = ""
        if hasattr(table, 'cellWidget'):
            # 首先尝试从编辑组件中获取
            key_edit = table.cellWidget(row, 3)
            if key_edit and hasattr(key_edit, 'text'):
                key = key_edit.text().strip()
        if not key and hasattr(table, 'item'):
            # 如果编辑组件中没有值，从表格项中获取
            key_item = table.item(row, 3)
            if key_item:
                key = key_item.text().strip()
        # 验证标识符
        valid, error = self.validate_required(key, "标识符")
        if not valid:
            return valid, error
        
        # 验证标识符唯一性（仅在新建数据时检查）
        if is_new and key and hasattr(table, 'points_data'):
            valid, error = self.validate_unique(key, table.points_data, 'key', current_index=row)
            if not valid:
                return valid, error
        
        return True, ""

    def validate_service_point_data(self, row, table, is_new=False):
        """验证服务 Tab 行数据（标识符 + 入参测点多选）。"""
        if not hasattr(table, 'points_data'):
            return True, ""

        service_name = ""
        if hasattr(table, 'cellWidget'):
            sn_edit = table.cellWidget(row, 2)
            if sn_edit is not None and hasattr(sn_edit, 'text'):
                service_name = sn_edit.text().strip()
        if not service_name and hasattr(table, 'item'):
            sn_item = table.item(row, 2)
            if sn_item:
                service_name = sn_item.text().strip()

        identifier = ""
        if hasattr(table, 'cellWidget'):
            id_edit = table.cellWidget(row, 3)
            if id_edit is not None and hasattr(id_edit, 'text'):
                identifier = id_edit.text().strip()
        if not identifier and hasattr(table, 'item'):
            id_item = table.item(row, 3)
            if id_item:
                identifier = id_item.text().strip()
        valid, error = self.validate_required(identifier, "标识符")
        if not valid:
            return valid, error

        key = ""
        if hasattr(table, 'cellWidget'):
            key_w = table.cellWidget(row, 4)
            if key_w is not None and hasattr(key_w, 'get_value'):
                key = key_w.get_value().strip()
            elif key_w is not None and hasattr(key_w, 'text'):
                key = key_w.text().strip()
        if not key and hasattr(table, 'item'):
            key_item = table.item(row, 4)
            if key_item:
                key = key_item.text().strip()
        valid, error = self.validate_required(key, "入参测点")
        if not valid:
            return valid, error

        data_idx = row
        if hasattr(table, 'utils') and table.utils:
            try:
                data_idx = table.utils._get_safe_data_index(row)
            except Exception:
                data_idx = row

        if is_new and identifier and hasattr(table, 'points_data'):
            valid, error = self.validate_unique(
                identifier, table.points_data, 'identifier', current_index=data_idx
            )
            if not valid:
                return valid, error

        return True, ""

    def validate_data(self, row, table, data_type='point', is_new=False):
        """验证数据
        
        参数:
        row: 行索引
        table: 表格实例
        data_type: 数据类型，'point' 或 'event'
        is_new: 是否为新建数据（默认False，即更新操作）
        
        返回:
        tuple: (是否通过验证, 错误信息)
        """
        if data_type == 'event':
            return self.validate_event_data(row, table, is_new)
        elif data_type == 'point':
            return self.validate_point_data(row, table, is_new)
        return True, ""
