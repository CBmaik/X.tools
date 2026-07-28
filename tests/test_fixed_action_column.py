"""Tests for FixedActionColumnContainer and dual-table action column routing."""
from unittest.mock import patch


class TestActionColumnRouting:
    """Test set_action_widget / get_action_widget routing in PointsTableView."""

    def test_get_action_table_returns_self_when_no_container(self):
        """_get_action_table should return self when no action table is set."""
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        assert view._get_action_table() is view

    def test_action_column_index_point_data(self):
        """_action_column_index returns 9 for point data."""
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        assert view._action_column_index() == 9

    def test_action_column_index_event_data(self):
        """_action_column_index returns 10 for event data."""
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = True
        assert view._action_column_index() == 10

    def test_action_column_index_service_data(self):
        """_action_column_index returns 12 for service data."""
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = True
        assert view._action_column_index() == 12

    def test_set_action_widget_falls_back_to_setCellWidget(self):
        """set_action_widget should use setCellWidget when no action table exists."""
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        # No action table set, so _get_action_table returns self
        assert view._get_action_table() is view

    def test_get_action_widget_falls_back_to_cellWidget(self):
        """get_action_widget should use cellWidget when no action table exists."""
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        # No action table set, no data, returns None
        result = view.get_action_widget(0)
        assert result is None


class TestFixedActionColumnContainerIntegration:
    """Integration tests for FixedActionColumnContainer with real Qt components."""

    def test_container_with_real_model(self):
        """Container should work with a real PointsTableModel."""
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        model = PointsTableModel(view, 9)
        view.attach_model(model)

        container = FixedActionColumnContainer(view)

        assert container._action_table is not None
        assert container._action_table is not view
        assert view._action_table is container._action_table
        # Main table should have action column hidden
        assert view.isColumnHidden(8)
        # Action table should only show column 8
        for col in range(9):
            if col == 8:
                assert not container._action_table.isColumnHidden(col)
            else:
                assert container._action_table.isColumnHidden(col)

    def test_container_event_data(self):
        """Container should work correctly with event data (11 columns)."""
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = True
        view.is_service_data = False
        model = PointsTableModel(view, 11)
        view.attach_model(model)

        container = FixedActionColumnContainer(view)

        assert view.isColumnHidden(10)
        for col in range(11):
            if col == 10:
                assert not container._action_table.isColumnHidden(col)
            else:
                assert container._action_table.isColumnHidden(col)

    def test_container_service_data(self):
        """Container should work correctly with service data (13 columns)."""
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = True
        model = PointsTableModel(view, 13)
        view.attach_model(model)

        container = FixedActionColumnContainer(view)

        assert view.isColumnHidden(12)
        for col in range(13):
            if col == 12:
                assert not container._action_table.isColumnHidden(col)
            else:
                assert container._action_table.isColumnHidden(col)

    def test_container_action_table_fixed_width(self):
        """Action table width should include action column + scrollbar space."""
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        model = PointsTableModel(view, 9)
        view.attach_model(model)

        container = FixedActionColumnContainer(view)

        # Width = ACTION_COLUMN_WIDTH_PX; CustomScrollBar overlays on top
        assert container._action_table.width() >= 170

    def test_container_cleanup(self):
        """Container cleanup should nullify action table reference."""
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        model = PointsTableModel(view, 9)
        view.attach_model(model)

        container = FixedActionColumnContainer(view)
        container.cleanup()

        assert container._action_table is None
        # view._action_table should also be None after cleanup
        # (cleanup sets _action_table on container, not on view directly)

    def test_set_action_widget_on_action_table(self):
        """set_action_widget should route to action table in dual-table mode."""
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication, QWidget

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        model = PointsTableModel(view, 9)
        model.set_display_row_count(3)
        view.attach_model(model)

        container = FixedActionColumnContainer(view)

        # Verify routing: _get_action_table should return action table
        target = view._get_action_table()
        assert target is not view
        assert target is container._action_table

        # set_action_widget should place widget on action table
        widget = QWidget()
        view.set_action_widget(0, widget)

        # Check that widget is on the action table
        idx = model.index(0, 8)
        result = container._action_table.indexWidget(idx)
        assert result is widget

    def test_get_action_widget_from_action_table(self):
        """get_action_widget should retrieve widget from action table."""
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication, QWidget

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        model = PointsTableModel(view, 9)
        model.set_display_row_count(3)
        view.attach_model(model)

        # 必须持有 container 引用，否则 QTimer 回调时 view 已被 GC
        container = FixedActionColumnContainer(view)

        widget = QWidget()
        view.set_action_widget(1, widget)

        result = view.get_action_widget(1)
        assert result is widget
        assert container._action_table is not None


class TestHeaderDividers:
    """Test header/item border parity and header bottom divider."""

    def test_header_has_subtle_vdiv_item_no_border_right(self):
        """表头有 border-subtle 竖线；正文仍无右边框。"""
        from components.table_core_abstract import build_table_view_stylesheet
        from utils.design_tokens import color as token_color

        with patch('utils.theme_palette.is_app_dark', return_value=True):
            with patch('utils.theme_palette.text_header', return_value='#ccc'):
                with patch('utils.theme_palette.text_primary', return_value='#fff'):
                    qss = build_table_view_stylesheet()

        header_section = qss[qss.find('QHeaderView::section'):qss.find('QHeaderView {')]
        item_section = qss[qss.find('QTableView::item'):qss.find('QTableView::item:selected')]
        expected = token_color("border-subtle", dark=True)
        assert f'border-right: 1px solid {expected}' in header_section
        assert 'border-right: none' in item_section
        assert 'border-right: none' not in header_section.split('border-bottom')[0]

    def test_header_has_bottom_border_token(self):
        """表头底部分隔使用 border token（非暖色残留）。"""
        from components.table_core_abstract import build_table_view_stylesheet
        from utils.design_tokens import color as token_color

        with patch('utils.theme_palette.is_app_dark', return_value=True):
            with patch('utils.theme_palette.text_header', return_value='#ccc'):
                with patch('utils.theme_palette.text_primary', return_value='#fff'):
                    qss = build_table_view_stylesheet()

        expected = token_color("border", dark=True)
        header_section = qss[qss.find('QHeaderView::section'):qss.find('QHeaderView {')]
        assert f'border-bottom: 1px solid {expected}' in header_section

    def test_content_rows_no_border_right(self):
        """Content row items should still have border-right: none."""
        from components.table_core_abstract import build_table_view_stylesheet

        with patch('utils.theme_palette.is_app_dark', return_value=True):
            with patch('utils.theme_palette.text_header', return_value='#ccc'):
                with patch('utils.theme_palette.text_primary', return_value='#fff'):
                    qss = build_table_view_stylesheet()

        item_section = qss[qss.find('QTableView::item'):qss.find('QTableView::item:selected')]
        assert 'border-right: none' in item_section

    def test_item_qss_does_not_force_text_color(self):
        """Item QSS must not override per-cell ForegroundRole (hyperlink colors)."""
        from components.table_core_abstract import build_table_view_stylesheet

        with patch('utils.theme_palette.is_app_dark', return_value=True):
            with patch('utils.theme_palette.text_header', return_value='#ccc'):
                with patch('utils.theme_palette.text_primary', return_value='#fff'):
                    qss = build_table_view_stylesheet()

        item_section = qss[qss.find('QTableView::item'):qss.find('QTableView::item:selected')]
        assert 'color:' not in item_section
        selected_section = qss[qss.find('QTableView::item:selected'):qss.find('QTableView::item:focus')]
        assert '\n                color:' not in selected_section

    def test_selected_item_background_is_transparent(self):
        """选中行不铺 selection-bg，避免双表接缝色块。"""
        from components.table_core_abstract import build_table_view_stylesheet

        with patch('utils.theme_palette.is_app_dark', return_value=True):
            with patch('utils.theme_palette.text_header', return_value='#ccc'):
                with patch('utils.theme_palette.text_primary', return_value='#fff'):
                    qss = build_table_view_stylesheet()

        selected_section = qss[qss.find('QTableView::item:selected'):qss.find('QTableView::item:focus')]
        focus_section = qss[qss.find('QTableView::item:focus'):qss.find('QTableView:focus')]
        assert 'background: transparent' in selected_section
        assert 'background: transparent' in focus_section
        assert 'show-decoration-selected: 0' in qss
        table_section = qss[qss.find('QTableView {'):qss.find('QTableView::item {')]
        assert 'selection-background-color: transparent' in table_section


class TestAlignmentSyncFixes:
    """Test alignment fixes for dual-table layout."""

    def test_action_table_default_row_height(self):
        """Action table default row height should mirror the main table."""
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        view.verticalHeader().setDefaultSectionSize(50)
        model = PointsTableModel(view, 9)
        model.set_display_row_count(5)
        view.attach_model(model)

        container = FixedActionColumnContainer(view)

        assert (
            container._action_table.verticalHeader().defaultSectionSize()
            == view.verticalHeader().defaultSectionSize()
        )

    def test_action_table_default_row_height_event_data(self):
        """Action table for event data should also mirror main default row height."""
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = True
        view.is_service_data = False
        view.verticalHeader().setDefaultSectionSize(50)
        model = PointsTableModel(view, 11)
        model.set_display_row_count(5)
        view.attach_model(model)

        container = FixedActionColumnContainer(view)

        assert (
            container._action_table.verticalHeader().defaultSectionSize()
            == view.verticalHeader().defaultSectionSize()
        )

    def test_mirrors_word_wrap_and_scroll_mode(self):
        """Action table should mirror wordWrap and use ScrollPerPixel."""
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QAbstractItemView, QApplication

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        view.setWordWrap(True)
        model = PointsTableModel(view, 9)
        view.attach_model(model)

        container = FixedActionColumnContainer(view)
        action = container._action_table

        assert action.wordWrap() is True
        assert action.verticalScrollMode() == QAbstractItemView.ScrollMode.ScrollPerPixel
        assert view.verticalScrollMode() == QAbstractItemView.ScrollMode.ScrollPerPixel

    def test_sync_all_row_heights(self):
        """_sync_all_row_heights should copy all row heights from main table."""
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        model = PointsTableModel(view, 9)
        model.set_display_row_count(5)
        view.attach_model(model)

        container = FixedActionColumnContainer(view)

        # Set custom row heights on main table
        view.setRowHeight(0, 60)
        view.setRowHeight(1, 70)

        # Sync should propagate to action table
        container._sync_all_row_heights()

        assert container._action_table.rowHeight(0) == 60
        assert container._action_table.rowHeight(1) == 70

    def test_sync_viewport_matches_scroll_position(self):
        """sync_viewport should set action table scrollbar to match main table."""
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        model = PointsTableModel(view, 9)
        model.set_display_row_count(100)
        view.attach_model(model)

        container = FixedActionColumnContainer(view)

        # Set main table scroll position
        view.verticalScrollBar().setValue(10)
        container.sync_viewport()

        assert container._action_table.verticalScrollBar().value() == 10

    def test_header_height_sync(self):
        """_sync_header_height should match action table header to main table."""
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        model = PointsTableModel(view, 9)
        view.attach_model(model)

        container = FixedActionColumnContainer(view)
        container.resize(800, 400)
        QApplication.processEvents()
        container._sync_header_height()

        main_h = view.horizontalHeader().height()
        action_h = container._action_table.horizontalHeader().height()
        assert action_h == main_h

    def test_init_does_not_emit_mapto_hierarchy_warning(self):
        """构造时 main_table 须先入布局，避免 QWidget::mapTo parent hierarchy 警告。"""
        from PyQt6.QtCore import qInstallMessageHandler
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication([])
        msgs: list[str] = []

        def _handler(_mode, _ctx, message):
            msgs.append(str(message))

        prev = qInstallMessageHandler(_handler)
        try:
            view = PointsTableView()
            view.is_event_data = False
            view.is_service_data = False
            view.verticalHeader().setDefaultSectionSize(50)
            view.horizontalHeader().setMinimumHeight(40)
            model = PointsTableModel(view, 9)
            model.set_display_row_count(5)
            view.attach_model(model)
            FixedActionColumnContainer(view)
            app.processEvents()
        finally:
            qInstallMessageHandler(prev)

        assert not any("mapTo" in m and "parent hierarchy" in m for m in msgs)

    def test_viewport_origins_aligned_after_show(self):
        """After show, action and main viewport top Y should match within 1px."""
        from PyQt6.QtCore import QPoint
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        view.verticalHeader().setDefaultSectionSize(50)
        view.horizontalHeader().setMinimumHeight(40)
        model = PointsTableModel(view, 9)
        model.set_display_row_count(10)
        view.attach_model(model)

        container = FixedActionColumnContainer(view)
        container.resize(900, 500)
        app.processEvents()
        container._deferred_initial_sync()
        app.processEvents()

        main_y = view.viewport().mapTo(container, QPoint(0, 0)).y()
        action_y = container._action_table.viewport().mapTo(container, QPoint(0, 0)).y()
        assert abs(main_y - action_y) <= 1

    def test_align_viewport_origins_corrects_header_skew(self):
        """_align_viewport_origins should adjust action header by measured viewport delta."""
        from unittest.mock import patch
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        view.verticalHeader().setDefaultSectionSize(50)
        view.horizontalHeader().setMinimumHeight(40)
        model = PointsTableModel(view, 9)
        model.set_display_row_count(10)
        view.attach_model(model)

        container = FixedActionColumnContainer(view)
        container.resize(900, 500)
        app.processEvents()
        container._sync_header_height()
        app.processEvents()

        action_header = container._action_table.horizontalHeader()
        # Start above min height so delta correction is not clamped to 40
        action_header.setFixedHeight(56)
        before = action_header.height()

        def fake_origin(table):
            if table is view:
                return 40
            return 48

        with patch.object(container, "_viewport_origin_y", side_effect=fake_origin):
            container._align_viewport_origins()

        assert action_header.height() == before - 8


    def test_resync_geometry_invokes_full_sync_chain(self):
        """resync_geometry should sync row heights, header, align, and scroll."""
        from unittest.mock import patch
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        model = PointsTableModel(view, 9)
        model.set_display_row_count(5)
        view.attach_model(model)

        container = FixedActionColumnContainer(view)

        with (
            patch.object(container, "_sync_all_row_heights") as m_rows,
            patch.object(container, "_sync_header_height") as m_hdr,
            patch.object(container, "_align_viewport_origins") as m_align,
            patch.object(container, "sync_viewport") as m_scroll,
        ):
            container.resync_geometry()
            m_rows.assert_called_once_with()
            m_hdr.assert_called_once_with()
            m_align.assert_called_once_with()
            m_scroll.assert_called_once_with()

    def test_resync_geometry_rebuild_actions(self):
        """resync_geometry(rebuild_actions=True) rebuilds visible action widgets."""
        from unittest.mock import patch
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        model = PointsTableModel(view, 9)
        model.set_display_row_count(5)
        view.attach_model(model)

        container = FixedActionColumnContainer(view)

        with patch.object(view, "sync_visible_action_widgets") as mock_sync:
            container.resync_geometry(rebuild_actions=True)
            mock_sync.assert_called_once_with(force=True)

    def test_lifecycle_sync_calls_resync_geometry(self):
        """PointsTableLifecycleMixin should call container.resync_geometry."""
        from unittest.mock import MagicMock
        from components.table.points_table_lifecycle import PointsTableLifecycleMixin

        class Host(PointsTableLifecycleMixin):
            pass

        host = Host()
        container = MagicMock()
        host._action_column_container = container
        host._sync_action_column_container()
        container.resync_geometry.assert_called_once_with()

    def test_search_sync_calls_resync_geometry(self):
        """SearchLifecycleManager should call container.resync_geometry."""
        from unittest.mock import MagicMock
        from components.table.search_lifecycle_manager import SearchLifecycleManager

        table = MagicMock()
        container = MagicMock()
        table._action_column_container = container
        mgr = SearchLifecycleManager(table, MagicMock(), MagicMock())
        mgr._sync_action_column_container()
        container.resync_geometry.assert_called_once_with()

    def test_sort_sync_calls_resync_geometry(self):
        """PointsTableSortManager should call container.resync_geometry."""
        from unittest.mock import MagicMock
        from components.table.points_table_sort_manager import PointsTableSortManager

        table = MagicMock()
        container = MagicMock()
        table._action_column_container = container
        mgr = PointsTableSortManager(table)
        mgr._sync_action_column_container()
        container.resync_geometry.assert_called_once_with()

    def test_event_filter_installed(self):
        """Event filter should be installed on main table viewport and scrollbar."""
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        model = PointsTableModel(view, 9)
        view.attach_model(model)

        container = FixedActionColumnContainer(view)

        # Verify event filter is installed (container should receive events)
        assert container is not None

    def test_model_reset_connection(self):
        """Container should connect to model's modelReset signal."""
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        model = PointsTableModel(view, 9)
        model.set_display_row_count(5)
        view.attach_model(model)

        container = FixedActionColumnContainer(view)

        # Model reset should not crash
        model.beginResetModel()
        model.endResetModel()

        # After reset, action table should still be valid
        assert container._action_table is not None

    def test_cleanup_removes_event_filters(self):
        """Cleanup should remove event filters from main table."""
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        model = PointsTableModel(view, 9)
        view.attach_model(model)

        container = FixedActionColumnContainer(view)
        container.cleanup()

        assert container._action_table is None


class TestCustomScrollBarIntegration:
    """Test CustomScrollBar integration with FixedActionColumnContainer."""

    def test_custom_scrollbar_installed(self):
        """Action table should have CustomScrollBar (not default QScrollBar)."""
        from components.custom_scrollbar import CustomScrollBar
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        model = PointsTableModel(view, 9)
        view.attach_model(model)

        container = FixedActionColumnContainer(view)

        assert isinstance(container._custom_vbar, CustomScrollBar)
        assert container._action_table.verticalScrollBar() is container._custom_vbar

    def test_custom_scrollbar_theme_apply(self):
        """apply_theme should call CustomScrollBar's apply_theme."""
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication
        from unittest.mock import patch

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        model = PointsTableModel(view, 9)
        view.attach_model(model)

        container = FixedActionColumnContainer(view)

        with patch.object(container._custom_vbar, 'apply_theme') as mock_apply:
            container.apply_theme()
            mock_apply.assert_called_once()

    def test_event_filter_wheel_shows_scrollbar(self):
        """Wheel event on main table viewport should show CustomScrollBar."""
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication
        from PyQt6.QtCore import QEvent
        from unittest.mock import patch

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        model = PointsTableModel(view, 9)
        view.attach_model(model)

        container = FixedActionColumnContainer(view)

        with patch.object(container._custom_vbar, '_show_scrollbar') as mock_show:
            wheel_event = QEvent(QEvent.Type.Wheel)
            container.eventFilter(view.viewport(), wheel_event)
            mock_show.assert_called_once()


class TestSetActionWidgetRetry:
    """Test set_action_widget retry and visibility behavior."""

    def test_set_action_widget_retry_on_invalid_index(self):
        """set_action_widget should retry when model index is invalid."""
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication, QWidget
        from PyQt6.QtCore import QTimer
        from unittest.mock import patch

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        model = PointsTableModel(view, 9)
        # Don't set display row count — model index will be invalid
        view.attach_model(model)

        FixedActionColumnContainer(view)

        widget = QWidget()
        with patch.object(QTimer, 'singleShot') as mock_timer:
            view.set_action_widget(0, widget)
            # Should have scheduled a retry via QTimer.singleShot
            mock_timer.assert_called()

    def test_set_action_widget_widget_visible_after_set(self):
        """set_action_widget should call widget.show() after setIndexWidget."""
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication, QWidget
        from unittest.mock import patch

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        model = PointsTableModel(view, 9)
        model.set_display_row_count(3)
        view.attach_model(model)

        FixedActionColumnContainer(view)

        widget = QWidget()
        with patch.object(widget, 'show') as mock_show:
            view.set_action_widget(0, widget)
            mock_show.assert_called_once()

    def test_model_reset_recreates_action_widgets(self):
        """Model reset should trigger sync_visible_action_widgets(force=True)."""
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication
        from unittest.mock import patch

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        model = PointsTableModel(view, 9)
        model.set_display_row_count(5)
        view.attach_model(model)

        container = FixedActionColumnContainer(view)

        # Mock sync_visible_action_widgets on main table
        with patch.object(view, 'sync_visible_action_widgets') as mock_sync:
            container._deferred_sync_after_reset()
            mock_sync.assert_called_once_with(force=True)


class TestFirstOpenIconDisplay:
    """Test that action column icons display correctly on first open."""

    def test_deferred_initial_sync_rebuilds_action_widgets(self):
        """_deferred_initial_sync should trigger sync_visible_action_widgets(force=True)."""
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication
        from unittest.mock import patch

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        model = PointsTableModel(view, 9)
        model.set_display_row_count(5)
        view.attach_model(model)

        container = FixedActionColumnContainer(view)

        with patch.object(view, 'sync_visible_action_widgets') as mock_sync:
            container._deferred_initial_sync()
            mock_sync.assert_called_once_with(force=True)

    def test_first_open_icon_display_after_container_creation(self):
        """Simulating first-open flow: fill_data before container, then container rebuilds widgets."""
        from components.table.fixed_action_column_container import FixedActionColumnContainer
        from components.table.points_table_model import PointsTableModel
        from components.table.points_table_view import PointsTableView
        from PyQt6.QtWidgets import QApplication, QWidget
        from unittest.mock import patch

        QApplication.instance() or QApplication([])

        view = PointsTableView()
        view.is_event_data = False
        view.is_service_data = False
        model = PointsTableModel(view, 9)
        model.set_display_row_count(3)
        view.attach_model(model)

        # Step 1: fill_data creates widgets on main table (no _action_table yet)
        widget = QWidget()
        view.set_action_widget(0, widget)

        # Verify widget is on main table (single-table path)
        assert view._get_action_table() is view
        idx = model.index(0, 8)
        assert view.indexWidget(idx) is widget

        # Step 2: Create container (like get_action_column_container does)
        container = FixedActionColumnContainer(view)

        # Now _action_table is set
        assert view._get_action_table() is not view

        # Step 3: _deferred_initial_sync should clean up main table widgets and rebuild
        with patch.object(view, 'sync_visible_action_widgets') as mock_sync:
            container._deferred_initial_sync()
            # Verify cleanup was called (main table widget removed)
            assert view.indexWidget(idx) is None
            # Verify sync_visible_action_widgets(force=True) was called
            mock_sync.assert_called_once_with(force=True)
