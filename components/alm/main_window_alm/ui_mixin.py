from __future__ import annotations

from components.alm.main_window_alm.alm_panel_ui_mixin import AlmPanelUiMixin
from components.alm.main_window_alm.http_preview_ui_mixin import AlmHttpPreviewUiMixin
from components.alm.main_window_alm.page_shell_mixin import AlmPageShellMixin
from components.alm.main_window_alm.test_plan_detail_mixin import AlmTestPlanDetailMixin
from components.alm.main_window_alm.work_item_detail_mixin import AlmWorkItemDetailMixin


class AlmUiMixin(
    AlmWorkItemDetailMixin,
    AlmTestPlanDetailMixin,
    AlmPanelUiMixin,
    AlmPageShellMixin,
    AlmHttpPreviewUiMixin,
):
    """ALM / HTTP 工作区 UI：组合页面壳、ALM 与 HTTP 预览构建。"""


__all__ = ["AlmUiMixin"]
