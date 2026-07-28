"""测点表生命周期：清理、实时更新启停、可见性事件。"""

from __future__ import annotations

from PyQt6.QtCore import QTimer


class PointsTableLifecycleMixin:
    """资源清理与页面可见性（由 PointsTableCore 混入）。"""

    def _sync_action_column_container(self):
        """Sync action column container after data changes."""
        container = getattr(self, '_action_column_container', None)
        if container is not None:
            try:
                container.resync_geometry()
            except RuntimeError:
                pass

    def _stop_rebuild_index_timer(self) -> None:
        if self._rebuild_index_timer is None:
            return
        try:
            self._rebuild_index_timer.stop()
            self._rebuild_index_timer.deleteLater()
        except Exception:
            pass
        self._rebuild_index_timer = None

    def _cleanup_submodule(self, attr: str) -> None:
        obj = getattr(self, attr, None)
        if not obj:
            return
        try:
            obj.cleanup()
        except Exception:
            pass
        setattr(self, attr, None)

    def cleanup(self):
        if self._cleaned:
            from utils.logger import global_logger

            global_logger.debug("🔄 [PointsTableCore] 已清理，跳过重复调用")
            return

        self._cleaned = True
        self._is_rendering = False

        try:
            from utils.logger import debug_log, global_logger

            file_name = getattr(self, "file_name", "未知")
            tab_title = getattr(self, "tab_title", "未知")

            debug_log(
                f"🧹 [PointsTableCore] 开始清理资源: "
                f"tab={tab_title}, file={file_name}"
            )

            if self._render_lock:
                self._render_lock["cancelled"] = True
                self._render_lock = None

            renderer = getattr(self, "renderer", None)
            if renderer is not None:
                renderer._deferred_gen = getattr(renderer, "_deferred_gen", 0) + 1

            self._stop_rebuild_index_timer()

            ui_mgr = getattr(self, "ui_manager", None)
            if ui_mgr is not None:
                try:
                    ui_mgr.cleanup_pool()
                except Exception:
                    pass

            self.cleanup_custom_scrollbars()
            self.cleanup_compat_caches()

            try:
                self.render_completed.disconnect(self._start_realtime_after_first_render)
            except TypeError:
                pass

            if self.realtime_updater:
                try:
                    self.realtime_updater.stop_real_time_update()
                    self.realtime_updater.cleanup()
                    global_logger.debug("[PointsTableCore] RealtimeUpdater 已停止并清理")
                except Exception as e:
                    global_logger.debug(f"[PointsTableCore] 停止 RealtimeUpdater 失败: {e}")
                finally:
                    self.realtime_updater = None

            for attr_name in (
                "edit_mode_manager",
                "event_handler",
                "data_manager",
                "data_fetcher",
                "ui_manager",
                "search",
                "search_state_manager",
                "index_mapper",
                "search_lifecycle_mgr",
            ):
                self._cleanup_submodule(attr_name)

            if self.points_data:
                self.points_data.clear()
                self.points_data = None
            if self.original_data:
                self.original_data.clear()
                self.original_data = None
            if self.editing_rows:
                self.editing_rows.clear()

            debug_log(
                f"✅ [PointsTableCore] 资源清理完成: "
                f"tab={tab_title}, file={file_name}"
            )

        except Exception as e:
            from utils.logger import global_logger

            global_logger.error(f"❌ [PointsTableCore] 清理资源时发生异常: {e}")

    def _start_realtime_after_first_render(self):
        if getattr(self, "_realtime_event_mode_started", False):
            return
        ru = getattr(self, "realtime_updater", None)
        if not ru:
            return
        try:
            utils = getattr(self, "utils", None)
            if utils and not utils._is_object_alive():
                return
        except Exception:
            return

        def _deferred_start() -> None:
            if getattr(self, "_realtime_event_mode_started", False):
                return
            if getattr(self, "_cleaned", False):
                return
            updater = getattr(self, "realtime_updater", None)
            if not updater:
                return
            try:
                utils = getattr(self, "utils", None)
                if utils and not utils._is_object_alive():
                    return
            except Exception:
                return
            try:
                updater.start_event_driven_update()
                self._realtime_event_mode_started = True
            except Exception as e:
                from utils.logger import global_logger

                global_logger.warning(f"启动事件驱动更新失败: {e}")

        # ✅ 优化：从0ms改为10ms，给UI一点渲染时间但比"等到下一个事件循环"更及时
        QTimer.singleShot(10, _deferred_start)

    def reload_with_points_data(self, file_name, points_data, *, loading_overlay=None):
        if getattr(self, "_cleaned", False):
            return False
        try:
            utils = getattr(self, "utils", None)
            if utils and not utils._is_object_alive():
                return False
        except Exception:
            return False

        ru = getattr(self, "realtime_updater", None)
        if ru:
            try:
                ru.stop_real_time_update()
            except Exception:
                pass
        self._realtime_event_mode_started = False
        from utils.tab_device_paths import normalize_device_file_name
        from components.table.publish_hydrator import global_publish_hydrator

        file_name = normalize_device_file_name(file_name)
        self.file_name = file_name
        global_publish_hydrator.invalidate_table(self)
        tab_title = getattr(self, "tab_title", None)
        if tab_title and file_name:
            if getattr(self, "is_event_data", False):
                data_type = "event"
            elif getattr(self, "is_service_data", False):
                data_type = "service"
            else:
                data_type = "point"
            global_publish_hydrator.invalidate(
                tab_title, file_name, data_type=data_type
            )
        self.points_data = list(points_data) if points_data else []
        self.original_data = self.points_data
        self.total_rows = len(self.points_data)
        if self.messagebody_dir and self.tab_title and self.file_name:
            self.file_path = __import__("os").path.join(
                self.messagebody_dir, self.tab_title, self.file_name
            )

        if self.search:
            try:
                self.search.clear_search()
            except Exception:
                pass

        store = getattr(self, "publish_snapshot_store", None)
        if store is not None:
            try:
                store.clear()
            except Exception:
                pass

        if loading_overlay is not None:
            try:
                self.render_completed.disconnect(loading_overlay.hide)
            except (TypeError, RuntimeError):
                pass
            self.render_completed.connect(loading_overlay.hide)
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

        # 让 overlay 先完成一帧绘制，再挂载/刷新大数据，避免 spinner 停转
        from PyQt6.QtCore import QTimer

        def _deferred_fill() -> None:
            if getattr(self, "_cleaned", False):
                return
            try:
                self.fill_data(is_initial_load=True)
                self._sync_action_column_container()
            except RuntimeError:
                return

        QTimer.singleShot(0, _deferred_fill)
        return True

    def _ensure_realtime_event_mode_started(self):
        if getattr(self, "_realtime_event_mode_started", False):
            return
        try:
            _ = self.objectName()
        except RuntimeError:
            return
        self._start_realtime_after_first_render()

    def _on_table_destroyed(self):
        try:
            from utils.logger import global_logger

            file_name = getattr(self, "file_name", "未知")
            tab_title = getattr(self, "tab_title", "未知")

            global_logger.warning(
                f"⚠️ [PointsTableCore] 表格已被销毁但 cleanup 未被调用！"
                f"tab={tab_title}, file={file_name} "
                f"(这是不正常的，应该先调用 cleanup)"
            )

            if self.realtime_updater:
                try:
                    self.realtime_updater.stop_real_time_update()
                    self.realtime_updater.cleanup()
                except Exception:
                    pass
                finally:
                    self.realtime_updater = None

            bridge = getattr(self, "publish_display_bridge", None)
            if bridge is not None:
                try:
                    bridge.cleanup()
                except Exception:
                    pass
                finally:
                    self.publish_display_bridge = None

            store = getattr(self, "publish_snapshot_store", None)
            if store is not None:
                store.clear()

            index = getattr(self, "publish_key_row_index", None)
            if index is not None:
                index.clear()
                self.publish_key_row_index = None

        except Exception:
            pass

    def showEvent(self, event):
        super().showEvent(event)

        try:
            if self.realtime_updater:
                self._pending_show_event = True

                def do_show_activation():
                    from utils.logger import debug_log

                    try:
                        from sip import isdeleted

                        if isdeleted(self):
                            return
                    except ImportError:
                        try:
                            from PyQt6.QtCore import Qt

                            self.testAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
                        except (RuntimeError, AttributeError):
                            return
                    except RuntimeError:
                        return

                    if not self.realtime_updater:
                        return

                    if not getattr(self.realtime_updater, "is_running", False):
                        debug_log(
                            f"[PointsTableCore] showEvent: 实时更新尚未启动，跳过激活/回填 - "
                            f"file={getattr(self, 'file_name', 'unknown')}"
                        )
                        return

                    if not getattr(self, "_pending_show_event", False):
                        debug_log(
                            f"[PointsTableCore] showEvent已取消 - "
                            f"file={getattr(self, 'file_name', 'unknown')}"
                        )
                        return

                    self.realtime_updater.set_active(True)
                    bridge = getattr(self, "publish_display_bridge", None)
                    if bridge is not None:
                        bridge.set_ui_active(True)
                    count = self.realtime_updater.force_backfill_now()
                    debug_log(
                        f"✅ [PointsTableCore] 页面已激活, 强制回填{count}个脏行 - "
                        f"file={getattr(self, 'file_name', 'unknown')}"
                    )

                    self._pending_show_event = False

                QTimer.singleShot(100, do_show_activation)

        except Exception as e:
            from utils.logger import global_logger

            global_logger.warning(f"[PointsTableCore] showEvent 处理失败: {e}")

    def hideEvent(self, event):
        super().hideEvent(event)

        try:
            self._pending_show_event = False

            if self.realtime_updater:
                self.realtime_updater.set_active(False)
                bridge = getattr(self, "publish_display_bridge", None)
                if bridge is not None:
                    bridge.set_ui_active(False)

                from utils.logger import debug_log

                debug_log(
                    f"⏸️ [PointsTableCore] 页面已隐藏，已停用UI更新并取消待执行的激活 - "
                    f"file={getattr(self, 'file_name', 'unknown')}"
                )
        except Exception as e:
            from utils.logger import global_logger

            global_logger.warning(f"[PointsTableCore] hideEvent 处理失败: {e}")

    def closeEvent(self, event):
        try:
            self.cleanup()
        except Exception as e:
            from utils.logger import global_logger

            global_logger.debug(f"[PointsTableCore] closeEvent cleanup 异常: {e}")

        super().closeEvent(event)
