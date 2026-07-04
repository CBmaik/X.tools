from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QPushButton
from PyQt6.QtCore import Qt
from components.common.batch_toolbar_layout import (
    connect_batch_toolbar_visibility,
    create_batch_toolbar_left,
)
from components.common.edit_widget_styles import BATCH_TOOLBAR_ROW_HEIGHT_PX
from components.points_table import PointsTable
from components.table_loading_overlay import TableLoadingOverlay
from utils.path_manager import global_path_manager
from utils.left_container.layout_constants import PAGE_TABLE_PAD_H
from utils.pages.common import PageCreatorCommon
from utils.pages.points_page_creator import create_batch_handlers
from utils.file_handler import global_file_handler
from utils.theme_styles import apply_themed_style
import os


def _table_initial_has_checked(table) -> bool:
    """与 points_page_creator 一致：根据勾选状态初始化批量按钮。"""
    initial_count = getattr(table, "_checked_count", 0)
    if hasattr(table, "checkbox_states"):
        from_states = sum(1 for v in table.checkbox_states.values() if v)
        if from_states != initial_count:
            initial_count = from_states
    return initial_count > 0


def _load_db_tab_data(file_path, ext, tab_index, *, events_data=None):
    """从 DB 文件读取指定子 Tab 的数据切片。"""
    if ext != ".db":
        return []
    if tab_index == 1 and events_data:
        return events_data
    try:
        file_data = global_file_handler.read_file(file_path)
    except Exception:
        file_data = None
    if not file_data:
        return []
    if tab_index == 0:
        return file_data.get("points", []) or []
    if tab_index == 1:
        return file_data.get("events", []) or []
    if tab_index == 2:
        return file_data.get("services", []) or []
    return []


def _wire_events_table(
    tbl,
    load_overlay,
    *,
    tab_index,
    cached_hit,
    events_content,
    points_value_wrap,
    common_actions_wrap,
    value_edit_widget,
    save_btn,
    delete_btn,
    cancel_btn,
):
    """绑定批量工具栏与表格实例（Tab 切换时复用）。"""
    if cached_hit:
        load_overlay.hide()

    connect_batch_toolbar_visibility(
        tbl,
        points_value_wrap,
        common_actions_wrap,
        show_value_wrap=lambda: tab_index == 0,
        reconnect=True,
    )

    handle_save, handle_delete, handle_cancel = create_batch_handlers(
        tbl, value_edit_widget, None, events_content
    )
    for btn in (save_btn, delete_btn, cancel_btn):
        try:
            btn.clicked.disconnect()
        except TypeError:
            pass
    save_btn.clicked.connect(handle_save)
    delete_btn.clicked.connect(handle_delete)
    cancel_btn.clicked.connect(handle_cancel)

    def update_buttons_state(has_checked):
        save_btn.setEnabled(has_checked and tab_index == 0)
        delete_btn.setEnabled(has_checked)
        cancel_btn.setEnabled(has_checked)

    try:
        tbl.checkbox_state_changed.disconnect()
    except TypeError:
        pass
    tbl.checkbox_state_changed.connect(update_buttons_state)
    update_buttons_state(_table_initial_has_checked(tbl))

    header = tbl.horizontalHeader()
    if tab_index == 1:
        header.setSectionResizeMode(9, header.ResizeMode.Fixed)
        header.resizeSection(9, 170)
    else:
        header.setSectionResizeMode(7, header.ResizeMode.Fixed)
        header.resizeSection(7, 170)

    vh = tbl.verticalHeader()
    vh.setDefaultSectionSize(50)
    vh.setSectionResizeMode(vh.ResizeMode.Fixed)


class EventsPageCreator:
    """事件页面创建器"""

    @staticmethod
    def show_events_list(page, file_name, events_data, initial_edit_row=-1, tooltip=None):
        """显示事件列表"""
        page.clear_content()

        events_content = QWidget(page)
        events_content.setObjectName("PageSurface")
        from utils.theme_palette import page_surface_stylesheet

        events_content.setStyleSheet(page_surface_stylesheet())
        events_content_layout = QVBoxLayout(events_content)
        events_content_layout.setContentsMargins(0, 0, 0, 0)
        events_content_layout.setSpacing(0)

        file_name_display = os.path.splitext(file_name)[0]
        title_layout, _ = PageCreatorCommon.create_title_layout(
            events_content, file_name_display, show_batch_icon=False, show_search=False
        )
        events_content_layout.addLayout(title_layout)
        events_content_layout.addLayout(PageCreatorCommon.create_divider(events_content))

        tab_container, tab_buttons = PageCreatorCommon.create_tab_container(
            events_content, ["测点", "事件", "服务"], initial_index=1
        )
        events_content_layout.addWidget(tab_container)

        initial_tab_index = 1
        events_subtab_current_index = initial_tab_index

        top_row_container = QWidget(events_content)
        top_row_container.setFixedHeight(BATCH_TOOLBAR_ROW_HEIGHT_PX)
        top_row_layout = QHBoxLayout(top_row_container)
        top_row_layout.setContentsMargins(0, 0, 0, 0)
        top_row_layout.setSpacing(0)

        toolbar = create_batch_toolbar_left(
            top_row_container,
            horizontal_padding=PAGE_TABLE_PAD_H,
        )
        points_value_wrap = toolbar.points_value_wrap
        value_edit_widget = toolbar.value_edit_widget
        common_actions_wrap = toolbar.common_actions_wrap
        save_btn = toolbar.save_btn
        delete_btn = toolbar.delete_btn
        cancel_btn = toolbar.cancel_btn
        top_row_layout.addWidget(toolbar.batch_toolbar_left)
        top_row_layout.addStretch(1)

        search_container = QWidget(top_row_container)
        search_container.setFixedHeight(BATCH_TOOLBAR_ROW_HEIGHT_PX)
        search_layout = QHBoxLayout(search_container)
        search_layout.setContentsMargins(PAGE_TABLE_PAD_H, 5, PAGE_TABLE_PAD_H, 5)
        search_layout.setSpacing(8)
        search_layout.setAlignment(Qt.AlignmentFlag.AlignRight)

        import_button = QPushButton("导入")
        import_button.setFixedHeight(30)
        apply_themed_style(import_button, "success_action")
        search_layout.addWidget(import_button)
        top_row_layout.addWidget(search_container)
        events_content_layout.addWidget(top_row_container)

        content_container, content_layout = PageCreatorCommon.create_content_container(
            events_content
        )
        content_layout.setContentsMargins(PAGE_TABLE_PAD_H, 0, PAGE_TABLE_PAD_H, 0)

        messagebody_path = global_path_manager.get_messagebody_path()
        file_path = os.path.join(messagebody_path, page.tab_title, file_name)
        ext = os.path.splitext(file_path)[1].lower()

        loading_overlay = TableLoadingOverlay(content_container)
        tab_table_cache = {}

        def make_device_points_supplier():
            def _supplier():
                cached = tab_table_cache.get(0)
                if cached is not None:
                    pdata = getattr(cached, "points_data", None)
                    if isinstance(pdata, list):
                        return pdata
                try:
                    fd = global_file_handler.read_file(file_path)
                except Exception:
                    fd = None
                if isinstance(fd, dict) and isinstance(fd.get("points"), list):
                    return fd.get("points") or []
                return []

            return _supplier

        def create_table_for_tab(tab_index, load_overlay, *, use_events_data=False):
            data_type = "event" if tab_index == 1 else "service" if tab_index == 2 else None
            current_data = _load_db_tab_data(
                file_path,
                ext,
                tab_index,
                events_data=events_data if use_events_data else None,
            )
            svc_supplier = make_device_points_supplier() if tab_index == 2 else None
            return PointsTable(
                parent=page,
                file_name=file_name,
                points_data=current_data,
                tab_title=page.tab_title,
                initial_edit_row=initial_edit_row if tab_index == initial_tab_index else -1,
                tooltip=tooltip,
                data_type=data_type,
                loading_overlay=load_overlay,
                device_points_supplier=svc_supplier,
            )

        table = create_table_for_tab(initial_tab_index, loading_overlay, use_events_data=True)
        tab_table_cache[initial_tab_index] = table
        _wire_events_table(
            table,
            loading_overlay,
            tab_index=initial_tab_index,
            cached_hit=False,
            events_content=events_content,
            points_value_wrap=points_value_wrap,
            common_actions_wrap=common_actions_wrap,
            value_edit_widget=value_edit_widget,
            save_btn=save_btn,
            delete_btn=delete_btn,
            cancel_btn=cancel_btn,
        )
        content_layout.addWidget(table)
        events_content_layout.addWidget(content_container)

        def switch_tab(index):
            nonlocal table, events_subtab_current_index
            for btn in tab_buttons:
                btn.setChecked(False)
            tab_buttons[index].setChecked(True)

            old_idx = events_subtab_current_index
            while content_layout.count() > 0:
                item = content_layout.takeAt(0)
                widget = item.widget()
                if widget:
                    widget.setParent(None)
                    tab_table_cache[old_idx] = widget

            events_subtab_current_index = index

            tab_loading_overlay = TableLoadingOverlay(content_container)
            cached_tbl = tab_table_cache.get(index)
            if cached_tbl is not None:
                table = cached_tbl
                content_layout.addWidget(table)
                _wire_events_table(
                    table,
                    tab_loading_overlay,
                    tab_index=index,
                    cached_hit=True,
                    events_content=events_content,
                    points_value_wrap=points_value_wrap,
                    common_actions_wrap=common_actions_wrap,
                    value_edit_widget=value_edit_widget,
                    save_btn=save_btn,
                    delete_btn=delete_btn,
                    cancel_btn=cancel_btn,
                )
                return

            table = create_table_for_tab(index, tab_loading_overlay)
            tab_table_cache[index] = table
            content_layout.addWidget(table)
            _wire_events_table(
                table,
                tab_loading_overlay,
                tab_index=index,
                cached_hit=False,
                events_content=events_content,
                points_value_wrap=points_value_wrap,
                common_actions_wrap=common_actions_wrap,
                value_edit_widget=value_edit_widget,
                save_btn=save_btn,
                delete_btn=delete_btn,
                cancel_btn=cancel_btn,
            )

        for i, btn in enumerate(tab_buttons):
            btn.clicked.connect(lambda _, idx=i: switch_tab(idx))

        page.layout.addWidget(events_content)
