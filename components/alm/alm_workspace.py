"""ALM workspace: left member panel + right tabs (Perf-like content_stack page)."""

from __future__ import annotations

from PyQt6.QtCore import Qt, QThreadPool, QTimer
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from components.alm.app_page_constants import APP_PAGE_ALM
from components.alm.http.alm_background_scheduler import AlmBackgroundScheduler
from components.alm.http.alm_browser_auth import AlmBrowserAuthTask
from components.alm.http.alm_filter_store import (
    DEFAULT_CREATED_END,
    DEFAULT_CREATED_START,
    STATUS_TAB_DEFECTS,
    STATUS_TAB_TEST_CASES,
    STATUS_TAB_TEST_PLANS,
    STATUS_TAB_WORK_ITEMS,
    default_status_categories_for_tab,
)
from components.alm.http.alm_list_styles import install_alm_table_tooltip_style
from components.alm.http.alm_poll_message_anchor import AlmPollMessageAnchor
from components.alm.http.alm_request_worker import (
    ALM_DEFAULT_TEST_CASE_LIBRARY_UUIDS,
    AlmRequestTask,
)
from components.alm.http.alm_token_refresh import AlmTokenRefreshTask
from components.alm.http.alm_ui_constants import (
    ALM_TAB_DEFECTS,
    ALM_TAB_TEST_CASE,
    ALM_TAB_TEST_PLAN,
    ALM_TAB_WORK_ITEMS,
    AlmTaskRow,
    LEFT_PANEL_WIDTH,
    empty_alm_pagination_state,
)
from components.alm.main_window_alm import AlmPageMixin
from components.alm.ui.alm_member_filter_panel import AlmMemberFilterPanel
from components.alm.ui.alm_tab_button import AlmTabButton
from components.alm.ui.line_icon_button import IconButton as LineIconButton
from utils.style_manager import global_style_manager
from utils.theme_palette import main_splitter_stylesheet


class AlmWorkspace(AlmPageMixin, QWidget):
    """Full ALM page hosted in MainWindow.content_stack."""

    def __init__(self, main_window, parent=None, left_width: int = LEFT_PANEL_WIDTH):
        QWidget.__init__(self, parent or main_window)
        self._main_window = main_window
        self.sidebar = getattr(main_window, "sidebar", None)
        self._left_width = left_width
        self._alm_activated_once = False

        self._init_alm_runtime_state()
        install_alm_table_tooltip_style()

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setStyleSheet(main_splitter_stylesheet())
        root.addWidget(self.splitter)

        # Keep ST mixin attribute names: left_stack / right_stack as single-page stacks.
        self.left_stack = QStackedWidget(self)
        self.left_stack.setFixedWidth(left_width)
        left_panel = self._build_alm_left_panel()
        self.left_stack.addWidget(left_panel)
        self.splitter.addWidget(self.left_stack)

        self.right_stack = QStackedWidget(self)
        right_page = self._build_mqtt_page()  # legacy ST name = ALM right page
        self.right_stack.addWidget(right_page)
        self.splitter.addWidget(self.right_stack)
        self.splitter.setSizes([left_width, max(600, left_width * 2)])
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)

        from utils.splitter_hover_filter import SplitterHandleHoverFilter

        self._hover_filter = SplitterHandleHoverFilter(self.splitter, vertical=False)

        self._sync_alm_auth_status_label()

    # ------------------------------------------------------------------ state
    def _init_alm_runtime_state(self) -> None:
        self._alm_task_pool = QThreadPool.globalInstance()
        self._alm_tasks: list[AlmRequestTask] = []
        self._alm_stamps_tasks: list[AlmRequestTask] = []
        self._alm_member_search_tasks: list[AlmRequestTask] = []
        self._alm_auth_tasks: list[AlmBrowserAuthTask] = []
        self._alm_token_refresh_tasks: list[AlmTokenRefreshTask] = []
        self._alm_snapshot_tasks: list = []
        self._alm_db_load_tasks: list = []
        self._alm_auth_in_progress = False
        self._alm_token_refresh_in_progress = False
        self._alm_token_refresh_callbacks: list = []
        self._alm_retry_after_auth = False
        self._alm_current_user_fetch_in_progress = False
        self._alm_current_user_fetched_session = False
        self._alm_current_user_tasks: list = []
        self._alm_login_btn = None
        self._alm_preview_login_btn = None
        self.alm_status_label: QLabel | None = None
        self.alm_status_activity_dot: QWidget | None = None
        self.alm_result_table = None
        self.alm_defect_table = None
        self.alm_test_plan_table = None
        self.alm_test_plan_detail_table = None
        self._alm_test_plan_page_stack = None
        self._alm_test_plan_detail_plan_uuid: str | None = None
        self._alm_test_plan_detail_plan_row = None
        self._alm_test_plan_detail_tasks: list = []
        self._alm_test_plan_detail_loading_uuid: str | None = None
        self.alm_test_case_table = None
        self._alm_current_tab_index = ALM_TAB_WORK_ITEMS
        self._alm_filter_panel: AlmMemberFilterPanel | None = None
        self._alm_filter_btn: LineIconButton | None = None
        self._alm_toolbar_search = None
        self._alm_sync_btn: LineIconButton | None = None
        self._alm_sync_progress = None
        self._alm_tab_buttons: list[AlmTabButton] = []
        self._alm_content_stack: QStackedWidget | None = None
        self._alm_left_cards_layout: QVBoxLayout | None = None
        self._alm_show_all_members_btn: QPushButton | None = None
        self._alm_members_count_label: QLabel | None = None
        self._alm_focused_member_identity: str | None = None
        self._alm_focused_member_record: dict[str, str] | None = None
        self._alm_all_task_rows: list[AlmTaskRow] = []
        self._alm_all_defect_rows: list[AlmTaskRow] = []
        self._alm_all_test_plan_rows: list[AlmTaskRow] = []
        self._alm_all_test_case_rows: list[AlmTaskRow] = []
        self._alm_api_defect_rows: list[AlmTaskRow] = []
        self._alm_api_task_rows: list[AlmTaskRow] = []
        self._alm_api_member_roster = None
        self._alm_api_test_plan_rows: list[AlmTaskRow] = []
        self._alm_api_test_case_rows: list[AlmTaskRow] = []
        self._alm_api_test_case_member_roster = None
        self._alm_work_item_key_by_uuid: dict[str, str] = {}
        self._alm_work_item_detail_popup = None
        self._alm_work_item_detail_tasks: list = []
        self._alm_work_item_detail_loading_key: str | None = None
        self._alm_work_item_total_count: int | None = None
        self._alm_defect_total_count: int | None = None
        self._alm_test_plan_total_count: int | None = None
        self._alm_test_case_total_count: int | None = None
        self._alm_test_case_library_uuids: list[str] = list(ALM_DEFAULT_TEST_CASE_LIBRARY_UUIDS)
        self._alm_left_cards_host: QWidget | None = None
        self._alm_left_cards_scroll = None
        self._alm_pending_filter_request = False
        self._alm_refresh_batch_queue: list[tuple[int, bool]] = []
        self._alm_refresh_batch_running = False
        self._alm_full_sync_running = False
        self._alm_full_sync_tab_index: int | None = None
        self._alm_full_sync_pages_fetched: dict[int, int] = {}
        self._alm_full_sync_ui_rows_shown: dict[int, int] = {}
        self._alm_full_sync_cache_dirty = False
        self._alm_full_sync_pending_tab: int | None = None
        self._alm_list_request_in_flight = False
        self._alm_list_request_tabs_in_flight: set[int] = set()
        self._alm_statuses_by_tab: dict[int, list[str]] = {
            ALM_TAB_WORK_ITEMS: default_status_categories_for_tab(STATUS_TAB_WORK_ITEMS),
            ALM_TAB_DEFECTS: default_status_categories_for_tab(STATUS_TAB_DEFECTS),
            ALM_TAB_TEST_PLAN: default_status_categories_for_tab(STATUS_TAB_TEST_PLANS),
            ALM_TAB_TEST_CASE: default_status_categories_for_tab(STATUS_TAB_TEST_CASES),
        }
        self._alm_page_search_keyword = ""
        self._alm_created_dates_by_tab: dict[int, dict[str, str]] = {
            ALM_TAB_WORK_ITEMS: {"start": DEFAULT_CREATED_START, "end": DEFAULT_CREATED_END},
            ALM_TAB_DEFECTS: {"start": DEFAULT_CREATED_START, "end": DEFAULT_CREATED_END},
            ALM_TAB_TEST_PLAN: {"start": DEFAULT_CREATED_START, "end": DEFAULT_CREATED_END},
            ALM_TAB_TEST_CASE: {"start": DEFAULT_CREATED_START, "end": DEFAULT_CREATED_END},
        }
        self._alm_pagination_by_tab: dict[int, dict[str, bool | str]] = {
            ALM_TAB_WORK_ITEMS: empty_alm_pagination_state(),
            ALM_TAB_DEFECTS: empty_alm_pagination_state(),
            ALM_TAB_TEST_PLAN: empty_alm_pagination_state(),
            ALM_TAB_TEST_CASE: empty_alm_pagination_state(),
        }
        self._alm_seen_row_keys: dict[int, set[str]] = {
            ALM_TAB_WORK_ITEMS: set(),
            ALM_TAB_DEFECTS: set(),
            ALM_TAB_TEST_PLAN: set(),
            ALM_TAB_TEST_CASE: set(),
        }
        self._alm_table_scroll_hooked = False
        self._alm_defect_table_scroll_hooked = False
        self._alm_test_plan_table_scroll_hooked = False
        self._alm_test_case_table_scroll_hooked = False
        self._alm_stamps_retry_pending = False
        self._alm_table_column_widths_restoring = False
        self._alm_table_column_widths_header_hooked = False
        self._alm_initial_data_loaded = False
        self._alm_online_state: bool | None = None
        self._alm_last_http_activity: dict | None = None
        self._alm_last_success_http_activity: dict | None = None
        self._alm_last_poll_attempt_mono: float | None = None
        self._alm_poll_interval_ms = 5 * 60 * 1000
        self._alm_background_scheduler = AlmBackgroundScheduler(
            poll_interval_ms=self._alm_poll_interval_ms,
            session_watch_interval_ms=30 * 1000,
            host=self,
            parent=self,
        )
        self._alm_poll_message_anchor = AlmPollMessageAnchor(parent=None)
        self._alm_background_scheduler_started = False
        self._workspace_pages_ready = {APP_PAGE_ALM}
        self._fs_page_unlocked = False
        self._alm_tray_poll_ui_dirty = False
        self._tray_manager = None
        self._init_alm_perf_helpers()
        if hasattr(self, "_init_alm_test_plan_cascade_state"):
            self._init_alm_test_plan_cascade_state()

    # ------------------------------------------------------------------ API
    def is_alm_active(self) -> bool:
        stack = getattr(self._main_window, "content_stack", None)
        if stack is None:
            return False
        return stack.currentWidget() is self

    def on_shown(self) -> None:
        """Called when sidebar switches to ALM (lazy start)."""
        self.sidebar = getattr(self._main_window, "sidebar", None)
        if not self._alm_activated_once:
            self._alm_activated_once = True
            QTimer.singleShot(0, self._maybe_load_alm_data_on_startup)
            QTimer.singleShot(0, self._maybe_start_alm_background_scheduler)
        elif hasattr(self, "_apply_alm_workspace_on_switch"):
            self._apply_alm_workspace_on_switch()
        # 主题异步补刷：回到 ALM 时 catch-up stale 工作区/表
        mw = self._main_window
        if mw is not None:
            try:
                from utils.theme_applier import catch_up_stale_theme

                catch_up_stale_theme(mw)
            except Exception:
                pass
            if hasattr(self, "_catch_up_stale_alm_table_theme"):
                self._catch_up_stale_alm_table_theme()

    def _maybe_start_alm_background_scheduler(self) -> None:
        scheduler = getattr(self, "_alm_background_scheduler", None)
        if scheduler is None or getattr(self, "_alm_background_scheduler_started", False):
            return
        self._alm_background_scheduler_started = True
        scheduler.start()
        if hasattr(scheduler, "tray_poll_finished"):
            try:
                from PyQt6.QtCore import Qt

                # 托盘 HTTP 线程 emit → 必须排队到 GUI 线程，避免跨线程 UI/父子关系
                scheduler.tray_poll_finished.connect(
                    self._on_tray_scheduled_poll_activity,
                    Qt.ConnectionType.QueuedConnection,
                )
            except Exception:
                pass

    def apply_theme(self, *, mode: str = "full") -> None:
        """mode=visible：仅当前 Tab 表 + 壳层；mode=full：全部表/成员/象限。"""
        sm = global_style_manager
        self.left_stack.setStyleSheet(sm.get_style("window", "left_container"))
        self.right_stack.setStyleSheet(sm.get_style("window", "right_container"))
        self.splitter.setStyleSheet(main_splitter_stylesheet())
        hover = getattr(self, "_hover_filter", None)
        if hover is not None and hasattr(hover, "refresh_theme"):
            hover.refresh_theme()
        if hasattr(self, "_apply_alm_page_theme"):
            self._apply_alm_page_theme(mode=mode)

    def cleanup(self) -> None:
        try:
            if hasattr(self, "_shutdown_alm_runtime_resources"):
                self._shutdown_alm_runtime_resources()
        except Exception:
            pass
        scheduler = getattr(self, "_alm_background_scheduler", None)
        if scheduler is not None and hasattr(scheduler, "stop"):
            try:
                scheduler.stop()
            except Exception:
                pass

    def _xiaotai_autonomous_on_alm_refresh_done(self) -> None:
        """转发到 MainWindow 上的小泰自主巡查。"""
        mw = getattr(self, "_main_window", None) or self.window()
        auto = getattr(mw, "_xiaotai_autonomous", None)
        if auto is not None:
            auto.on_alm_data_changed()

    def sync_window_chrome_buttons(self) -> None:
        sync = getattr(self._main_window, "_sync_window_chrome", None)
        if callable(sync):
            sync()

    def eventFilter(self, watched, event):  # noqa: N802
        from PyQt6.QtCore import QEvent

        if (
            watched is getattr(self, "alm_status_label", None)
            and event.type() in {QEvent.Type.Enter, QEvent.Type.ToolTip}
        ):
            scheduler = getattr(self, "_alm_background_scheduler", None)
            if scheduler is None or (
                hasattr(scheduler, "poll_is_overdue") and scheduler.poll_is_overdue()
            ):
                if hasattr(self, "_catch_up_alm_poll_if_overdue"):
                    self._catch_up_alm_poll_if_overdue()
            if hasattr(self, "_refresh_alm_status_tooltip"):
                self._refresh_alm_status_tooltip()
        return QWidget.eventFilter(self, watched, event)
