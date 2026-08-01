"""Agent shell 工具：沙箱执行 / 超时 / 黑名单。"""

from __future__ import annotations

import sys

from components.test_mgmt.test_mgmt_agent_tools import (
    AGENT_TOOLS_SYSTEM_EXTRA,
    execute_tool,
    parse_tool_calls,
)
from components.test_mgmt.test_mgmt_timeline import (
    format_tool_args_preview,
    format_tool_result_body,
    format_tool_result_summary,
    format_tool_running_summary,
)


def test_shell_in_system_prompt():
    assert "`shell`" in AGENT_TOOLS_SYSTEM_EXTRA
    assert "read_file" in AGENT_TOOLS_SYSTEM_EXTRA
    assert "禁止用" in AGENT_TOOLS_SYSTEM_EXTRA or "优先用" in AGENT_TOOLS_SYSTEM_EXTRA


def test_parse_shell_tool_call():
    text = """
<tool_call>
{"name":"shell","arguments":{"command":"pytest -q","timeout_sec":30}}
</tool_call>
"""
    calls = parse_tool_calls(text)
    assert len(calls) == 1
    assert calls[0]["name"] == "shell"
    assert calls[0]["arguments"]["command"] == "pytest -q"


def test_shell_requires_project_root():
    r = execute_tool("shell", {"command": "echo hi"}, project_root=None)
    assert r["ok"] is False
    assert "项目" in str(r.get("error") or "")


def test_shell_runs_python_print(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    cmd = f'{sys.executable} -c "print(42)"'
    r = execute_tool("shell", {"command": cmd}, project_root=str(root))
    assert r["ok"] is True
    assert r.get("exit_code") == 0
    assert "42" in str(r.get("stdout") or "")
    assert str(r.get("cwd") or "").replace("\\", "/").endswith("proj")


def test_shell_timeout(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    cmd = f'{sys.executable} -c "import time; time.sleep(5)"'
    r = execute_tool(
        "shell",
        {"command": cmd, "timeout_sec": 1},
        project_root=str(root),
    )
    assert r["ok"] is False
    assert "超时" in str(r.get("error") or "")


def test_shell_kill_on_request(tmp_path):
    import threading
    import time

    from components.test_mgmt.test_mgmt_agent_tools import request_shell_kill

    root = tmp_path / "proj"
    root.mkdir()
    cmd = f'{sys.executable} -c "import time; time.sleep(30)"'
    result_box: list = []

    def _run():
        result_box.append(
            execute_tool(
                "shell",
                {"command": cmd, "timeout_sec": 60},
                project_root=str(root),
            )
        )

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    time.sleep(0.4)
    request_shell_kill()
    t.join(timeout=15)
    assert result_box, "shell did not finish after kill"
    r = result_box[0]
    assert r["ok"] is False
    assert "停止" in str(r.get("error") or "") or r.get("meta", {}).get("killed")


def test_shell_blacklist(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    r = execute_tool(
        "shell",
        {"command": "rm -rf /"},
        project_root=str(root),
    )
    assert r["ok"] is False
    assert "拒绝" in str(r.get("error") or "") or "安全" in str(r.get("error") or "")


def test_shell_empty_command(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    r = execute_tool("shell", {"command": "  "}, project_root=str(root))
    assert r["ok"] is False
    assert "command" in str(r.get("error") or "").lower() or "缺少" in str(
        r.get("error") or ""
    )


def test_shell_timeline_formatters():
    preview = format_tool_args_preview(
        "shell", {"command": "pytest tests -q --tb=short"}
    )
    assert "pytest" in preview
    running = format_tool_running_summary("shell", {"command": "pytest -q"})
    assert "执行中" in running
    ok = {
        "ok": True,
        "tool": "shell",
        "command": "echo hi",
        "exit_code": 0,
        "stdout": "hi\n",
        "stderr": "",
    }
    assert "退出码 0" in format_tool_result_summary("shell", ok)
    body = format_tool_result_body("shell", ok)
    assert "$ echo hi" in body
    assert "hi" in body
    fail = {
        "ok": False,
        "tool": "shell",
        "command": "exit 1",
        "exit_code": 1,
        "error": "失败 · exit 1",
        "stdout": "",
        "stderr": "boom",
    }
    assert "exit 1" in format_tool_result_summary("shell", fail)
    fail_body = format_tool_result_body("shell", fail)
    assert "boom" in fail_body or "stderr" in fail_body.lower()
