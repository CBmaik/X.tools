#!/usr/bin/env python3
"""收集性能基线：跑回归测试并写出 benchmarks/baseline_metrics.json。"""

from __future__ import annotations

import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE_PATH = ROOT / "benchmarks" / "baseline_metrics.json"
TEMPLATE_PATH = ROOT / "benchmarks" / "baseline_metrics.template.json"

# Legacy perf tests (optional — run only when tests/ exists in the workspace).
LEGACY_PERF_TEST_FILES = (
    "tests/test_tab_switch_performance.py",
    "tests/test_file_card_click_performance.py",
    "tests/test_window_chrome_performance.py",
    "tests/test_theme_applier_scope.py",
    "tests/test_theme_scope_audit.py",
    "tests/test_mqtt_tab_theme_stale.py",
    "tests/test_performance_env.py",
    "tests/test_palette_pipeline.py",
    "tests/test_theme_refresh.py",
    "tests/test_mqtt_p0_performance.py",
    "tests/test_pick_newer_publish_snapshot.py",
    "tests/test_scroll_backfill_display_index.py",
    "tests/test_light_mqtt_form_labels.py",
    "tests/test_adaptive_runtime_tuning.py",
    "tests/test_perf_budget.py",
    "tests/test_system_metrics.py",
    "tests/test_runtime_tuning.py",
    "tests/test_log_perf_closed_loop.py",
    "tests/test_mqtt_p1_performance.py",
)


def _discover_perf_test_files() -> list[str]:
    """Return legacy perf test paths that exist on disk."""
    return [
        rel_path
        for rel_path in LEGACY_PERF_TEST_FILES
        if (ROOT / rel_path).is_file()
    ]


def _load_template() -> dict:
    if TEMPLATE_PATH.is_file():
        return json.loads(TEMPLATE_PATH.read_text(encoding="utf-8"))
    return {"schema": "xtools.perf_baseline.v1", "slo_targets_ms": {}}


def _run_pytest(test_files: list[str]) -> dict:
    if not test_files:
        message = (
            "No perf tests found under tests/. "
            "Add tests or run scripts/benchmark_*.py manually."
        )
        print(message)
        return {
            "returncode": 0,
            "stdout_tail": message,
            "stderr_tail": "",
            "passed": 0,
            "failed": 0,
            "performance_suite": "skipped",
        }

    cmd = [sys.executable, "-m", "pytest", *test_files, "-q", "--tb=no"]
    proc = subprocess.run(
        cmd,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    stdout = proc.stdout or ""
    passed = failed = 0
    import re

    m = re.search(r"(\d+)\s+passed", stdout)
    if m:
        passed = int(m.group(1))
    m_fail = re.search(r"(\d+)\s+failed", stdout)
    if m_fail:
        failed = int(m_fail.group(1))
    return {
        "returncode": proc.returncode,
        "stdout_tail": stdout.strip()[-1200:],
        "stderr_tail": (proc.stderr or "").strip()[-800:],
        "passed": passed,
        "failed": failed,
        "performance_suite": "pass" if proc.returncode == 0 else "fail",
    }


def _merge_existing_boot(payload: dict) -> None:
    if not BASELINE_PATH.is_file():
        return
    try:
        prior = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    boot = prior.get("boot")
    if isinstance(boot, dict) and boot.get("total_ms") is not None:
        payload["boot"] = boot


def _collect_mqtt_wire_snapshot() -> dict:
    """离线快照：不依赖 GUI 的 publish 队列指标占位（运行中应用可调用 observability）。"""
    try:
        from utils.observability import collect_mqtt_publish_wire_metrics

        return collect_mqtt_publish_wire_metrics()
    except Exception as exc:
        return {"error": str(exc), "aggregate": {}, "tabs": {}}


def main() -> int:
    import os

    template = _load_template()
    test_files = _discover_perf_test_files()
    pytest_result = _run_pytest(test_files)

    payload = {
        "schema": "xtools.perf_baseline.v1",
        "description": template.get("description"),
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "runtime": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "perf_profile": os.environ.get("XTOOLS_PERF_PROFILE", "").strip() or "default",
        },
        "slo_targets_ms": template.get("slo_targets_ms", {}),
        "pytest": {
            "files": test_files,
            "tests_run": pytest_result["passed"] + pytest_result["failed"],
            "failures": pytest_result["failed"],
            "returncode": pytest_result["returncode"],
            "performance_suite": pytest_result["performance_suite"],
            "stdout_tail": pytest_result["stdout_tail"],
        },
        "boot": {"total_ms": None, "segments": []},
        "mqtt_publish_wire": _collect_mqtt_wire_snapshot(),
        "notes": template.get("notes", []),
    }
    _merge_existing_boot(payload)

    BASELINE_PATH.parent.mkdir(parents=True, exist_ok=True)
    BASELINE_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Wrote {BASELINE_PATH}")
    print(pytest_result["stdout_tail"])
    return pytest_result["returncode"]


if __name__ == "__main__":
    raise SystemExit(main())
