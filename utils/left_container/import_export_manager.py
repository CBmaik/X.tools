import os
from components.dialogs.file_picker_dialog import FilePickerDialog
from utils.async_utils import run_async
from utils.file_handler import global_file_handler
from utils.logger import global_logger
from utils.tab_helper import get_tab_title


class ImportExportManager:
    """导入导出管理器：Tab 级 devices.db + JSON 快照。"""

    def __init__(self, container_manager, main_window, tab_manager):
        self.container_manager = container_manager
        self.main_window = main_window
        self.tab_manager = tab_manager
        self._busy = False
        self._busy_overlay = None
        self._batch_update_req_id = 0

    def _set_busy(self, busy: bool) -> None:
        """软忙碌：禁用导入/导出入口 + 列表遮罩，绝不禁用整个主窗口。"""
        self._busy = busy
        global_logger.debug("import_busy_soft busy=%s", busy)
        try:
            flc = getattr(self.container_manager, "file_list_container", None)
            if flc is not None and hasattr(flc, "set_import_export_busy"):
                flc.set_import_export_busy(busy)
        except RuntimeError:
            pass
        try:
            self._set_list_overlay(busy)
        except Exception as e:
            global_logger.debug("import_busy_soft overlay: %s", e)

    def _set_list_overlay(self, busy: bool) -> None:
        host = getattr(self.container_manager, "file_card_list", None)
        if host is None:
            host = getattr(self.container_manager, "file_list_container", None)
        if host is None:
            return
        if busy:
            if self._busy_overlay is None:
                from components.table_loading_overlay import TableLoadingOverlay

                self._busy_overlay = TableLoadingOverlay(host)
            try:
                self._busy_overlay.setParent(host)
            except RuntimeError:
                from components.table_loading_overlay import TableLoadingOverlay

                self._busy_overlay = TableLoadingOverlay(host)
            self._busy_overlay.show()
            self._busy_overlay.raise_()
        elif self._busy_overlay is not None:
            try:
                self._busy_overlay.hide()
            except RuntimeError:
                pass

    def handle_export_file(self):
        if self._busy:
            return
        try:
            current_tab_index = self.tab_manager.active_tab_index
            current_tab_title = get_tab_title(self.tab_manager, current_tab_index)
            if not current_tab_title:
                return

            from utils.path_manager import global_path_manager

            messagebody_dir = global_path_manager.get_messagebody_path()
            tab_folder = os.path.join(messagebody_dir, current_tab_title)

            downloads_path = os.path.join(os.path.expanduser("~"), "Downloads")
            zip_output_path, _ = FilePickerDialog.get_save_file_name(
                self.main_window,
                "导出设备库",
                os.path.join(downloads_path, f"{current_tab_title}_devices.zip"),
                "ZIP Files (*.zip)",
            )
            if not zip_output_path:
                return

            self._set_busy(True)

            def _on_export_done(result) -> None:
                self._set_busy(False)
                if not result.get("success"):
                    global_logger.error("设备库导出失败: %s", result.get("error"))
                    print("设备库导出失败")
                    return
                if result.get("data"):
                    print(f"设备库导出成功: {zip_output_path}")
                else:
                    print("设备库导出失败")

            run_async(
                global_file_handler.export_files_to_zip,
                tab_folder,
                zip_output_path,
                tab_title=current_tab_title,
                callback=_on_export_done,
            )
        except Exception as e:
            self._set_busy(False)
            print(f"处理导出文件事件失败: {e}")

    def handle_import_file(self):
        if self._busy:
            return
        try:
            current_tab_index = self.tab_manager.active_tab_index
            current_tab_title = get_tab_title(self.tab_manager, current_tab_index)
            if not current_tab_title:
                return

            from utils.path_manager import global_path_manager

            messagebody_dir = global_path_manager.get_messagebody_path()
            tab_folder = os.path.join(messagebody_dir, current_tab_title)
            os.makedirs(tab_folder, exist_ok=True)

            downloads_path = os.path.join(os.path.expanduser("~"), "Downloads")
            file_paths, _ = FilePickerDialog.get_open_file_names(
                self.main_window,
                "导入设备",
                downloads_path,
                "设备文件 (*.db *.zip)",
            )
            if not file_paths:
                return

            self._set_busy(True)

            def _import_worker(paths: list[str], tab_title: str) -> bool:
                ok = True
                for file_path in paths:
                    ext = os.path.splitext(file_path)[1].lower()
                    try:
                        if ext == ".zip":
                            if not global_file_handler.import_tab_from_zip(tab_title, file_path):
                                ok = False
                        elif ext == ".db":
                            if not global_file_handler.import_device_db_file(tab_title, file_path):
                                ok = False
                    except Exception:
                        ok = False
                return ok

            def _on_import_done(result) -> None:
                self._set_busy(False)
                tab_title = current_tab_title
                if result.get("success") and result.get("data"):
                    try:
                        self.container_manager.file_list_manager.update_files(tab_title)
                        self.container_manager.update_file_count_indicator()
                        print("设备导入成功")
                    except Exception as exc:
                        global_logger.error("导入后刷新列表失败: %s", exc)
                else:
                    global_logger.error("设备导入失败: %s", result.get("error"))
                    print("设备导入失败")

            run_async(_import_worker, file_paths, current_tab_title, callback=_on_import_done)
        except Exception as e:
            self._set_busy(False)
            print(f"处理导入文件事件失败: {e}")

    def handle_batch_update_points(self):
        """按标识符批量修改当前页签全部设备的测点配置值（SQLite 走 run_async）。"""
        if self._busy:
            return
        try:
            from components.confirm_dialog import ConfirmDialog

            current_tab_index = self.tab_manager.active_tab_index
            current_tab_title = get_tab_title(self.tab_manager, current_tab_index)
            if not current_tab_title:
                ConfirmDialog.show_warning(self.main_window, "提示", "无法获取当前页签。")
                return

            self._batch_update_req_id += 1
            req_id = self._batch_update_req_id
            self._set_busy(True)

            def _load_keys():
                from utils.tab_device_store import TabDeviceStore

                return TabDeviceStore.for_tab(current_tab_title).list_distinct_point_keys()

            def _on_keys(result) -> None:
                self._release_busy_if_request(req_id)
                if not self._is_batch_update_current(req_id, current_tab_title):
                    return
                if not result.get("success"):
                    self._show_batch_update_error(result.get("error"))
                    return
                point_keys = result.get("data") or []
                if not point_keys:
                    ConfirmDialog.show_warning(
                        self.main_window,
                        "提示",
                        "当前页签暂无测点标识符可选择。",
                    )
                    return
                self._batch_update_after_keys(req_id, current_tab_title, point_keys)

            run_async(_load_keys, callback=_on_keys)
        except Exception as e:
            self._set_busy(False)
            self._show_batch_update_error(str(e))

    def _batch_update_after_keys(self, req_id: int, tab_title: str, point_keys) -> None:
        from components.confirm_dialog import ConfirmDialog
        from components.dialogs.batch_update_points_dialog import BatchUpdatePointsDialog

        if not self._is_batch_update_current(req_id, tab_title):
            return
        ok, point_key, new_val = BatchUpdatePointsDialog.run(
            self.main_window, point_keys=point_keys
        )
        if not ok:
            return
        if not self._is_batch_update_current(req_id, tab_title):
            return
        self._batch_update_count_and_confirm(req_id, tab_title, point_key, new_val)

    def _batch_update_count_and_confirm(
        self, req_id: int, tab_title: str, point_key: str, new_val: str
    ) -> None:
        from components.confirm_dialog import ConfirmDialog

        if self._busy or not self._is_batch_update_current(req_id, tab_title):
            return
        self._set_busy(True)

        def _count():
            from utils.tab_device_store import TabDeviceStore

            return TabDeviceStore.for_tab(tab_title).count_points_by_key(point_key)

        def _on_count(result) -> None:
            self._release_busy_if_request(req_id)
            if not self._is_batch_update_current(req_id, tab_title):
                return
            if not result.get("success"):
                self._show_batch_update_error(result.get("error"))
                return
            match_count = int(result.get("data") or 0)
            if match_count <= 0:
                ConfirmDialog.show_warning(
                    self.main_window,
                    "提示",
                    f"当前页签未找到标识符为「{point_key}」的测点。",
                )
                return
            if not ConfirmDialog.show_confirm(
                self.main_window,
                title="确认批量修改",
                message=(
                    f"将更新当前页签中 {match_count} 条标识符为「{point_key}」"
                    f"的测点配置值，是否继续？"
                ),
            ):
                return
            if not self._is_batch_update_current(req_id, tab_title):
                return
            self._batch_update_apply(req_id, tab_title, point_key, new_val)

        run_async(_count, callback=_on_count)

    def _batch_update_apply(
        self, req_id: int, tab_title: str, point_key: str, new_val: str
    ) -> None:
        if self._busy or not self._is_batch_update_current(req_id, tab_title):
            return
        self._set_busy(True)

        def _update():
            from utils.tab_device_store import TabDeviceStore

            return TabDeviceStore.for_tab(tab_title).update_points_val_by_key(
                point_key, new_val
            )

        def _on_update(result) -> None:
            self._release_busy_if_request(req_id)
            if not self._is_batch_update_current(req_id, tab_title):
                return
            if not result.get("success"):
                self._show_batch_update_error(result.get("error"))
                return
            updated = int(result.get("data") or 0)
            try:
                from PyQt6.QtCore import QTimer

                QTimer.singleShot(
                    0,
                    lambda: self._finish_batch_update_ui(
                        req_id, tab_title, point_key, new_val, updated
                    ),
                )
            except Exception:
                self._finish_batch_update_ui(
                    req_id, tab_title, point_key, new_val, updated
                )

        run_async(_update, callback=_on_update)

    def _finish_batch_update_ui(
        self,
        req_id: int,
        tab_title: str,
        point_key: str,
        new_val: str,
        updated: int,
    ) -> None:
        from components.confirm_dialog import ConfirmDialog

        if not self._is_batch_update_current(req_id, tab_title):
            return
        self._refresh_open_points_tables(tab_title, point_key, new_val)
        ConfirmDialog.show_info(
            self.main_window,
            "批量修改完成",
            f"已更新 {updated} 条测点配置值。",
        )

    def _is_batch_update_current(self, req_id: int, tab_title: str) -> bool:
        if self.main_window is None or self.tab_manager is None:
            return False
        if req_id != self._batch_update_req_id:
            return False
        try:
            active = get_tab_title(self.tab_manager, self.tab_manager.active_tab_index)
        except Exception:
            return False
        return str(active or "") == str(tab_title or "")

    def _release_busy_if_request(self, req_id: int) -> None:
        if self._busy and req_id == self._batch_update_req_id:
            self._set_busy(False)

    def _show_batch_update_error(self, error) -> None:
        msg = str(error or "未知错误")
        global_logger.error("批量修改测点失败: %s", msg)
        try:
            from components.confirm_dialog import ConfirmDialog

            if self.main_window is not None:
                ConfirmDialog.show_error(
                    self.main_window, "错误", f"批量修改测点失败：{msg}"
                )
        except Exception:
            pass

    def _refresh_open_points_tables(self, tab_title: str, point_key: str, new_val: str) -> None:
        """同步刷新当前页签已打开测点表中的匹配配置值。"""
        mw = self.main_window
        if mw is None:
            return
        try:
            from components.points_table import PointsTable
        except Exception:
            return

        key = str(point_key or "").strip()
        val = "" if new_val is None else str(new_val)
        try:
            tables = mw.findChildren(PointsTable)
        except Exception:
            return

        for tbl in tables:
            try:
                if str(getattr(tbl, "tab_title", "") or "") != tab_title:
                    continue
                data = getattr(tbl, "points_data", None)
                if not isinstance(data, list):
                    continue
                changed = False
                for point in data:
                    if not isinstance(point, dict):
                        continue
                    if str(point.get("key", "") or "").strip() != key:
                        continue
                    point["val"] = val
                    changed = True
                if not changed:
                    continue
                if hasattr(tbl, "original_data") and isinstance(tbl.original_data, list):
                    for point in tbl.original_data:
                        if isinstance(point, dict) and str(point.get("key", "") or "").strip() == key:
                            point["val"] = val
                if hasattr(tbl, "fill_data"):
                    tbl.fill_data(is_initial_load=False)
            except RuntimeError:
                continue
            except Exception as exc:
                global_logger.debug("刷新测点表失败: %s", exc)

    def cleanup(self):
        try:
            self._batch_update_req_id += 1
            self._set_busy(False)
            self._busy_overlay = None
            self.container_manager = None
            self.main_window = None
            self.tab_manager = None
            global_logger.debug("ImportExportManager 资源已清理")
        except Exception as e:
            global_logger.warning(f"ImportExportManager cleanup 失败: {e}")
