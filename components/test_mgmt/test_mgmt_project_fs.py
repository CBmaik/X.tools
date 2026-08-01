"""测试管理：项目目录沙箱读写（仅允许项目根下）。"""

from __future__ import annotations

import fnmatch
import json
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from components.test_mgmt.test_mgmt_attachment_extract import (
    extract_attachments,
    truncate_text,
)

# Diff / UI 展示可截断；还原与 Accept 必须读磁盘全文。
DISPLAY_TEXT_LIMIT = 16_000
STAGED_DIR_NAME = ".test_mgmt/staged"
BROWSER_ARTIFACT_KEEP = 20
E2E_ARTIFACT_KEEP = 30


def rotate_output_artifacts(
    directory: Path | str,
    *,
    pattern: str = "*.png",
    keep: int = BROWSER_ARTIFACT_KEEP,
) -> int:
    """删除目录内按 mtime 最旧的匹配文件，保留最近 keep 个。返回删除数。"""
    root = Path(directory)
    if not root.is_dir():
        return 0
    keep_n = max(0, int(keep))
    try:
        files = sorted(
            (p for p in root.glob(pattern) if p.is_file()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
    except OSError:
        return 0
    removed = 0
    for path in files[keep_n:]:
        try:
            path.unlink(missing_ok=True)
            removed += 1
        except OSError:
            pass
    return removed

_SKIP_DIR_NAMES = {
    ".git",
    ".svn",
    ".hg",
    ".idea",
    ".vscode",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
    "dist",
    "build",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "Target",
    "target",
}

_TEXT_EXTS = {
    ".md",
    ".txt",
    ".csv",
    ".json",
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".html",
    ".css",
    ".yml",
    ".yaml",
    ".toml",
    ".ini",
    ".cfg",
    ".xml",
    ".log",
    ".rst",
    ".sql",
    ".sh",
    ".bat",
    ".ps1",
    ".java",
    ".go",
    ".rs",
    ".kt",
    ".swift",
    ".c",
    ".h",
    ".cpp",
    ".hpp",
}

_DOC_EXTS = {".docx", ".pdf", ".xlsx", ".xls", ".doc"}

DEFAULT_MAX_DEPTH = 3
DEFAULT_MAX_ENTRIES = 200
DEFAULT_MAX_CHARS = 20_000
DEFAULT_MAX_TOTAL_CHARS = 60_000
DEFAULT_MAX_READ_FILES = 6
DEFAULT_MAX_LIST_FILES = 100


@dataclass
class ReadResult:
    rel_path: str
    ok: bool
    text: str = ""
    error: str = ""
    truncated: bool = False
    kind: str = "file"
    total_lines: int = 0
    offset: int = 0
    limit: int | None = None


def normalize_root(path: str | Path | None) -> Path | None:
    """必须是已存在的目录。"""
    raw = str(path or "").strip()
    if not raw:
        return None
    try:
        root = Path(raw).expanduser().resolve()
    except OSError:
        return None
    if not root.is_dir():
        return None
    return root


def resolve_under_root(root: Path | str, rel_or_abs: str | Path) -> Path | None:
    """解析路径并禁止逃逸项目根。"""
    base = normalize_root(root)
    if base is None:
        return None
    raw = str(rel_or_abs or "").strip()
    if not raw:
        return None
    # 拒绝显式 .. 段（在 resolve 前拦截 Windows/Unix 混写）
    parts = Path(raw.replace("\\", "/")).parts
    if ".." in parts:
        return None
    try:
        candidate = Path(raw).expanduser()
        if not candidate.is_absolute():
            candidate = (base / candidate).resolve()
        else:
            candidate = candidate.resolve()
    except OSError:
        return None
    try:
        candidate.relative_to(base)
    except ValueError:
        return None
    return candidate


def _rel_str(root: Path, path: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


# root path → (mtime, summary)；根目录 mtime 变化时失效
_TREE_SUMMARY_CACHE: dict[str, tuple[float, int, int, str]] = {}


def build_tree_summary(
    root: Path | str,
    *,
    max_depth: int = DEFAULT_MAX_DEPTH,
    max_entries: int = DEFAULT_MAX_ENTRIES,
) -> str:
    """生成有界目录树文本（按根目录 mtime 缓存）。"""
    base = normalize_root(root)
    if base is None:
        return ""
    try:
        key = str(base.resolve())
        mtime = float(base.stat().st_mtime)
    except OSError:
        key = str(base)
        mtime = -1.0
    cached = _TREE_SUMMARY_CACHE.get(key)
    if (
        cached is not None
        and cached[0] == mtime
        and cached[1] == int(max_depth)
        and cached[2] == int(max_entries)
    ):
        return cached[3]

    lines: list[str] = [f"{base.name}/"]
    count = 0
    truncated = False

    def walk(dir_path: Path, prefix: str, depth: int) -> None:
        nonlocal count, truncated
        if truncated or depth > max_depth:
            return
        try:
            entries = sorted(
                dir_path.iterdir(),
                key=lambda p: (not p.is_dir(), p.name.lower()),
            )
        except OSError:
            return
        visible: list[Path] = []
        for entry in entries:
            if entry.name.startswith(".") and entry.name not in {".env.example"}:
                if entry.name in _SKIP_DIR_NAMES or entry.name.startswith("."):
                    if entry.is_dir() and entry.name in _SKIP_DIR_NAMES:
                        continue
                    if entry.is_dir() and entry.name.startswith("."):
                        continue
            if entry.is_dir() and entry.name in _SKIP_DIR_NAMES:
                continue
            visible.append(entry)

        for i, entry in enumerate(visible):
            if count >= max_entries:
                truncated = True
                lines.append(f"{prefix}…（目录已截断）")
                return
            is_last = i == len(visible) - 1
            branch = "└── " if is_last else "├── "
            name = entry.name + ("/" if entry.is_dir() else "")
            lines.append(f"{prefix}{branch}{name}")
            count += 1
            if entry.is_dir() and depth < max_depth:
                extension = "    " if is_last else "│   "
                walk(entry, prefix + extension, depth + 1)

    walk(base, "", 1)
    summary = "\n".join(lines)
    _TREE_SUMMARY_CACHE[key] = (mtime, int(max_depth), int(max_entries), summary)
    return summary


def _iter_project_files(base: Path):
    """遍历项目文件，walk 时跳过 _SKIP_DIR_NAMES / 点目录。"""
    import os

    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [
            d
            for d in dirnames
            if d not in _SKIP_DIR_NAMES and not str(d).startswith(".")
        ]
        for name in filenames:
            yield Path(dirpath) / name


def list_files(
    root: Path | str,
    pattern: str = "**/*",
    *,
    max_files: int = DEFAULT_MAX_LIST_FILES,
) -> list[str]:
    """相对路径列表（仅文件）。"""
    base = normalize_root(root)
    if base is None:
        return []
    pat = str(pattern or "**/*").strip() or "**/*"
    out: list[str] = []
    try:
        for path in sorted(_iter_project_files(base)):
            if not path.is_file():
                continue
            rel = _rel_str(base, path)
            if pat not in {"**/*", "*"}:
                if not (
                    fnmatch.fnmatch(rel, pat)
                    or fnmatch.fnmatch(path.name, pat)
                    or fnmatch.fnmatch(rel, "**/" + pat.lstrip("*/"))
                ):
                    continue
            out.append(rel)
            if len(out) >= max_files:
                break
    except OSError:
        return out
    return out


# 兼容旧私有名（实现见 attachment_extract.truncate_text）
_truncate = truncate_text


def read_project_file(
    root: Path | str,
    rel: str,
    *,
    max_chars: int = DEFAULT_MAX_CHARS,
    offset: int | None = None,
    limit: int | None = None,
) -> ReadResult:
    """沙箱内读取单文件正文。

    offset/limit 按 1-based 行号切片（仅文本文件）；文档类忽略行切片。
    """
    base = normalize_root(root)
    if base is None:
        return ReadResult(rel_path=str(rel or ""), ok=False, error="项目根无效")
    target = resolve_under_root(base, rel)
    if target is None:
        return ReadResult(rel_path=str(rel or ""), ok=False, error="路径非法或越出项目根")
    rel_path = _rel_str(base, target) if target else str(rel)
    overlay = get_staged_overlay_text(base, rel)
    if overlay is not None:
        # 待审阅 overlay：按文本切片返回，即使目标尚未落盘
        lines = overlay.splitlines(keepends=True)
        total_lines = len(lines)
        line_offset = max(1, int(offset)) if offset is not None else None
        line_limit = max(1, int(limit)) if limit is not None else None
        if line_offset is not None:
            start = max(0, line_offset - 1)
            end = start + (line_limit if line_limit is not None else total_lines)
            sliced = lines[start:end]
            slice_offset = start + 1
            numbered = []
            for i, line in enumerate(sliced, start=slice_offset):
                numbered.append(f"{i:>6}|{line.rstrip(chr(10) + chr(13))}")
            text_body = "\n".join(numbered)
            text, truncated = _truncate(text_body, max_chars)
            more = end < total_lines
            return ReadResult(
                rel_path=rel_path,
                ok=True,
                text=text,
                truncated=truncated or more,
                kind="text",
                total_lines=total_lines,
                offset=slice_offset,
                limit=len(sliced),
            )
        text, truncated = _truncate(overlay, max_chars)
        return ReadResult(
            rel_path=rel_path,
            ok=True,
            text=text,
            truncated=truncated,
            kind="text",
            total_lines=total_lines,
        )
    if not target.is_file():
        return ReadResult(
            rel_path=rel_path if target.exists() else str(rel),
            ok=False,
            error="不是文件或不存在",
        )
    rel_path = _rel_str(base, target)
    ext = target.suffix.lower()

    line_offset = max(1, int(offset)) if offset is not None else None
    line_limit = max(1, int(limit)) if limit is not None else None

    if ext in _DOC_EXTS:
        results = extract_attachments([str(target)], max_chars_per_file=max_chars)
        if not results:
            return ReadResult(rel_path=rel_path, ok=False, error="文档提取失败", kind="doc")
        item = results[0]
        if not item.ok:
            return ReadResult(
                rel_path=rel_path,
                ok=False,
                error=item.error or "文档提取失败",
                kind=item.kind or "doc",
            )
        text, truncated = _truncate(item.text, max_chars)
        return ReadResult(
            rel_path=rel_path,
            ok=True,
            text=text,
            truncated=truncated or item.truncated,
            kind=item.kind or "doc",
        )

    # 文本 / 未知扩展尝试 utf-8
    try:
        raw = target.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return ReadResult(rel_path=rel_path, ok=False, error=str(exc), kind="text")
    if "\x00" in raw[:2000] and ext not in _TEXT_EXTS and ext != "":
        return ReadResult(
            rel_path=rel_path,
            ok=False,
            error="二进制文件，跳过",
            kind="binary",
        )
    lines = raw.splitlines(keepends=True)
    total_lines = len(lines)
    if line_offset is not None:
        start = max(0, line_offset - 1)
        end = start + (line_limit if line_limit is not None else total_lines)
        sliced = lines[start:end]
        slice_offset = start + 1
        numbered = []
        for i, line in enumerate(sliced, start=slice_offset):
            numbered.append(f"{i:>6}|{line.rstrip(chr(10) + chr(13))}")
        text_body = "\n".join(numbered)
        text, truncated = _truncate(text_body, max_chars)
        more = end < total_lines
        return ReadResult(
            rel_path=rel_path,
            ok=True,
            text=text,
            truncated=truncated or more,
            kind="text",
            total_lines=total_lines,
            offset=slice_offset,
            limit=len(sliced),
        )
    text, truncated = _truncate(raw, max_chars)
    return ReadResult(
        rel_path=rel_path,
        ok=True,
        text=text,
        truncated=truncated,
        kind="text",
        total_lines=total_lines,
    )


def ensure_dir_under_root(root: Path | str, rel: str | Path) -> Path | None:
    """在项目根下创建目录（含父级）；返回绝对路径。"""
    base = normalize_root(root)
    if base is None:
        return None
    target = resolve_under_root(base, rel)
    if target is None:
        return None
    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError:
        return None
    if not target.is_dir():
        return None
    return target


def write_project_text(
    root: Path | str,
    rel: str | Path,
    content: str,
    *,
    overwrite: bool = True,
) -> tuple[str | None, str]:
    """沙箱内写入文本文件。返回 (abs_path, error)。"""
    base = normalize_root(root)
    if base is None:
        return None, "项目根无效"
    target = resolve_under_root(base, rel)
    if target is None:
        return None, "路径非法或越出项目根"
    if target.exists() and target.is_dir():
        return None, "目标是目录，不能写入文件"
    if target.exists() and not overwrite:
        return None, "文件已存在且不允许覆盖"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(str(content if content is not None else ""), encoding="utf-8")
    except OSError as exc:
        return None, str(exc)
    return str(target.resolve()), ""


def _staged_root(base: Path) -> Path:
    return base / ".test_mgmt" / "staged"


def _stage_index_path(base: Path) -> Path:
    return _staged_root(base) / "index.json"


def _load_stage_index(base: Path) -> dict[str, str]:
    path = _stage_index_path(base)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    out: dict[str, str] = {}
    for key, value in data.items():
        if isinstance(key, str) and isinstance(value, str) and key and value:
            out[key] = value
    return out


def _save_stage_index(base: Path, index: dict[str, str]) -> None:
    root = _staged_root(base)
    root.mkdir(parents=True, exist_ok=True)
    path = _stage_index_path(base)
    path.write_text(
        json.dumps(index, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _stage_entry_dir(base: Path, stage_id: str) -> Path:
    return _staged_root(base) / str(stage_id)


def _truncate_for_display(text: str, limit: int = DISPLAY_TEXT_LIMIT) -> str:
    raw = str(text if text is not None else "")
    if len(raw) <= limit:
        return raw
    return raw[:limit]


def _read_effective_text(base: Path, rel_posix: str, target: Path) -> tuple[str, bool]:
    """读取当前生效正文：优先 staged overlay，否则磁盘。返回 (text, target_existed)。"""
    index = _load_stage_index(base)
    stage_id = index.get(rel_posix)
    if stage_id:
        content_path = _stage_entry_dir(base, stage_id) / "content"
        if content_path.is_file():
            try:
                return content_path.read_text(encoding="utf-8"), target.is_file()
            except OSError:
                pass
    if target.is_file():
        try:
            return target.read_text(encoding="utf-8"), True
        except OSError:
            return "", True
    return "", False


def get_staged_overlay_text(root: Path | str, rel: str | Path) -> str | None:
    """若 rel 有待审阅 staged 内容则返回全文，否则 None。"""
    base = normalize_root(root)
    if base is None:
        return None
    target = resolve_under_root(base, rel)
    if target is None:
        return None
    rel_posix = _rel_str(base, target)
    index = _load_stage_index(base)
    stage_id = index.get(rel_posix)
    if not stage_id:
        return None
    content_path = _stage_entry_dir(base, stage_id) / "content"
    if not content_path.is_file():
        return None
    try:
        return content_path.read_text(encoding="utf-8")
    except OSError:
        return None


def stage_project_text(
    root: Path | str,
    rel: str | Path,
    content: str,
    *,
    overwrite: bool = True,
    append: bool = False,
) -> tuple[str | None, str, dict[str, Any]]:
    """将写入暂存到 .test_mgmt/staged/，不改目标文件。返回 (intended_abs, error, meta)。"""
    meta: dict[str, Any] = {
        "prev_text": "",
        "new_text": "",
        "stage_id": "",
        "is_new": False,
        "pending_review": True,
        "rel_path": "",
        "bytes": 0,
        "appended": False,
    }
    base = normalize_root(root)
    if base is None:
        return None, "项目根无效", meta
    target = resolve_under_root(base, rel)
    if target is None:
        return None, "路径非法或越出项目根", meta
    if target.exists() and target.is_dir():
        return None, "目标是目录，不能写入文件", meta
    rel_posix = _rel_str(base, target)
    meta["rel_path"] = rel_posix
    prev, _target_existed = _read_effective_text(base, rel_posix, target)
    has_effective = target.is_file() or get_staged_overlay_text(base, rel_posix) is not None
    if has_effective and not overwrite and not append:
        return None, "文件已存在且不允许覆盖", meta

    chunk = str(content if content is not None else "")
    if append:
        new_text = prev + chunk
        meta["appended"] = True
    else:
        new_text = chunk
    stage_id = uuid.uuid4().hex
    entry = _stage_entry_dir(base, stage_id)
    is_new = not target.is_file()
    try:
        entry.mkdir(parents=True, exist_ok=True)
        (entry / "content").write_text(new_text, encoding="utf-8")
        (entry / "prev").write_text(prev, encoding="utf-8")
        (entry / "meta.json").write_text(
            json.dumps(
                {
                    "rel_path": rel_posix,
                    "is_new": is_new,
                    "target_existed": bool(target.is_file()),
                    "appended": bool(append),
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    except OSError as exc:
        return None, str(exc), meta

    index = _load_stage_index(base)
    index[rel_posix] = stage_id
    try:
        _save_stage_index(base, index)
    except OSError as exc:
        return None, str(exc), meta

    meta.update(
        {
            "stage_id": stage_id,
            "is_new": is_new,
            "pending_review": True,
            "prev_text": _truncate_for_display(prev),
            "new_text": _truncate_for_display(new_text),
            "bytes": len(new_text.encode("utf-8")),
            "staged_path": str((entry / "content").resolve()),
        }
    )
    return str(target.resolve()), "", meta


def commit_staged_write(
    root: Path | str,
    stage_id: str,
) -> tuple[str | None, str]:
    """Accept：将 staged 全文写入目标路径并清理该 stage。"""
    base = normalize_root(root)
    if base is None:
        return None, "项目根无效"
    sid = str(stage_id or "").strip()
    if not sid:
        return None, "缺少 stage_id"
    entry = _stage_entry_dir(base, sid)
    meta_path = entry / "meta.json"
    content_path = entry / "content"
    if not content_path.is_file() or not meta_path.is_file():
        return None, "暂存不存在或已清理"
    try:
        info = json.loads(meta_path.read_text(encoding="utf-8"))
        new_text = content_path.read_text(encoding="utf-8")
    except (OSError, json.JSONDecodeError) as exc:
        return None, str(exc)
    rel_posix = str(info.get("rel_path") or "").strip()
    if not rel_posix:
        return None, "暂存缺少路径"
    abs_path, err = write_project_text(base, rel_posix, new_text, overwrite=True)
    if abs_path is None:
        return None, err or "写入失败"
    _cleanup_stage_entry(base, sid, rel_posix)
    return abs_path, ""


def reject_staged_write(
    root: Path | str,
    stage_id: str,
) -> tuple[str | None, str, dict[str, Any]]:
    """Reject：丢弃 staged；若目标曾被误写则按 is_new 删除或用 prev 还原。

    真暂存模式下目标通常未改：新建确保不存在；修改保持原文件。
    返回 (abs_or_rel_hint, error, info)。
    """
    info: dict[str, Any] = {"is_new": False, "rel_path": "", "action": "discard"}
    base = normalize_root(root)
    if base is None:
        return None, "项目根无效", info
    sid = str(stage_id or "").strip()
    if not sid:
        return None, "缺少 stage_id", info
    entry = _stage_entry_dir(base, sid)
    meta_path = entry / "meta.json"
    prev_path = entry / "prev"
    if not meta_path.is_file():
        return None, "暂存不存在或已清理", info
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        prev_text = (
            prev_path.read_text(encoding="utf-8") if prev_path.is_file() else ""
        )
    except (OSError, json.JSONDecodeError) as exc:
        return None, str(exc), info
    rel_posix = str(meta.get("rel_path") or "").strip()
    is_new = bool(meta.get("is_new"))
    info.update({"is_new": is_new, "rel_path": rel_posix})
    if not rel_posix:
        _cleanup_stage_entry(base, sid, "")
        return None, "暂存缺少路径", info

    target = resolve_under_root(base, rel_posix)
    if target is None:
        _cleanup_stage_entry(base, sid, rel_posix)
        return None, "路径非法或越出项目根", info

    # 若 index 仍指向本 stage，清 overlay；否则仅删本 entry
    index = _load_stage_index(base)
    if index.get(rel_posix) == sid:
        # 回退到更早 stage（若有）不在此实现；清当前 overlay
        index.pop(rel_posix, None)
        try:
            _save_stage_index(base, index)
        except OSError:
            pass

    if is_new:
        if target.is_file():
            try:
                target.unlink()
            except OSError as exc:
                return None, str(exc), info
        info["action"] = "deleted"
        _remove_stage_dir(entry)
        return str(target.resolve()), "", info

    # 修改：目标应仍是旧内容；若被改过则用 prev 全文还原
    if target.is_file() or prev_text:
        abs_path, err = write_project_text(base, rel_posix, prev_text, overwrite=True)
        if abs_path is None:
            return None, err or "还原失败", info
        info["action"] = "restored"
        _remove_stage_dir(entry)
        return abs_path, "", info

    _remove_stage_dir(entry)
    return str(target.resolve()), "", info


def _remove_stage_dir(entry: Path) -> None:
    import shutil

    try:
        if entry.is_dir():
            shutil.rmtree(entry, ignore_errors=True)
    except OSError:
        pass


def _cleanup_stage_entry(base: Path, stage_id: str, rel_posix: str) -> None:
    if rel_posix:
        index = _load_stage_index(base)
        if index.get(rel_posix) == stage_id:
            index.pop(rel_posix, None)
            try:
                _save_stage_index(base, index)
            except OSError:
                pass
    _remove_stage_dir(_stage_entry_dir(base, stage_id))


def load_staged_meta(root: Path | str, stage_id: str) -> dict[str, Any] | None:
    """读取 stage 元数据（不含全文）。"""
    base = normalize_root(root)
    if base is None:
        return None
    sid = str(stage_id or "").strip()
    if not sid:
        return None
    meta_path = _stage_entry_dir(base, sid) / "meta.json"
    if not meta_path.is_file():
        return None
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def grep_project(
    root: Path | str,
    pattern: str,
    *,
    glob: str | None = None,
    path: str | None = None,
    case_insensitive: bool = False,
    max_matches: int = 50,
) -> tuple[list[dict[str, Any]], str]:
    """项目内内容搜索。返回 (matches, error)。match: {path,line,text}。"""
    import re as _re

    base = normalize_root(root)
    if base is None:
        return [], "项目根无效"
    pat = str(pattern or "")
    if not pat:
        return [], "缺少 pattern"
    try:
        flags = _re.IGNORECASE if case_insensitive else 0
        cre = _re.compile(pat, flags)
    except _re.error as exc:
        return [], f"正则无效: {exc}"

    search_root = base
    if path:
        scoped = resolve_under_root(base, path)
        if scoped is None:
            return [], "path 非法或越出项目根"
        search_root = scoped

    glob_pat = str(glob or "").strip() or None
    limit = max(1, min(int(max_matches), 200))
    matches: list[dict[str, Any]] = []

    def _iter_files():
        if search_root.is_file():
            yield search_root
            return
        if search_root.is_dir():
            import os

            for dirpath, dirnames, filenames in os.walk(search_root):
                dirnames[:] = [
                    d
                    for d in dirnames
                    if d not in _SKIP_DIR_NAMES and not str(d).startswith(".")
                ]
                for name in filenames:
                    yield Path(dirpath) / name

    for file_path in _iter_files():
        if not file_path.is_file():
            continue
        rel = _rel_str(base, file_path)
        if glob_pat:
            if not (
                fnmatch.fnmatch(rel, glob_pat)
                or fnmatch.fnmatch(file_path.name, glob_pat)
                or fnmatch.fnmatch(rel, "**/" + glob_pat.lstrip("*/"))
            ):
                continue
        ext = file_path.suffix.lower()
        if ext in _DOC_EXTS:
            continue
        try:
            raw = file_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if "\x00" in raw[:2000]:
            continue
        for i, line in enumerate(raw.splitlines(), start=1):
            if cre.search(line):
                matches.append(
                    {
                        "path": rel,
                        "line": i,
                        "text": line[:240] + ("…" if len(line) > 240 else ""),
                    }
                )
                if len(matches) >= limit:
                    return matches, ""
    return matches, ""


def search_replace_project(
    root: Path | str,
    rel: str | Path,
    old_string: str,
    new_string: str,
    *,
    replace_all: bool = False,
) -> tuple[str | None, str, dict]:
    """局部替换并暂存（不立即改目标）。返回 (abs_path, error, meta)。"""
    base = normalize_root(root)
    meta: dict = {
        "replacements": 0,
        "prev_text": "",
        "new_text": "",
        "stage_id": "",
        "is_new": False,
        "pending_review": True,
        "rel_path": "",
    }
    if base is None:
        return None, "项目根无效", meta
    old = str(old_string if old_string is not None else "")
    new = str(new_string if new_string is not None else "")
    if not old:
        return None, "old_string 不能为空", meta
    target = resolve_under_root(base, rel)
    if target is None:
        return None, "路径非法或越出项目根", meta
    rel_posix = _rel_str(base, target)
    meta["rel_path"] = rel_posix
    prev, _ = _read_effective_text(base, rel_posix, target)
    if not target.is_file() and get_staged_overlay_text(base, rel_posix) is None:
        return None, "文件不存在", meta
    count = prev.count(old)
    if count == 0:
        return None, "未找到 old_string 匹配", meta
    if not replace_all and count > 1:
        return None, f"old_string 匹配 {count} 处，请扩大上下文或设 replace_all=true", meta
    if replace_all:
        updated = prev.replace(old, new)
        replacements = count
    else:
        updated = prev.replace(old, new, 1)
        replacements = 1

    abs_path, err, stage_meta = stage_project_text(
        base, rel_posix, updated, overwrite=True
    )
    if abs_path is None:
        return None, err or "暂存失败", meta
    meta = {
        "replacements": replacements,
        "prev_text": stage_meta.get("prev_text", _truncate_for_display(prev)),
        "new_text": stage_meta.get("new_text", _truncate_for_display(updated)),
        "stage_id": stage_meta.get("stage_id", ""),
        "is_new": bool(stage_meta.get("is_new")),
        "pending_review": True,
        "rel_path": rel_posix,
        "staged_path": stage_meta.get("staged_path", ""),
        "bytes": stage_meta.get("bytes", 0),
    }
    return abs_path, "", meta


def delete_project_file(root: Path | str, rel: str | Path) -> tuple[str | None, str]:
    """删除项目内文件（拒目录）。返回 (abs_path, error)。"""
    base = normalize_root(root)
    if base is None:
        return None, "项目根无效"
    target = resolve_under_root(base, rel)
    if target is None:
        return None, "路径非法或越出项目根"
    if not target.exists():
        return None, "文件不存在"
    if target.is_dir():
        return None, "拒绝删除目录，仅允许删除文件"
    if not target.is_file():
        return None, "不是普通文件"
    try:
        abs_path = str(target.resolve())
        target.unlink()
    except OSError as exc:
        return None, str(exc)
    return abs_path, ""


def move_project_file(
    root: Path | str,
    src: str | Path,
    dest: str | Path,
) -> tuple[str | None, str]:
    """移动/重命名文件。返回 (abs_dest, error)。"""
    import shutil

    base = normalize_root(root)
    if base is None:
        return None, "项目根无效"
    source = resolve_under_root(base, src)
    target = resolve_under_root(base, dest)
    if source is None or target is None:
        return None, "路径非法或越出项目根"
    if not source.is_file():
        return None, "源不是文件或不存在"
    if target.exists():
        return None, "目标已存在"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(target))
    except OSError as exc:
        return None, str(exc)
    return str(target.resolve()), ""


def copy_project_file(
    root: Path | str,
    src: str | Path,
    dest: str | Path,
) -> tuple[str | None, str]:
    """复制文件。返回 (abs_dest, error)。"""
    import shutil

    base = normalize_root(root)
    if base is None:
        return None, "项目根无效"
    source = resolve_under_root(base, src)
    target = resolve_under_root(base, dest)
    if source is None or target is None:
        return None, "路径非法或越出项目根"
    if not source.is_file():
        return None, "源不是文件或不存在"
    if target.exists():
        return None, "目标已存在"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(source), str(target))
    except OSError as exc:
        return None, str(exc)
    return str(target.resolve()), ""


def write_project_workbook(
    root: Path | str,
    rel: str | Path,
    sheets: list[dict],
    *,
    overwrite: bool = True,
) -> tuple[str | None, str]:
    """沙箱内写入 xlsx。sheets: [{name, rows: [[cell,...],...]}, ...]。"""
    base = normalize_root(root)
    if base is None:
        return None, "项目根无效"
    raw_rel = str(rel or "").strip().replace("\\", "/")
    if not raw_rel:
        return None, "未指定路径"
    if not raw_rel.lower().endswith(".xlsx"):
        raw_rel = f"{raw_rel}.xlsx"
    target = resolve_under_root(base, raw_rel)
    if target is None:
        return None, "路径非法或越出项目根"
    if target.exists() and target.is_dir():
        return None, "目标是目录，不能写入文件"
    if target.exists() and not overwrite:
        return None, "文件已存在且不允许覆盖"
    if not isinstance(sheets, list) or not sheets:
        return None, "sheets 不能为空"

    try:
        from openpyxl import Workbook
    except Exception as exc:  # noqa: BLE001
        return None, f"无法加载 openpyxl：{exc}"

    wb = Workbook()
    # 删除默认表，按 sheets 重建
    default = wb.active
    wb.remove(default)
    for idx, sheet in enumerate(sheets):
        if not isinstance(sheet, dict):
            continue
        name = str(sheet.get("name") or f"Sheet{idx + 1}").strip() or f"Sheet{idx + 1}"
        # Excel sheet name max 31
        name = name[:31]
        rows = sheet.get("rows")
        if not isinstance(rows, list):
            rows = []
        ws = wb.create_sheet(title=name)
        for r_i, row in enumerate(rows, start=1):
            if not isinstance(row, (list, tuple)):
                ws.cell(row=r_i, column=1, value=str(row))
                continue
            for c_i, cell in enumerate(row, start=1):
                if cell is None:
                    continue
                if isinstance(cell, (int, float, bool)):
                    ws.cell(row=r_i, column=c_i, value=cell)
                else:
                    ws.cell(row=r_i, column=c_i, value=str(cell))
    if not wb.sheetnames:
        return None, "没有有效工作表"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        wb.save(str(target))
    except OSError as exc:
        return None, str(exc)
    finally:
        try:
            wb.close()
        except Exception:
            pass
    return str(target.resolve()), ""


def find_by_name(root: Path | str, name: str, *, max_hits: int = 8) -> list[str]:
    """按文件名（可含通配）在项目内查找相对路径。"""
    base = normalize_root(root)
    if base is None:
        return []
    needle = str(name or "").strip().replace("\\", "/")
    if not needle or ".." in Path(needle).parts:
        return []
    hits: list[str] = []
    # 若像相对路径且存在，直接返回
    direct = resolve_under_root(base, needle)
    if direct is not None and direct.is_file():
        return [_rel_str(base, direct)]
    basename = Path(needle).name
    try:
        for path in _iter_project_files(base):
            if not path.is_file():
                continue
            if path.name.lower() == basename.lower() or fnmatch.fnmatch(
                path.name, basename
            ):
                hits.append(_rel_str(base, path))
                if len(hits) >= max_hits:
                    break
    except OSError:
        pass
    return hits


def pack_project_context(
    root: Path | str,
    reads: list[str] | None = None,
    *,
    max_chars_per_file: int = DEFAULT_MAX_CHARS,
    max_total_chars: int = DEFAULT_MAX_TOTAL_CHARS,
    max_files: int = DEFAULT_MAX_READ_FILES,
    include_tree: bool = True,
) -> str:
    """拼给 prompt 的 Project Workspace 块。"""
    base = normalize_root(root)
    if base is None:
        return ""
    parts: list[str] = [
        "# Project Workspace",
        f"根目录: `{base}`",
        "说明: 只能依据下列项目内容与用户附件作答；禁止编造未提供的文件内容。",
        "如需更多文件，请在下一轮明确相对路径。",
    ]
    if include_tree:
        tree = build_tree_summary(base)
        if tree:
            parts.append("## 目录树")
            parts.append("```")
            parts.append(tree)
            parts.append("```")

    selected = [str(r).strip() for r in (reads or []) if str(r).strip()]
    selected = selected[: max(0, int(max_files))]
    if not selected:
        return "\n\n".join(parts)

    parts.append("## 预读文件")
    used = 0
    for rel in selected:
        remaining = max_total_chars - used
        if remaining <= 200:
            parts.append("…（预读总长度已达上限）")
            break
        result = read_project_file(
            base, rel, max_chars=min(max_chars_per_file, remaining)
        )
        if not result.ok:
            parts.append(f"### `{rel}`\n（读取失败: {result.error}）")
            continue
        header = f"### `{result.rel_path}`"
        if result.truncated:
            header += " （已截断）"
        body = result.text.strip() or "（空文件）"
        chunk = f"{header}\n```\n{body}\n```"
        parts.append(chunk)
        used += len(body)
    return "\n\n".join(parts)


def pack_folder_context(
    root: Path | str | None,
    folder_rel_or_abs: str | Path,
    *,
    max_files: int = 12,
    max_chars_per_file: int = 4_000,
    max_total_chars: int = 16_000,
) -> str:
    """打包 @ 文件夹摘要：文件列表 + 可选小文件正文。"""
    base = normalize_root(root) if root else None
    try:
        folder = Path(str(folder_rel_or_abs)).expanduser().resolve()
    except OSError:
        return f"（无法解析目录：{folder_rel_or_abs}）"
    if base is not None:
        target = resolve_under_root(base, folder_rel_or_abs)
        if target is not None:
            folder = target
        else:
            try:
                folder.relative_to(base)
            except ValueError:
                return f"（目录越出项目根：{folder_rel_or_abs}）"
    if not folder.is_dir():
        return f"（不是目录：{folder_rel_or_abs}）"

    rel_dir = _rel_str(base, folder) if base is not None else str(folder)
    lines: list[str] = [f"文件夹 `{rel_dir}/`", "", "文件列表："]
    files: list[Path] = []
    import os

    try:
        for dirpath, dirnames, filenames in os.walk(folder):
            dirnames[:] = [
                d
                for d in dirnames
                if d not in _SKIP_DIR_NAMES and not str(d).startswith(".")
            ]
            for name in filenames:
                files.append(Path(dirpath) / name)
            if len(files) >= 200:
                break
    except OSError as exc:
        return f"（无法列出：{exc}）"

    files = sorted(files, key=lambda p: p.as_posix().lower())
    for fp in files[:80]:
        label = _rel_str(base, fp) if base is not None else fp.name
        lines.append(f"- `{label}`")
    if len(files) > 80:
        lines.append(f"- … 另有 {len(files) - 80} 个文件")

    lines.append("")
    lines.append("小文件正文：")
    used = 0
    n = 0
    for fp in files:
        if n >= max_files or used >= max_total_chars:
            break
        try:
            if fp.stat().st_size > max_chars_per_file:
                continue
        except OSError:
            continue
        if base is not None:
            rel = _rel_str(base, fp)
            result = read_project_file(
                base,
                rel,
                max_chars=min(max_chars_per_file, max_total_chars - used),
            )
            if not result.ok or not result.text.strip():
                continue
            chunk = f"### `{rel}`\n{result.text}"
        else:
            try:
                text = fp.read_text(encoding="utf-8", errors="replace")[
                    :max_chars_per_file
                ]
            except OSError:
                continue
            chunk = f"### `{fp.name}`\n{text}"
        if used + len(chunk) > max_total_chars:
            break
        lines.append(chunk)
        used += len(chunk)
        n += 1
    if n == 0:
        lines.append("（无适合内联的小文本文件）")
    return "\n".join(lines)
