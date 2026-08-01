"""项目 Rules：从 AGENTS.md / .cursor/rules / TestManagement/rules 加载。"""

from __future__ import annotations

from pathlib import Path

MAX_RULES_CHARS = 8_000

_RULE_CANDIDATES = (
    "AGENTS.md",
    ".cursor/rules",
    "TestManagement/rules",
)


def load_project_rules(project_root: str | Path | None) -> str:
    """读取项目规则文本（首个命中来源，最多 8k 字符）。"""
    raw = str(project_root or "").strip()
    if not raw:
        return ""
    try:
        root = Path(raw).expanduser().resolve()
    except OSError:
        return ""
    if not root.is_dir():
        return ""

    for candidate in _RULE_CANDIDATES:
        path = root / candidate
        if path.is_file():
            text = _read_text_limited(path)
            if text:
                return text
        if path.is_dir():
            parts: list[str] = []
            try:
                files = sorted(path.glob("*.md"))
            except OSError:
                files = []
            for md in files:
                chunk = _read_text_limited(md)
                if chunk:
                    parts.append(f"## {md.name}\n\n{chunk}")
            if parts:
                return _truncate("\n\n".join(parts))
    return ""


def _read_text_limited(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
    return _truncate(str(text or "").strip())


def _truncate(text: str) -> str:
    body = str(text or "").strip()
    if len(body) <= MAX_RULES_CHARS:
        return body
    return body[:MAX_RULES_CHARS].rstrip() + "\n…（规则已截断）"
