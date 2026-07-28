"""tab_helper 页签 canonical 标题解析单元测试。"""

from __future__ import annotations

from types import SimpleNamespace

from utils.tab_helper import get_tab_title, get_tab_title_for_save


class _FakeLabel:
    def __init__(self, text: str, full_text: str | None = None):
        self._text = text
        self._full_text = full_text

    def text(self):
        return self._text

    def property(self, name: str):
        if name == "fullText":
            return self._full_text
        return None


def test_get_tab_title_prefers_tab_pages_title():
    tm = SimpleNamespace(
        tab_pages=[{"title": "调度中心"}],
        tab_labels=[_FakeLabel("调度中...")],
    )
    assert get_tab_title(tm, 0) == "调度中心"


def test_get_tab_title_falls_back_to_full_text_property():
    tm = SimpleNamespace(
        tab_pages=[],
        tab_labels=[_FakeLabel("调度中...", full_text="调度中心")],
    )
    assert get_tab_title(tm, 0) == "调度中心"


def test_get_tab_title_for_save_prefers_page_data():
    label = _FakeLabel("调度中...", full_text="ignored")
    page = {"title": "调度中心"}
    assert get_tab_title_for_save(page, label) == "调度中心"
