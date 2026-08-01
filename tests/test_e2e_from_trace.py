"""Wave F: e2e_from_trace generator + timeline collect + e2e_run artifact scan."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from components.test_mgmt.test_mgmt_agent_tools import ASK_BLOCKED_TOOLS, execute_tool
from components.test_mgmt.test_mgmt_e2e_trace import (
    collect_browser_trace_from_timeline,
    e2e_from_trace,
    generate_playwright_from_trace,
)
from components.test_mgmt.test_mgmt_playwright import _scan_stamp_artifacts, run_playwright_e2e
from components.test_mgmt.test_mgmt_timeline import TimelineItem, default_step_title, tool_badge_label


def test_generate_playwright_from_trace_maps_core_actions():
    steps = [
        {"name": "browser_navigate", "arguments": {"url": "https://example.com", "wait_until": "domcontentloaded"}},
        {"name": "browser_snapshot", "arguments": {"mode": "elements"}},
        {"name": "browser_click", "arguments": {"selector": "button.submit"}},
        {"name": "browser_type", "arguments": {"selector": "input#q", "text": "hello"}},
        {"name": "browser_wait", "arguments": {"selector": "#ready", "state": "visible", "timeout_ms": 5000}},
        {"name": "browser_wait", "arguments": {"state": "text", "text": "Done"}},
        {"name": "browser_screenshot", "arguments": {"name": "home"}},
        {"name": "browser_click", "arguments": {"ref": "e3"}},
        {"name": "browser_eval", "arguments": {"expression": "1+1"}},
    ]
    script = generate_playwright_from_trace(steps)
    assert "page.goto(" in script
    assert "https://example.com" in script
    assert "page.click(" in script
    assert "button.submit" in script
    assert "page.fill(" in script
    assert "page.wait_for_selector(" in script
    assert "expect(page.get_by_text(" in script
    assert "page.screenshot(" in script
    assert "OUTPUT_DIR" in script
    assert "data-tm-ref" in script
    assert "skipped browser_snapshot" in script
    assert "skipped browser_eval" in script
    assert "sync_playwright" in script


def test_collect_browser_trace_from_timeline_items():
    items = [
        TimelineItem(
            id="1",
            kind="user",
            body="hi",
        ),
        TimelineItem(
            id="2",
            kind="step",
            meta={
                "tool": "browser_navigate",
                "arguments": {"url": "https://a.test"},
            },
        ),
        TimelineItem(
            id="3",
            kind="step",
            meta={
                "tool": "write_file",
                "arguments": {"path": "x.md"},
            },
        ),
        {
            "kind": "step",
            "meta": {
                "tool": "browser_click",
                "arguments": {"selector": "#go"},
            },
        },
    ]
    trace = collect_browser_trace_from_timeline(items)
    assert len(trace) == 2
    assert trace[0]["name"] == "browser_navigate"
    assert trace[0]["arguments"]["url"] == "https://a.test"
    assert trace[1]["name"] == "browser_click"
    assert trace[1]["arguments"]["selector"] == "#go"


def test_e2e_from_trace_writes_script(tmp_path: Path):
    steps = [
        {"name": "browser_navigate", "arguments": {"url": "https://example.com"}},
        {"name": "browser_screenshot", "arguments": {}},
    ]
    r = e2e_from_trace({"steps": steps}, project_root=tmp_path)
    assert r["ok"] is True
    path = Path(str(r.get("path") or ""))
    assert path.is_file()
    assert path.parent.name == "e2e"
    assert path.name.startswith("generated_")
    text = path.read_text(encoding="utf-8")
    assert "page.goto(" in text
    assert "example.com" in text


def test_e2e_from_trace_uses_browser_trace_callback(tmp_path: Path):
    def supplier():
        return [
            {"name": "browser_navigate", "arguments": {"url": "https://cb.test"}},
        ]

    r = e2e_from_trace({"steps": []}, project_root=tmp_path, browser_trace=supplier)
    assert r["ok"] is True
    text = Path(str(r["path"])).read_text(encoding="utf-8")
    assert "cb.test" in text


def test_e2e_from_trace_ask_blocked(tmp_path: Path):
    assert "e2e_from_trace" in ASK_BLOCKED_TOOLS
    r = execute_tool(
        "e2e_from_trace",
        {"steps": [{"name": "browser_navigate", "arguments": {"url": "https://x"}}]},
        project_root=str(tmp_path),
        ask_mode=True,
    )
    assert r["ok"] is False
    assert "Ask" in str(r.get("error") or "")


def test_e2e_from_trace_via_execute_tool(tmp_path: Path):
    r = execute_tool(
        "e2e_from_trace",
        {
            "steps": [
                {"name": "browser_navigate", "arguments": {"url": "https://via.tools"}},
            ]
        },
        project_root=str(tmp_path),
        ask_mode=False,
    )
    assert r["ok"] is True
    assert Path(str(r["path"])).is_file()


def test_scan_stamp_artifacts(tmp_path: Path):
    stamp = "20260801_120000"
    out = tmp_path / "output" / "e2e"
    out.mkdir(parents=True)
    shot = out / f"home_{stamp}.png"
    shot.write_bytes(b"\x89PNG\r\n\x1a\nstub")
    result = out / f"result_{stamp}.json"
    result.write_text(json.dumps({"ok": True}), encoding="utf-8")
    (out / "other.png").write_bytes(b"x")
    shots, arts = _scan_stamp_artifacts(out, stamp)
    assert str(shot.resolve()) in shots
    assert str(result.resolve()) in arts
    assert all(stamp in Path(p).name for p in shots + arts)


def test_e2e_run_meta_shots_without_playwright(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Stub playwright status + subprocess so artifact scan is unit-testable."""
    import components.test_mgmt.test_mgmt_playwright as pw

    monkeypatch.setattr(
        pw,
        "playwright_status",
        lambda: {"ok": True, "tool": "e2e_status", "meta": {"installed": True}},
    )

    class _Proc:
        returncode = 0
        stdout = "ok"
        stderr = ""

    def fake_run(*_a, **_k):
        # Mimic wrapper: write stamped shot + result json using env stamp from wrapper is hard;
        # instead write files that match the stamp the runner will use — race-free by patching time.
        return _Proc()

    monkeypatch.setattr(pw.subprocess, "run", fake_run)
    monkeypatch.setattr(pw.time, "strftime", lambda _fmt: "20260801_999999")

    out = tmp_path / "output" / "e2e"
    out.mkdir(parents=True)
    stamp = "20260801_999999"
    shot = out / f"demo_{stamp}.png"
    shot.write_bytes(b"\x89PNG\r\n\x1a\nstub")
    # result json may be written by wrapper; create beforehand so scan picks it up if wrapper skipped
    result = out / f"result_{stamp}.json"
    result.write_text(
        json.dumps({"ok": True, "artifacts": [str(shot)], "shots": [str(shot)]}),
        encoding="utf-8",
    )

    r = run_playwright_e2e(
        {"script": "assert True"},
        project_root=tmp_path,
    )
    assert r["ok"] is True
    meta = r.get("meta") or {}
    assert isinstance(meta.get("shots"), list)
    assert any(str(shot.resolve()) == s or "demo_" in s for s in meta["shots"])
    assert isinstance(meta.get("artifacts"), list)


def test_timeline_e2e_from_trace_labels():
    assert default_step_title("e2e_from_trace") == "生成 E2E 脚本"
    assert tool_badge_label("e2e_from_trace") == "E2E"


def test_smoke_example_file_exists():
    root = Path(__file__).resolve().parents[1]
    example = root / "TestManagement" / "examples" / "e2e_smoke_example.py"
    assert example.is_file()
    text = example.read_text(encoding="utf-8")
    assert "example.com" in text
    assert "E2E_OUTPUT_DIR" in text
