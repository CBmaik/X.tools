from __future__ import annotations

from components.alm.app_page_constants import APP_PAGE_ALM


class AlmHttpPreviewUiMixin:
    """ALM host helpers; BI lives on MainWindow.content_stack and is notified from here."""

    def _build_lazy_workspace_placeholder(self, page_index: int):
        from PyQt6.QtWidgets import QWidget
        from utils.style_manager import global_style_manager

        placeholder = QWidget(self)
        placeholder.setStyleSheet(global_style_manager.get_style("window", "right_container"))
        return placeholder

    def _ensure_workspace_page_built(self, page_index: int) -> None:
        return

    def _apply_http_workspace_theme(self) -> None:
        self._apply_workspace_pages_theme()

    def _apply_workspace_pages_theme(self) -> None:
        from PyQt6.QtWidgets import QLabel

        from components.alm.http.alm_surface_styles import alm_work_item_count_label_style

        if getattr(self, "_alm_content_stack", None) is None:
            return
        for index in range(self._alm_content_stack.count()):
            page = self._alm_content_stack.widget(index)
            if page is None:
                continue
            for label in page.findChildren(QLabel, "AlmTabPlaceholderLabel"):
                label.setStyleSheet(alm_work_item_count_label_style())

    def _build_fs_workspace_page(self):
        return self._build_lazy_workspace_placeholder(1)

    def _build_bi_workspace_page(self):
        return self._build_lazy_workspace_placeholder(2)

    def _wire_bi_preview_navigation(self) -> None:
        return

    def _notify_bi_data_changed(self, reason: str = "", *, refresh_ui: bool = True) -> None:
        """Forward ALM sync/persist events to the BI content_stack workspace."""
        mw = getattr(self, "_main_window", None)
        bi = getattr(mw, "bi_workspace", None) if mw is not None else None
        if bi is None:
            bi = getattr(self, "bi_workspace", None)
        if bi is not None and hasattr(bi, "notify_data_changed"):
            bi.notify_data_changed(reason, refresh_ui=refresh_ui)

    def _refresh_bi_project_selector(self, *, force: bool = False) -> None:
        mw = getattr(self, "_main_window", None)
        bi = getattr(mw, "bi_workspace", None) if mw is not None else None
        if bi is None:
            bi = getattr(self, "bi_workspace", None)
        if bi is not None and hasattr(bi, "_refresh_bi_project_selector"):
            bi._refresh_bi_project_selector(force=force)

    def _shutdown_workspace_runtime_resources(self) -> None:
        return

    def _preview_table(self, table_key: str):
        from components.alm.ui.alm_task_table_view import AlmTaskTableView

        return AlmTaskTableView(table_key, self)
