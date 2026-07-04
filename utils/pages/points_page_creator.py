from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QLineEdit,
    QLabel,
)
from PyQt6.QtCore import Qt
from components.common.batch_toolbar_layout import (
    connect_batch_toolbar_visibility,
    create_batch_toolbar_left,
)
from components.common.edit_widget_styles import BATCH_TOOLBAR_ROW_HEIGHT_PX
from components.points_table import PointsTable
from components.table_loading_overlay import TableLoadingOverlay
from utils.file_handler import global_file_handler
from utils.path_manager import global_path_manager
from utils.pages.common import PageCreatorCommon
from utils.theme_styles import apply_themed_style
from utils.log.ui.log_container_ui import LogContainerUI
import os


def create_batch_handlers(table, value_edit_widget, points_search_input, parent_widget):
    """创建批量操作处理函数（保存/删除/取消）的工厂函数

    统一处理批量操作逻辑，避免代码重复。

    Args:
        table: PointsTable实例
        value_edit_widget: 值编辑组件
        points_search_input: 搜索输入框
        parent_widget: 父组件（用于对话框）

    Returns:
        tuple: (handle_save, handle_delete, handle_cancel)
    """
    def handle_save():
        """保存所有选中行的修改"""
        if getattr(table, "is_event_data", False) or getattr(table, "is_service_data", False):
            return
        # 使用公共方法获取选中行（问题#5修复）
        selected_rows = table.get_selected_rows()

        if selected_rows:
            # ✅ 修复#7: 超过10行时显示确认对话框，防止误操作
            if len(selected_rows) >= 10:
                from components.confirm_dialog import ConfirmDialog
                dialog = ConfirmDialog(
                    parent_widget,
                    "确认批量保存",
                    f"确定要将当前配置保存到 {len(selected_rows)} 行数据吗？\n这将覆盖这些行的原有值。"
                )
                if not dialog.exec():
                    return

            # 先验证编辑组件的值（使用数据验证器的逻辑）
            validation_passed, error_message = table.data_validator.validate_value_config(value_edit_widget)
            if validation_passed:
                # 获取编辑组件的值
                new_value = value_edit_widget.get_value()
                # 保存所有选中行
                success_count = 0
                error_count = 0

                # 临时禁用tooltip，避免每行都显示提示
                original_tooltip = table.tooltip
                table.tooltip = None

                try:
                    from utils.logger import global_logger

                    for i, display_row in enumerate(selected_rows):
                        try:
                            # ✅ 修复#2: 使用安全索引映射（兼容搜索模式）
                            data_index = table.utils._get_safe_data_index(display_row)
                            if 0 <= data_index < len(table.points_data):
                                # 直接更新数据，而不是通过组件
                                if table.is_event_data:
                                    # 事件数据：更新outParams中的val
                                    if 'outParams' not in table.points_data[data_index]:
                                        table.points_data[data_index]['outParams'] = [{}]
                                    elif not table.points_data[data_index]['outParams']:
                                        table.points_data[data_index]['outParams'].append({})
                                    table.points_data[data_index]['outParams'][0]['val'] = new_value
                                elif table.is_service_data:
                                    # 服务数据：更新val字段
                                    table.points_data[data_index]['val'] = new_value
                                else:
                                    # 普通测点数据：更新val字段
                                    table.points_data[data_index]['val'] = new_value

                                # 同步更新原始数据（使用映射后的索引）
                                table.data_manager._sync_to_original_data(data_index)
                                success_count += 1
                        except Exception as e:
                            error_count += 1
                            global_logger.warning(
                                f"[批量保存] 第{i+1}/{len(selected_rows)}行失败 "
                                f"(display_row={display_row}, data_index={data_index if 'data_index' in dir() else 'N/A'}): {e}"
                            )
                except Exception as e:
                    from utils.logger import global_logger
                    global_logger.error(f"[批量保存] 过程异常: {e}", exc_info=True)
                finally:
                    # 恢复tooltip
                    table.tooltip = original_tooltip

                # ✅ 修复#3: 批量保存后强制刷新所有更新行的UI
                if success_count > 0:
                    for display_row in selected_rows:
                        data_index = table.utils._get_safe_data_index(display_row)
                        if 0 <= data_index < len(table.points_data):
                            try:
                                table.data_manager._force_refresh_ui_after_save(display_row)
                            except Exception:
                                pass  # 单行刷新失败不影响整体

                # 保存到文件（只保存一次）
                if table.tab_title and table.file_name:
                    file_path = table.messagebody_dir + '/' + table.tab_title + '/' + table.file_name
                    # 使用original_data保存，与单个保存逻辑保持一致
                    success = global_file_handler.update_points_data(file_path, table.original_data)

                    # 使用公共方法清除复选框状态（问题#5修复）
                table.clear_all_checkboxes()

                # ✅ 修复#1: 强制刷新表格显示，确保用户立即看到最新值
                _refresh_after_operation(table, points_search_input)

                # 显示汇总提示（在刷新后显示，用户体验更好）- 只显示一次
                if table.tooltip:
                    if success and error_count == 0:
                        table.tooltip.show_tooltip(f"成功保存 {success_count} 行数据！", status="success")
                    elif success and error_count > 0:
                        table.tooltip.show_tooltip(f"部分保存成功：{success_count} 行成功，{error_count} 行失败", status="warning")
                    else:
                        table.tooltip.show_tooltip("保存失败，请检查文件权限或格式", status="error")
            else:
                # 显示验证失败的提示
                if table.tooltip:
                    table.tooltip.show_tooltip(error_message, status="error")

    def handle_delete():
        """删除所有选中行"""
        # 使用公共方法获取选中行（问题#5修复）
        selected_rows = table.get_selected_rows()

        if selected_rows:
            from components.confirm_dialog import ConfirmDialog
            # ✅ 修复#7: 增强删除确认信息，提醒用户操作不可撤销
            dialog = ConfirmDialog(
                parent_widget,
                "确认删除",
                f"确定要删除选中的 {len(selected_rows)} 行数据吗？\n此操作不可撤销，请谨慎操作。"
            )
            if dialog.exec():
                # 临时禁用tooltip，避免每行都显示提示
                original_tooltip = table.tooltip
                table.tooltip = None

                try:
                    from utils.logger import global_logger

                    # ✅ 修复#4: 记录实际删除计数（避免使用可能过时的 selected_rows 长度）
                    actual_deleted = 0

                    # 从后往前删除，避免索引变化
                    for i, row in enumerate(sorted(selected_rows, reverse=True)):
                        try:
                            # ✅ 修复#4续: 使用安全索引映射（兼容搜索模式）
                            data_index = table.utils._get_safe_data_index(row)
                            if 0 <= data_index < len(table.points_data):
                                # 直接调用删除（不再手动清理checkbox_states，由delete_row内部统一处理）
                                table.delete_row(data_index, skip_confirm=True)
                                actual_deleted += 1
                        except Exception as e:
                            global_logger.warning(
                                f"[批量删除] 第{i+1}/{len(selected_rows)}行失败 "
                                f"(row={row}, data_index={data_index if 'data_index' in dir() else 'N/A'}): {e}"
                            )
                except Exception as e:
                    from utils.logger import global_logger
                    global_logger.error(f"[批量删除] 过程异常: {e}", exc_info=True)
                finally:
                    # 恢复tooltip
                    table.tooltip = original_tooltip

                # 使用公共方法清除复选框状态（统一清理，只做一次）
                table.clear_all_checkboxes()

                # 刷新表格显示（如果在搜索模式则重新应用搜索过滤）（问题#8修复）
                _refresh_after_operation(table, points_search_input)

                # 显示汇总提示（使用实际删除数量，而非选中数量）
                if table.tooltip and actual_deleted > 0:
                    table.tooltip.show_tooltip(f"成功删除 {actual_deleted} 行数据！", status="success")

    def handle_cancel():
        """取消操作：恢复初始状态（逻辑闭环）

        ✅ 优化#6: 增强取消逻辑，确保状态完全干净
        - 清除所有复选框选中状态
        - 退出所有正在编辑的行（避免编辑状态残留）
        """
        # 1. 清除所有复选框
        table.clear_all_checkboxes()

        # 2. 如果有正在编辑的行，退出编辑模式（避免状态不一致）
        if hasattr(table, 'editing_rows') and table.editing_rows:
            for row in list(table.editing_rows):  # 使用list()复制，避免迭代时修改集合
                try:
                    table.toggle_edit_mode(row, False)
                except Exception:
                    pass  # 单行退出失败不影响整体

    return handle_save, handle_delete, handle_cancel


def _refresh_after_operation(table, points_search_input):
    """批量操作后刷新表格显示

    如果在搜索模式下，重新执行搜索并应用过滤（SearchLifecycleManager会自动触发渲染）；
    否则直接重新加载数据。

    Args:
        table: PointsTable实例
        points_search_input: 搜索输入框
    """
    if table.is_in_search_mode() and points_search_input is not None:
        current_keyword = points_search_input.text().strip()
        if current_keyword:
            table.search.search(current_keyword)
        else:
            table.clear_search_filter()
    else:
        table.fill_data(is_initial_load=True)


class PointsPageCreator:
    """测点页面创建器"""

    @staticmethod
    def _shell_is_valid(page) -> bool:
        ctx = getattr(page, "_points_list_ctx", None)
        if not isinstance(ctx, dict):
            return False
        pc = ctx.get("points_content")
        cc = ctx.get("content_container")
        if pc is None or cc is None:
            return False
        try:
            if pc.parent() is None or cc.parent() is None:
                return False
            _ = pc.objectName()
            _ = cc.objectName()
        except RuntimeError:
            return False
        return isinstance(ctx.get("tab_table_cache"), dict)

    @staticmethod
    def _show_shell_loading_overlay(page, file_name) -> bool:
        """在已有测点页壳上显示加载遮罩（切换设备时不拆 UI）。"""
        if not PointsPageCreator._shell_is_valid(page):
            return False
        ctx = page._points_list_ctx
        cc = ctx["content_container"]
        overlay = ctx.get("loading_overlay")
        if overlay is None:
            overlay = TableLoadingOverlay(cc)
            ctx["loading_overlay"] = overlay
        overlay.show()
        overlay.raise_()
        pc = ctx["points_content"]
        label = pc.findChild(QLabel, "PageTitleLabel")
        if label is not None:
            label.setText(os.path.splitext(file_name)[0])
        file_ctx = ctx.get("file_ctx")
        if isinstance(file_ctx, dict):
            file_ctx["file_name"] = file_name
        return True

    @staticmethod
    def _try_refresh_points_shell(page, file_name, points_data, tooltip=None) -> bool:
        """复用已有测点页壳，仅替换测点 Tab 数据。"""
        if points_data is None or not PointsPageCreator._shell_is_valid(page):
            return False
        ctx = page._points_list_ctx
        cache = ctx["tab_table_cache"]
        tbl = cache.get(0)
        if tbl is None:
            return False
        overlay = ctx.get("loading_overlay")
        try:
            if not tbl.reload_with_points_data(file_name, points_data, loading_overlay=overlay):
                return False
        except RuntimeError:
            return False
        file_ctx = ctx.get("file_ctx")
        if isinstance(file_ctx, dict):
            file_ctx["file_name"] = file_name
            file_ctx["points_data"] = points_data
        for idx in (1, 2):
            old = cache.pop(idx, None)
            if old is None:
                continue
            try:
                old.cleanup()
            except Exception:
                pass
            try:
                old.deleteLater()
            except Exception:
                pass
        switch_tab = ctx.get("switch_tab")
        if callable(switch_tab):
            try:
                switch_tab(0)
            except Exception:
                pass
        return True

    @staticmethod
    def show_points_loading(page, file_name):
        """显示测点加载占位（不读 DB、不创建表格，避免阻塞主线程）。"""
        if PointsPageCreator._show_shell_loading_overlay(page, file_name):
            return

        page.clear_content()

        points_content = QWidget(page)
        points_content.setObjectName("PageSurface")
        from utils.theme_palette import page_surface_stylesheet

        points_content.setStyleSheet(page_surface_stylesheet())
        points_content_layout = QVBoxLayout(points_content)
        points_content_layout.setContentsMargins(0, 0, 0, 0)
        points_content_layout.setSpacing(0)

        file_name_display = os.path.splitext(file_name)[0]
        title_layout, _ = PageCreatorCommon.create_title_layout(
            points_content, file_name_display, show_batch_icon=False, show_search=False
        )
        points_content_layout.addLayout(title_layout)
        points_content_layout.addLayout(PageCreatorCommon.create_divider(points_content))

        content_container, _ = PageCreatorCommon.create_content_container(points_content)
        loading_overlay = TableLoadingOverlay(content_container)
        loading_overlay.show()
        points_content_layout.addWidget(content_container, 1)
        page.layout.addWidget(points_content, 1)

    @staticmethod
    def show_points_list(page, file_name, points_data, initial_edit_row=-1, data_type=None, tooltip=None):
        """显示测点列表"""
        if points_data is not None and PointsPageCreator._try_refresh_points_shell(
            page, file_name, points_data, tooltip=tooltip
        ):
            return

        # 清空现有内容，确保布局干净
        page.clear_content()

        file_ctx = {"file_name": file_name, "points_data": points_data}
        
        # 1. 创建测点内容区域
        points_content = QWidget(page)
        points_content.setObjectName("PageSurface")
        from utils.theme_palette import page_surface_stylesheet
        points_content.setStyleSheet(page_surface_stylesheet())
        points_content_layout = QVBoxLayout(points_content)
        points_content_layout.setContentsMargins(0, 0, 0, 0)
        points_content_layout.setSpacing(0)
        
        # 创建标题区域布局
        file_name_display = os.path.splitext(file_name)[0]
        title_layout, _ = PageCreatorCommon.create_title_layout(points_content, file_name_display, show_batch_icon=False, show_search=False)
        
        # 将标题布局添加到测点内容布局
        points_content_layout.addLayout(title_layout)
        
        # 添加分割线
        divider_layout = PageCreatorCommon.create_divider(points_content)
        points_content_layout.addLayout(divider_layout)
        
        # 创建TAB页容器
        tab_container, tab_buttons = PageCreatorCommon.create_tab_container(points_content, ["测点", "事件", "服务"])
        
        # 确定初始选中的tab页
        initial_tab_index = 0
        if data_type == 'event':
            initial_tab_index = 1
        elif data_type == 'service':
            initial_tab_index = 2
        
        # 默认选中对应的数据类型tab页
        if tab_buttons and 0 <= initial_tab_index < len(tab_buttons):
            tab_buttons[initial_tab_index].setChecked(True)
        
        # 添加TAB页容器到布局
        points_content_layout.addWidget(tab_container)
        

        
        from utils.left_container.layout_constants import PAGE_TABLE_PAD_H

        # 创建同一行容器，包含搜索框和值编辑组件
        top_row_container = QWidget(points_content)
        top_row_container.setFixedHeight(BATCH_TOOLBAR_ROW_HEIGHT_PX)
        top_row_layout = QHBoxLayout(top_row_container)
        top_row_layout.setContentsMargins(0, 0, 0, 0)
        top_row_layout.setSpacing(0)
        
        # 批量工具栏左侧：测点专属「类型+数值」与通用「保存/删除/取消」分区，便于按子 Tab 分别显隐
        toolbar = create_batch_toolbar_left(
            top_row_container,
            horizontal_padding=PAGE_TABLE_PAD_H,
            include_count_label=True,
        )
        batch_toolbar_left = toolbar.batch_toolbar_left
        points_value_wrap = toolbar.points_value_wrap
        value_edit_widget = toolbar.value_edit_widget
        common_actions_wrap = toolbar.common_actions_wrap
        save_btn = toolbar.save_btn
        delete_btn = toolbar.delete_btn
        cancel_btn = toolbar.cancel_btn
        count_label = toolbar.count_label

        top_row_layout.addWidget(batch_toolbar_left)
        
        # 添加伸缩项，使内容靠左
        top_row_layout.addStretch(1)
        
        # 添加搜索框到右侧
        search_container = QWidget(top_row_container)
        search_container.setFixedHeight(BATCH_TOOLBAR_ROW_HEIGHT_PX)
        search_layout = QHBoxLayout(search_container)
        search_layout.setContentsMargins(PAGE_TABLE_PAD_H, 5, PAGE_TABLE_PAD_H, 5)
        search_layout.setSpacing(8)
        search_layout.setAlignment(Qt.AlignmentFlag.AlignRight)

        # 测点导入 / 服务导入（测点 Tab、服务 Tab 各显示其一；样式与搜索框一致）
        points_import_btn = QPushButton("测点导入")
        points_import_btn.setFixedHeight(30)
        points_import_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        apply_themed_style(points_import_btn, "import_chip")

        service_import_btn = QPushButton("服务导入")
        service_import_btn.setFixedHeight(30)
        service_import_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        apply_themed_style(service_import_btn, "import_chip")

        # 子 Tab 与搜索框提示语一一对应（测点 / 事件 / 服务）
        _points_search_placeholders = (
            "搜索测点名称或标识符",
            "搜索事件名称或标识符",
            "搜索服务名称或标识符",
        )

        # 创建测点搜索框
        points_search_input = QLineEdit()
        points_search_input.setPlaceholderText(
            _points_search_placeholders[initial_tab_index]
            if 0 <= initial_tab_index < len(_points_search_placeholders)
            else _points_search_placeholders[0]
        )
        points_search_input.setFixedHeight(30)
        points_search_input.setMinimumWidth(150)
        apply_themed_style(points_search_input, "inline_search_field")

        search_layout.addWidget(points_import_btn)
        search_layout.addWidget(service_import_btn)
        search_layout.addWidget(points_search_input)

        clear_button = QPushButton("×")
        clear_button.setFixedSize(30, 30)
        clear_button.setFlat(True)
        clear_button.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_button.setVisible(False)
        clear_button.setToolTip("清空搜索")
        apply_themed_style(clear_button, "inline_search_clear")

        search_layout.addWidget(clear_button)

        # 清空按钮点击事件处理（在UI组件创建后定义，避免作用域问题）
        def handle_clear_search():
            """清空搜索框并恢复显示全部数据

            ✅ 关键修复：使用 blockSignals 防止双重调用
            问题：clear() 会触发 textChanged 信号 → 防抖定时器 → 再次调用 clear_search_filter()
            解决：先阻止信号，清空输入框，再恢复信号，确保只调用一次 clear_search_filter()
            """
            # ✅ 方案：阻止信号 → 清空 → 恢复信号（避免级联触发 textChanged）
            points_search_input.blockSignals(True)
            points_search_input.clear()
            points_search_input.blockSignals(False)

            clear_button.hide()

            # 只调用一次 clear_search_filter()（不会被 textChanged 再次触发）
            table.clear_search_filter()

        clear_button.clicked.connect(handle_clear_search)

        points_import_btn.setVisible(initial_tab_index == 0)
        service_import_btn.setVisible(initial_tab_index == 2)

        def _open_points_import_dialog():
            from components.confirm_dialog import ConfirmDialog
            from components.dialogs.model_import_dialog import ModelImportDialog

            fp = os.path.join(messagebody_path, page.tab_title, file_ctx["file_name"])
            if not str(fp).lower().endswith(".db"):
                ConfirmDialog.show_warning(
                    points_content, "提示", "仅支持 DB 设备文件的测点导入。"
                )
                return
            pts_tbl = tab_table_cache.get(0)
            ModelImportDialog(
                points_content,
                import_file_path=fp,
                tab_title=page.tab_title,
                file_name=file_name,
                points_table=pts_tbl,
            ).exec()

        points_import_btn.clicked.connect(_open_points_import_dialog)

        def _open_service_import_dialog():
            from components.confirm_dialog import ConfirmDialog
            from components.dialogs.model_import_dialog import ModelImportDialog

            fp = os.path.join(messagebody_path, page.tab_title, file_ctx["file_name"])
            if not str(fp).lower().endswith(".db"):
                ConfirmDialog.show_warning(
                    points_content, "提示", "仅支持 DB 设备文件的服务导入。"
                )
                return
            svc_tbl = tab_table_cache.get(2)
            ModelImportDialog(
                points_content,
                import_file_path=fp,
                tab_title=page.tab_title,
                file_name=file_name,
                target_table=svc_tbl,
                import_kind="services",
            ).exec()

        service_import_btn.clicked.connect(_open_service_import_dialog)

        # 添加搜索容器到同一行布局
        top_row_layout.addWidget(search_container)
        
        # 添加同一行容器到布局
        points_content_layout.addWidget(top_row_container)
        
        # 创建内容容器
        content_container, content_layout = PageCreatorCommon.create_content_container(points_content)
        
        # 移除顶部间距，使列表往上移动40px
        from utils.left_container.layout_constants import PAGE_TABLE_PAD_H
        content_layout.setContentsMargins(PAGE_TABLE_PAD_H, 0, PAGE_TABLE_PAD_H, 0)
        
        # 获取文件路径
        messagebody_path = global_path_manager.get_messagebody_path()
        file_path = os.path.join(messagebody_path, page.tab_title, file_ctx["file_name"])
        
        # 检查文件类型
        ext = os.path.splitext(file_path)[1].lower()
        
        # 初始化数据
        current_data = []

        if ext == '.db':
            # 处理DB文件（显式区分 None=未传入 与 []=空列表，避免误触发同步读盘）
            if points_data is not None:
                current_data = points_data
            else:
                from utils.file_handler import global_file_handler

                file_data = global_file_handler.read_file(file_path)
                if file_data:
                    if initial_tab_index == 0:
                        current_data = file_data.get('points', [])
                    elif initial_tab_index == 1:
                        current_data = file_data.get('events', [])
                    elif initial_tab_index == 2:
                        current_data = file_data.get('services', [])
        
        # 创建加载遮罩层（在表格渲染期间显示，绝对定位覆盖）
        loading_overlay = TableLoadingOverlay(content_container)

        # 子 Tab（测点/事件/服务）表格实例缓存，避免来回切换时重复构造
        tab_table_cache = {}
        points_subtab_current_index = initial_tab_index

        def make_device_points_supplier():
            """服务 Tab 入参下拉：优先缓存的测点 Tab 内存数据，否则读设备文件。"""
            def _supplier():
                cached = tab_table_cache.get(0)
                if cached is not None:
                    pdata = getattr(cached, 'points_data', None)
                    if isinstance(pdata, list):
                        return pdata
                from utils.file_handler import global_file_handler

                try:
                    fd = global_file_handler.read_file(file_path)
                except Exception:
                    fd = None
                if isinstance(fd, dict) and isinstance(fd.get('points'), list):
                    return fd.get('points') or []
                return []

            return _supplier

        def update_count_label(count):
            if count > 0:
                count_label.setText(f"已选中 {count} 项")
                count_label.setVisible(True)
            else:
                count_label.setVisible(False)

        def wire_points_table(tbl, load_overlay, *, tab_index, cached_hit=False):
            """绑定搜索、批量操作、列宽等与当前表格实例。"""
            # 非缓存表格在 PointsTable(..., loading_overlay=...) 内已连接 render_completed → hide
            if cached_hit:
                load_overlay.hide()

            def on_points_search_text_changed(text):
                """处理测点搜索文本变化"""
                from PyQt6.QtCore import QTimer

                if text and text.strip():
                    clear_button.show()
                else:
                    clear_button.hide()

                if hasattr(on_points_search_text_changed, '_debounce_timer'):
                    try:
                        on_points_search_text_changed._debounce_timer.stop()
                    except Exception:
                        pass

                on_points_search_text_changed._debounce_timer = QTimer.singleShot(
                    200, lambda: _execute_search(text)
                )

            def _execute_search(keyword):
                from utils.logger import global_logger

                try:
                    _ = tbl.objectName()
                except (RuntimeError, AttributeError):
                    global_logger.warning(
                        "_execute_search: PointsTable 对象已销毁，跳过搜索操作"
                    )
                    return

                if not keyword or not keyword.strip():
                    try:
                        tbl.clear_search_filter()
                    except RuntimeError as e:
                        global_logger.warning(
                            f"_execute_search: 清除搜索过滤失败（对象可能已销毁）: {e}"
                        )
                    return

                try:
                    tbl.search.search(keyword)
                except RuntimeError as e:
                    global_logger.error(
                        f"_execute_search: 搜索过程中 PointsTable 对象被销毁: {e}",
                        exc_info=True,
                    )
                except Exception as e:
                    global_logger.error(f"_execute_search: 搜索操作失败: {e}", exc_info=True)

            try:
                points_search_input.textChanged.disconnect()
            except TypeError:
                pass
            points_search_input.textChanged.connect(on_points_search_text_changed)

            try:
                tbl.checkbox_state_changed.disconnect()
            except TypeError:
                pass

            connect_batch_toolbar_visibility(
                tbl,
                points_value_wrap,
                common_actions_wrap,
                show_value_wrap=lambda: tab_index == 0,
                reconnect=True,
            )

            initial_count = getattr(tbl, '_checked_count', 0)
            if hasattr(tbl, 'checkbox_states'):
                from_states = sum(1 for v in tbl.checkbox_states.values() if v)
                if from_states != initial_count:
                    initial_count = from_states
            initial_has_checked = initial_count > 0

            handle_save, handle_delete, handle_cancel = create_batch_handlers(
                tbl, value_edit_widget, points_search_input, points_content
            )
            for b in (save_btn, delete_btn, cancel_btn):
                try:
                    b.clicked.disconnect()
                except TypeError:
                    pass
            save_btn.clicked.connect(handle_save)
            delete_btn.clicked.connect(handle_delete)
            cancel_btn.clicked.connect(handle_cancel)

            def update_buttons_state(has_checked):
                save_btn.setEnabled(has_checked and tab_index == 0)
                delete_btn.setEnabled(has_checked)
                cancel_btn.setEnabled(has_checked)

            tbl.checkbox_state_changed.connect(update_buttons_state)
            update_buttons_state(initial_has_checked)

            if hasattr(tbl, 'checkbox_count_changed'):
                try:
                    tbl.checkbox_count_changed.disconnect(update_count_label)
                except TypeError:
                    pass
                tbl.checkbox_count_changed.connect(update_count_label)

            update_count_label(initial_count)

            header = tbl.horizontalHeader()
            if tab_index == 1:
                header.setSectionResizeMode(9, header.ResizeMode.Fixed)
                header.resizeSection(9, 170)
            else:
                header.setSectionResizeMode(7, header.ResizeMode.Fixed)
                header.resizeSection(7, 170)

        # 创建表格并添加到容器
        service_supplier = None
        if data_type == 'service' or initial_tab_index == 2:
            service_supplier = make_device_points_supplier()
        table = PointsTable(
            parent=page,
            file_name=file_name,
            points_data=current_data,
            tab_title=page.tab_title,
            initial_edit_row=initial_edit_row,
            tooltip=tooltip,
            data_type=data_type,
            loading_overlay=loading_overlay,
            device_points_supplier=service_supplier,
        )
        tab_table_cache[initial_tab_index] = table
        wire_points_table(
            table, loading_overlay, tab_index=initial_tab_index, cached_hit=False
        )
        content_layout.addWidget(table)

        # 添加内容容器到测点内容布局
        points_content_layout.addWidget(content_container)

        # 实现TAB页切换逻辑
        def switch_tab(index):
            nonlocal table, points_subtab_current_index
            if 0 <= index < len(_points_search_placeholders):
                points_search_input.setPlaceholderText(_points_search_placeholders[index])
            points_import_btn.setVisible(index == 0)
            service_import_btn.setVisible(index == 2)
            for btn in tab_buttons:
                btn.setChecked(False)
            tab_buttons[index].setChecked(True)

            old_idx = points_subtab_current_index
            while content_layout.count() > 0:
                item = content_layout.takeAt(0)
                widget = item.widget()
                if widget:
                    widget.setParent(None)
                    tab_table_cache[old_idx] = widget

            points_subtab_current_index = index

            tab_loading_overlay = TableLoadingOverlay(content_container)
            cached_tbl = tab_table_cache.get(index)
            if cached_tbl is not None:
                try:
                    table = cached_tbl
                    content_layout.addWidget(table)
                    wire_points_table(
                        table, tab_loading_overlay, tab_index=index, cached_hit=True
                    )
                    return
                except RuntimeError:
                    del tab_table_cache[index]

            messagebody_path = global_path_manager.get_messagebody_path()
            file_path = os.path.join(messagebody_path, page.tab_title, file_ctx["file_name"])
            ext = os.path.splitext(file_path)[1].lower()
            current_data = []

            if ext == '.db':
                if index == 0 and points_data is not None:
                    current_data = points_data
                else:
                    from utils.file_handler import global_file_handler

                    file_data = global_file_handler.read_file(file_path)
                    if file_data:
                        if index == 0:
                            current_data = file_data.get('points', [])
                        elif index == 1:
                            current_data = file_data.get('events', [])
                        elif index == 2:
                            current_data = file_data.get('services', [])

            data_type = 'event' if index == 1 else 'service' if index == 2 else None
            svc_supplier = make_device_points_supplier() if index == 2 else None
            table = PointsTable(
                parent=page,
                file_name=file_name,
                points_data=current_data,
                tab_title=page.tab_title,
                initial_edit_row=-1,
                tooltip=tooltip,
                data_type=data_type,
                loading_overlay=tab_loading_overlay,
                device_points_supplier=svc_supplier,
            )
            tab_table_cache[index] = table
            content_layout.addWidget(table)
            wire_points_table(
                table, tab_loading_overlay, tab_index=index, cached_hit=False
            )

        # 连接TAB页按钮的点击事件
        for i, btn in enumerate(tab_buttons):
            btn.clicked.connect(lambda _, idx=i: switch_tab(idx))

        page._points_list_ctx = {
            "points_content": points_content,
            "content_container": content_container,
            "content_layout": content_layout,
            "tab_table_cache": tab_table_cache,
            "file_ctx": file_ctx,
            "loading_overlay": loading_overlay,
            "switch_tab": switch_tab,
        }

        # 添加测点内容到主布局
        page.layout.addWidget(points_content)