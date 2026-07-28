"""卡片标题按显示宽度截断。"""

from __future__ import annotations

from PyQt6.QtWidgets import QApplication

from utils.display_text import truncate_card_title


_APP = None


def _qapp() -> QApplication:
    global _APP
    _APP = QApplication.instance() or QApplication([])
    return _APP


def test_truncate_card_title_english_31():
    # 31 英文完整显示；32 起省略（"..." 占 3 → 正文最多 28）
    name31 = "a" * 31
    name32 = "a" * 32
    assert truncate_card_title(name31) == name31
    assert truncate_card_title(name32) == ("a" * 28) + "..."


def test_truncate_card_title_chinese_13():
    thirteen = "一二三四五六七八九十一二三"
    fourteen = thirteen + "四"
    assert len(thirteen) == 13
    assert truncate_card_title(thirteen) == thirteen
    shown = truncate_card_title(fourteen)
    assert shown.endswith("...")
    # 省略号占 3 英文权重；正文最多 11 个汉字
    assert shown == "一二三四五六七八九十一..."
    assert len([c for c in shown if c != "."]) == 11


def test_truncate_card_title_short_unchanged():
    assert truncate_card_title("edge-sync-bznwzrmsqhzwe95") == "edge-sync-bznwzrmsqhzwe95"  # 24
    assert truncate_card_title("edge-sync-bznwz-kuobs") == "edge-sync-bznwz-kuobs"  # 21
    assert truncate_card_title("测试-副本") == "测试-副本"


def test_file_card_label_uses_truncated_title():
    _qapp()
    from components.file_card import FileCard

    long_name = "x" * 40
    card = FileCard(None, file_name=long_name, full_file_name=f"{long_name}.db")
    assert card.file_name == long_name
    assert card.file_name_label.text() == ("x" * 28) + "..."
    assert card.file_name_label.toolTip() == long_name
