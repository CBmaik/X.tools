from __future__ import annotations

from components.alm.main_window_alm.connection_mixin import AlmConnectionMixin
from components.alm.main_window_alm.data_mixin import AlmDataMixin
from components.alm.main_window_alm.filter_mixin import AlmFilterMixin
from components.alm.main_window_alm.lifecycle_mixin import AlmLifecycleMixin
from components.alm.main_window_alm.members_mixin import AlmMembersMixin
from components.alm.main_window_alm.perf_mixin import AlmPerfMixin
from components.alm.main_window_alm.refresh_mixin import AlmRefreshMixin
from components.alm.main_window_alm.request_mixin import AlmRequestMixin
from components.alm.main_window_alm.sync_mixin import AlmSyncMixin
from components.alm.main_window_alm.table_mixin import AlmTableMixin
from components.alm.main_window_alm.ui_mixin import AlmUiMixin
from components.alm.main_window_alm.work_item_assignee_mixin import AlmWorkItemAssigneeMixin


class AlmPageMixin(
    AlmRequestMixin,
    AlmRefreshMixin,
    AlmSyncMixin,
    AlmFilterMixin,
    AlmTableMixin,
    AlmWorkItemAssigneeMixin,
    AlmUiMixin,
    AlmMembersMixin,
    AlmDataMixin,
    AlmPerfMixin,
    AlmConnectionMixin,
    AlmLifecycleMixin,
):
    """ALM 工作区：组合各职责 mixin，保持与 MainWindow 的单一接入点。"""


__all__ = ["AlmPageMixin"]
