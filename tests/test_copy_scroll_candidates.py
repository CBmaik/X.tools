"""复制后定位：候选文件名与异步完成顺序。"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from components.virtual_file_card_list import VirtualFileCardList


def test_candidate_prefers_real_new_name():
    names = VirtualFileCardList._candidate_copy_names(
        "edge-sync-bznwzrmsqhzwe95-副本(1).db",
        "edge-sync-bznwzrmsqhzwe95-副本(1)-副本.db",
    )
    assert names[0] == "edge-sync-bznwzrmsqhzwe95-副本(1)-副本.db"
    assert "edge-sync-bznwzrmsqhzwe95-副本(1)-副本(1).db" in names


def test_candidate_fallback_without_new_name():
    names = VirtualFileCardList._candidate_copy_names("测试.db", "")
    assert names[0] == "测试-副本.db"
    assert "测试-副本(1).db" in names


def test_menu_copy_emits_only_after_async_success():
    from components.menu_action_handler import MenuActionHandler

    handler = MenuActionHandler(tab_title="t")
    emitted = []
    handler.action_completed.connect(lambda *a: emitted.append(a))

    def fake_copy(file_name, on_complete=None):
        # 模拟异步：先返回提交成功，稍后再回调
        assert on_complete is not None
        on_complete(True, file_name, r"C:\x\MessageBody\t\foo-副本.db")
        return True

    handler.file_handling = MagicMock()
    handler.file_handling.copy_file.side_effect = fake_copy

    handler.copy_file("foo.db")
    assert emitted == [("copy", "foo.db", "foo-副本.db")]


def test_menu_copy_failure_does_not_emit_completed():
    from components.menu_action_handler import MenuActionHandler

    handler = MenuActionHandler(tab_title="t")
    emitted = []
    handler.action_completed.connect(lambda *a: emitted.append(a))

    def fake_copy(file_name, on_complete=None):
        on_complete(False, file_name, "")
        return True

    handler.file_handling = MagicMock()
    handler.file_handling.copy_file.side_effect = fake_copy

    with patch("components.menu_action_handler.ConfirmDialog.show_confirm"):
        handler.copy_file("foo.db")
    assert emitted == []
