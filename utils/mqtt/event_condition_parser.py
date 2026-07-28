"""事件输出条件解析与求值。

expression 形如 `Ala_OverVoltage == 1` / `Ala_OverVoltage = 1` / `>= 1` 等。
LHS 为测点 key，RHS 为阈值。支持运算符：== != >= <= > < =。
"""
from __future__ import annotations

import re
from typing import Optional, Tuple

# 运算符按长度降序匹配，避免 `=` 误吞 `==`、`>=` 等
_OPERATORS = ("==", "!=", ">=", "<=", ">", "<", "=")
_OPERATOR_PATTERN = re.compile(r"\s*(==|!=|>=|<=|>|<|=)\s*")


def parse_expression(expression: str) -> Optional[Tuple[str, str, str]]:
    """解析 expression 为 (lhs_key, op, rhs)。

    返回 None 表示无法解析（空串、无运算符等）。
    """
    if not expression:
        return None
    text = expression.strip()
    # 多行条件只取第一行（事件多条件按首条触发）
    first_line = text.splitlines()[0].strip() if text else ""
    if not first_line:
        return None
    match = _OPERATOR_PATTERN.search(first_line)
    if not match:
        return None
    op = match.group(1)
    lhs = first_line[: match.start()].strip()
    rhs = first_line[match.end():].strip()
    if not lhs:
        return None
    # `=` 视为 `==`
    normalized_op = "==" if op == "=" else op
    return lhs, normalized_op, rhs


def _coerce(value: str):
    """尝试转 float，失败则返回原字符串（去首尾空白）。"""
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return ""
    try:
        f = float(s)
        # 整数尽量保持整型比较语义
        if f.is_integer():
            return int(f)
        return f
    except (TypeError, ValueError):
        return s


def evaluate(val, op: str, rhs) -> bool:
    """对 val <op> rhs 求值。数值优先数值比较，否则字符串比较。"""
    lhs_v = _coerce(val)
    rhs_v = _coerce(rhs)
    numeric = isinstance(lhs_v, (int, float)) and isinstance(rhs_v, (int, float))
    try:
        if op == "==":
            return (lhs_v == rhs_v) if numeric else (str(lhs_v) == str(rhs_v))
        if op == "!=":
            return (lhs_v != rhs_v) if numeric else (str(lhs_v) != str(rhs_v))
        if not numeric:
            # 非数值仅支持 == / !=，其余运算符不成立
            return False
        if op == ">":
            return lhs_v > rhs_v
        if op == "<":
            return lhs_v < rhs_v
        if op == ">=":
            return lhs_v >= rhs_v
        if op == "<=":
            return lhs_v <= rhs_v
    except Exception:
        return False
    return False


def condition_holds(expression: str, point_key: str, val) -> bool:
    """expression 引用的测点 key 与 point_key 一致且条件成立时返回 True。"""
    parsed = parse_expression(expression)
    if parsed is None:
        return False
    lhs, op, rhs = parsed
    if lhs != point_key:
        return False
    return evaluate(val, op, rhs)
