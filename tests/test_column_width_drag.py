from unittest.mock import patch, MagicMock


def test_set_column_widths_constraints():
    """验证 set_column_widths 中的宽度约束逻辑"""
    from components.table_core_abstract import TableCoreAbstract
    
    mock_table = MagicMock()
    mock_header = MagicMock()
    mock_header.sectionSize.return_value = 100
    mock_table.horizontalHeader.return_value = mock_header
    
    core = TableCoreAbstract(mock_table)
    core.set_column_widths(4, 5)
    
    mock_header.setMinimumSectionSize.assert_called_once_with(28)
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


def test_points_table_core_point_publish_time_interactive():
    """测点表「发布时间」列应允许拖动调整（非 Fixed）。"""
    from PyQt6.QtWidgets import QHeaderView
    from components.table.points_table_core import PointsTableCore

    with patch.object(PointsTableCore, '__init__', lambda self, *args, **kwargs: None):
        table = PointsTableCore.__new__(PointsTableCore)
        table.is_event_data = False
        table.is_service_data = False
        table._column_width_config = None

        resize_modes: dict[int, QHeaderView.ResizeMode] = {}

        mock_header = MagicMock()

        def _record_mode(col, mode):
            resize_modes[col] = mode

        mock_header.setSectionResizeMode.side_effect = _record_mode
        mock_header.ResizeMode = QHeaderView.ResizeMode
        table.horizontalHeader = MagicMock(return_value=mock_header)
        table.set_column_widths = MagicMock()
        table.columnCount = MagicMock(return_value=9)
        table._notify_dual_table_stretch = MagicMock()

        table._set_column_widths()

        assert resize_modes[0] == QHeaderView.ResizeMode.Fixed
        assert resize_modes[1] == QHeaderView.ResizeMode.Fixed
        assert resize_modes[6] == QHeaderView.ResizeMode.Interactive
        assert resize_modes[7] == QHeaderView.ResizeMode.Interactive
        assert resize_modes[8] == QHeaderView.ResizeMode.Fixed
        mock_header.resizeSection.assert_any_call(0, PointsTableCore.CHECKBOX_COL_WIDTH_PX)
        mock_header.resizeSection.assert_any_call(1, PointsTableCore.INDEX_COL_WIDTH_PX)


def test_compact_checkbox_and_index_columns_real_header():
    """真实 Header：复选框 / 序号紧凑宽不被全局 min 钳宽。"""
    import sys

    from PyQt6.QtWidgets import QApplication
    from components.table.points_table_core import PointsTableCore
    from components.table.points_table_model import PointsTableModel
    from components.table.points_table_view import PointsTableView
    from components.table.sort_indicator_header_view import ensure_sort_indicator_header

    app = QApplication.instance() or QApplication(sys.argv)
    view = PointsTableView()
    view.is_event_data = False
    view.is_service_data = False
    model = PointsTableModel(view, 9)
    view.attach_model(model)
    ensure_sort_indicator_header(view)
    header = view.horizontalHeader()
    header.setMinimumSectionSize(28)
    header.setSectionResizeMode(0, header.ResizeMode.Fixed)
    header.setSectionResizeMode(1, header.ResizeMode.Fixed)
    header.resizeSection(0, PointsTableCore.CHECKBOX_COL_WIDTH_PX)
    header.resizeSection(1, PointsTableCore.INDEX_COL_WIDTH_PX)
    app.processEvents()
    assert header.sectionSize(0) == PointsTableCore.CHECKBOX_COL_WIDTH_PX
    assert header.sectionSize(1) == PointsTableCore.INDEX_COL_WIDTH_PX


def test_points_table_core_event_publish_time_interactive():
    """事件表「发布时间」列应允许拖动调整。"""
    from PyQt6.QtWidgets import QHeaderView
    from components.table.points_table_core import PointsTableCore

    with patch.object(PointsTableCore, '__init__', lambda self, *args, **kwargs: None):
        table = PointsTableCore.__new__(PointsTableCore)
        table.is_event_data = True
        table.is_service_data = False
        table._column_width_config = None

        resize_modes: dict[int, QHeaderView.ResizeMode] = {}

        mock_header = MagicMock()

        def _record_mode(col, mode):
            resize_modes[col] = mode

        mock_header.setSectionResizeMode.side_effect = _record_mode
        mock_header.ResizeMode = QHeaderView.ResizeMode
        table.horizontalHeader = MagicMock(return_value=mock_header)
        table.set_column_widths = MagicMock()
        table.columnCount = MagicMock(return_value=11)

        table._set_column_widths()

        assert resize_modes[8] == QHeaderView.ResizeMode.Interactive
        assert resize_modes[9] == QHeaderView.ResizeMode.Fixed
        assert resize_modes[10] == QHeaderView.ResizeMode.Fixed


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
        
        table.set_column_widths.assert_called_once_with(5, 10)


def test_refresh_viewport_on_resize_handler():
    """验证 _emit_viewport_data_changed 处理函数"""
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


def test_refresh_viewport_empty_viewport():
    """验证视口为空时 _emit_viewport_data_changed 的处理"""
    from components.table.points_table_core import PointsTableCore
    
    with patch.object(PointsTableCore, '__init__', lambda self, *args, **kwargs: None):
        table = PointsTableCore.__new__(PointsTableCore)
        table.viewport_row_range = MagicMock(return_value=(-1, -1))
        
        mock_model = MagicMock()
        table.model = MagicMock(return_value=mock_model)
        
        table._emit_viewport_data_changed()
        
        mock_model.dataChanged.emit.assert_not_called()


def test_refresh_viewport_exception_handling():
    """验证 _emit_viewport_data_changed 的异常处理"""
    from components.table.points_table_core import PointsTableCore
    
    with patch.object(PointsTableCore, '__init__', lambda self, *args, **kwargs: None):
        table = PointsTableCore.__new__(PointsTableCore)
        table.viewport_row_range = MagicMock(side_effect=RuntimeError("C++ object destroyed"))
        
        result = table._emit_viewport_data_changed()
        
        assert result is None
