from unittest.mock import patch, MagicMock


def test_column_width_config_save_load():
    """验证列宽配置保存和加载"""
    from utils.column_width_config import global_column_width_config
    
    widths = [48, 60, 200, 150, 250, 100, 140, 170]
    global_column_width_config.save_column_widths('test_device', 'point', widths)
    
    loaded = global_column_width_config.load_column_widths('test_device', 'point')
    assert loaded == widths


def test_column_width_config_empty():
    """验证不存在的配置返回 None"""
    from utils.column_width_config import global_column_width_config
    
    result = global_column_width_config.load_column_widths('nonexistent_device', 'point')
    assert result is None


def test_column_width_config_diff_data_type():
    """验证不同数据类型的配置隔离"""
    from utils.column_width_config import global_column_width_config
    
    global_column_width_config.save_column_widths('device', 'point', [1, 2, 3])
    global_column_width_config.save_column_widths('device', 'event', [4, 5, 6])
    
    point_widths = global_column_width_config.load_column_widths('device', 'point')
    event_widths = global_column_width_config.load_column_widths('device', 'event')
    
    assert point_widths == [1, 2, 3]
    assert event_widths == [4, 5, 6]


def test_column_width_config_cache():
    """验证内存缓存机制"""
    from utils.column_width_config import global_column_width_config
    
    global_column_width_config._width_cache.clear()
    
    widths = [100, 200, 300]
    global_column_width_config.save_column_widths('cache_test', 'point', widths)
    
    assert ('cache_test', 'point') in global_column_width_config._width_cache
    
    loaded1 = global_column_width_config.load_column_widths('cache_test', 'point')
    loaded2 = global_column_width_config.load_column_widths('cache_test', 'point')
    
    assert loaded1 == widths
    assert loaded2 == widths


def test_column_width_config_fallback():
    """验证配置管理器不可用时的降级处理"""
    from utils.column_width_config import ColumnWidthConfig
    
    with patch('utils.config_manager.global_config_manager', None):
        config = ColumnWidthConfig()
        assert config._config_manager is None
        
        config.save_column_widths('test', 'point', [1, 2, 3])
        result = config.load_column_widths('test', 'point')
        assert result is None


def test_points_table_core_on_column_resized_handler():
    """验证 PointsTableCore._on_column_resized 处理函数"""
    from components.table.points_table_core import PointsTableCore
    
    with patch.object(PointsTableCore, '__init__', lambda self, *args, **kwargs: None):
        table = PointsTableCore.__new__(PointsTableCore)
        
        table._update_header_checkbox_position = MagicMock()
        table._save_column_widths_async = MagicMock()
        table._refresh_viewport_on_resize = MagicMock()
        
        table._on_column_resized(2, 100, 200)
        
        table._update_header_checkbox_position.assert_called_once()
        table._save_column_widths_async.assert_called_once()
        table._refresh_viewport_on_resize.assert_called_once()


def test_points_table_core_on_column_resized_exception():
    """验证 _on_column_resized 的异常处理"""
    from components.table.points_table_core import PointsTableCore
    
    with patch.object(PointsTableCore, '__init__', lambda self, *args, **kwargs: None):
        table = PointsTableCore.__new__(PointsTableCore)
        
        table._update_header_checkbox_position = MagicMock(side_effect=RuntimeError("Test error"))
        
        result = table._on_column_resized(2, 100, 200)
        
        assert result is None


def test_points_table_core_save_column_widths_async():
    """验证异步保存列宽配置（验证数据类型判断逻辑）"""
    from components.table.points_table_core import PointsTableCore
    
    with patch.object(PointsTableCore, '__init__', lambda self, *args, **kwargs: None):
        table = PointsTableCore.__new__(PointsTableCore)
        
        table._column_width_config = None
        table.file_name = 'test_device'
        table.is_event_data = False
        table.is_service_data = False
        
        table._save_column_widths_async()


def test_points_table_core_save_column_widths_no_file_name():
    """验证无文件名时不保存"""
    from components.table.points_table_core import PointsTableCore
    
    with patch.object(PointsTableCore, '__init__', lambda self, *args, **kwargs: None):
        table = PointsTableCore.__new__(PointsTableCore)
        
        mock_config = MagicMock()
        table._column_width_config = mock_config
        table.file_name = ''
        
        table._save_column_widths_async()
        
        mock_config.save_column_widths.assert_not_called()


def test_points_table_core_save_column_widths_no_config():
    """验证无配置管理器时不保存"""
    from components.table.points_table_core import PointsTableCore
    
    with patch.object(PointsTableCore, '__init__', lambda self, *args, **kwargs: None):
        table = PointsTableCore.__new__(PointsTableCore)
        
        table._column_width_config = None
        table.file_name = 'test_device'
        
        table._save_column_widths_async()


def test_points_table_core_emit_viewport_data_changed():
    """验证列宽变化后 emit 视口 dataChanged"""
    from components.table.points_table_core import PointsTableCore
    
    with patch.object(PointsTableCore, '__init__', lambda self, *args, **kwargs: None):
        table = PointsTableCore.__new__(PointsTableCore)
        
        table.viewport_row_range = MagicMock(return_value=(0, 10))
        
        mock_model = MagicMock()
        table.model = MagicMock(return_value=mock_model)
        
        mock_index = MagicMock()
        mock_index.isValid.return_value = True
        table.index = MagicMock(return_value=mock_index)
        table.columnCount = MagicMock(return_value=8)
        
        table._emit_viewport_data_changed()
        
        mock_model.dataChanged.emit.assert_called_once()


def test_points_table_core_emit_viewport_data_changed_empty():
    """验证视口为空时不 emit dataChanged"""
    from components.table.points_table_core import PointsTableCore
    
    with patch.object(PointsTableCore, '__init__', lambda self, *args, **kwargs: None):
        table = PointsTableCore.__new__(PointsTableCore)
        
        table.viewport_row_range = MagicMock(return_value=(-1, -1))
        
        mock_model = MagicMock()
        table.model = MagicMock(return_value=mock_model)
        
        table._emit_viewport_data_changed()
        
        mock_model.dataChanged.emit.assert_not_called()


def test_points_table_core_refresh_viewport_on_resize_debounce():
    """验证列宽变化时 debounce timer 启动"""
    from components.table.points_table_core import PointsTableCore
    
    with patch.object(PointsTableCore, '__init__', lambda self, *args, **kwargs: None):
        table = PointsTableCore.__new__(PointsTableCore)
        mock_timer = MagicMock()
        table._resize_refresh_timer = mock_timer
        table._refresh_viewport_on_resize()
        mock_timer.start.assert_called_once_with(16)


def test_points_table_core_update_header_checkbox_position():
    """验证按 sectionViewportPosition 同步表头复选框。"""
    from components.table.points_table_core import PointsTableCore

    with patch.object(PointsTableCore, "__init__", lambda self, *args, **kwargs: None):
        table = PointsTableCore.__new__(PointsTableCore)

        mock_vp = MagicMock()
        mock_vp.height.return_value = 40
        mock_vp.width.return_value = 200
        mock_header = MagicMock()
        mock_header.viewport.return_value = mock_vp
        mock_header.sectionViewportPosition.return_value = 12
        mock_header.sectionSize.return_value = 36
        mock_header.height.return_value = 40
        table.horizontalHeader = MagicMock(return_value=mock_header)

        mock_checkbox = MagicMock()
        mock_checkbox.parent.return_value = mock_vp
        table._header_checkbox_widget = mock_checkbox

        table._update_header_checkbox_position()

        mock_checkbox.setGeometry.assert_called_once_with(12, 0, 36, 40)
        mock_checkbox.show.assert_called()
        mock_checkbox.raise_.assert_called()


def test_points_table_core_update_header_checkbox_hides_when_scrolled_away():
    """横向滚出视口时应隐藏表头复选框。"""
    from components.table.points_table_core import PointsTableCore

    with patch.object(PointsTableCore, "__init__", lambda self, *args, **kwargs: None):
        table = PointsTableCore.__new__(PointsTableCore)

        mock_vp = MagicMock()
        mock_vp.height.return_value = 40
        mock_vp.width.return_value = 200
        mock_header = MagicMock()
        mock_header.viewport.return_value = mock_vp
        mock_header.sectionViewportPosition.return_value = -40
        mock_header.sectionSize.return_value = 36
        table.horizontalHeader = MagicMock(return_value=mock_header)

        mock_checkbox = MagicMock()
        mock_checkbox.parent.return_value = mock_vp
        table._header_checkbox_widget = mock_checkbox

        table._update_header_checkbox_position()

        mock_checkbox.hide.assert_called()


def test_points_table_core_update_header_checkbox_no_widget():
    """验证无复选框widget时不更新"""
    from components.table.points_table_core import PointsTableCore

    with patch.object(PointsTableCore, "__init__", lambda self, *args, **kwargs: None):
        table = PointsTableCore.__new__(PointsTableCore)

        table._header_checkbox_widget = None

        table._update_header_checkbox_position()


def test_points_table_core_update_header_checkbox_exception():
    """验证更新复选框位置时的异常处理"""
    from components.table.points_table_core import PointsTableCore

    with patch.object(PointsTableCore, "__init__", lambda self, *args, **kwargs: None):
        table = PointsTableCore.__new__(PointsTableCore)

        mock_header = MagicMock()
        mock_header.viewport.side_effect = RuntimeError("C++ object destroyed")
        table.horizontalHeader = MagicMock(return_value=mock_header)

        mock_checkbox = MagicMock()
        table._header_checkbox_widget = mock_checkbox

        result = table._update_header_checkbox_position()

        assert result is None


def test_points_table_core_set_column_widths_with_saved_config():
    """验证加载保存的 9 列测点表列宽；复选框/序号始终紧凑固定。"""
    from components.table.points_table_core import PointsTableCore

    with patch.object(PointsTableCore, '__init__', lambda self, *args, **kwargs: None):
        table = PointsTableCore.__new__(PointsTableCore)
        table.is_event_data = False
        table.is_service_data = False

        mock_config = MagicMock()
        mock_config.load_column_widths.return_value = [
            50, 70, 250, 180, 200, 120, 150, 130, 170,
        ]
        table._column_width_config = mock_config
        table.file_name = 'test_device'

        mock_header = MagicMock()
        table.horizontalHeader = MagicMock(return_value=mock_header)
        table.set_column_widths = MagicMock()

        table._set_column_widths()

        mock_config.load_column_widths.assert_called_once_with('test_device', 'point')
        # 复选框/序号不采用 saved，始终用紧凑常量
        from components.table.points_table_core import PointsTableCore

        mock_header.resizeSection.assert_any_call(0, PointsTableCore.CHECKBOX_COL_WIDTH_PX)
        mock_header.resizeSection.assert_any_call(1, PointsTableCore.INDEX_COL_WIDTH_PX)
        mock_header.resizeSection.assert_any_call(2, 250)
        mock_header.resizeSection.assert_any_call(3, 180)


def test_points_table_core_discards_legacy_8_width_config():
    """8 列 legacy 配置应丢弃；复选框/序号用紧凑默认。"""
    from components.table.points_table_core import PointsTableCore

    with patch.object(PointsTableCore, '__init__', lambda self, *args, **kwargs: None):
        table = PointsTableCore.__new__(PointsTableCore)
        table.is_event_data = False
        table.is_service_data = False

        mock_config = MagicMock()
        mock_config.load_column_widths.return_value = [50, 70, 250, 180, 200, 120, 150, 180]
        table._column_width_config = mock_config
        table.file_name = 'test_device'

        mock_header = MagicMock()
        table.horizontalHeader = MagicMock(return_value=mock_header)
        table.set_column_widths = MagicMock()

        table._set_column_widths()

        from components.table.points_table_core import PointsTableCore

        mock_header.resizeSection.assert_any_call(0, PointsTableCore.CHECKBOX_COL_WIDTH_PX)
        mock_header.resizeSection.assert_any_call(1, PointsTableCore.INDEX_COL_WIDTH_PX)
        # legacy 丢弃后内容列不应使用 saved 的 250
        saved_content_calls = [
            c for c in mock_header.resizeSection.call_args_list if c.args == (2, 250)
        ]
        assert saved_content_calls == []
