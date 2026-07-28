"""左侧顶栏间距与收起侧栏展开钮让位一致。"""

from utils.left_container.layout_constants import (
    LEFT_TOP_BAR_HEIGHT,
    LEFT_TOP_BAR_MARGIN_LEFT,
    LEFT_TOP_BAR_MARGIN_TOP,
    left_top_bar_margins,
)
from utils.sidebar_animation_manager import SidebarAnimationManager


def test_left_top_bar_margins_match_mqtt_brand_row():
    assert left_top_bar_margins() == (34, 4, 4, 0)
    assert LEFT_TOP_BAR_HEIGHT == 38
    assert LEFT_TOP_BAR_MARGIN_TOP == 4


def test_left_top_bar_top_matches_mqtt_tab_capsule_inset():
    """左侧顶栏上间距 = 右侧页签 top_container 上间距。"""
    assert LEFT_TOP_BAR_MARGIN_TOP == 4


def test_collapsed_sidebar_btn_clears_left_top_bar_margin():
    """展开钮右缘 + 间隙 ≤ 顶栏左内边距，主题文案自动让位。"""
    btn_right = (
        SidebarAnimationManager.COLLAPSED_OFFSET_X
        + SidebarAnimationManager.MENU_BTN_SIZE
    )
    assert btn_right + 2 <= LEFT_TOP_BAR_MARGIN_LEFT
