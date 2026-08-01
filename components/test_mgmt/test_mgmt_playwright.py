"""Playwright E2E 运行时（Phase C / Wave F）：与 QWebEngine 解耦。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from components.test_mgmt.test_mgmt_project_fs import normalize_root, resolve_under_root

DEFAULT_E2E_TIMEOUT_SEC = 120
E2E_TIMEOUT_CAP_SEC = 600


def playwright_status() -> dict[str, Any]:
    try:
        import playwright  # noqa: F401

        ver = getattr(playwright, "__version__", "") or "installed"
        return {
            "ok": True,
            "tool": "e2e_status",
            "text": f"Playwright 可用（{ver}）",
            "meta": {"installed": True, "version": str(ver)},
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "tool": "e2e_status",
            "error": (
                "未安装 Playwright。请执行：pip install playwright && playwright install chromium"
            ),
            "text": "",
            "meta": {"installed": False, "detail": str(exc)},
        }


def _resolve_script(
    args: dict[str, Any],
    *,
    project_root: Path | None,
) -> tuple[str | None, str]:
    inline = str(args.get("script") or args.get("code") or "").strip()
    if inline:
        return inline, ""
    rel = str(args.get("path") or args.get("file") or "").strip()
    if not rel:
        return None, "需要 script 或 path"
    if project_root is None:
        return None, "未绑定项目根"
    target = resolve_under_root(project_root, rel)
    if target is None or not target.is_file():
        return None, f"脚本不存在或越出项目根：{rel}"
    try:
        return target.read_text(encoding="utf-8"), ""
    except OSError as exc:
        return None, str(exc)


def _indent_script(script: str, spaces: int = 4) -> str:
    pad = " " * spaces
    lines = str(script or "").replace("\r\n", "\n").split("\n")
    if not any(line.strip() for line in lines):
        return pad + "pass"
    return "\n".join(pad + line if line.strip() else pad + "pass" for line in lines)


def _scan_stamp_artifacts(out_dir: Path, stamp: str) -> tuple[list[str], list[str]]:
    """扫描本轮 stamp 对应的 png / json，返回 (shots, artifacts)。"""
    shots: list[str] = []
    artifacts: list[str] = []
    if not stamp or not out_dir.is_dir():
        return shots, artifacts
    try:
        entries = sorted(out_dir.iterdir(), key=lambda p: p.name)
    except OSError:
        return shots, artifacts
    for p in entries:
        if not p.is_file():
            continue
        if stamp not in p.name:
            continue
        abs_p = str(p.resolve())
        suf = p.suffix.lower()
        if suf == ".png":
            shots.append(abs_p)
        if suf in {".png", ".json"}:
            artifacts.append(abs_p)
    return shots, artifacts


def _merge_unique(paths: list[str], extra: list[Any] | None) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in list(paths) + list(extra or []):
        s = str(item or "").strip()
        if not s or s in seen:
            continue
        seen.add(s)
        out.append(s)
    return out


def run_playwright_e2e(
    args: dict[str, Any],
    *,
    project_root: Path | str | None,
) -> dict[str, Any]:
    """在子进程中执行用户提供的 Playwright 同步脚本。"""
    status = playwright_status()
    if not status.get("ok"):
        return {
            "ok": False,
            "tool": "e2e_run",
            "error": status.get("error") or "Playwright 不可用",
        }

    base = normalize_root(project_root)
    if base is None:
        return {"ok": False, "tool": "e2e_run", "error": "未绑定项目根"}

    script, err = _resolve_script(args, project_root=base)
    if not script:
        return {"ok": False, "tool": "e2e_run", "error": err or "缺少脚本"}

    try:
        timeout_sec = float(args.get("timeout_sec") or args.get("timeout") or DEFAULT_E2E_TIMEOUT_SEC)
    except (TypeError, ValueError):
        timeout_sec = float(DEFAULT_E2E_TIMEOUT_SEC)
    timeout_sec = max(5.0, min(timeout_sec, float(E2E_TIMEOUT_CAP_SEC)))

    out_dir = base / "output" / "e2e"
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return {"ok": False, "tool": "e2e_run", "error": f"无法创建输出目录：{exc}"}

    stamp = time.strftime("%Y%m%d_%H%M%S")
    result_json = out_dir / f"result_{stamp}.json"
    indented = _indent_script(script)
    # Injected helpers: E2E_OUTPUT_DIR / e2e_shot / best-effort failure screenshot via `page`.
    wrapper = (
        "# -*- coding: utf-8 -*-\n"
        "import json, os, traceback\n"
        "from pathlib import Path\n"
        f"OUTPUT_DIR = Path(r'''{out_dir.resolve()}''')\n"
        "OUTPUT_DIR.mkdir(parents=True, exist_ok=True)\n"
        "os.environ['E2E_OUTPUT_DIR'] = str(OUTPUT_DIR)\n"
        f"RUN_STAMP = {stamp!r}\n"
        "_RESULT = {'ok': False, 'error': '', 'artifacts': [], 'shots': []}\n"
        "\n"
        "def e2e_shot(page, name='shot'):\n"
        "    '''Save a PNG under OUTPUT_DIR; name is sanitized and stamped.'''\n"
        "    safe = ''.join(c if (c.isalnum() or c in '-_') else '_' for c in str(name or 'shot'))\n"
        "    if not safe:\n"
        "        safe = 'shot'\n"
        "    path = OUTPUT_DIR / f'{safe}_{RUN_STAMP}.png'\n"
        "    page.screenshot(path=str(path), full_page=True)\n"
        "    abs_path = str(path.resolve())\n"
        "    _RESULT.setdefault('artifacts', []).append(abs_path)\n"
        "    _RESULT.setdefault('shots', []).append(abs_path)\n"
        "    return abs_path\n"
        "\n"
        "try:\n"
        f"{indented}\n"
        "    _RESULT['ok'] = True\n"
        "except Exception as _exc:\n"
        "    _RESULT['ok'] = False\n"
        "    _RESULT['error'] = str(_exc)\n"
        "    _RESULT['traceback'] = traceback.format_exc()\n"
        "    try:\n"
        "        _page = page  # may NameError if script never bound page\n"
        "        _fp = OUTPUT_DIR / f'failure_{RUN_STAMP}.png'\n"
        "        _page.screenshot(path=str(_fp), full_page=True)\n"
        "        _abs = str(_fp.resolve())\n"
        "        _RESULT.setdefault('artifacts', []).append(_abs)\n"
        "        _RESULT.setdefault('shots', []).append(_abs)\n"
        "    except Exception:\n"
        "        pass\n"
        f"Path(r'''{result_json.resolve()}''').write_text(\n"
        "    json.dumps(_RESULT, ensure_ascii=False, indent=2), encoding='utf-8'\n"
        ")\n"
        "if not _RESULT.get('ok'):\n"
        "    raise SystemExit(1)\n"
    )

    with tempfile.NamedTemporaryFile(
        "w",
        suffix="_e2e_runner.py",
        delete=False,
        encoding="utf-8",
    ) as tmp:
        tmp.write(wrapper)
        runner_path = tmp.name

    env = dict(os.environ)
    env["E2E_OUTPUT_DIR"] = str(out_dir.resolve())
    try:
        proc = subprocess.run(
            [sys.executable, runner_path],
            cwd=str(base),
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            env=env,
        )
    except subprocess.TimeoutExpired:
        shots, artifacts = _scan_stamp_artifacts(out_dir, stamp)
        return {
            "ok": False,
            "tool": "e2e_run",
            "error": f"E2E 超时（>{int(timeout_sec)}s）",
            "path": str(out_dir.resolve()),
            "meta": {
                "output_dir": str(out_dir.resolve()),
                "stamp": stamp,
                "shots": shots,
                "artifacts": artifacts,
            },
        }
    finally:
        try:
            Path(runner_path).unlink(missing_ok=True)
        except OSError:
            pass

    payload: dict[str, Any] = {}
    if result_json.is_file():
        try:
            payload = json.loads(result_json.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            payload = {}

    ok = bool(payload.get("ok")) if payload else proc.returncode == 0
    err_text = str(payload.get("error") or "").strip()
    if not ok and not err_text:
        err_text = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()[:2000]

    scanned_shots, scanned_arts = _scan_stamp_artifacts(out_dir, stamp)
    payload_shots = payload.get("shots") if isinstance(payload.get("shots"), list) else []
    payload_arts = payload.get("artifacts") if isinstance(payload.get("artifacts"), list) else []
    shots = _merge_unique(scanned_shots, payload_shots)
    artifacts = _merge_unique(scanned_arts, payload_arts)
    # Always list result_json among artifacts when present.
    if result_json.is_file():
        artifacts = _merge_unique(artifacts, [str(result_json.resolve())])

    stdout_tail = (proc.stdout or "")[-1500:]
    text_parts = ["E2E 通过" if ok else "E2E 失败"]
    if result_json.is_file():
        text_parts.append(f"结果：`{result_json}`")
    if shots:
        text_parts.append(f"截图：{len(shots)} 张（首张 `{shots[0]}`）")
    if stdout_tail.strip():
        text_parts.append("输出：\n" + stdout_tail.strip())
    if not ok and proc.stderr and not err_text:
        text_parts.append("stderr：\n" + (proc.stderr or "")[-1500:])

    try:
        from components.test_mgmt.test_mgmt_project_fs import (
            E2E_ARTIFACT_KEEP,
            rotate_output_artifacts,
        )

        rotate_output_artifacts(out_dir, pattern="*.png", keep=E2E_ARTIFACT_KEEP)
        rotate_output_artifacts(
            out_dir, pattern="result_*.json", keep=E2E_ARTIFACT_KEEP
        )
    except Exception:
        pass

    return {
        "ok": ok,
        "tool": "e2e_run",
        "text": "\n".join(text_parts),
        "error": "" if ok else err_text,
        "path": str(result_json.resolve()) if result_json.is_file() else str(out_dir.resolve()),
        "meta": {
            "exit_code": proc.returncode,
            "output_dir": str(out_dir.resolve()),
            "result_json": str(result_json.resolve()) if result_json.is_file() else "",
            "stamp": stamp,
            "shots": shots,
            "artifacts": artifacts,
            "stderr_tail": (proc.stderr or "")[-1500:] if not ok else "",
        },
    }
