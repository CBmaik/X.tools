from __future__ import annotations

from main_window_alm.auth_mixin import AlmAuthMixin
from main_window_alm.member_search_mixin import AlmMemberSearchMixin
from main_window_alm.persist_mixin import AlmPersistMixin
from main_window_alm.test_plan_cascade_mixin import AlmTestPlanCascadeMixin
from main_window_alm.request_core_mixin import AlmRequestCoreMixin
from main_window_alm.result_mixin import AlmResultMixin
from main_window_alm.stamps_mixin import AlmStampsMixin


class AlmRequestMixin(
    AlmRequestCoreMixin,
    AlmAuthMixin,
    AlmMemberSearchMixin,
    AlmStampsMixin,
    AlmPersistMixin,
    AlmTestPlanCascadeMixin,
    AlmResultMixin,
):
    """ALM HTTP 请求：组合认证、检索、基础数据、持久化与结果处理。"""


__all__ = ["AlmRequestMixin"]
