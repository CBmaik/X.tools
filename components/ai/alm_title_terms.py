"""从快照标题提取高频词语（本地规则分词，无外部依赖）。"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

_TITLE_SPLIT_RE = re.compile(
    r"[、，,。；;：:\s\[\]【】()（）\-_/\\|·]+"
)
_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]{2,}")
_EN_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9_\-]{1,}")

_TITLE_STOP_WORDS = frozenset(
    {
        "一个",
        "一些",
        "不是",
        "不能",
        "可以",
        "可能",
        "是否",
        "需要",
        "进行",
        "出现",
        "存在",
        "相关",
        "问题",
        "缺陷",
        "故障",
        "异常",
        "报错",
        "测试",
        "提交",
        "版本",
        "页面",
        "系统",
        "功能",
        "模块",
        "数据",
        "显示",
        "无法",
        "没有",
        "什么",
        "怎么",
        "如何",
        "为什么",
        "情况",
        "目前",
        "当前",
        "已经",
        "还是",
        "以及",
        "或者",
        "关于",
        "对于",
        "因为",
        "所以",
        "但是",
        "如果",
        "然后",
        "这个",
        "那个",
        "其中",
        "如下",
        "如下所示",
        "标题",
        "词语",
        "最多",
        "出现",
    }
)


def _is_valid_token(token: str) -> bool:
    text = str(token or "").strip()
    if len(text) < 2 or len(text) > 16:
        return False
    if text in _TITLE_STOP_WORDS:
        return False
    if re.fullmatch(r"[\d\.]+", text):
        return False
    if re.fullmatch(r"[Vv]\d+(\.\d+)*[A-Za-z]?", text):
        return False
    return True


def tokenize_snapshot_title(title: str) -> list[str]:
    """从单条标题提取候选词语。"""
    text = str(title or "").strip()
    if not text:
        return []

    tokens: list[str] = []
    seen: set[str] = set()

    def add(raw: str) -> None:
        token = str(raw or "").strip()
        if not _is_valid_token(token) or token in seen:
            return
        seen.add(token)
        tokens.append(token)

    for part in _TITLE_SPLIT_RE.split(text):
        part = part.strip()
        if part:
            add(part)

    for match in _EN_WORD_RE.finditer(text):
        add(match.group(0))

    for match in _CJK_RUN_RE.finditer(text):
        segment = match.group(0)
        if len(segment) <= 8:
            add(segment)
            continue
        add(segment[: min(8, len(segment))])
        for size in (2, 3, 4):
            for index in range(0, len(segment) - size + 1):
                add(segment[index : index + size])

    return tokens


def aggregate_title_term_counts(
    titles: list[str],
    *,
    top_n: int = 15,
) -> tuple[list[dict[str, Any]], int]:
    counter: Counter[str] = Counter()
    analyzed = 0
    for title in titles:
        chunk = tokenize_snapshot_title(title)
        if not chunk:
            continue
        analyzed += 1
        counter.update(chunk)

    ranked = counter.most_common(max(1, int(top_n)))
    items = [
        {"term": term, "count": count, "rank": index}
        for index, (term, count) in enumerate(ranked, start=1)
    ]
    return items, analyzed
