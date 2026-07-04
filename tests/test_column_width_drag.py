import pytest
from unittest.mock import patch, MagicMock
from PyQt6.QtWidgets import QHeaderView


def test_set_column_widths_constraints():
    """验证 set_column_widths 中的宽度约束逻辑"""
    from components.table_core_abstract import TableCoreAbstract
    
    mock_table = MagicMock()
    mock_header = MagicMock()
    mock_header.sectionSize.return_value = 100
    mock_table.horizontalHeader.return_value = mock_header
    
    core = TableCoreAbstract(mock_table)
    core.set_column_widths(4, 5)
    
    mock_header.setMinimumSectionSize.assert_called_once_with(60)
    mock_header.resizeSection.assert_any_call(4, 220)
    mock_header.resizeSection.assert_any_call(5, 100)


def test_set_column_widths_minimum_enforcement():
    """验证 set_column_widths 强制执行最小宽度"""
    from components.table_core_abstract import TableCoreAbstract
    
    mock_table = MagicMock()
    mock_header = MagicMock()
    mock_header.sectionSize.return_value = 50
    mock_table.horizontalHeader.return_value = mock_header
    
    core = TableCoreAbstract(mock_table)
    core.set_column_widths(4, 5)
    
    mock_header.resizeSection.assert_any_call(4, 220)
    mock_header.resizeSection.assert_any_call(5, 80)


def test_points_table_core_set_column_widths_structure():
    """验证 PointsTableCore._set_column_widths 的结构正确性"""
    from components.table.points_table_core import PointsTableCore
    
    with patch.object(PointsTableCore, '__init__', lambda self, *args, **kwargs: None):
        table = PointsTableCore.__new__(PointsTableCore)
        table.is_event_data = False
        table.is_service_data = False
        table._column_width_config = None
        
        mock_header = MagicMock()
        table.horizontalHeader = MagicMock(return_value=mock_header)
        table.set_column_widths = MagicMock()
        
        table._set_column_widths()
        
        assert mock_header.setSectionResizeMode.call_count > 0
        assert mock_header.resizeSection.call_count > 0
        table.set_column_widths.assert_called_once_with(4, 5)


def test_points_table_core_event_data_columns():
    """验证事件数据类型的列宽配置"""
    from components.table.points_table_core import PointsTableCore
    
    with patch.object(PointsTableCore, '__init__', lambda self, *args, **kwargs: None):
        table = PointsTableCore.__new__(PointsTableCore)
        table.is_event_data = True
        table.is_service_data = False
        table._column_width_config = None
        
        mock_header = MagicMock()
        table.horizontalHeader = MagicMock(return_value=mock_header)
        table.set_column_widths = MagicMock()
        
        table._set_column_widths()
        
        table.set_column_widths.assert_called_once_with(6, 7)


def test_points_table_core_service_data_columns():
    """验证服务数据类型的列宽配置"""
    from components.table.points_table_core import PointsTableCore
    
    with patch.object(PointsTableCore, '__init__', lambda self, *args, **kwargs: None):
        table = PointsTableCore.__new__(PointsTableCore)
        table.is_event_data = False
        table.is_service_data = True
        table._column_width_config = None
        
        mock_header = MagicMock()
        table.horizontalHeader = MagicMock(return_value=mock_header)
        table.set_column_widths = MagicMock()
        
        table._set_column_widths()
        
        table.set_column_widths.assert_called_once_with(5, 6)


def test_refresh_viewport_on_resize_handler():
    """验证 _refresh_viewport_on_resize 处理函数"""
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
        
        table._refresh_viewport_on_resize()
        
        mock_model.dataChanged.emit.assert_called_once()


def test_refresh_viewport_empty_viewport():
    """验证视口为空时 _refresh_viewport_on_resize 的处理"""
    from components.table.points_table_core import PointsTableCore
    
    with patch.object(PointsTableCore, '__init__', lambda self, *args, **kwargs: None):
        table = PointsTableCore.__new__(PointsTableCore)
        table.viewport_row_range = MagicMock(return_value=(-1, -1))
        
        mock_model = MagicMock()
        table.model = MagicMock(return_value=mock_model)
        
        table._refresh_viewport_on_resize()
        
        mock_model.dataChanged.emit.assert_not_called()


def test_refresh_viewport_exception_handling():
    """验证 _refresh_viewport_on_resize 的异常处理"""
    from components.table.points_table_core import PointsTableCore
    
    with patch.object(PointsTableCore, '__init__', lambda self, *args, **kwargs: None):
        table = PointsTableCore.__new__(PointsTableCore)
        table.viewport_row_range = MagicMock(side_effect=RuntimeError("C++ object destroyed"))
        
        result = table._refresh_viewport_on_resize()
        
        assert result is None
