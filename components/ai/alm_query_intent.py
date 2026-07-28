"""从自然语言解析工作项/缺陷快照查询条件（项目、迭代、优先级、截止、负责人、关键词等）。"""

from __future__ import annotations

import re
from typing import Any

from components.alm.http.alm_filter_store import STATUS_DONE, STATUS_IN_PROGRESS, STATUS_TO_DO

_STATUS_IN_QUERY = r"(?:未开始|进行中|已完成|待办|待处理|处理中)"
_ITEM_KIND = r"(?:工作项|任务|缺陷|工单|待办|事项)"
_STATUS_WORDS = frozenset({"未开始", "进行中", "已完成", "待办", "待处理", "处理中"})
_INVALID_ASSIGNEE_NAME = re.compile(
    rf"多少|{_STATUS_IN_QUERY}|任务|工作项|缺陷|工单|事项|负责|名下|手头|项目|迭代"
)
_INVALID_SEARCH_KEYWORDS = frozenset(
    {
        "一下", "什么", "哪些", "哪个", "上面", "下面", "怎么", "如何", "为什么",
        "情况", "东西", "内容", "数据", "信息", "明细", "详情", "列表", "主要", "相关", "关于",
        "工作项", "任务", "缺陷", "工单", "待办", "事项", "项目", "迭代", "进行", "完成",
    }
)

# 截止筛选：overdue / due_this_week / no_deadline / has_deadline
VALID_DEADLINE_MODES = frozenset({"overdue", "due_this_week", "no_deadline", "has_deadline"})

# 快照 keyword 搜索可限定列（须为 alm_task_db_ai._SEARCHABLE_SNAPSHOT_COLUMNS 子集）
VALID_SEARCH_FIELDS = frozenset(
    {
        "task_name",
        "task_number",
        "task_key",
        "description_text",
        "assign_name",
        "project_name",
        "sprint_name",
        "priority_value",
        "important_fields_json",
    }
)

# 样例表可选列：逻辑名 -> format_snapshot_record_for_ai 的键
SAMPLE_DISPLAY_FIELDS: dict[str, tuple[str, str]] = {
    "number": ("编号", "number"),
    "name": ("标题", "name"),
    "status": ("状态", "status"),
    "project": ("项目", "project"),
    "assignee": ("负责人", "assignee"),
    "owner": ("创建人", "owner"),
    "sprint": ("迭代", "sprint"),
    "priority": ("优先级", "priority"),
    "deadline": ("截止时间", "deadline"),
    "manhour_summary": ("工时", "manhour_summary"),
    "sub_tasks": ("子任务", "sub_tasks"),
    "parent_label": ("父项", "parent_label"),
}

_PROJECT_STOP = r"(?:的|里|下|中|内)?(?:工作项|任务|缺陷|工单|待办|事项|列表|情况|数据)?"
_SPRINT_STOP = r"(?:的|里|下|中|内)?(?:工作项|任务|缺陷|工单)?"


def _clean_entity_name(raw: str) -> str | None:
    name = str(raw or "").strip()
    for ch in "「」\"'？?。，；;、":
        name = name.strip(ch)
    name = name.strip()
    if len(name) < 2:
        return None
    if re.fullmatch(r"(工作项|任务|缺陷|工单|待办|事项|项目|迭代|冲刺)", name):
        return None
    return name[:48].strip()


def extract_project_names(prompt: str) -> list[str]:
    text = prompt.strip()
    patterns = (
        rf"项目[是为叫：:\s]+([^\n，。；;？?]{{2,32}}?){_PROJECT_STOP}",
        r"项目([^\n，。；;？?]{2,32}?)(?=进行|里|下|中|的)",
        r"在[「\"']?([^\n「」\"'，。；;？?]{2,32}?)[」\"']?项目",
        r"[「\"']([^\n「」\"'，。；;？?]{2,32}?)[」\"']项目",
        r"([^\n，。；;？?]{2,32}?)项目",
    )
    names: list[str] = []
    for pattern in patterns:
        for match in re.finditer(pattern, text):
            name = _clean_entity_name(match.group(1))
            if name and name not in names:
                names.append(name)
    return names


def extract_sprint_names(prompt: str) -> list[str]:
    text = prompt.strip()
    patterns = (
        rf"(?:迭代|冲刺|Sprint)[是为叫：:\s]+[「\"']?([^\n「」\"'，。；;？?]{{2,32}}?)[」\"']?{_SPRINT_STOP}",
        r"(?:迭代|冲刺|Sprint)\s+([^\n，。；;？?]{2,32}?)(?:里|的|中|下|内)",
        r"[「\"']([^\n「」\"'，。；;？?]{2,32}?)[」\"'](?:迭代|冲刺)",
        r"在[「\"']?([^\n「」\"'，。；;？?]{2,32}?)[」\"']?(?:迭代|冲刺)",
    )
    names: list[str] = []
    for pattern in patterns:
        for match in re.finditer(pattern, text):
            name = _clean_entity_name(match.group(1))
            if name and name not in names:
                names.append(name)
    return names


def extract_priority_values(prompt: str) -> list[str]:
    text = prompt.strip()
    values: list[str] = []
    if re.search(r"最高优先级|最高优|紧急|高优", text):
        values.extend(["紧急", "最高", "高"])
    elif re.search(r"低优先级|低优", text):
        values.append("低")
    elif re.search(r"中优先级|中优", text):
        values.append("中")
    for match in re.finditer(r"\bP([0-3])\b", text, re.IGNORECASE):
        token = f"P{match.group(1)}"
        if token not in values:
            values.append(token)
    explicit = re.search(
        r"优先级[是为叫：:\s]+([^\n，。；;？?]{1,12})",
        text,
    )
    if explicit:
        name = _clean_entity_name(explicit.group(1))
        if name and name not in values:
            values.append(name)
    # 去重且限制数量
    seen: list[str] = []
    for item in values:
        if item not in seen:
            seen.append(item)
    return seen[:4]


def extract_defect_level_values(prompt: str) -> list[str]:
    """从问句提取缺陷等级（严重/一般/轻微等，对应 defect_level_value）。"""
    text = prompt.strip()
    values: list[str] = []
    patterns = (
        (r"严重(?:的)?(?:缺陷|问题|bug|BUG)?|缺陷等级.*严重|等级[是为叫：:\s]*严重", "严重"),
        (r"致命(?:的)?(?:缺陷|问题)?|缺陷等级.*致命", "致命"),
        (r"一般(?:的)?(?:缺陷|问题)?|缺陷等级.*一般", "一般"),
        (r"轻微(?:的)?(?:缺陷|问题)?|缺陷等级.*轻微", "轻微"),
        (r"建议(?:的)?(?:缺陷|问题)?|缺陷等级.*建议", "建议"),
    )
    for pattern, label in patterns:
        if re.search(pattern, text, re.IGNORECASE) and label not in values:
            values.append(label)
    return values[:3]


def wants_ratio_query(prompt: str) -> bool:
    text = prompt.strip()
    return bool(re.search(r"占比|比例|百分之|百分比|占多少|占总数", text))


def extract_status_categories(prompt: str) -> list[str] | None:
    text = prompt.strip()
    categories: list[str] = []
    if re.search(r"未开始|待办|待处理", text):
        categories.append(STATUS_TO_DO)
    if re.search(r"进行中|处理中", text):
        categories.append(STATUS_IN_PROGRESS)
    if re.search(r"已完成|完成(?!的)", text):
        categories.append(STATUS_DONE)
    return categories or None


def extract_deadline_mode(prompt: str) -> str | None:
    text = prompt.strip()
    if re.search(r"逾期|已过期|过期了|过了截止|超期|拖期", text):
        return "overdue"
    if re.search(
        r"本周到期|本周截止|这周到期|这周截止|本周内到期|快到期|临近截止|即将到期|快要到期",
        text,
    ):
        return "due_this_week"
    if re.search(r"没设截止|无截止|没有截止|未设截止|不设截止", text):
        return "no_deadline"
    if re.search(r"有截止时间|设了截止|已设截止", text):
        return "has_deadline"
    return None


def _sanitize_assignee_name(name: str) -> str | None:
    cleaned = str(name or "").strip()
    if not cleaned:
        return None
    prefix = re.match(
        rf"^([一-龥A-Za-z·]{{2,8}}?)"
        rf"(?:有多少|有(?:多少|几)|有(?:的)?{_STATUS_IN_QUERY}|(?:的)?{_STATUS_IN_QUERY})",
        cleaned,
    )
    if prefix:
        cleaned = prefix.group(1).strip()
    if len(cleaned) > 8:
        short = re.match(r"^([一-龥A-Za-z·]{2,8})", cleaned)
        cleaned = short.group(1).strip() if short else cleaned[:8].strip()
    if not cleaned or _INVALID_ASSIGNEE_NAME.search(cleaned):
        return None
    return cleaned


def extract_assignee_name(prompt: str) -> str | None:
    """从问句提取负责人姓名（2～8 字）。"""
    text = prompt.strip()
    patterns = (
        rf"([一-龥A-Za-z·]{{2,8}})的(?:工作量大|工作量|负荷)(?:大|高|重|怎么样|如何)?",
        rf"([一-龥A-Za-z·]{{2,8}})(?:忙不忙|忙吗|累吗)",
        rf"([一-龥A-Za-z·]{{2,8}})有多少(?:个|条)?(?:的)?{_STATUS_IN_QUERY}(?:的)?{_ITEM_KIND}",
        rf"([一-龥A-Za-z·]{{2,8}})有(?:多少|几)(?:个|条)?(?:的)?{_STATUS_IN_QUERY}(?:的)?{_ITEM_KIND}",
        rf"([一-龥A-Za-z·]{{2,8}})有(?:的)?{_STATUS_IN_QUERY}(?:的)?{_ITEM_KIND}",
        rf"([一-龥A-Za-z·]{{2,8}})有多少(?:个|条)?(?:的)?{_ITEM_KIND}",
        rf"([一-龥A-Za-z·]{{2,8}})有(?:多少|几)(?:个|条)?(?:的)?{_ITEM_KIND}",
        rf"([一-龥A-Za-z·]{{2,8}})(?:的)?{_ITEM_KIND}有多少",
        rf"([一-龥A-Za-z·]{{2,8}})负责的",
        rf"([一-龥A-Za-z·]{{2,8}})的{_ITEM_KIND}",
        r"负责人[是为叫]?([一-龥A-Za-z·]{2,8})",
        r"指派给([一-龥A-Za-z·]{2,8})",
        rf"([一-龥A-Za-z·]{{2,8}})(?:名下|手头)",
        rf"由([一-龥A-Za-z·]{{2,8}})(?:负责|处理|跟进)",
        r"提出人[是为叫]?([一-龥A-Za-z·]{2,8})",
        r"创建人[是为叫]?([一-龥A-Za-z·]{2,8})",
        rf"([一-龥A-Za-z·]{{2,8}})提出的(?:缺陷|bug|问题)",
    )
    skip = {"谁", "哪些", "多少", "几个", "哪个", "什么", "大家", "各位", *_STATUS_WORDS}
    invalid_name = re.compile(r"搜索|查找|包含|关于|哪些|什么|怎么|如何")
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            name = _sanitize_assignee_name(match.group(1).strip())
            if name and name not in skip and not invalid_name.search(name):
                return name
    return None


def extract_self_assignee(prompt: str, focused_member_name: str = "") -> str | None:
    """识别「我的/我负责的」并映射为当前选中成员或界面筛选成员。"""
    text = prompt.strip()
    if not re.search(r"我(?:的|负责|名下|手头|这边|自己)|给我(?:安排|指派|分配)", text):
        return None
    focused = str(focused_member_name or "").strip()
    return focused or None


def _normalize_search_keyword(raw: str) -> str | None:
    keyword = str(raw or "").strip().strip("？?。，；;、\"'「」")
    if len(keyword) < 2:
        return None
    if keyword in _INVALID_SEARCH_KEYWORDS:
        return None
    if re.fullmatch(r"[上面下面哪些什么怎么如何为什么吗呢吧]+[？?]?", keyword):
        return None
    if re.fullmatch(r"[？?。，；;、]+", keyword):
        return None
    return keyword


def extract_search_keyword(prompt: str) -> str | None:
    """显式搜索关键词（包含/搜索/查找/关于…）。"""
    text = prompt.strip()
    patterns = (
        r"包含[「\"']?([^「\"'\n，。；;？?]{2,24}?)(?:的(?:工作项|任务|缺陷|工单)|[」\"']|[，。；;？?]|$)",
        r"包含[「\"']([^「\"'\n，。；;？?]+)[」\"']",
        r"关于[「\"']([^「\"'\n，。；;？?]+)[」\"']",
        r"搜索[「\"']([^「\"'\n，。；;？?]+)[」\"']",
        r"查找[「\"']([^「\"'\n，。；;？?]+)[」\"']",
        r"(?:搜索|查找|搜|找)(?:一下|下)?[「\"']?([^「\"'\n，。；;？?]{2,32})[」\"']?",
        r"有没有[「\"']?([^「\"'\n，。；;？?]{2,32})[」\"']?",
        r"标题(?:里|中)?(?:有|含|包含)[「\"']?([^「\"'\n，。；;？?]{2,24})[」\"']?",
        r"涉及[「\"']?([^「\"'\n，。；;？?]{2,24})[」\"']?",
    )
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            keyword = _normalize_search_keyword(match.group(1))
            if keyword:
                return keyword
    return None


def wants_title_term_analysis(prompt: str) -> bool:
    """用户要统计标题/名称中的高频词语。"""
    text = prompt.strip()
    return bool(
        re.search(
            r"标题.*(词语|词|关键字|关键词|热词|高频词|词频)|"
            r"(词语|词|关键字|关键词|热词|高频词|词频).*(标题|名称|名字)|"
            r"标题.*(最多|最高|频繁|常见|常见).*(词|字)|"
            r"(名称|名字).*(词语|词).*(最多|最高|频繁|常见)",
            text,
        )
    )


def extract_implicit_keyword(prompt: str) -> str | None:
    """无显式「搜索/包含」时的主题词（如「登录相关的问题」）。"""
    text = prompt.strip()
    if extract_search_keyword(text):
        return None
    if wants_title_term_analysis(text):
        return None
    patterns = (
        r"(?:有关|关于|涉及)([一-龥A-Za-z0-9_\-]{2,20})(?:的)?(?:工作项|任务|缺陷|问题|故障|bug)?",
        r"([一-龥A-Za-z0-9_\-]{2,16})(?:相关|方面)(?:的)?(?:工作项|任务|缺陷|问题|故障)?",
        r"(?:出现|发生|遇到)([一-龥A-Za-z0-9_\-]{2,16})(?:问题|故障|异常|报错)?",
    )
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            keyword = _normalize_search_keyword(match.group(1))
            if keyword:
                return keyword
    return None


def mentions_test_plan(prompt: str) -> bool:
    text = str(prompt or "").strip()
    return bool(
        re.search(
            r"测试计划|计划详情|test\s*plan|计划列表|testcase\s*plan",
            text,
            re.IGNORECASE,
        )
    )


def mentions_test_plan_case(prompt: str) -> bool:
    text = str(prompt or "").strip()
    if mentions_test_step(prompt) and extract_case_identifier(prompt):
        return True
    return bool(
        re.search(
            r"计划用例|测试用例|用例明细|用例列表|执行结果|用例结果|"
            r"失败用例|通过用例|阻塞用例|未执行用例|跳过用例",
            text,
            re.IGNORECASE,
        )
    )


def mentions_test_step(prompt: str) -> bool:
    text = str(prompt or "").strip()
    return bool(
        re.search(
            r"步骤|实际结果|预期结果|弹窗|step\s*detail|用例步骤",
            text,
            re.IGNORECASE,
        )
    )


def extract_test_plan_name(prompt: str) -> str | None:
    text = str(prompt or "").strip()
    patterns = (
        r"[「『\"]([^」』\"]{2,48})[」』\"].*?(?:测试)?计划",
        r"(?:测试)?计划[「『\"]([^」』\"]{2,48})[」』\"]",
        r"计划[：:]\s*([^\s，。；;]{2,48})",
        r"([\u4e00-\u9fa5A-Za-z0-9_\-\.]{2,40})测试计划",
        r"([\u4e00-\u9fa5A-Za-z0-9_\-\.]{2,40})(?:的)?计划",
        r"(?:在|于)\s*([^\s，。]{2,40})\s*(?:计划|测试计划)",
    )
    skip = {"当前", "这个", "该", "所有", "全部", "哪些", "多少"}
    for pattern in patterns:
        match = re.search(pattern, text)
        if not match:
            continue
        name = str(match.group(1)).strip()
        if name.endswith("测试"):
            name = name[:-2].strip()
        if name and name not in skip and len(name) >= 2:
            return name
    return None


def extract_case_identifier(prompt: str) -> str | None:
    text = str(prompt or "").strip()
    patterns = (
        r"用例\s*[#№]?\s*([A-Za-z0-9][A-Za-z0-9_\-]{1,40})",
        r"case\s*[#№]?\s*([A-Za-z0-9][A-Za-z0-9_\-]{1,40})",
        r"\b([A-Z]\d{4,8})(?=\D|$)",
        r"(?<![A-Za-z0-9])(T\d{4,8})(?=\D|$)",
        r"TC[-_]?(\d{2,8})",
        r"([A-Za-z]{1,8}-\d{2,8})",
    )
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            token = str(match.group(1) if match.lastindex else match.group(0)).strip()
            if token:
                if pattern.startswith("TC"):
                    return f"TC-{token}" if not token.upper().startswith("TC") else token
                if pattern == r"\b(T\d{4,8})\b":
                    return token if token.upper().startswith("T") else f"T{token}"
                return token
    quoted = re.search(r"用例[「『\"]([^」』\"]{2,40})[」』\"]", text)
    if quoted:
        return str(quoted.group(1)).strip()
    return None


def extract_case_result_values(prompt: str) -> list[str]:
    text = str(prompt or "").strip()
    values: list[str] = []
    if re.search(r"失败|未通过|fail", text, re.IGNORECASE):
        values.append("failed")
    if re.search(r"阻塞|blocked", text, re.IGNORECASE):
        values.append("blocked")
    if re.search(r"跳过|skip", text, re.IGNORECASE):
        values.append("skipped")
    if re.search(r"未执行|待执行|todo|未测", text, re.IGNORECASE):
        values.append("todo")
    if re.search(r"(?<![未])通过|passed|成功", text, re.IGNORECASE):
        values.append("passed")
    deduped: list[str] = []
    for token in values:
        if token not in deduped:
            deduped.append(token)
    return deduped


def extract_test_plan_executor_name(prompt: str) -> str | None:
    text = str(prompt or "").strip()
    patterns = (
        r"执行人[是为叫]?([一-龥A-Za-z·]{2,8})",
        r"由([一-龥A-Za-z·]{2,8})执行",
        r"([一-龥A-Za-z·]{2,8})执行的用例",
    )
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            name = str(match.group(1)).strip()
            if name:
                return name
    return None


def parse_test_plan_filters_from_prompt(
    prompt: str,
    *,
    focused_member_name: str = "",
) -> dict[str, Any]:
    parsed: dict[str, Any] = {}
    plan_name = extract_test_plan_name(prompt)
    if plan_name:
        parsed["plan_name"] = plan_name
    case_id = extract_case_identifier(prompt)
    if case_id:
        parsed["case_identifier"] = case_id
    results = extract_case_result_values(prompt)
    if results:
        parsed["result_values"] = results
    executor = extract_test_plan_executor_name(prompt) or focused_member_name
    if executor and re.search(r"执行|用例", prompt):
        parsed["executor_names"] = [executor]
    actual_keyword = extract_actual_result_keyword(prompt)
    if actual_keyword:
        parsed["keyword"] = actual_keyword
    actual_mode = extract_actual_result_mode(prompt)
    if actual_mode != "all":
        parsed["actual_mode"] = actual_mode
    keyword = extract_search_keyword(prompt) or extract_implicit_keyword(prompt)
    if keyword and (mentions_test_plan_case(prompt) or mentions_test_plan(prompt)):
        parsed.setdefault("keyword", keyword)
    if mentions_actual_result(prompt) and not parsed.get("keyword"):
        generic = extract_search_keyword(prompt)
        if generic:
            parsed["keyword"] = generic
    return parsed


def merge_test_plan_tool_args(
    prompt: str,
    base: dict[str, Any] | None = None,
    *,
    focused_member_name: str = "",
) -> dict[str, Any]:
    merged = dict(base or {})
    parsed = parse_test_plan_filters_from_prompt(
        prompt, focused_member_name=focused_member_name
    )
    for key, value in parsed.items():
        if key not in merged or merged[key] in (None, "", []):
            merged[key] = value
    return merged


def mentions_actual_result(prompt: str) -> bool:
    text = str(prompt or "").strip()
    return bool(re.search(r"实际结果|actual\s*result", text, re.IGNORECASE))


def wants_actual_result_analysis(prompt: str) -> bool:
    text = str(prompt or "").strip()
    if not mentions_actual_result(text):
        return bool(
            re.search(
                r"实际结果.*(分析|统计|汇总|概况|分布|总结|洞察|报告)|"
                r"(分析|统计|汇总|概况|分布|总结|洞察|报告).*实际结果",
                text,
            )
        )
    return bool(
        re.search(
            r"分析|统计|汇总|概况|分布|总结|洞察|报告|怎么样|如何|有哪些|多少|占比|填写率",
            text,
        )
    )


def extract_actual_result_mode(prompt: str) -> str:
    text = str(prompt or "").strip()
    if re.search(r"未填|没填|未填写|空白|为空|缺失|没写", text):
        return "empty"
    if re.search(r"非.?显示正确|不是显示正确|不正确|异常描述|失败原因|问题描述", text):
        return "non_trivial"
    if re.search(r"失败步骤|步骤失败|步骤.*失败|失败.*步骤", text):
        return "failed_step"
    if re.search(r"已填|填了|填写完|填完|都有填", text) and not re.search(
        r"未填|没填|未填写", text
    ):
        return "filled"
    return "all"


def extract_actual_result_keyword(prompt: str) -> str | None:
    text = str(prompt or "").strip()
    patterns = (
        r"实际结果.*?(?:包含|含有|提到|写了|出现|是|为)\s*[「『\"]?([^」』\"，。；;]{2,40})",
        r"(?:包含|含有|提到)\s*[「『\"]?([^」』\"，。；;]{2,40})[」』\"]?.*?实际结果",
        r"实际结果.*?(总控|断路器|显示|计算|数据|接口|报错|异常)",
    )
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            token = str(match.group(1)).strip()
            if token and token not in {"什么", "哪些", "如何", "怎样"}:
                return token
    implicit = extract_search_keyword(text) or extract_implicit_keyword(text)
    if implicit and mentions_actual_result(text):
        return implicit
    return None


def wants_actual_result_term_analysis(prompt: str) -> bool:
    """统计实际结果文本中的高频词/词语。"""
    text = str(prompt or "").strip()
    if mentions_actual_result(text):
        return bool(
            re.search(
                r"(词|词语|词频|高频词|关键字|关键词).*(最多|最高|频繁|常见|出现)|"
                r"实际结果.*(词|词语|词频).*(最多|最高|频繁|常见|出现)|"
                r"出现.*(词|词语).*(最多|最高|频繁|常见)",
                text,
            )
        )
    return bool(re.search(r"实际结果.*(词|词语|词频|高频词)", text))


def infer_dataset_from_prompt(prompt: str) -> str | None:
    """推断查询数据集：work_items / defects / test_plans / test_plan_cases / test_plan_steps / actual_results。"""
    text = prompt.strip()
    if mentions_actual_result(text) or (
        re.search(r"预期结果|步骤描述", text) and mentions_test_step(text)
    ):
        if wants_actual_result_analysis(text):
            return "actual_results"
        return "actual_results"
    if mentions_test_step(text) and (
        extract_case_identifier(text)
        or extract_test_plan_name(text)
        or mentions_test_plan_case(text)
    ):
        return "test_plan_steps"
    if mentions_test_plan_case(text) or (
        extract_case_result_values(text)
        and (extract_test_plan_name(text) or mentions_test_plan(text))
    ):
        return "test_plan_cases"
    if mentions_test_plan(text):
        return "test_plans"

    is_defect = bool(
        re.search(
            r"缺陷|bug|问题单|故障单|故障|报错|异常|issue|质量问题|"
            r"缺陷分析|缺陷数据|缺陷情况|缺陷概况|缺陷质量|缺陷风险|缺陷积压",
            text,
            re.IGNORECASE,
        )
    )
    is_work = bool(re.search(r"工作项|工单|待办|任务", text))
    if is_defect and not is_work:
        return "defects"
    if is_work and not is_defect:
        return "work_items"
    return None


def mentions_defect(prompt: str) -> bool:
    text = prompt.strip()
    return bool(
        re.search(
            r"缺陷|bug|问题单|故障单|故障|报错|异常|issue|质量问题",
            text,
            re.IGNORECASE,
        )
    )


def mentions_work_item(prompt: str) -> bool:
    return bool(re.search(r"工作项|工单|待办|任务", str(prompt or "").strip()))


def is_defect_focused_analysis(prompt: str) -> bool:
    """用户明确要缺陷维度的分析/质量/风险洞察。"""
    text = prompt.strip()
    return bool(
        re.search(
            r"缺陷.*(分析|质量|风险|积压|概况|情况|洞察|评估|解读|报告|总结|趋势|瓶颈|密度|闭环)|"
            r"(分析|评估|解读|洞察|报告|总结).*(缺陷|bug|质量问题)|"
            r"缺陷数据|缺陷整体|缺陷现状|质量情况|质量风险",
            text,
            re.IGNORECASE,
        )
    )


def resolve_query_dataset(
    prompt: str,
    scope: dict[str, Any] | None = None,
    slot_base: dict[str, Any] | None = None,
) -> str:
    """
    解析本轮查询主数据集：显式 NL > 会话槽位 > 当前 ALM 页签 > 默认工作项。
    保证在缺陷页签下的口语问法默认查缺陷库。
    """
    hinted = infer_dataset_from_prompt(prompt)
    if hinted:
        return hinted
    test_datasets = {
        "test_plans",
        "test_plan_cases",
        "test_plan_steps",
        "test_cases",
        "actual_results",
    }
    if slot_base and str(slot_base.get("dataset", "")).strip() in {
        "work_items",
        "defects",
        *test_datasets,
    }:
        return str(slot_base["dataset"])
    scope_dataset = str((scope or {}).get("dataset", "")).strip()
    if scope_dataset in test_datasets and (scope or {}).get("on_alm_page"):
        if not mentions_defect(prompt) and not mentions_work_item(prompt):
            if scope_dataset == "test_cases":
                return "test_plan_cases"
            return scope_dataset
    if scope_dataset in {"work_items", "defects"} and (scope or {}).get("on_alm_page"):
        if scope_dataset == "defects" and not mentions_work_item(prompt):
            return "defects"
        if scope_dataset == "work_items" and not mentions_defect(prompt):
            return "work_items"
    return "work_items"


def resolve_query_context(
    prompt: str,
    scope: dict[str, Any] | None = None,
    slot_base: dict[str, Any] | None = None,
) -> tuple[str, bool, bool]:
    """返回 (主数据集, 是否提及缺陷, 是否提及工作项)。"""
    is_defect = mentions_defect(prompt)
    is_work = mentions_work_item(prompt)
    primary = resolve_query_dataset(prompt, scope, slot_base)
    return primary, is_defect, is_work


def list_tool_for_dataset(dataset: str) -> str:
    if dataset == "defects":
        return "query_defects"
    if dataset == "work_items":
        return "query_work_items"
    if dataset == "test_plans":
        return "query_test_plans"
    if dataset in {"test_plan_cases", "test_cases"}:
        return "query_test_plan_cases"
    if dataset == "test_plan_steps":
        return "query_test_plan_steps"
    if dataset == "actual_results":
        return "query_actual_results"
    return "query_work_items"


def assignee_field_label(dataset: str, person_role: str = "") -> str:
    if dataset == "defects":
        if person_role == "assignee":
            return "负责人"
        return "创建人"
    return "负责人"


def defect_person_distribution_label(person_role: str = "creator") -> str:
    return "负责人分布" if person_role == "assignee" else "创建人分布"


def infer_defect_person_role(prompt: str) -> str:
    """
    缺陷按人聚合时的角色：默认创建人（提交 BUG 的人）。
    仅当用户明确问负责人/指派时，才按 assign_name 统计。
    """
    text = prompt.strip()
    if re.search(r"负责人|指派|谁负责|担当|分配给|处理人|跟进人|指派给", text):
        return "assignee"
    if re.search(
        r"创建人|提出人|提交人|谁提|谁提交|提交的|提交\s*bug|提交\s*BUG|"
        r"谁创建|谁提出|提交者|提bug|提BUG",
        text,
        re.IGNORECASE,
    ):
        return "creator"
    return "creator"


def wants_project_wide_analysis(prompt: str) -> bool:
    """跨工作项/缺陷/测试计划的全项目、综合类分析。"""
    text = prompt.strip()
    return bool(
        re.search(
            r"全项目|整个项目|项目整体|项目全貌|项目情况|项目数据|"
            r"全面分析|综合分析|综合情况|整体情况|整体数据|"
            r"工作项.*缺陷|缺陷.*工作项|研发.*测试|交付.*质量|"
            r"项目.*(健康|风险|问题|状况|现状)",
            text,
        )
    )


def wants_solution_recommendations(prompt: str) -> bool:
    """用户需要解决方案、改善措施类输出。"""
    text = prompt.strip()
    return bool(
        re.search(
            r"怎么办|如何解决|解决方案|如何改善|怎么改善|如何优化|"
            r"优化建议|改进措施|处理建议|行动建议|应对.*(措施|方案)|"
            r"应该.*(做|采取|处理)|下一步.*(做|怎么)|给出.*(建议|方案|措施)",
            text,
        )
    )


def wants_count_only(prompt: str) -> bool:
    """用户只要数量，不需要样例列表。"""
    text = prompt.strip()
    if re.search(r"列表|有哪些|列出|显示|看看|列举|样例|明细|详情", text):
        return False
    return bool(re.search(r"多少|几个|数量|总数|共有|一共|几条|有多少|还剩", text))


def wants_list_samples(prompt: str) -> bool:
    text = prompt.strip()
    return bool(re.search(r"列表|有哪些|列出|显示|看看|列举|样例|明细|详情|都是什么", text))


AGGREGATE_DIMENSIONS: dict[str, dict[str, str]] = {
    "defect_type": {
        "label": "软件类型",
        "expr": "COALESCE(NULLIF(TRIM(defect_software_type_value), ''), '（未填类型）')",
        "datasets": "defects",
    },
    "priority": {
        "label": "优先级",
        "expr": "COALESCE(NULLIF(TRIM(priority_value), ''), '（未填优先级）')",
        "datasets": "both",
    },
    "project": {
        "label": "项目",
        "expr": "COALESCE(NULLIF(TRIM(project_name), ''), '（未填项目）')",
        "datasets": "both",
    },
    "sprint": {
        "label": "迭代",
        "expr": "COALESCE(NULLIF(TRIM(sprint_name), ''), '（未填迭代）')",
        "datasets": "both",
    },
    "status": {
        "label": "状态",
        "expr": "COALESCE(NULLIF(TRIM(status_name), ''), '（未填状态）')",
        "datasets": "both",
    },
}


def infer_aggregate_dimension(prompt: str) -> str | None:
    """推断用户要按哪个维度做分布/排行分析。"""
    text = prompt.strip()
    if re.search(
        r"软件类型|bug类型|BUG类型|缺陷类型|什么类型|哪种类型|哪类|类型分布|"
        r"种类|什么种类|哪种bug|什么bug类型",
        text,
        re.IGNORECASE,
    ):
        return "defect_type"
    if re.search(r"优先级|紧急程度|高优|priority", text, re.IGNORECASE):
        return "priority"
    if re.search(r"哪个项目|哪些项目|项目分布|按项目|哪一?个项目", text):
        return "project"
    if re.search(r"迭代|冲刺|sprint", text, re.IGNORECASE):
        return "sprint"
    if re.search(r"状态分布|各状态|按状态|哪种状态|什么状态", text):
        return "status"
    if re.search(r"类型|种类", text, re.IGNORECASE) and re.search(
        r"bug|BUG|缺陷", text, re.IGNORECASE
    ):
        return "defect_type"
    return None


def wants_dimension_analysis(prompt: str) -> bool:
    """按类型/优先级/项目等维度的分布或「哪种最多」类分析。"""
    text = prompt.strip()
    if infer_aggregate_dimension(text):
        return True
    return bool(
        re.search(
            r"分布|占比|比例|构成|结构|集中在|主要集中|"
            r"哪种最多|哪类最多|什么最多|哪些最多|哪个最多|"
            r"最多的是什么|最多的是哪",
            text,
        )
        and re.search(r"类型|种类|优先级|项目|状态|迭代", text)
    )


def wants_dimension_rank_query(prompt: str) -> bool:
    """「BUG 什么类型最多」类：需要维度聚合，而非明细列表。"""
    text = prompt.strip()
    if not re.search(r"最多|最大|最少|排行|排名|第一|TOP|top", text, re.IGNORECASE):
        return False
    return bool(infer_aggregate_dimension(text)) or bool(
        re.search(r"哪种|哪类|什么类型|哪些类型|什么种类", text, re.IGNORECASE)
    )


def extract_search_fields(prompt: str) -> list[str] | None:
    text = prompt.strip()
    if re.search(r"标题(里|中|上)?(包含|含有|有|含)|只在标题", text):
        return ["task_name"]
    if re.search(r"描述(里|中|上)?(包含|含有|有|含)|只在描述", text):
        return ["description_text"]
    if re.search(r"编号(里|中|上)?(包含|含有|有|含)|按编号", text):
        return ["task_number", "task_key"]
    return None


def detect_select_fields(prompt: str) -> list[str] | None:
    """根据问句推断样例表需要展示的字段键。"""
    text = prompt.strip()
    fields: list[str] = []
    rules = (
        (r"工时|预估|剩余工时|登记工时|manhour", "manhour_summary"),
        (r"截止|到期|逾期|deadline", "deadline"),
        (r"子任务", "sub_tasks"),
        (r"迭代|冲刺|sprint", "sprint"),
        (r"优先级|紧急", "priority"),
        (r"父项|父任务|parent", "parent_label"),
        (r"创建人|提出人", "owner"),
    )
    for pattern, key in rules:
        if re.search(pattern, text, re.IGNORECASE) and key not in fields:
            fields.append(key)
    explicit = re.findall(
        r"(?:只要|需要|带上|显示|展示|列出)(?:字段)?[：:]\s*([^\n，。；;]+)",
        text,
    )
    for chunk in explicit:
        for token in re.split(r"[、,，\s]+", chunk):
            token = token.strip()
            for key, (label, _) in SAMPLE_DISPLAY_FIELDS.items():
                if token in {key, label} and key not in fields:
                    fields.append(key)
    return fields or None


def parse_snapshot_filters_from_prompt(
    prompt: str,
    *,
    focused_member_name: str = "",
) -> dict[str, Any]:
    """解析快照查询附加条件，供工具 args 合并。"""
    text = str(prompt or "").strip()
    result: dict[str, Any] = {}
    projects = extract_project_names(text)
    if projects:
        result["project_names"] = projects
        result["project_match_fuzzy"] = True
    sprints = extract_sprint_names(text)
    if sprints:
        result["sprint_names"] = sprints
        result["sprint_match_fuzzy"] = True
    priorities = extract_priority_values(text)
    if priorities:
        result["priority_values"] = priorities
    deadline_mode = extract_deadline_mode(text)
    if deadline_mode:
        result["deadline_mode"] = deadline_mode
    search_fields = extract_search_fields(text)
    if search_fields:
        result["search_fields"] = search_fields
    select_fields = detect_select_fields(text)
    if select_fields:
        result["select_fields"] = select_fields
    assignee = extract_self_assignee(text, focused_member_name) or extract_assignee_name(text)
    if assignee:
        result["assignee_names"] = [assignee]
    keyword = extract_search_keyword(text) or extract_implicit_keyword(text)
    if keyword:
        result["keyword"] = keyword
    dataset = infer_dataset_from_prompt(text)
    if dataset:
        result["dataset"] = dataset
    return result


def infer_sample_table_columns(
    prompt: str = "",
    select_fields: list[str] | None = None,
) -> list[tuple[str, str]]:
    """返回样例表 (列标题, 行字段键)。"""
    base_keys = ["number", "name", "status", "project", "assignee"]
    extra_keys: list[str] = []
    merged_field_keys: list[str] = []
    for key in (detect_select_fields(prompt) or []) + (select_fields or []):
        if key not in merged_field_keys:
            merged_field_keys.append(key)
    for key in merged_field_keys:
        if key not in base_keys and key not in extra_keys:
            extra_keys.append(key)
    columns: list[tuple[str, str]] = []
    for key in base_keys + extra_keys:
        spec = SAMPLE_DISPLAY_FIELDS.get(key)
        if spec:
            columns.append(spec)
    return columns or [
        SAMPLE_DISPLAY_FIELDS["number"],
        SAMPLE_DISPLAY_FIELDS["name"],
        SAMPLE_DISPLAY_FIELDS["status"],
        SAMPLE_DISPLAY_FIELDS["project"],
        SAMPLE_DISPLAY_FIELDS["assignee"],
    ]


def merge_snapshot_tool_args(
    prompt: str,
    base: dict[str, Any] | None = None,
    *,
    focused_member_name: str = "",
) -> dict[str, Any]:
    """将 NL 解析结果并入工具参数（显式 args 优先）。"""
    merged = dict(base or {})
    parsed = parse_snapshot_filters_from_prompt(prompt, focused_member_name=focused_member_name)
    for key, value in parsed.items():
        if key not in merged or merged[key] in (None, "", []):
            merged[key] = value
    return merged
