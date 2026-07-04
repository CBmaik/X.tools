from __future__ import annotations



from main_window_alm.mixin_imports import *  # noqa: F403





class AlmHttpPreviewUiMixin:

    """ALM mixin: FS / BI 等工作区预览 UI"""

    def _build_lazy_workspace_placeholder(self, page_index: int) -> QWidget:
        placeholder = QWidget(self)
        placeholder.setObjectName(
            "FsWorkspacePlaceholder" if page_index == APP_PAGE_FS else "BiWorkspacePlaceholder"
        )
        placeholder.setStyleSheet(global_style_manager.get_style("window", "right_container"))
        return placeholder

    def _ensure_workspace_page_built(self, page_index: int) -> None:
        """FS/BI 右侧页首访时再构建，避免阻塞启动（幂等）。"""
        if page_index == APP_PAGE_ALM:
            return
        ready = getattr(self, "_workspace_pages_ready", None)
        if ready is None:
            self._workspace_pages_ready = {APP_PAGE_ALM}
            ready = self._workspace_pages_ready
        if page_index in ready:
            return

        stack = getattr(self, "right_stack", None)
        if stack is None or page_index < 0 or page_index >= stack.count():
            return

        if page_index == APP_PAGE_FS:
            widget = self._build_fs_workspace_page()
        elif page_index == APP_PAGE_BI:
            widget = self._build_bi_workspace_page()
            self._wire_bi_preview_navigation()
        else:
            return

        old = stack.widget(page_index)
        stack.removeWidget(old)
        old.deleteLater()
        stack.insertWidget(page_index, widget)
        ready.add(page_index)
        if hasattr(self, "_apply_workspace_pages_theme"):
            self._apply_workspace_pages_theme()

    def _apply_http_workspace_theme(self) -> None:

        self._apply_workspace_pages_theme()



    def _apply_workspace_pages_theme(self) -> None:

        from components.app_workspace_left_panel import apply_workspace_left_panel_theme



        for panel in (

            getattr(self, "_fs_left_panel", None),

            getattr(self, "_bi_left_panel", None),

        ):

            apply_workspace_left_panel_theme(panel)



        for page in (

            getattr(self, "_fs_workspace_page", None),

            getattr(self, "_bi_workspace_shell", None),

            getattr(self, "_bi_workspace_page", None),

        ):

            if page is not None:

                page.apply_theme()



        if self._alm_content_stack is not None:

            for index in range(self._alm_content_stack.count()):

                page = self._alm_content_stack.widget(index)

                if page is None:

                    continue

                for label in page.findChildren(QLabel, "AlmTabPlaceholderLabel"):

                    label.setStyleSheet(alm_work_item_count_label_style())



    def _build_fs_workspace_page(self) -> AppWorkspacePage:

        page = AppWorkspacePage(

            self,

            workspace_id="fs",

            header_title="FS workspace",

            main_window=self,

        )

        self._fs_workspace_page = page

        self._bind_fs_workspace_aliases(page)

        return page



    def _build_bi_workspace_page(self):
        from components.bi.bi_workspace_shell import BiWorkspaceShell

        shell = BiWorkspaceShell(self, main_window=self)
        self._bi_workspace_shell = shell
        self._bi_workspace_page = shell.email_page
        return shell

    def _wire_bi_preview_navigation(self) -> None:
        panel = getattr(self, "_bi_left_panel", None)
        shell = getattr(self, "_bi_workspace_shell", None)
        if panel is None or shell is None:
            return
        signal = getattr(panel, "preview_item_selected", None)
        if signal is None:
            return
        signal.connect(self._on_bi_preview_item_selected)
        if hasattr(shell, "wire_left_panel"):
            shell.wire_left_panel(panel)
        elif hasattr(shell, "wire_left_panel_metric_visibility"):
            shell.wire_left_panel_metric_visibility(panel)

    def _on_bi_preview_item_selected(self, index: int, _title: str = "") -> None:
        from PyQt6.QtCore import QTimer

        shell = getattr(self, "_bi_workspace_shell", None)
        if shell is None:
            return
        shell.show_preview_index(index)
        if index == 0:
            QTimer.singleShot(0, self._apply_bi_page_on_switch)

    def _refresh_bi_project_selector(self, *, force: bool = False) -> None:
        page = getattr(self, "_bi_workspace_page", None)
        if page is None:
            return
        if hasattr(page, "refresh_scope_options"):
            page.refresh_scope_options(force=force)
        elif hasattr(page, "refresh_project_options"):
            page.refresh_project_options()
        elif hasattr(page, "refresh_defect_count"):
            page.refresh_defect_count()

    def _apply_bi_page_on_switch(self) -> None:
        stack = getattr(self, "right_stack", None)
        if stack is None or stack.currentIndex() != APP_PAGE_BI:
            return
        page = getattr(self, "_bi_workspace_page", None)
        if page is not None and hasattr(page, "refresh_scope_options_on_page_switch"):
            page.refresh_scope_options_on_page_switch()
            return
        self._refresh_bi_project_selector(force=False)

    def bi_selected_project(self) -> dict[str, str]:
        page = getattr(self, "_bi_workspace_page", None)
        if page is None or not hasattr(page, "selected_project"):
            return {"project_uuid": "", "project_name": ""}
        return page.selected_project()

    def bi_selected_scope(self) -> dict[str, str]:
        page = getattr(self, "_bi_workspace_page", None)
        if page is None or not hasattr(page, "selected_scope"):
            return {
                "project_uuid": "",
                "project_name": "",
                "sprint_uuid": "",
                "sprint_name": "",
                "created_start": "",
                "created_end": "",
            }
        return page.selected_scope()



    def _bind_fs_workspace_aliases(self, page: AppWorkspacePage) -> None:

        """保留 MainWindow 上对 FS 控件的既有属性名。"""

        self.http_method_combo = page.method_combo

        self.http_url_input = page.url_input

        self.http_send_button = page.send_button

        self.http_request_body_editor = page.request_body_editor

        self.http_response_preview_editor = page.response_preview_editor

    def _shutdown_workspace_runtime_resources(self) -> None:
        shell = getattr(self, "_bi_workspace_shell", None)
        if shell is not None and hasattr(shell, "shutdown"):
            shell.shutdown()

    def _preview_table(self, table_key: str) -> AlmTaskTableView:

        return AlmTaskTableView(table_key, self)


