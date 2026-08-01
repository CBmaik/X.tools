"""Deterministic Playwright script generation from browser_* tool traces (Wave F)."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Iterable

from components.test_mgmt.test_mgmt_agent_tools import (
    BROWSER_TRACE_ACTION_TOOLS,
    BROWSER_TRACE_COMMENT_TOOLS,
)
from components.test_mgmt.test_mgmt_project_fs import normalize_root


def _py_str(value: Any) -> str:
    return json.dumps("" if value is None else str(value), ensure_ascii=False)


def _step_name_args(step: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(step, dict):
        name = str(step.get("name") or step.get("tool") or "").strip()
        args = step.get("arguments") if isinstance(step.get("arguments"), dict) else {}
        if not args and isinstance(step.get("args"), dict):
            args = step.get("args") or {}
        return name, dict(args)
    name = str(getattr(step, "name", "") or getattr(step, "tool", "") or "").strip()
    raw_args = getattr(step, "arguments", None)
    if not isinstance(raw_args, dict):
        raw_args = getattr(step, "args", None)
    return name, dict(raw_args) if isinstance(raw_args, dict) else {}


def _item_kind_meta(item: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(item, dict):
        kind = str(item.get("kind") or "").strip()
        meta = item.get("meta") if isinstance(item.get("meta"), dict) else {}
        return kind, dict(meta)
    kind = str(getattr(item, "kind", "") or "").strip()
    meta = getattr(item, "meta", None)
    return kind, dict(meta) if isinstance(meta, dict) else {}


def collect_browser_trace_from_timeline(
    items: Iterable[Any] | None,
    *,
    limit: int = 80,
) -> list[dict[str, Any]]:
    """从时间线 step 项收集 browser_* 调用（需 meta.tool + meta.arguments）。"""
    out: list[dict[str, Any]] = []
    for item in items or []:
        kind, meta = _item_kind_meta(item)
        if kind and kind != "step":
            continue
        tool = str(meta.get("tool") or "").strip()
        if not tool.startswith("browser_"):
            continue
        args = meta.get("arguments")
        if not isinstance(args, dict):
            args = meta.get("args") if isinstance(meta.get("args"), dict) else {}
        out.append({"name": tool, "arguments": dict(args)})
    if limit and len(out) > limit:
        return out[-limit:]
    return out


def _emit_navigate(args: dict[str, Any]) -> list[str]:
    url = str(args.get("url") or args.get("href") or "").strip()
    wait_until = str(args.get("wait_until") or "domcontentloaded").strip() or "domcontentloaded"
    if wait_until not in {"load", "domcontentloaded", "networkidle", "commit"}:
        wait_until = "domcontentloaded"
    if not url:
        return ["    # browser_navigate: missing url"]
    return [
        f"    page.goto({_py_str(url)}, wait_until={_py_str(wait_until)})",
    ]


def _selector_from_args(args: dict[str, Any]) -> tuple[str | None, str | None]:
    """返回 (css_selector, ref) — 优先 CSS。"""
    sel = str(args.get("selector") or args.get("css") or "").strip()
    ref = str(args.get("ref") or "").strip()
    if sel:
        return sel, ref or None
    if ref:
        return None, ref
    return None, None


def _emit_click(args: dict[str, Any]) -> list[str]:
    sel, ref = _selector_from_args(args)
    if sel:
        return [f"    page.click({_py_str(sel)})"]
    if ref:
        loc = f'[data-tm-ref="{ref}"]'
        return [
            f"    # browser_click ref={ref!r}（宿主 snapshot ref，Playwright 页可能无此属性）",
            f"    page.locator({_py_str(loc)}).click()",
        ]
    return ["    # browser_click: missing selector/ref"]


def _emit_type(args: dict[str, Any]) -> list[str]:
    sel, ref = _selector_from_args(args)
    text = args.get("text")
    if text is None:
        text = args.get("value")
    text_s = "" if text is None else str(text)
    if sel:
        return [f"    page.fill({_py_str(sel)}, {_py_str(text_s)})"]
    if ref:
        loc = f'[data-tm-ref="{ref}"]'
        return [
            f"    # browser_type ref={ref!r}",
            f"    page.locator({_py_str(loc)}).fill({_py_str(text_s)})",
        ]
    return ["    # browser_type: missing selector/ref"]


def _emit_wait(args: dict[str, Any]) -> list[str]:
    state = str(args.get("state") or "visible").strip().lower() or "visible"
    try:
        timeout_ms = int(args.get("timeout_ms") or args.get("timeout") or 10000)
    except (TypeError, ValueError):
        timeout_ms = 10000
    timeout_ms = max(100, min(timeout_ms, 120_000))
    text = str(args.get("text") or "").strip()
    sel, ref = _selector_from_args(args)

    if state == "text" or (text and not sel and not ref):
        if not text:
            return ["    # browser_wait state=text: missing text"]
        return [
            f"    expect(page.get_by_text({_py_str(text)})).to_be_visible(timeout={timeout_ms})",
        ]

    target = sel
    if not target and ref:
        target = f'[data-tm-ref="{ref}"]'
        prefix = [f"    # browser_wait ref={ref!r}"]
    else:
        prefix = []
    if not target:
        return ["    # browser_wait: missing selector/ref/text"]

    if state == "hidden":
        return prefix + [
            f"    page.wait_for_selector({_py_str(target)}, state='hidden', timeout={timeout_ms})",
        ]
    # visible / default
    return prefix + [
        f"    page.wait_for_selector({_py_str(target)}, state='visible', timeout={timeout_ms})",
    ]


def _emit_screenshot(args: dict[str, Any], *, index: int) -> list[str]:
    name = str(args.get("name") or args.get("filename") or f"trace_shot_{index}").strip()
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in name) or f"trace_shot_{index}"
    return [
        f"    page.screenshot(path=str(OUTPUT_DIR / {_py_str(safe + '.png')}), full_page=True)",
    ]


def generate_playwright_from_trace(steps: list[Any] | None) -> str:
    """将 browser_* 步骤列表转为可被 e2e_run 执行的同步 Playwright 脚本。"""
    lines: list[str] = [
        "# -*- coding: utf-8 -*-",
        "# Generated by e2e_from_trace — deterministic from browser_* trace",
        "from playwright.sync_api import sync_playwright, expect",
        "import os",
        "from pathlib import Path",
        "",
        "OUTPUT_DIR = Path(os.environ.get('E2E_OUTPUT_DIR') or 'output/e2e')",
        "OUTPUT_DIR.mkdir(parents=True, exist_ok=True)",
        "",
        "with sync_playwright() as p:",
        "    browser = p.chromium.launch(headless=True)",
        "    page = browser.new_page()",
    ]
    shot_i = 0
    for raw in steps or []:
        name, args = _step_name_args(raw)
        if not name:
            continue
        if name == "browser_navigate":
            lines.extend(_emit_navigate(args))
        elif name == "browser_click":
            lines.extend(_emit_click(args))
        elif name == "browser_type":
            lines.extend(_emit_type(args))
        elif name == "browser_wait":
            lines.extend(_emit_wait(args))
        elif name == "browser_screenshot":
            shot_i += 1
            lines.extend(_emit_screenshot(args, index=shot_i))
        elif name in BROWSER_TRACE_COMMENT_TOOLS:
            lines.append(f"    # skipped {name} (exploration-only / not portable to Playwright)")
        elif name.startswith("browser_"):
            lines.append(f"    # skipped unknown browser tool: {name}")
        else:
            lines.append(f"    # skipped non-browser step: {name}")
    lines.append("    browser.close()")
    lines.append("")
    return "\n".join(lines)


def e2e_from_trace(
    args: dict[str, Any] | None,
    *,
    project_root: Path | str | None,
    browser_trace: Any | None = None,
) -> dict[str, Any]:
    """根据 steps（或 host 注入的 browser_trace）生成 Playwright 脚本并写入 output/e2e。"""
    payload = args if isinstance(args, dict) else {}
    base = normalize_root(project_root)
    if base is None:
        return {"ok": False, "tool": "e2e_from_trace", "error": "未绑定项目根"}

    steps = payload.get("steps")
    if not isinstance(steps, list) or not steps:
        supplier = browser_trace
        if callable(supplier):
            try:
                supplied = supplier()
            except Exception as exc:  # noqa: BLE001
                return {
                    "ok": False,
                    "tool": "e2e_from_trace",
                    "error": f"无法从会话收集 browser_* 轨迹：{exc}",
                }
            steps = supplied if isinstance(supplied, list) else []
        elif isinstance(supplier, list):
            steps = supplier

    if not isinstance(steps, list) or not steps:
        return {
            "ok": False,
            "tool": "e2e_from_trace",
            "error": "缺少 steps；请传入 browser_* 调用列表，或先在本会话用 browser_* 探索后再调用",
        }

    script = generate_playwright_from_trace(steps)
    out_dir = base / "output" / "e2e"
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return {"ok": False, "tool": "e2e_from_trace", "error": f"无法创建输出目录：{exc}"}

    stamp = time.strftime("%Y%m%d_%H%M%S")
    path = out_dir / f"generated_{stamp}.py"
    try:
        path.write_text(script, encoding="utf-8")
    except OSError as exc:
        return {"ok": False, "tool": "e2e_from_trace", "error": f"写入失败：{exc}"}
    try:
        from components.test_mgmt.test_mgmt_project_fs import (
            E2E_ARTIFACT_KEEP,
            rotate_output_artifacts,
        )

        rotate_output_artifacts(
            out_dir, pattern="generated_*.py", keep=E2E_ARTIFACT_KEEP
        )
    except Exception:
        pass

    preview = script if len(script) <= 2500 else script[:2500].rstrip() + "\n…（已截断）"
    return {
        "ok": True,
        "tool": "e2e_from_trace",
        "path": str(path.resolve()),
        "text": f"已生成 Playwright 脚本 → `{path.resolve()}`\n\n```python\n{preview}\n```",
        "meta": {
            "steps": len(steps),
            "stamp": stamp,
            "preview": preview,
            "output_dir": str(out_dir.resolve()),
        },
    }
