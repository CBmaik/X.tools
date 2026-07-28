"""Shared imports for main_window_alm mixins (import * in mixin modules only)."""
from __future__ import annotations

import html
import json
import re
import time
from datetime import datetime
from typing import Any, Callable

from PyQt6.QtCore import QTimer, Qt, pyqtSignal, pyqtSlot, QRect
from PyQt6.QtGui import QBrush, QColor, QMouseEvent
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from components.alm.app_page_constants import APP_PAGE_ALM, APP_PAGE_BI, APP_PAGE_FS
from components.confirm_dialog import ConfirmDialog
from components.alm.ui.alm_sync_progress_bar import AlmSyncProgressCapsule
from components.alm.ui.alm_member_card import (
    ALM_MEMBER_CARD_EMPTY_STYLE,
    ALM_MEMBER_CARD_STYLE,
    ALM_MEMBER_CARD_STYLE_FOCUSED,
    AlmMemberCard,
    AlmMemberCardMetrics,
    member_card_metric_items,
)
from components.alm.ui.alm_task_table_view import AlmTaskTableView
from components.alm.ui.alm_login_button import AlmLoginButton
from components.alm.ui.alm_tab_button import AlmTabButton
from components.alm.ui.cursor_helper import apply_pointer_cursor
from components.alm.ui.line_icon_button import IconButton as LineIconButton
from components.alm.ui.alm_member_filter_panel import AlmMemberFilterPanel
from components.custom_scroll_area import CustomScrollArea
from components.alm.ui.member_avatar import (
    MemberAvatarLabel,
    format_member_search_row,
    member_display_name,
    member_search_display_text,
)
from components.alm.http.alm_browser_auth import AlmBrowserAuthTask
from components.alm.http.alm_credentials_store import load_alm_credentials
from components.alm.http.alm_response_parse import (
    alm_task_dict_to_row,
    alm_test_case_dict_to_row,
    alm_test_plan_dict_to_row,
    collect_alm_response_tasks,
    collect_alm_test_case_records,
    collect_alm_test_plan_tasks,
    collect_alm_test_plan_case_records,
    extract_alm_test_case_library_uuids,
    update_alm_project_name_lookup,
    extract_alm_response_page_info,
    extract_alm_response_total_count,
    parse_alm_response_preview,
)
from components.alm.http.alm_request_worker import (
    ALM_POST_URL,
    ALM_DEFAULT_TEST_CASE_LIBRARY_UUIDS,
    ALM_TEST_CASE_POST_URL,
    ALM_TEST_PLAN_POST_URL,
    ALM_STAMPS_BODY,
    ALM_STAMPS_URL,
    ALM_USER_SEARCH_URL,
    AlmRequestTask,
    build_alm_defect_request_body,
    build_alm_task_request_body,
    build_alm_test_case_request_body,
    build_alm_test_plan_request_body,
    build_alm_user_search_body,
    normalize_authorization_header,
)
from components.alm.http.alm_snapshot_worker import AlmSnapshotPersistTask
from components.alm.http.alm_db_load_worker import (
    ALM_DB_LOAD_DEFECTS,
    ALM_DB_LOAD_TEST_CASES,
    ALM_DB_LOAD_TEST_PLANS,
    ALM_DB_LOAD_WORK_ITEMS,
    AlmDbTableLoadTask,
)
from components.alm.http.alm_current_user import AlmCurrentUserTask
from components.alm.http.alm_session_store import (
    clear_alm_current_user,
    decode_jwt_exp,
    format_alm_session_source,
    get_access_expires_at,
    load_alm_current_user,
    load_alm_session,
    save_alm_session,
)
from components.alm.http.alm_session_dialog import ALMLoginDialog
from components.alm.http.alm_token_refresh import (
    AlmTokenRefreshTask,
    has_alm_refresh_token,
    is_access_token_expiring_soon,
)
from components.alm.http.alm_filter_store import (
    DEFAULT_CREATED_END,
    DEFAULT_CREATED_START,
    FILTER_CREATED_DATES_BY_TAB_KEY,
    FILTER_CREATED_END_KEY,
    FILTER_CREATED_START_KEY,
    FILTER_STATUSES_BY_TAB_KEY,
    MEMBER_KIND_KEY,
    MEMBER_KIND_USER_GROUP,
    STATUS_TAB_DEFECTS,
    STATUS_TAB_TEST_CASES,
    STATUS_TAB_TEST_PLANS,
    STATUS_TAB_WORK_ITEMS,
    default_status_categories_for_tab,
    load_alm_filter_state,
    member_card_merge_keys,
    member_record_identity,
    normalize_member_record,
    save_alm_filter_state,
)
from components.alm.http.alm_task_cache import (
    get as get_alm_task_cache,
    is_fresh as is_alm_task_cache_fresh,
    set_entry as set_alm_task_cache,
)
from components.alm.http.alm_task_store import (
    load_defect_creator_member_cards,
    load_member_card_count_bundle,
    load_test_case_assignee_member_cards,
    load_work_item_assignee_member_cards,
    save_alm_defect_snapshots,
    save_alm_task_snapshots,
)
from components.alm.ui.alm_table_column_defs import (
    COLUMN_KEY_ASSIGNEE,
    COLUMN_KEY_CREATED,
    COLUMN_KEY_CREATOR,
    COLUMN_KEY_DEADLINE,
    COLUMN_KEY_DEFECT_LEVEL,
    COLUMN_KEY_DEFECT_PENDING_REGRESSION_TIME,
    COLUMN_KEY_DEFECT_REGRESSION_FAIL_STAY_COUNT,
    COLUMN_KEY_DEFECT_QUALITY,
    COLUMN_KEY_DEFECT_SOFTWARE_TYPE,
    COLUMN_KEY_MANHOUR,
    COLUMN_KEY_NUMBER,
    COLUMN_KEY_PARENT,
    COLUMN_KEY_PRIMARY,
    COLUMN_KEY_PRIORITY,
    COLUMN_KEY_PROJECT,
    COLUMN_KEY_RDM_PROJECT,
    COLUMN_KEY_SPRINT,
    COLUMN_KEY_STATUS,
    COLUMN_KEY_SUB_TASKS,
    TABLE_KEY_DEFECTS,
    TABLE_KEY_TEST_CASES,
    TABLE_KEY_TEST_PLANS,
    TABLE_KEY_WORK_ITEMS,
)
from components.alm.http.alm_table_layout_store import load_alm_table_column_layout
from components.alm.http.alm_surface_styles import (
    alm_filter_btn_style,
    alm_sync_btn_style,
    alm_heading_style,
    alm_login_btn_style,
    alm_members_count_style,
    alm_members_label_style,
    alm_page_header_label_style,
    alm_page_header_style,
    alm_show_all_members_btn_style,
    alm_status_activity_dot_style,
    alm_status_offline_style,
    alm_status_online_style,
    alm_work_item_count_label_style,
    http_preview_card_style,
    http_preview_card_subtitle_style,
    http_preview_card_title_style,
    http_section_label_style,
    workspace_body_style,
    workspace_page_style,
    workspace_stack_style,
)
from components.alm.http.alm_list_styles import (
    ALM_MEMBER_AVATAR_SIZE,
    ALM_MEMBER_CARD_SPACING,
    ALM_MEMBER_SUBTITLE_STYLE,
    ALM_TAB_BUTTON_STYLE,
    member_card_stylesheet,
    member_name_stylesheet,
    member_subtitle_stylesheet,
)
from components.alm.http.alm_ui_constants import (
    ALM_DATA_TABS,
    ALM_TAB_DEFECTS,
    ALM_TAB_LABELS,
    ALM_TAB_TEST_CASE,
    ALM_TAB_TEST_PLAN,
    ALM_TAB_WORK_ITEMS,
    AlmTaskRow,
    LEFT_SIDEBAR_CARD_MARGIN_H,
    LEFT_SIDEBAR_CARD_MARGIN_V,
    LEFT_SIDEBAR_CARD_MIN_HEIGHT,
    empty_alm_pagination_state,
)
from components.alm.support.http_request_log_popup import HttpRequestLogPopup
from components.alm.support.alm_logger import global_logger
from utils.style_manager import global_style_manager
