"""TabUIManager 页签宽度两阶段计算单元测试。"""

from __future__ import annotations

import pytest
from PyQt6.QtWidgets import QApplication

from utils.tab_ui_manager import TabUIManager


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture
def manager(qapp):
    return TabUIManager()


def _window_controls_width() -> int:
    from components.window_controls import WindowControls

    return WindowControls.chrome_width()


def _window_width_for_tabs(n: int, *, tab_width: int = 250, manager: TabUIManager | None = None) -> int:
    mgr = manager or TabUIManager()
    sep_count = max(0, n - 1)
    chrome = _window_controls_width() + mgr.layout_margins
    tabs_width = n * tab_width + sep_count * mgr.separator_width + mgr.add_btn_width
    return chrome + tabs_width


class TestCalculateTabWidths:
    def test_empty_tabs(self, manager):
        assert manager.calculate_tab_widths(1200, []) == []

    def test_not_full_two_tabs_use_max_width(self, manager):
        width = _window_width_for_tabs(2, manager=manager) + 100
        tabs = [object(), object()]
        assert manager.calculate_tab_widths(width, tabs) == [250, 250]

    def test_not_full_single_tab_use_max_width(self, manager):
        width = _window_width_for_tabs(1, manager=manager) + 50
        tabs = [object()]
        assert manager.calculate_tab_widths(width, tabs) == [250]

    def test_full_two_tabs_equal_split(self, manager):
        # 2 tabs at min 100 + sep 12 + add 28 + controls 114 + margins 20 = 374
        width = 374
        tabs = [object(), object()]
        assert manager.calculate_tab_widths(width, tabs) == [100, 100]

    def test_full_five_tabs_equal_split(self, manager):
        width = 800
        tabs = [object()] * 5
        # available = 800 - 114 - 20 = 666; chrome = 4*12 + 28 = 76; for_tabs = 590; 590//5 = 118
        assert manager.calculate_tab_widths(width, tabs) == [118, 118, 118, 118, 118]

    def test_full_caps_at_max_width(self, manager):
        width = 3000
        tabs = [object()] * 2
        assert manager.calculate_tab_widths(width, tabs) == [250, 250]

    def test_single_tab_full_uses_available_not_window(self, manager):
        width = 400
        tabs = [object()]
        # available = 400 - 114 - 20 = 266; chrome = 28; for_tabs = 238 -> min(250, 238) = 238
        assert manager.calculate_tab_widths(width, tabs) == [238]

    def test_single_tab_narrow_clamps_to_min(self, manager):
        width = 200
        tabs = [object()]
        # available = 200 - 114 - 20 = 66; chrome = 28; for_tabs = 38 -> max(100, 38) = 100
        assert manager.calculate_tab_widths(width, tabs) == [100]

    def test_cache_returns_same_result(self, manager):
        width = 1200
        tabs = [object(), object()]
        first = manager.calculate_tab_widths(width, tabs)
        second = manager.calculate_tab_widths(width, tabs)
        assert first is second

    def test_invalidate_cache_recomputes(self, manager):
        width = 1200
        tabs = [object(), object()]
        manager.calculate_tab_widths(width, tabs)
        manager.invalidate_tab_width_cache()
        second = manager.calculate_tab_widths(width, tabs)
        assert second == [250, 250]


class TestTabChromeWidth:
    def test_mqtt_chrome(self):
        assert TabUIManager.tab_chrome_width(is_mqtt=True) == 48

    def test_http_chrome(self):
        assert TabUIManager.tab_chrome_width(is_mqtt=False) == 41
