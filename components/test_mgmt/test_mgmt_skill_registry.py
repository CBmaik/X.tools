"""测试管理 Skill 发现与上下文打包（Agent Skills 风格）。"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

_FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?(.*)\Z", re.DOTALL)


@dataclass
class SkillSpec:
    id: str
    name: str
    description: str
    dir: Path
    skill_md_path: Path
    dependencies: list[str] = field(default_factory=list)


def skills_root() -> Path:
    """定位 TestManagement/skills（优先 path_manager 资源根）。"""
    candidates: list[Path] = []
    try:
        from utils.path_manager import PathManager

        base = Path(PathManager().get_base_path())
        candidates.append(base / "TestManagement" / "skills")
        # 源码树：utils 的上级为仓库根
        candidates.append(base.parent / "TestManagement" / "skills")
    except Exception:
        pass
    here = Path(__file__).resolve()
    # components/test_mgmt -> repo root
    candidates.append(here.parents[2] / "TestManagement" / "skills")
    candidates.append(Path.cwd() / "TestManagement" / "skills")
    for path in candidates:
        if path.is_dir():
            return path.resolve()
    return (here.parents[2] / "TestManagement" / "skills").resolve()


def _parse_frontmatter(text: str) -> tuple[dict, str]:
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return {}, text
    raw_meta, body = match.group(1), match.group(2)
    meta: dict = {}
    try:
        import yaml

        loaded = yaml.safe_load(raw_meta) or {}
        if isinstance(loaded, dict):
            meta = loaded
    except Exception:
        meta = {}
    return meta, body


def _dependency_list(meta: dict) -> list[str]:
    deps: list[str] = []
    metadata = meta.get("metadata") if isinstance(meta.get("metadata"), dict) else {}
    raw = metadata.get("dependencies") if metadata else meta.get("dependencies")
    if isinstance(raw, list):
        for item in raw:
            s = str(item or "").strip()
            if s:
                deps.append(s)
    return deps


def discover_skills() -> list[SkillSpec]:
    """扫描 skills/*/SKILL.md，跳过 shared。"""
    root = skills_root()
    if not root.is_dir():
        return []
    skills: list[SkillSpec] = []
    for child in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if not child.is_dir() or child.name.lower() == "shared":
            continue
        skill_md = child / "SKILL.md"
        if not skill_md.is_file():
            continue
        try:
            text = skill_md.read_text(encoding="utf-8")
        except OSError:
            continue
        meta, _body = _parse_frontmatter(text)
        skill_id = str(meta.get("name") or child.name).strip() or child.name
        description = str(meta.get("description") or "").strip()
        skills.append(
            SkillSpec(
                id=skill_id,
                name=skill_id,
                description=description,
                dir=child.resolve(),
                skill_md_path=skill_md.resolve(),
                dependencies=_dependency_list(meta),
            )
        )
    return skills


def get_skill(skill_id: str) -> SkillSpec | None:
    target = str(skill_id or "").strip()
    if not target:
        return None
    for spec in discover_skills():
        if spec.id == target or spec.dir.name == target:
            return spec
    return None


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def _resolve_dep(skill_dir: Path, rel: str) -> Path | None:
    root = skills_root().resolve()
    for base in (skill_dir, root):
        candidate = (base / rel).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            continue
        if candidate.is_file():
            return candidate
    return None


_SIBLING_SKILL_RE = re.compile(r"(?:^|[\\/])SKILL\.md$", re.IGNORECASE)
# shared 全文上限；过大 shared（如长规则）只留摘要，避免截断浪费
_SHARED_DEP_MAX_CHARS = 4_000
_SIBLING_SKILL_MAX_CHARS = 600


def _dep_excerpt(rel: str, content: str) -> str | None:
    """依赖节选：不内联完整 sibling SKILL；shared 限长。"""
    text = str(content or "").strip()
    if not text:
        return None
    norm = rel.replace("\\", "/")
    # 其它 skill 的 SKILL.md：仅摘要，打断循环打包
    if _SIBLING_SKILL_RE.search(norm) or "/SKILL.md" in f"/{norm}":
        meta, body = _parse_frontmatter(text)
        desc = str(meta.get("description") or "").strip()
        head = (body or text).strip().splitlines()
        title = next((ln for ln in head if ln.strip().startswith("#")), "")
        summary = desc or "\n".join(head[:12]).strip()
        blob = f"{title}\n\n{summary}".strip() if title else summary
        if len(blob) > _SIBLING_SKILL_MAX_CHARS:
            blob = blob[: _SIBLING_SKILL_MAX_CHARS - 20].rstrip() + "\n…（sibling SKILL 摘要）"
        return blob
    # shared / references：保留正文但封顶
    if len(text) > _SHARED_DEP_MAX_CHARS:
        return text[: _SHARED_DEP_MAX_CHARS - 24].rstrip() + "\n…（dependency 已截断）"
    return text


def pack_skill_context(skill_id: str, *, max_chars: int = 24_000) -> str:
    """组装 Active Skill 上下文：description + SKILL 正文 + 节选 dependencies。"""
    spec = get_skill(skill_id)
    if spec is None:
        return ""

    text = _read_text(spec.skill_md_path)
    _meta, body = _parse_frontmatter(text)
    parts: list[str] = [
        f"# Skill: {spec.name}",
        "",
        f"description: {spec.description}".rstrip(),
        "",
        "## SKILL.md",
        "",
        body.strip() or text.strip(),
    ]

    for rel in spec.dependencies:
        dep_path = _resolve_dep(spec.dir, rel)
        if dep_path is None:
            parts.extend(["", f"## Missing dependency: {rel}", ""])
            continue
        excerpt = _dep_excerpt(rel, _read_text(dep_path))
        if not excerpt:
            continue
        parts.extend(["", f"## Dependency: {rel}", "", excerpt])

    packed = "\n".join(parts).strip()
    limit = max(1024, int(max_chars))
    if len(packed) <= limit:
        return packed
    return packed[: limit - 40].rstrip() + "\n\n[提示] skill 上下文已截断"


def short_description(text: str, max_chars: int = 48) -> str:
    cleaned = re.sub(r"\s+", " ", str(text or "").strip())
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max_chars - 1] + "…"
