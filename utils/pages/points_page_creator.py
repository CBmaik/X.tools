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
from components.common.inline_search_field import setup_inline_search_field
from components.common.edit_widget_styles import BATCH_TOOLBAR_ROW_HEIGHT_PX
from components.points_table import PointsTable
from components.table_loading_overlay import TableLoadingOverlay
from utils.file_handler import global_file_handler
from utils.path_manager import global_path_manager
from utils.pages.common import PageCreatorCommon
from utils.theme_styles import apply_themed_style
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
    def _find_display_row_by_point_key(table, point_key: str) -> int:
        """在测点表显示行中按 key 定位，找不到返回 -1。"""
        key = str(point_key or "").strip()
        if not key or table is None:
            return -1
        index = getattr(table, "publish_key_row_index", None)
        if index is not None:
            try:
                rows = index.lookup_rows([key])
            except Exception:
                rows = None
            if rows:
                return next(iter(rows.keys()))
        display_rows = int(getattr(table, "get_display_row_count", lambda: 0)() or 0)
        get_point = getattr(table, "get_point_for_display_row", None)
        if not callable(get_point):
            return -1
        for row in range(display_rows):
            point = get_point(row)
            if not isinstance(point, dict):
                continue
            pk = str(point.get("key", "") or point.get("identifier", "") or "").strip()
            if pk == key:
                return row
        return -1

    @staticmethod
    def _open_point_edit_on_table(table, point_key: str) -> bool:
        """滚动到测点行并进入编辑态；必要时先清除搜索过滤。"""
        row = PointsPageCreator._find_display_row_by_point_key(table, point_key)
        if row < 0:
            clear = getattr(table, "clear_search_filter", None)
            if callable(clear):
                try:
                    clear()
                except Exception:
                    pass
                index = getattr(table, "publish_key_row_index", None)
                if index is not None:
                    try:
                        index.rebuild(table)
                    except Exception:
                        pass
                row = PointsPageCreator._find_display_row_by_point_key(table, point_key)
        if row < 0:
            return False
        scroll = getattr(table, "scrollToRow", None)
        if callable(scroll):
            try:
                scroll(row, 0)
            except Exception:
                pass

        sync_vp = getattr(table, "sync_viewport_content", None)
        if callable(sync_vp):
            try:
                sync_vp(force_actions=True)
            except Exception:
                pass

        get_container = getattr(table, "get_action_column_container", None)
        if callable(get_container):
            try:
                container = get_container()
                sync_action = getattr(container, "sync_viewport", None)
                if callable(sync_action):
                    sync_action()
            except Exception:
                pass

        toggle = getattr(table, "toggle_edit_mode", None)
        if not callable(toggle):
            return False

        from PyQt6.QtCore import QTimer

        target_row = row

        def _enter_edit() -> None:
            try:
                toggle(target_row, True, force=True)
            except TypeError:
                toggle(target_row, True)
            except Exception:
                pass

        QTimer.singleShot(0, _enter_edit)
        return True

    @staticmethod
    def _notify_point_not_found(page, table, key: str) -> None:
        msg = f"未找到测点 {key}"
        tip = getattr(table, "tooltip", None) if table is not None else None
        if tip is None:
            tip = getattr(page, "tooltip", None)
        if tip is not None and hasattr(tip, "show_tooltip"):
            try:
                tip.show_tooltip(msg, status="error", duration=3000)
                return
            except Exception:
                pass
        from utils.logger import global_logger

        global_logger.warning(msg)

    @staticmethod
    def _consume_pending_point_edit(page, table) -> None:
        ctx = getattr(page, "_points_list_ctx", None)
        if not isinstance(ctx, dict) or table is None:
            return
        key = ctx.pop("pending_point_edit_key", None)
        if not key:
            return
        ok = PointsPageCreator._open_point_edit_on_table(table, key)
        if not ok:
            PointsPageCreator._notify_point_not_found(page, table, key)

    @staticmethod
    def navigate_to_point_edit(page, point_key: str) -> bool:
        """切换到测点 Tab，定位测点并进入行编辑态。"""
        key = str(point_key or "").strip()
        if not key or page is None:
            return False
        ctx = getattr(page, "_points_list_ctx", None)
        if not isinstance(ctx, dict):
            return False
        switch_tab = ctx.get("switch_tab")
        if callable(switch_tab):
            try:
                switch_tab(0)
            except Exception:
                pass
        cache = ctx.get("tab_table_cache")
        if not isinstance(cache, dict):
            return False
        table = cache.get(0)
        if table is None:
            ctx["pending_point_edit_key"] = key
            return True
        ok = PointsPageCreator._open_point_edit_on_table(table, key)
        if not ok:
            PointsPageCreator._notify_point_not_found(page, table, key)
        return ok

    @staticmethod
    def _current_file_name(file_ctx: dict | None) -> str:
        """从 file_ctx 读取当前设备文件名（设备切换后以 ctx 为准）。"""
        if not isinstance(file_ctx, dict):
            return ""
        return str(file_ctx.get("file_name") or "")

    @staticmethod
    def _current_file_path(tab_title: str, file_ctx: dict | None) -> str:
        """按当前 file_ctx 拼设备 DB 路径。"""
        file_name = PointsPageCreator._current_file_name(file_ctx)
        if not file_name or not tab_title:
            return ""
        return os.path.join(
            global_path_manager.get_messagebody_path(),
            tab_title,
            file_name,
        )

    @staticmethod
    def _clear_file_data_cache(ctx: dict) -> None:
        fdc = ctx.get("file_data_cache")
        if isinstance(fdc, dict):
            fdc["data"] = None

    @staticmethod
    def _drop_subtab_table_cache(ctx: dict, *indices: int) -> None:
        cache = ctx.get("tab_table_cache")
        if not isinstance(cache, dict):
            return
        for idx in indices:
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

    @staticmethod
    def on_device_file_data_changed(page, file_name: str) -> None:
        """设备 DB 内容更新后失效事件/服务子 Tab 缓存，必要时重载当前子 Tab。"""
        if not PointsPageCreator._shell_is_valid(page):
            return
        from utils.tab_device_paths import normalize_device_file_name

        ctx = page._points_list_ctx
        file_ctx = ctx.get("file_ctx") or {}
        current = normalize_device_file_name(str(file_ctx.get("file_name") or ""))
        target = normalize_device_file_name(str(file_name or ""))
        if not target or current != target:
            return

        PointsPageCreator._clear_file_data_cache(ctx)
        PointsPageCreator._drop_subtab_table_cache(ctx, 1, 2)

        sub_idx = int(ctx.get("points_subtab_current_index") or 0)
        switch_tab = ctx.get("switch_tab")
        if callable(switch_tab) and sub_idx in (1, 2):
            try:
                switch_tab(sub_idx)
            except Exception:
                pass

    @staticmethod
    def _dismiss_orphan_overlays(content_container, keep=None) -> None:
        """隐藏并销毁除 keep 以外的 TableLoadingOverlay，防止叠层遮罩残留。"""
        if content_container is None:
            return
        try:
            for child in list(content_container.findChildren(TableLoadingOverlay)):
                if keep is not None and child is keep:
                    continue
                try:
                    child.hide()
                    child.deleteLater()
                except RuntimeError:
                    pass
        except RuntimeError:
            pass

    @staticmethod
    def _ensure_loading_overlay(content_container, existing=None):
        """复用唯一加载遮罩；无效则新建并清理孤儿。"""
        overlay = existing
        if overlay is not None:
            try:
                _ = overlay.isVisible()
            except RuntimeError:
                overlay = None
        if overlay is None:
            PointsPageCreator._dismiss_orphan_overlays(content_container, keep=None)
            overlay = TableLoadingOverlay(content_container)
        else:
            PointsPageCreator._dismiss_orphan_overlays(content_container, keep=overlay)
        return overlay

    @staticmethod
    def _show_shell_loading_overlay(page, file_name) -> bool:
        """在已有测点页壳上显示加载遮罩（切换设备时不拆 UI）。"""
        if not PointsPageCreator._shell_is_valid(page):
            return False
        ctx = page._points_list_ctx
        cc = ctx["content_container"]
        overlay = PointsPageCreator._ensure_loading_overlay(cc, ctx.get("loading_overlay"))
        ctx["loading_overlay"] = overlay
        overlay.set_message(TableLoadingOverlay.message_for_tab_index(0))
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
        PointsPageCreator._clear_file_data_cache(ctx)
        PointsPageCreator._drop_subtab_table_cache(ctx, 1, 2)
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
        # 占位壳：后续同页切换可走 overlay，完整 shell 在 show_points_list 建表后写入
        page._points_list_ctx = {
            "points_content": points_content,
            "content_container": content_container,
            "loading_overlay": loading_overlay,
            "tab_table_cache": {},
            "file_data_cache": {"data": None},
            "points_subtab_current_index": 0,
            "file_ctx": {"file_name": file_name, "points_data": None},
        }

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
        
        # 确定初始选中的tab页
        initial_tab_index = 0
        if data_type == 'event':
            initial_tab_index = 1
        elif data_type == 'service':
            initial_tab_index = 2

        # 创建TAB页容器（胶囊分段）
        tab_container, tab_buttons = PageCreatorCommon.create_tab_container(
            points_content, ["测点", "事件", "服务"], initial_index=initial_tab_index
        )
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

        events_import_btn = QPushButton("事件导入")
        events_import_btn.setFixedHeight(30)
        events_import_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        apply_themed_style(events_import_btn, "import_chip")

        # 子 Tab 与搜索框提示语一一对应（测点 / 事件 / 服务）
        _points_search_placeholders = (
            "搜索测点名称或标识符",
            "搜索事件名称或标识符",
            "搜索服务名称或标识符",
        )

        # 创建测点搜索框
        points_search_input = QLineEdit()
        ph = (
            _points_search_placeholders[initial_tab_index]
            if 0 <= initial_tab_index < len(_points_search_placeholders)
            else _points_search_placeholders[0]
        )

        def handle_clear_search():
            table.clear_search_filter()

        setup_inline_search_field(
            points_search_input,
            placeholder=ph,
            height=30,
            min_width=150,
            on_clear=handle_clear_search,
            block_text_changed=True,
        )

        search_layout.addWidget(points_import_btn)
        search_layout.addWidget(service_import_btn)
        search_layout.addWidget(events_import_btn)
        search_layout.addWidget(points_search_input)

        # 内联清除：block textChanged，避免与防抖搜索双重 clear_search_filter

        points_import_btn.setVisible(initial_tab_index == 0)
        service_import_btn.setVisible(initial_tab_index == 2)
        events_import_btn.setVisible(initial_tab_index == 1)

        def _open_points_import_dialog():
            from components.confirm_dialog import ConfirmDialog
            from components.dialogs.model_import_dialog import ModelImportDialog

            fp = PointsPageCreator._current_file_path(page.tab_title, file_ctx)
            if not str(fp).lower().endswith(".db"):
                ConfirmDialog.show_warning(
                    points_content, "提示", "仅支持 DB 设备文件的测点导入。"
                )
                return
            pts_tbl = tab_table_cache.get(0)
            current_name = PointsPageCreator._current_file_name(file_ctx) or file_name
            ModelImportDialog(
                points_content,
                import_file_path=fp,
                tab_title=page.tab_title,
                file_name=current_name,
                points_table=pts_tbl,
            ).exec()

        points_import_btn.clicked.connect(_open_points_import_dialog)

        def _open_service_import_dialog():
            from components.confirm_dialog import ConfirmDialog
            from components.dialogs.model_import_dialog import ModelImportDialog

            fp = PointsPageCreator._current_file_path(page.tab_title, file_ctx)
            if not str(fp).lower().endswith(".db"):
                ConfirmDialog.show_warning(
                    points_content, "提示", "仅支持 DB 设备文件的服务导入。"
                )
                return
            svc_tbl = tab_table_cache.get(2)
            current_name = PointsPageCreator._current_file_name(file_ctx) or file_name
            ModelImportDialog(
                points_content,
                import_file_path=fp,
                tab_title=page.tab_title,
                file_name=current_name,
                target_table=svc_tbl,
                import_kind="services",
            ).exec()

        service_import_btn.clicked.connect(_open_service_import_dialog)

        def _open_events_import_dialog():
            from components.confirm_dialog import ConfirmDialog
            from components.dialogs.model_import_dialog import ModelImportDialog

            fp = PointsPageCreator._current_file_path(page.tab_title, file_ctx)
            if not str(fp).lower().endswith(".db"):
                ConfirmDialog.show_warning(
                    points_content, "提示", "仅支持 DB 设备文件的事件导入。"
                )
                return
            ev_tbl = tab_table_cache.get(1)
            current_name = PointsPageCreator._current_file_name(file_ctx) or file_name
            ModelImportDialog(
                points_content,
                import_file_path=fp,
                tab_title=page.tab_title,
                file_name=current_name,
                target_table=ev_tbl,
                import_kind="events",
            ).exec()

        events_import_btn.clicked.connect(_open_events_import_dialog)

        # 添加搜索容器到同一行布局
        top_row_layout.addWidget(search_container)
        
        # 添加同一行容器到布局
        points_content_layout.addWidget(top_row_container)
        
        # 创建内容容器
        content_container, content_layout = PageCreatorCommon.create_content_container(points_content)
        
        # 移除顶部间距，使列表往上移动40px
        from utils.left_container.layout_constants import PAGE_TABLE_PAD_H
        content_layout.setContentsMargins(PAGE_TABLE_PAD_H, 0, PAGE_TABLE_PAD_H, 0)
        
        # 初始化数据（路径一律跟 file_ctx，避免切换设备后闭包残留旧设备）
        file_data_cache: dict = {"data": None}

        def _slice_device_tab_data(file_data, tab_index: int) -> list:
            if not isinstance(file_data, dict):
                return []
            key = ("points", "events", "services")[tab_index]
            value = file_data.get(key, [])
            return value if isinstance(value, list) else []

        def make_device_points_supplier():
            """服务 Tab 入参下拉：优先缓存的测点 Tab 内存数据，否则读已加载的文件缓存。"""
            def _supplier():
                cached = tab_table_cache.get(0)
                if cached is not None:
                    pdata = getattr(cached, 'points_data', None)
                    if isinstance(pdata, list):
                        return pdata
                fd = file_data_cache.get("data")
                if isinstance(fd, dict) and isinstance(fd.get('points'), list):
                    return fd.get('points') or []
                return []

            return _supplier

        # 创建加载遮罩层（在表格渲染期间显示，绝对定位覆盖）
        loading_overlay = TableLoadingOverlay(content_container)

        # 子 Tab（测点/事件/服务）表格实例缓存，避免来回切换时重复构造
        tab_table_cache = {}
        points_subtab_current_index = initial_tab_index
        table = None

        def _resolve_tab_data_sync(tab_index: int) -> list | None:
            if tab_index == 0:
                pdata = file_ctx.get("points_data")
                if pdata is not None:
                    return pdata
            cached = file_data_cache.get("data")
            if cached is not None:
                return _slice_device_tab_data(cached, tab_index)
            current_path = PointsPageCreator._current_file_path(
                page.tab_title, file_ctx
            )
            ext = os.path.splitext(current_path)[1].lower()
            if ext != '.db':
                return []
            return None

        def _load_tab_data_async(tab_index: int, on_ready) -> None:
            sync_data = _resolve_tab_data_sync(tab_index)
            if sync_data is not None:
                on_ready(sync_data)
                return
            from utils.file_handler import global_file_handler

            current_path = PointsPageCreator._current_file_path(
                page.tab_title, file_ctx
            )
            if not current_path:
                on_ready([])
                return

            def _on_read(file_data) -> None:
                file_data_cache["data"] = file_data
                on_ready(_slice_device_tab_data(file_data, tab_index))

            global_file_handler.read_file_async(current_path, callback=_on_read)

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
                """处理测点搜索文本变化（清除显隐由 attach_inline_clear 管理）"""
                from PyQt6.QtCore import QTimer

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

            # 只断开上一张表的搜索回调，勿 disconnect() 全拆（会拆掉清除按钮显隐）
            prev = getattr(points_search_input, "_points_search_handler", None)
            if prev is not None:
                try:
                    points_search_input.textChanged.disconnect(prev)
                except (TypeError, RuntimeError):
                    pass
            points_search_input._points_search_handler = on_points_search_text_changed
            points_search_input.textChanged.connect(on_points_search_text_changed)
            try:
                from components.common.inline_search_field import refresh_inline_search_field

                refresh_inline_search_field(points_search_input)
            except Exception:
                pass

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

            # Action column width is managed by FixedActionColumnContainer in dual-table mode
            if tab_index == 0:
                PointsPageCreator._consume_pending_point_edit(page, tbl)

        def _mount_points_table(tab_index: int, tab_data: list, load_overlay, *, cached_hit: bool = False) -> None:
            nonlocal table
            data_type = 'event' if tab_index == 1 else 'service' if tab_index == 2 else None
            svc_supplier = make_device_points_supplier() if tab_index == 2 else None
            current_file_name = PointsPageCreator._current_file_name(file_ctx) or file_name
            table = PointsTable(
                parent=page,
                file_name=current_file_name,
                points_data=tab_data,
                tab_title=page.tab_title,
                initial_edit_row=initial_edit_row if tab_index == initial_tab_index else -1,
                tooltip=tooltip,
                data_type=data_type,
                loading_overlay=load_overlay,
                device_points_supplier=svc_supplier,
            )
            tab_table_cache[tab_index] = table
            wire_points_table(table, load_overlay, tab_index=tab_index, cached_hit=cached_hit)
            content_layout.addWidget(table.get_action_column_container())
            # fill_data 同步完成：展示就绪后立即关遮罩（render_completed 作二次保险）
            if load_overlay is not None:
                load_overlay.hide()

        def _finish_initial_table(tab_data: list) -> None:
            loading_overlay.set_message(
                TableLoadingOverlay.message_for_tab_index(initial_tab_index)
            )
            loading_overlay.show()
            loading_overlay.raise_()
            try:
                from PyQt6.QtCore import QEventLoop
                from PyQt6.QtWidgets import QApplication

                app = QApplication.instance()
                if app is not None:
                    app.processEvents(
                        QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents
                    )
            except Exception:
                pass
            from PyQt6.QtCore import QTimer

            QTimer.singleShot(
                0,
                lambda: _mount_points_table(
                    initial_tab_index, tab_data, loading_overlay, cached_hit=False
                ),
            )

        sync_initial = _resolve_tab_data_sync(initial_tab_index)
        if sync_initial is not None:
            _finish_initial_table(sync_initial)
        else:
            loading_overlay.set_message(
                TableLoadingOverlay.message_for_tab_index(initial_tab_index)
            )
            loading_overlay.show()
            _load_tab_data_async(initial_tab_index, _finish_initial_table)

        # 添加内容容器到测点内容布局（stretch=1：空容器也撑满，避免切换子 Tab 异步加载时标题/工具栏被垂直居中）
        points_content_layout.addWidget(content_container, 1)

        # 实现TAB页切换逻辑
        def switch_tab(index):
            nonlocal table, points_subtab_current_index, loading_overlay
            if 0 <= index < len(_points_search_placeholders):
                points_search_input.setPlaceholderText(_points_search_placeholders[index])
            points_import_btn.setVisible(index == 0)
            service_import_btn.setVisible(index == 2)
            events_import_btn.setVisible(index == 1)
            for btn in tab_buttons:
                btn.setChecked(False)
            tab_buttons[index].setChecked(True)
            capsule = getattr(tab_container, "_capsule_bar", None)
            if capsule is not None:
                capsule.set_active_index(index, animated=True)

            old_idx = points_subtab_current_index
            while content_layout.count() > 0:
                item = content_layout.takeAt(0)
                widget = item.widget()
                if widget:
                    # Cache the PointsTable (may be inside a container)
                    if hasattr(widget, '_main_table'):
                        tab_table_cache[old_idx] = widget._main_table
                    else:
                        tab_table_cache[old_idx] = widget
                    widget.setParent(None)

            points_subtab_current_index = index
            ctx_ref = getattr(page, "_points_list_ctx", None)
            if isinstance(ctx_ref, dict):
                ctx_ref["points_subtab_current_index"] = index

            # 复用壳层唯一 overlay，禁止每次 switch 新建叠层
            loading_overlay = PointsPageCreator._ensure_loading_overlay(
                content_container, loading_overlay
            )
            if isinstance(ctx_ref, dict):
                ctx_ref["loading_overlay"] = loading_overlay
            loading_overlay.set_message(
                TableLoadingOverlay.message_for_tab_index(index)
            )
            loading_overlay.hide()
            tab_loading_overlay = loading_overlay

            cached_tbl = tab_table_cache.get(index)
            if cached_tbl is not None:
                try:
                    table = cached_tbl
                    container = table.get_action_column_container()
                    content_layout.addWidget(container)
                    wire_points_table(
                        table, tab_loading_overlay, tab_index=index, cached_hit=True
                    )
                    tab_loading_overlay.hide()
                    return
                except RuntimeError:
                    del tab_table_cache[index]

            def _finish_switch(tab_data: list) -> None:
                nonlocal table
                try:
                    _ = content_container.objectName()
                except RuntimeError:
                    return
                _mount_points_table(index, tab_data, tab_loading_overlay, cached_hit=False)

            sync_data = _resolve_tab_data_sync(index)
            if sync_data is not None:
                _finish_switch(sync_data)
            else:
                tab_loading_overlay.show()
                tab_loading_overlay.raise_()
                _load_tab_data_async(index, _finish_switch)

        # 连接TAB页按钮的点击事件
        for i, btn in enumerate(tab_buttons):
            btn.clicked.connect(lambda _, idx=i: switch_tab(idx))

        page._points_list_ctx = {
            "points_content": points_content,
            "content_container": content_container,
            "content_layout": content_layout,
            "tab_table_cache": tab_table_cache,
            "file_data_cache": file_data_cache,
            "points_subtab_current_index": points_subtab_current_index,
            "file_ctx": file_ctx,
            "loading_overlay": loading_overlay,
            "switch_tab": switch_tab,
        }

        # 添加测点内容到主布局
        page.layout.addWidget(points_content)
