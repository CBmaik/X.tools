from __future__ import annotations

from main_window_alm.mixin_imports import *  # noqa: F403


class AlmPanelUiMixin:
    """ALM mixin: alm panel ui"""
    def _build_alm_left_panel(self) -> QWidget:
        panel = QWidget(self)
        panel.setObjectName("AlmLeftPanel")
        panel.setStyleSheet(global_style_manager.get_style("window", "left_container"))
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        title_bar = QHBoxLayout()
        title_bar.setContentsMargins(0, 0, 0, 0)
        title_bar.setSpacing(8)

        heading = QLabel("ALM")
        heading.setObjectName("AlmPanelHeading")
        heading.setStyleSheet(alm_heading_style())
        title_bar.addWidget(heading)

        self.alm_status_label = QLabel()
        self.alm_status_label.setFixedHeight(20)
        self.alm_status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.alm_status_label.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips, True)
        self.alm_status_label.installEventFilter(self)
        apply_pointer_cursor(self.alm_status_label)

        self.alm_status_activity_dot = self._create_alm_status_activity_dot()
        self._init_alm_http_inflight_listener()

        status_wrap = QWidget(panel)
        status_wrap.setObjectName("AlmStatusWrap")
        status_row = QHBoxLayout(status_wrap)
        status_row.setContentsMargins(0, 0, 0, 0)
        status_row.setSpacing(3)
        status_row.addWidget(self.alm_status_label)
        status_row.addWidget(
            self.alm_status_activity_dot,
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        title_bar.addWidget(status_wrap)
        title_bar.addStretch(1)

        login_btn = AlmLoginButton("登录", panel)
        login_btn.setObjectName("AlmLoginButton")
        login_btn.clicked.connect(self._show_login_dialog)
        self._alm_login_btn = login_btn
        title_bar.addWidget(login_btn)
        layout.addLayout(title_bar)

        members_header = QHBoxLayout()
        members_label = QLabel("列表成员")
        members_label.setObjectName("AlmMembersLabel")
        members_label.setStyleSheet(alm_members_label_style())
        members_header.addWidget(members_label)

        self._alm_members_count_label = QLabel("0")
        self._alm_members_count_label.setObjectName("AlmMembersCountLabel")
        self._alm_members_count_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self._alm_members_count_label.setStyleSheet(alm_members_count_style())
        members_header.addWidget(self._alm_members_count_label)
        members_header.addStretch(1)

        self._alm_show_all_members_btn = QPushButton("全部成员")
        self._alm_show_all_members_btn.setObjectName("AlmShowAllMembersButton")
        self._alm_show_all_members_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._alm_show_all_members_btn.setStyleSheet(alm_show_all_members_btn_style())
        self._alm_show_all_members_btn.clicked.connect(self._clear_alm_member_focus)
        self._alm_show_all_members_btn.setEnabled(False)
        members_header.addWidget(self._alm_show_all_members_btn)
        layout.addLayout(members_header)

        cards_scroll = CustomScrollArea(panel)
        cards_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._alm_left_cards_host = QWidget(cards_scroll)
        self._alm_left_cards_layout = QVBoxLayout(self._alm_left_cards_host)
        self._alm_left_cards_layout.setContentsMargins(0, 0, 0, 0)
        self._alm_left_cards_layout.setSpacing(ALM_MEMBER_CARD_SPACING)
        cards_scroll.setWidget(self._alm_left_cards_host)
        layout.addWidget(cards_scroll, 1)

        return panel
    def _alm_tab_badge_count(self, index: int) -> int | None:
        if index == ALM_TAB_WORK_ITEMS:
            return self._alm_work_item_total_count
        if index == ALM_TAB_DEFECTS:
            return self._alm_defect_total_count
        if index == ALM_TAB_TEST_PLAN:
            return self._alm_test_plan_total_count
        if index == ALM_TAB_TEST_CASE:
            return self._alm_test_case_total_count
        return None

    def _update_alm_tab_badge(self, index: int) -> None:
        if len(self._alm_tab_buttons) > index:
            self._alm_tab_buttons[index].set_badge_count(self._alm_tab_badge_count(index))

    def _update_alm_work_items_tab_count(self, total_count: int | None) -> None:
        self._alm_work_item_total_count = total_count
        self._update_alm_tab_badge(ALM_TAB_WORK_ITEMS)

    def _update_alm_defects_tab_count(self, total_count: int | None) -> None:
        self._alm_defect_total_count = total_count
        self._update_alm_tab_badge(ALM_TAB_DEFECTS)

    def _update_alm_test_plans_tab_count(self, total_count: int | None) -> None:
        self._alm_test_plan_total_count = total_count
        self._update_alm_tab_badge(ALM_TAB_TEST_PLAN)

    def _sync_alm_test_plans_tab_badge(self, rows: list[AlmTaskRow] | None = None) -> None:
        """角标展示筛选后测试计划的用例总数之和（已测用例分母）。"""
        from components.common.alm_test_plan_case_progress import sum_test_plan_case_totals

        if rows is None:
            rows = self._alm_rows_after_panel_filters(tab_index=ALM_TAB_TEST_PLAN)
            if self._alm_focused_member_record:
                rows = [
                    row
                    for row in rows
                    if self._row_matches_focused_member(row, tab_index=ALM_TAB_TEST_PLAN)
                ]
        self._update_alm_test_plans_tab_count(sum_test_plan_case_totals(rows))

    def _update_alm_test_cases_tab_count(self, total_count: int | None) -> None:
        self._alm_test_case_total_count = total_count
        self._update_alm_tab_badge(ALM_TAB_TEST_CASE)
    def _build_alm_defects_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("AlmDefectsPage")
        page.setStyleSheet(workspace_page_style())
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.alm_defect_table = self._preview_table(TABLE_KEY_DEFECTS)
        self._alm_all_defect_rows = []
        self.alm_defect_table.set_rows([])
        self._install_alm_table_column_width_persistence(self.alm_defect_table)
        self._install_alm_table_pagination_trigger(self.alm_defect_table, ALM_TAB_DEFECTS)
        layout.addWidget(self.alm_defect_table, 1)
        return page
    def _build_alm_test_case_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("AlmTestCasePage")
        page.setStyleSheet(workspace_page_style())
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.alm_test_case_table = self._preview_table(TABLE_KEY_TEST_CASES)
        self._alm_all_test_case_rows = []
        self.alm_test_case_table.set_rows([])
        self._install_alm_table_column_width_persistence(self.alm_test_case_table)
        self._install_alm_table_pagination_trigger(self.alm_test_case_table, ALM_TAB_TEST_CASE)
        layout.addWidget(self.alm_test_case_table, 1)
        return page
    def _apply_alm_page_theme(self) -> None:
        """主题切换后刷新 ALM 工作区已创建控件的样式。"""
        from components.http import alm_list_styles

        left_panel = self.left_stack.widget(0) if hasattr(self, "left_stack") else None
        if left_panel is not None:
            left_panel.setStyleSheet(global_style_manager.get_style("window", "left_container"))
            for name, style_fn in (
                ("AlmPanelHeading", alm_heading_style),
                ("AlmMembersLabel", alm_members_label_style),
                ("AlmMembersCountLabel", alm_members_count_style),
                ("AlmShowAllMembersButton", alm_show_all_members_btn_style),
            ):
                widget = left_panel.findChild(QWidget, name)
                if widget is not None:
                    widget.setStyleSheet(style_fn())
            login_btn = left_panel.findChild(AlmLoginButton, "AlmLoginButton")
            if login_btn is not None:
                login_btn.apply_theme()

        mqtt_page = self.right_stack.widget(0) if hasattr(self, "right_stack") else None
        if mqtt_page is not None:
            mqtt_page.setStyleSheet(global_style_manager.get_style("window", "right_container"))
            header = mqtt_page.findChild(QWidget, "AppPageHeader")
            if header is not None:
                header.setStyleSheet(alm_page_header_style())
                header_label = header.findChild(QLabel, "AppPageHeaderLabel")
                if header_label is not None:
                    header_label.setStyleSheet(alm_page_header_label_style())
                header_icon = header.findChild(
                    LineIconButton,
                    "AppPageHeaderTimelineIcon",
                )
                if header_icon is not None:
                    header_icon.refresh_theme()
                self._refresh_alm_timeline_header_status(header)
                self._refresh_app_page_header_window_controls(header)
            body = mqtt_page.findChild(QWidget, "AlmWorkspaceBody")
            if body is not None:
                body.setStyleSheet(workspace_body_style())
            if self._alm_content_stack is not None:
                self._alm_content_stack.setStyleSheet(workspace_stack_style())
            for page_name in (
                "AlmWorkItemsPage",
                "AlmDefectsPage",
                "AlmTestPlanPage",
                "AlmTestCasePage",
            ):
                tab_page = mqtt_page.findChild(QWidget, page_name)
                if tab_page is not None:
                    tab_page.setStyleSheet(workspace_page_style())

        for btn in getattr(self, "_alm_tab_buttons", []):
            btn.setStyleSheet(alm_list_styles.ALM_TAB_BUTTON_STYLE)
            btn.refresh_badge_theme()
        if self._alm_sync_btn is not None:
            self._alm_sync_btn.setStyleSheet(alm_sync_btn_style())
            self._alm_sync_btn.refresh_theme()
        if getattr(self, "_alm_sync_progress", None) is not None:
            self._alm_sync_progress.apply_theme()
        if self._alm_filter_btn is not None:
            self._alm_filter_btn.setStyleSheet(alm_filter_btn_style())
            self._alm_filter_btn.refresh_theme()
        if getattr(self, "_alm_toolbar_search", None) is not None:
            self._alm_toolbar_search.apply_theme()
        if self._alm_filter_panel is not None:
            self._alm_filter_panel.apply_theme()
        for table in (
            self.alm_result_table,
            self.alm_defect_table,
            self.alm_test_plan_table,
            getattr(self, "alm_test_case_table", None),
            getattr(self, "alm_test_plan_detail_table", None),
        ):
            if table is not None:
                table.apply_theme()
        if hasattr(self, "_apply_alm_test_plan_detail_theme"):
            self._apply_alm_test_plan_detail_theme()
        if hasattr(self, "_apply_alm_work_item_assignee_theme"):
            self._apply_alm_work_item_assignee_theme()
        self._sync_alm_auth_status_label()
        self._refresh_alm_member_cards_theme()
        self._apply_http_workspace_theme()
        if hasattr(self, "_alm_quadrant_view") and self._alm_quadrant_view is not None:
            self._alm_quadrant_view.apply_theme()
    def _refresh_alm_member_cards_theme(self) -> None:
        if self._alm_left_cards_layout is None:
            return
        from components.http import alm_list_styles

        for index in range(self._alm_left_cards_layout.count()):
            item = self._alm_left_cards_layout.itemAt(index)
            widget = item.widget() if item is not None else None
            if widget is None:
                continue
            if widget.objectName() == "AlmMemberCardEmpty":
                widget.setStyleSheet(alm_list_styles.ALM_MEMBER_CARD_EMPTY_STYLE)
            elif widget.objectName() == "AlmMemberCard":
                focused = getattr(widget, "_alm_focused", False)
                widget.setStyleSheet(alm_list_styles.member_card_stylesheet(focused=focused))
                for label in widget.findChildren(QLabel):
                    if label.objectName() == "AlmMemberName":
                        label.setStyleSheet(
                            alm_list_styles.member_name_stylesheet(focused=focused)
                        )
                metrics_widget = getattr(widget, "_alm_metrics_widget", None)
                if metrics_widget is not None and hasattr(metrics_widget, "apply_theme"):
                    metrics_widget.apply_theme(focused=focused)
    def _build_mqtt_page(self) -> QWidget:
        page = QWidget(self)
        page.setStyleSheet(global_style_manager.get_style("window", "right_container"))
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        header = self._build_header(icon_type=LineIconButton.ICON_TIME_NODE)
        self._install_alm_sync_progress_in_header(header)
        layout.addWidget(header)

        body = QWidget(page)
        body.setObjectName("AlmWorkspaceBody")
        body.setStyleSheet(workspace_body_style())
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(18, 18, 18, 18)
        body_layout.setSpacing(14)

        toolbar_layout_inner = QHBoxLayout()
        toolbar_layout_inner.setSpacing(8)
        toolbar_layout_inner.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom,
        )
        toolbar_row_align = Qt.AlignmentFlag.AlignBottom

        # 工具栏包装器（用于整体显隐）
        self._alm_toolbar_wrapper = QWidget(body)
        self._alm_toolbar_wrapper.setObjectName("AlmToolbarWrapper")
        self._alm_toolbar_wrapper.setStyleSheet("background: transparent;")
        toolbar_host = QVBoxLayout(self._alm_toolbar_wrapper)
        toolbar_host.setContentsMargins(0, 0, 0, 0)
        toolbar_host.setSpacing(0)
        self._alm_tab_buttons = []
        for index, label in enumerate(ALM_TAB_LABELS):
            btn = AlmTabButton(label)
            btn.setStyleSheet(ALM_TAB_BUTTON_STYLE)
            btn.set_badge_count(self._alm_tab_badge_count(index))
            btn.setChecked(index == ALM_TAB_WORK_ITEMS)
            btn.clicked.connect(lambda _checked=False, tab_index=index: self._switch_alm_tab(tab_index))
            self._alm_tab_buttons.append(btn)
            toolbar_layout_inner.addWidget(btn, 0, toolbar_row_align)
        toolbar_layout_inner.addStretch(1)
        from components.common.alm_toolbar_search import AlmToolbarSearchWidget

        self._alm_toolbar_search = AlmToolbarSearchWidget(body)
        self._alm_toolbar_search.search_committed.connect(self._on_alm_toolbar_search_committed)
        toolbar_layout_inner.addWidget(self._alm_toolbar_search, 0, toolbar_row_align)
        toolbar_layout_inner.addSpacing(6)
        self._alm_sync_btn = LineIconButton(LineIconButton.ICON_SYNC, self)
        self._alm_sync_btn.setFixedSize(32, 28)
        self._alm_sync_btn.set_icon_size(15)
        self._alm_sync_btn.set_line_width(1.45)
        self._alm_sync_btn.setToolTip("同步")
        self._alm_sync_btn.setStyleSheet(alm_sync_btn_style())
        self._alm_sync_btn.clicked.connect(self._on_alm_sync_clicked)
        toolbar_layout_inner.addWidget(self._alm_sync_btn, 0, toolbar_row_align)
        toolbar_layout_inner.addSpacing(6)
        self._alm_filter_btn = LineIconButton(LineIconButton.ICON_FILTER, self)
        self._alm_filter_btn.setFixedSize(32, 28)
        self._alm_filter_btn.set_icon_size(15)
        self._alm_filter_btn.set_line_width(1.45)
        self._alm_filter_btn.setToolTip("筛选")
        self._alm_filter_btn.setCheckable(True)
        self._alm_filter_btn.setStyleSheet(alm_filter_btn_style())
        self._alm_filter_btn.clicked.connect(self._toggle_alm_filter_panel)
        toolbar_layout_inner.addWidget(self._alm_filter_btn, 0, toolbar_row_align)
        toolbar_host.addLayout(toolbar_layout_inner)
        body_layout.addWidget(self._alm_toolbar_wrapper)

        self._alm_filter_panel = AlmMemberFilterPanel(
            body,
            search_callback=self._start_alm_member_search,
        )
        self._alm_filter_panel.filters_changed.connect(self._on_alm_filters_changed)
        self._alm_filter_panel.skip_request_without_members_changed.connect(
            self._on_alm_skip_request_without_members_changed,
        )
        self._alm_filter_panel.hide()
        body_layout.addWidget(self._alm_filter_panel)
        self._alm_toolbar_search.raise_()

        self._alm_content_stack = QStackedWidget(body)
        self._alm_content_stack.setObjectName("AlmContentStack")
        self._alm_content_stack.setStyleSheet(workspace_stack_style())
        work_items_page = QWidget(body)
        work_items_page.setObjectName("AlmWorkItemsPage")
        work_items_page.setStyleSheet(workspace_page_style())
        work_items_layout = QVBoxLayout(work_items_page)
        work_items_layout.setContentsMargins(0, 0, 0, 0)
        work_items_layout.setSpacing(0)

        self.alm_result_table = self._preview_table(TABLE_KEY_WORK_ITEMS)
        self._alm_all_task_rows = []
        self.alm_result_table.set_rows([])
        self._init_alm_work_item_assignee_state()
        self.alm_result_table.primary_link_clicked.connect(self._on_work_item_primary_clicked)
        self.alm_result_table.assignee_clicked.connect(self._on_work_item_assignee_cell_clicked)
        self._install_alm_table_column_width_persistence(self.alm_result_table)
        self._install_alm_table_pagination_trigger(self.alm_result_table, ALM_TAB_WORK_ITEMS)
        work_items_layout.addWidget(self.alm_result_table, 1)
        self._alm_content_stack.addWidget(work_items_page)

        self._alm_content_stack.addWidget(self._build_alm_defects_page())
        self._alm_content_stack.addWidget(self._build_alm_test_plan_page())
        self._alm_content_stack.addWidget(self._build_alm_test_case_page())

        self._alm_content_stack.setCurrentIndex(ALM_TAB_WORK_ITEMS)
        body_layout.addWidget(self._alm_content_stack, 1)

        # 四象限视图（点击单个成员卡片时显示）
        from components.alm_quadrant_view import AlmQuadrantView
        self._alm_quadrant_view = AlmQuadrantView(body)
        self._alm_quadrant_view.hide()
        self._alm_quadrant_view.cell_clicked.connect(self._on_quadrant_cell_clicked)
        self._alm_quadrant_view.item_clicked.connect(self._on_quadrant_item_clicked)
        self._alm_quadrant_view.back_clicked.connect(self._on_quadrant_back_clicked)
        body_layout.addWidget(self._alm_quadrant_view, 1)

        self._restore_alm_filter_state(load_data=False)

        layout.addWidget(body, 1)
        return page

    # ── 四象限视图显隐 ──

    def _show_alm_quadrant_view(self, member_name: str, rows_by_tab: dict[int, list]):
        """显示四象限视图，隐藏列表工具栏和内容区。"""
        self._alm_toolbar_wrapper.hide()
        self._alm_filter_panel.hide()
        self._alm_content_stack.hide()
        self._alm_quadrant_view.refresh_data(member_name, rows_by_tab)
        self._alm_quadrant_view.show()
        self._alm_quadrant_view.apply_theme()

    def _hide_alm_quadrant_view(self):
        """隐藏四象限视图，恢复列表工具栏和内容区。"""
        self._alm_quadrant_view.hide()
        self._alm_toolbar_wrapper.show()
        self._alm_content_stack.show()

    def _on_quadrant_cell_clicked(self, tab_index: int):
        """点击四象限卡片 → 清除成员聚焦，恢复列表视图并切换到对应 Tab。"""
        if self._alm_focused_member_identity:
            self._alm_focused_member_identity = None
            self._alm_focused_member_record = None
            self._update_alm_member_focus_controls()
            self._invalidate_alm_db_load_cache()
            self._sync_alm_left_member_cards()

        self._hide_alm_quadrant_view()
        self._switch_alm_tab(tab_index)
        self._apply_alm_active_tab_list_display(apply_table=True)

    def _on_quadrant_back_clicked(self):
        """点击返回按钮 → 清除成员聚焦，恢复列表视图。"""
        self._hide_alm_quadrant_view()

        if self._alm_focused_member_identity:
            self._alm_focused_member_identity = None
            self._alm_focused_member_record = None
            self._update_alm_member_focus_controls()
            self._invalidate_alm_db_load_cache()
            self._sync_alm_left_member_cards()

        self._apply_alm_active_tab_list_display(apply_table=True)

    def _on_quadrant_item_clicked(self, tab_index: int, item_uuid: str, item_number: str, item_name: str):
        """点击四象限中的任意项标题 → 根据类型显示对应详情弹窗。"""
        if not item_uuid:
            return

        if tab_index == 0:
            self._on_quadrant_work_item_clicked(item_uuid, item_number, item_name)
        elif tab_index == 1:
            self._on_quadrant_defect_clicked(item_uuid, item_number, item_name)
        elif tab_index == 2:
            self._on_quadrant_test_plan_clicked(item_uuid, item_number, item_name)
        elif tab_index == 3:
            self._on_quadrant_test_case_clicked(item_uuid, item_number, item_name)

    def _on_quadrant_work_item_clicked(self, task_uuid: str, task_number: str, task_name: str):
        """点击四象限中的工作项标题 → 显示工作项详情弹窗。"""
        if not task_uuid:
            return

        task_key = self._resolve_work_item_task_key(task_uuid)
        if not task_key:
            popup = self._ensure_alm_work_item_detail_popup()
            popup.set_loading(task_number=task_number, task_name=task_name)
            popup.apply_detail(None, error_text="未找到工作项 task_key，请先同步工作项数据")
            popup.present()
            return

        popup = self._ensure_alm_work_item_detail_popup()
        popup.set_loading(task_number=task_number, task_name=task_name)
        popup.present()
        self._fetch_alm_work_item_detail(
            task_key,
            preview_number=task_number,
            preview_name=task_name,
        )

    def _on_quadrant_defect_clicked(self, defect_uuid: str, defect_number: str, defect_name: str):
        """点击四象限中的缺陷 → 显示缺陷详情弹窗。"""
        if hasattr(self, '_resolve_defect_key') and hasattr(self, '_ensure_alm_defect_detail_popup') and hasattr(self, '_fetch_alm_defect_detail'):
            defect_key = self._resolve_defect_key(defect_uuid)
            if not defect_key:
                popup = self._ensure_alm_defect_detail_popup()
                popup.set_loading(defect_number=defect_number, defect_name=defect_name)
                popup.apply_detail(None, error_text="未找到缺陷，请先同步缺陷数据")
                popup.present()
                return

            popup = self._ensure_alm_defect_detail_popup()
            popup.set_loading(defect_number=defect_number, defect_name=defect_name)
            popup.present()
            self._fetch_alm_defect_detail(defect_key, preview_number=defect_number, preview_name=defect_name)
        else:
            popup = self._ensure_alm_work_item_detail_popup()
            popup.set_loading(task_number=defect_number, task_name=defect_name)
            popup.apply_detail(None, error_text="缺陷详情功能暂未实现")
            popup.present()

    def _on_quadrant_test_plan_clicked(self, plan_uuid: str, plan_number: str, plan_name: str):
        """点击四象限中的测试计划 → 显示测试计划详情弹窗。"""
        if hasattr(self, '_resolve_test_plan_key') and hasattr(self, '_ensure_alm_test_plan_detail_popup') and hasattr(self, '_fetch_alm_test_plan_detail'):
            plan_key = self._resolve_test_plan_key(plan_uuid)
            if not plan_key:
                popup = self._ensure_alm_test_plan_detail_popup()
                popup.set_loading(plan_number=plan_number, plan_name=plan_name)
                popup.apply_detail(None, error_text="未找到测试计划，请先同步测试计划数据")
                popup.present()
                return

            popup = self._ensure_alm_test_plan_detail_popup()
            popup.set_loading(plan_number=plan_number, plan_name=plan_name)
            popup.present()
            self._fetch_alm_test_plan_detail(plan_key, preview_number=plan_number, preview_name=plan_name)
        else:
            popup = self._ensure_alm_work_item_detail_popup()
            popup.set_loading(task_number=plan_number, task_name=plan_name)
            popup.apply_detail(None, error_text="测试计划详情功能暂未实现")
            popup.present()

    def _on_quadrant_test_case_clicked(self, case_uuid: str, case_number: str, case_name: str):
        """点击四象限中的测试用例 → 显示测试用例详情弹窗。"""
        if hasattr(self, '_resolve_test_case_key') and hasattr(self, '_ensure_alm_test_case_detail_popup') and hasattr(self, '_fetch_alm_test_case_detail'):
            case_key = self._resolve_test_case_key(case_uuid)
            if not case_key:
                popup = self._ensure_alm_test_case_detail_popup()
                popup.set_loading(case_number=case_number, case_name=case_name)
                popup.apply_detail(None, error_text="未找到测试用例，请先同步测试用例数据")
                popup.present()
                return

            popup = self._ensure_alm_test_case_detail_popup()
            popup.set_loading(case_number=case_number, case_name=case_name)
            popup.present()
            self._fetch_alm_test_case_detail(case_key, preview_number=case_number, preview_name=case_name)
        else:
            popup = self._ensure_alm_work_item_detail_popup()
            popup.set_loading(task_number=case_number, task_name=case_name)
            popup.apply_detail(None, error_text="测试用例详情功能暂未实现")
            popup.present()
