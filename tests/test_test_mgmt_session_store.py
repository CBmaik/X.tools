"""test_mgmt session store persistence."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from components.test_mgmt.test_mgmt_session_store import (
    DEFAULT_PROJECT_ID,
    DEFAULT_PROJECT_NAME,
    DEFAULT_SESSION_TITLE,
    SessionStore,
    format_relative_time,
    title_from_user_text,
)


def test_create_list_get_roundtrip(tmp_path: Path):
    store = SessionStore(tmp_path)
    assert store.list_projects() == []

    created = store.create_session(title="评审用例")
    assert created.id
    assert created.title == "评审用例"
    assert created.messages == []

    projects = store.list_projects()
    assert len(projects) == 1
    assert projects[0].id == DEFAULT_PROJECT_ID

    loaded = store.get_session(created.id)
    assert loaded is not None
    assert loaded.title == "评审用例"

    listed = store.list_sessions(DEFAULT_PROJECT_ID)
    assert len(listed) == 1
    assert listed[0].id == created.id


def test_ensure_project_and_only_with_sessions(tmp_path: Path):
    store = SessionStore(tmp_path)
    store.ensure_project("p_demo", "演示项目")
    assert store.get_project("p_demo") is not None
    assert store.list_projects(only_with_sessions=True) == []

    store.create_session("p_demo", title="任务", project_name="演示项目")
    only = store.list_projects(only_with_sessions=True)
    assert len(only) == 1
    assert only[0].name == "演示项目"


def test_save_messages_and_rename(tmp_path: Path):
    store = SessionStore(tmp_path)
    session = store.create_session()
    session.messages = [
        {"role": "user", "content": "帮我整理登录用例"},
        {"role": "assistant", "content": "好的，这是清单……"},
    ]
    session.active_skill_id = "web-test-case"
    store.save_session(session)

    again = store.get_session(session.id)
    assert again is not None
    assert len(again.messages) == 2
    assert again.active_skill_id == "web-test-case"

    renamed = store.rename_session(session.id, "登录用例")
    assert renamed is not None
    assert renamed.title == "登录用例"
    assert store.get_session(session.id).title == "登录用例"


def test_delete_session(tmp_path: Path):
    store = SessionStore(tmp_path)
    a = store.create_session(title="A")
    b = store.create_session(title="B")
    assert store.delete_session(a.id) is True
    assert store.get_session(a.id) is None
    assert store.get_session(b.id) is not None
    assert len(store.list_sessions()) == 1


def test_remove_project(tmp_path: Path):
    store = SessionStore(tmp_path)
    store.create_session("p_a", title="A1", project_name="项目A", project_path="/tmp/a")
    store.create_session("p_a", title="A2", project_name="项目A", project_path="/tmp/a")
    store.create_session("p_b", title="B1", project_name="项目B")
    assert store.remove_project("p_a") is True
    assert store.get_project("p_a") is None
    assert store.list_sessions("p_a") == []
    assert len(store.list_sessions("p_b")) == 1
    assert store.get_project("p_b") is not None


def test_latest_session_id_orders_by_updated(tmp_path: Path):
    store = SessionStore(tmp_path)
    first = store.create_session(title="first")
    second = store.create_session(title="second")
    store.touch_session(first.id)
    assert store.latest_session_id() == first.id
    assert second.id != first.id


def test_title_from_user_text():
    assert title_from_user_text("") == DEFAULT_SESSION_TITLE
    assert title_from_user_text("短标题") == "短标题"
    long = "这是一段非常非常非常非常非常非常长的用户输入内容用于截断"
    titled = title_from_user_text(long, max_chars=12)
    assert titled.endswith("…")
    assert len(titled) <= 12


def test_format_relative_time():
    now = datetime(2026, 7, 29, 12, 0, tzinfo=timezone.utc)
    assert format_relative_time(now.isoformat(), now=now) == "刚刚"
    assert (
        format_relative_time((now - timedelta(minutes=5)).isoformat(), now=now)
        == "5分钟前"
    )
    assert (
        format_relative_time((now - timedelta(hours=3)).isoformat(), now=now)
        == "3小时前"
    )
    assert (
        format_relative_time((now - timedelta(days=2)).isoformat(), now=now) == "2天前"
    )


def test_session_timeline_roundtrip(tmp_path: Path):
    store = SessionStore(tmp_path)
    session = store.create_session(title="时间线")
    session.messages = [{"role": "user", "content": "hi"}]
    session.timeline = [
        {
            "id": "u1",
            "kind": "user",
            "status": "done",
            "title": "你",
            "body": "hi",
            "meta": {},
        },
        {
            "id": "s1",
            "kind": "step",
            "status": "done",
            "title": "读取项目文件",
            "body": "ok",
            "meta": {"tool": "prefetch_project"},
        },
    ]
    store.save_session(session)
    loaded = store.get_session(session.id)
    assert loaded is not None
    assert len(loaded.timeline) == 2
    assert loaded.timeline[1]["kind"] == "step"

    # 旧数据无 timeline 字段也能加载
    path = store.sessions_dir / f"{session.id}.json"
    import json

    raw = json.loads(path.read_text(encoding="utf-8"))
    raw.pop("timeline", None)
    path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    legacy = store.get_session(session.id)
    assert legacy is not None
    assert legacy.timeline == []
    assert legacy.messages[0]["content"] == "hi"
