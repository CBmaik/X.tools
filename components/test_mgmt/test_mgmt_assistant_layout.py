"""助手正文层级：过程话术 (preamble) vs 结果正文 (result)。"""

from __future__ import annotations

import re
from pathlib import Path

_HEADING_LINE_RE = re.compile(r"^(#{1,6})\s+\S", re.MULTILINE)
_HR_LINE_RE = re.compile(r"^(?:-{3,}|\*{3,}|_{3,})\s*$", re.MULTILINE)
_CHATTER_START_RE = re.compile(
    r"^(好的|嗯|收到|了解|没问题|当然|我会|我将|我来|正在|继续|"
    r"已收到|按你的要求|根据(你的|上述)|接下来|"
    r"OK|Okay|Sure|I('ll| will)|Let me)\b",
    re.IGNORECASE,
)
# 无 # 的完成态标题行（截图里常见「测试用例生成完成」）
_BARE_RESULT_TITLE_RE = re.compile(
    r"^(?P<title>"
    r"(?:测试用例|用例|报告|评审|导出|文件)?"
    r".{0,24}?"
    r"(?:生成完成|导出完成|评审完成|写入完成|已完成|汇总|覆盖缺口|结果清单)"
    r".{0,16}"
    r")\s*$"
)
_SENTENCE_END_RE = re.compile(r"[。！？.!?]")


def split_assistant_preamble(text: str) -> tuple[str, str]:
    """拆成 (preamble, result)。

    优先：第一个 Markdown 标题行之前为 preamble。
    其次：水平线 --- 之后为 result。
    再次：无 # 的完成态标题行切开。
    否则：寒暄首段启发式。
    其余：整段作为 result（preamble 为空）。
    """
    body = str(text or "").strip()
    if not body:
        return "", ""

    match = _HEADING_LINE_RE.search(body)
    if match is not None:
        cut = match.start()
        return body[:cut].strip(), body[cut:].strip()

    hr = _HR_LINE_RE.search(body)
    if hr is not None and hr.start() > 0:
        after = body[hr.end() :].lstrip("\n")
        before = body[: hr.start()].strip()
        if before and after:
            return before, after

    bare = _find_bare_result_title(body)
    if bare is not None:
        cut, _title = bare
        if cut > 0:
            return body[:cut].strip(), body[cut:].strip()

    parts = re.split(r"\n\s*\n", body, maxsplit=1)
    if len(parts) == 2:
        first = parts[0].strip()
        rest = parts[1].strip()
        if (
            first
            and rest
            and "\n" not in first
            and len(first) <= 200
            and _CHATTER_START_RE.search(first)
        ):
            return first, rest

    return "", body


def _find_bare_result_title(body: str) -> tuple[int, str] | None:
    """返回 (行起始偏移, 标题文本)。"""
    offset = 0
    for line in body.splitlines(keepends=True):
        stripped = line.strip()
        if stripped and _BARE_RESULT_TITLE_RE.match(stripped):
            # 避免把整篇只有一行标题误切：标题后还应有内容，或前面有 preamble
            rest_start = offset + len(line)
            has_before = bool(body[:offset].strip())
            has_after = bool(body[rest_start:].strip())
            if has_before or has_after:
                return offset, stripped
        offset += len(line)
    return None


def truncate_preamble_for_display(text: str, *, max_chars: int = 96) -> str:
    """展示用：只保留首句或短截断，避免寒暄抢视觉。"""
    body = str(text or "").strip()
    if not body:
        return ""
    # 多段时只留第一段
    first_para = re.split(r"\n\s*\n", body, maxsplit=1)[0].strip()
    first_para = " ".join(first_para.split())
    m = _SENTENCE_END_RE.search(first_para)
    if m and m.end() <= max_chars + 8:
        clipped = first_para[: m.end()].strip()
        if len(first_para) > m.end():
            return clipped
        return clipped
    if len(first_para) <= max_chars:
        return first_para
    return first_para[: max(8, max_chars - 1)].rstrip("，,;；、 ") + "…"


def promote_bare_result_title(result: str) -> str:
    """结果区首行若是完成态标题且无 #，升为 ## 以便样式加重。"""
    body = str(result or "").strip()
    if not body or body.lstrip().startswith("#"):
        return body
    lines = body.splitlines()
    first = lines[0].strip()
    m = _BARE_RESULT_TITLE_RE.match(first)
    if not m:
        return body
    title = m.group("title").strip()
    rest = "\n".join(lines[1:]).lstrip("\n")
    promoted = f"## {title}"
    return f"{promoted}\n\n{rest}" if rest else promoted


def scrub_result_artifact_paths(result: str, paths: list[str]) -> str:
    """文件卡已展示时，正文里的绝对路径缩成文件名，减少重复。"""
    body = str(result or "")
    if not body or not paths:
        return body
    ordered = sorted(
        {str(p).strip() for p in paths if str(p).strip()},
        key=len,
        reverse=True,
    )
    for raw in ordered:
        name = Path(raw).name
        if not name or name == raw:
            continue
        body = body.replace(f"`{raw}`", f"`{name}`")
        body = body.replace(raw, name)
    return body


_PATH_META_LINE_RE = re.compile(
    r"^(?:"
    r"文件绝对路径|绝对路径|输出文件|产物(?:路径)?|保存到|写入(?:文件)?|"
    r"Generated file|Output|Saved to"
    r")\s*[:：]?\s*`?[^`\n]+`?\s*$",
    re.IGNORECASE,
)
_PURE_FILLER_RE = re.compile(
    r"^(好的|嗯|收到|了解|没问题|当然|OK|Okay|Sure)[。.!！…]?$",
    re.IGNORECASE,
)


def strip_redundant_meta_lines(result: str, *, has_artifacts: bool) -> str:
    """有文件卡时去掉「文件绝对路径：…」等元信息行。"""
    body = str(result or "")
    if not body or not has_artifacts:
        return body
    kept: list[str] = []
    for line in body.splitlines():
        if _PATH_META_LINE_RE.match(line.strip()):
            continue
        kept.append(line)
    text = "\n".join(kept)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text


def should_show_preamble(
    preamble: str,
    *,
    has_artifacts: bool = False,
    has_result_heading: bool = False,
) -> bool:
    """工具步骤/产物已说明进展时，隐藏极短寒暄。"""
    text = str(preamble or "").strip()
    if not text:
        return False
    if _PURE_FILLER_RE.match(text):
        return False
    if (has_artifacts or has_result_heading) and len(text) <= 40 and _CHATTER_START_RE.match(
        text
    ):
        return False
    return True


def prepare_assistant_blocks(
    text: str,
    *,
    artifact_paths: list[str] | None = None,
) -> tuple[str, str]:
    """定稿渲染用：拆分 + 截断 preamble + 晋升标题 + 路径精简。"""
    paths = [str(p).strip() for p in (artifact_paths or []) if str(p).strip()]
    preamble, result = split_assistant_preamble(text)
    preamble = truncate_preamble_for_display(preamble)
    result = promote_bare_result_title(result or str(text or "").strip())
    if paths:
        result = scrub_result_artifact_paths(result, paths)
        result = strip_redundant_meta_lines(result, has_artifacts=True)
    has_heading = bool(_HEADING_LINE_RE.search(result or ""))
    if not should_show_preamble(
        preamble, has_artifacts=bool(paths), has_result_heading=has_heading
    ):
        preamble = ""
    return preamble, result
