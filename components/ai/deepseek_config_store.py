from __future__ import annotations

import os
from datetime import datetime

from components.ai.deepseek_stream import (
    STREAM_ENABLED_KEY,
    THINKING_ENABLED_KEY,
    parse_stream_enabled,
    parse_thinking_enabled,
)
from components.ai.xiaotai_config_store import (
    SECTION_CREDENTIALS,
    load_xiaotai_config_section,
    save_xiaotai_config_section,
)


DEEPSEEK_CREDENTIALS_FILE = "xiaotai_config.json"  # legacy alias → unified config
API_KEY_KEY = "api_key"
BASE_URL_KEY = "base_url"
MODEL_KEY = "model"
SYSTEM_PROMPT_KEY = "system_prompt"
UPDATED_AT_KEY = "updated_at"
VISION_MODEL_KEY = "vision_model"
VISION_API_KEY_KEY = "vision_api_key"
VISION_MODEL_NAME_KEY = "vision_model_name"
TAVILY_API_KEY_KEY = "tavily_api_key"

DEFAULT_BASE_URL = "https://ai-model.chint.com/api"
DEFAULT_MODEL = "deepseek-v4"
DEFAULT_SYSTEM_PROMPT = "You are a helpful assistant."
DEFAULT_VISION_MODEL = "qwen-vl"
DEFAULT_VISION_MODEL_NAME = "正泰私有化Qwen-VL"

# 内置 AI 配置：打包后无需本地 credentials 节即可使用小泰。
EMBEDDED_DEEPSEEK_CONFIG: dict[str, object] = {
    API_KEY_KEY: "sk-c945fc69-f0c0-425c-8abb-500c1c52ccbe",
    BASE_URL_KEY: DEFAULT_BASE_URL,
    MODEL_KEY: DEFAULT_MODEL,
    SYSTEM_PROMPT_KEY: DEFAULT_SYSTEM_PROMPT,
    THINKING_ENABLED_KEY: True,
    STREAM_ENABLED_KEY: True,
    VISION_MODEL_KEY: DEFAULT_VISION_MODEL,
    VISION_API_KEY_KEY: "sk-bf39920f-3a7f-4591-9157-329a44711d39",
    VISION_MODEL_NAME_KEY: DEFAULT_VISION_MODEL_NAME,
}

ALM_ASSISTANT_SYSTEM_PROMPT = """你是「小泰」，本应用中的 ALM 智能助手。
你可以帮助用户理解 ALM 工作项与缺陷、本地数据同步、筛选与统计问法，并可基于本地库撰写工作周报。
本地数据库（data/alm_tasks.db）含已同步的工作项、缺陷与测试计划/用例/步骤快照；请先完成 ALM 页同步。
数据类问题会优先查本地库；支持口语化条件（项目/迭代/负责人/提出人/优先级/截止/关键词）与多轮追问。
在 ALM「缺陷」页签下的模糊问法默认查缺陷库；缺陷按人统计默认指创建人/提出人（测试角色），研发处理人称负责人。
「写周报」默认统计本周创建的事项。
回答请用清晰中文，简洁有条理；涉及数字时提醒用户先在 ALM 页完成同步。
不要编造未提供的 API 数据或工单详情。"""


def _embedded_defaults() -> dict[str, str | bool]:
    return {
        API_KEY_KEY: str(EMBEDDED_DEEPSEEK_CONFIG.get(API_KEY_KEY, "")).strip(),
        BASE_URL_KEY: str(EMBEDDED_DEEPSEEK_CONFIG.get(BASE_URL_KEY, DEFAULT_BASE_URL)).strip()
        or DEFAULT_BASE_URL,
        MODEL_KEY: str(EMBEDDED_DEEPSEEK_CONFIG.get(MODEL_KEY, DEFAULT_MODEL)).strip() or DEFAULT_MODEL,
        SYSTEM_PROMPT_KEY: str(EMBEDDED_DEEPSEEK_CONFIG.get(SYSTEM_PROMPT_KEY, DEFAULT_SYSTEM_PROMPT)).strip()
        or DEFAULT_SYSTEM_PROMPT,
        THINKING_ENABLED_KEY: parse_thinking_enabled(
            EMBEDDED_DEEPSEEK_CONFIG.get(THINKING_ENABLED_KEY, False)
        ),
        STREAM_ENABLED_KEY: parse_stream_enabled(
            EMBEDDED_DEEPSEEK_CONFIG.get(STREAM_ENABLED_KEY, True)
        ),
        VISION_MODEL_KEY: str(
            EMBEDDED_DEEPSEEK_CONFIG.get(VISION_MODEL_KEY, DEFAULT_VISION_MODEL)
        ).strip()
        or DEFAULT_VISION_MODEL,
        VISION_API_KEY_KEY: str(
            EMBEDDED_DEEPSEEK_CONFIG.get(VISION_API_KEY_KEY, "")
        ).strip(),
        VISION_MODEL_NAME_KEY: str(
            EMBEDDED_DEEPSEEK_CONFIG.get(VISION_MODEL_NAME_KEY, DEFAULT_VISION_MODEL_NAME)
        ).strip()
        or DEFAULT_VISION_MODEL_NAME,
        TAVILY_API_KEY_KEY: "",
    }


def _merge_file_overrides(data: dict[str, str | bool], file_data: dict[str, object]) -> None:
    if file_data.get(API_KEY_KEY):
        data[API_KEY_KEY] = str(file_data[API_KEY_KEY]).strip()
    if file_data.get(BASE_URL_KEY):
        data[BASE_URL_KEY] = str(file_data[BASE_URL_KEY]).strip() or data[BASE_URL_KEY]
    if file_data.get(MODEL_KEY):
        data[MODEL_KEY] = str(file_data[MODEL_KEY]).strip() or data[MODEL_KEY]
    if file_data.get(SYSTEM_PROMPT_KEY):
        data[SYSTEM_PROMPT_KEY] = str(file_data[SYSTEM_PROMPT_KEY]).strip() or data[SYSTEM_PROMPT_KEY]
    if THINKING_ENABLED_KEY in file_data:
        data[THINKING_ENABLED_KEY] = parse_thinking_enabled(file_data[THINKING_ENABLED_KEY])
    if STREAM_ENABLED_KEY in file_data:
        data[STREAM_ENABLED_KEY] = parse_stream_enabled(file_data[STREAM_ENABLED_KEY])
    if VISION_MODEL_KEY in file_data and str(file_data.get(VISION_MODEL_KEY) or "").strip():
        data[VISION_MODEL_KEY] = str(file_data[VISION_MODEL_KEY]).strip()
    if VISION_API_KEY_KEY in file_data and str(file_data.get(VISION_API_KEY_KEY) or "").strip():
        data[VISION_API_KEY_KEY] = str(file_data[VISION_API_KEY_KEY]).strip()
    if VISION_MODEL_NAME_KEY in file_data and str(file_data.get(VISION_MODEL_NAME_KEY) or "").strip():
        data[VISION_MODEL_NAME_KEY] = str(file_data[VISION_MODEL_NAME_KEY]).strip()
    if TAVILY_API_KEY_KEY in file_data and str(file_data.get(TAVILY_API_KEY_KEY) or "").strip():
        data[TAVILY_API_KEY_KEY] = str(file_data[TAVILY_API_KEY_KEY]).strip()


def load_deepseek_config() -> dict[str, str | bool]:
    data = _embedded_defaults()
    _merge_file_overrides(data, load_xiaotai_config_section(SECTION_CREDENTIALS))
    env_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if env_key:
        data[API_KEY_KEY] = env_key
    vision_env = os.environ.get("VISION_API_KEY", "").strip()
    if vision_env:
        data[VISION_API_KEY_KEY] = vision_env
    tavily_env = os.environ.get("TAVILY_API_KEY", "").strip()
    if tavily_env:
        data[TAVILY_API_KEY_KEY] = tavily_env
    return data


def apply_vision_model_if_needed(
    config: dict[str, str | bool],
    *,
    has_images: bool,
) -> dict[str, str | bool]:
    """有图片时切换到视觉模型；关闭 thinking（多数 VL 不支持）。"""
    out = dict(config)
    if not has_images:
        return out
    vision_model = str(out.get(VISION_MODEL_KEY, "") or "").strip()
    if not vision_model:
        return out
    out[MODEL_KEY] = vision_model
    vision_key = str(out.get(VISION_API_KEY_KEY, "") or "").strip()
    if vision_key:
        out[API_KEY_KEY] = vision_key
    out[THINKING_ENABLED_KEY] = False
    return out


def resolve_system_prompt(host: object | None = None) -> str:
    """按当前页面选择系统提示；ALM / BI 页注入界面上下文。"""
    config = load_deepseek_config()
    custom = str(config.get(SYSTEM_PROMPT_KEY, DEFAULT_SYSTEM_PROMPT)).strip()
    if host is None:
        return custom or DEFAULT_SYSTEM_PROMPT

    from components.bi.bi_ui_context import (
        BI_ASSISTANT_SYSTEM_PROMPT,
        format_bi_dashboard_hint,
        resolve_bi_dashboard_context,
    )

    bi_context = resolve_bi_dashboard_context(host)
    if bi_context.get("on_bi_page"):
        hint = format_bi_dashboard_hint(bi_context)
        parts = [BI_ASSISTANT_SYSTEM_PROMPT]
        if hint:
            parts.append(f"当前 BI 看板快照：\n{hint}")
        if custom and custom != DEFAULT_SYSTEM_PROMPT:
            parts.append(f"额外说明：{custom}")
        return "\n\n".join(parts)

    from components.ai.alm_ui_context import format_scope_hint, resolve_alm_query_scope

    scope = resolve_alm_query_scope(host)
    if not scope.get("on_alm_page"):
        return custom or DEFAULT_SYSTEM_PROMPT

    hint = format_scope_hint(scope)
    parts = [ALM_ASSISTANT_SYSTEM_PROMPT]
    if hint:
        parts.append(f"当前 ALM 界面上下文：\n{hint}")
    if custom and custom != DEFAULT_SYSTEM_PROMPT:
        parts.append(f"额外说明：{custom}")
    return "\n\n".join(parts)


def save_deepseek_config(
    *,
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    system_prompt: str | None = None,
    thinking_enabled: bool | None = None,
    stream_enabled: bool | None = None,
) -> None:
    current = load_deepseek_config()
    if api_key is not None:
        current[API_KEY_KEY] = api_key.strip()
    if base_url is not None:
        current[BASE_URL_KEY] = (base_url.strip() or DEFAULT_BASE_URL)
    if model is not None:
        current[MODEL_KEY] = (model.strip() or DEFAULT_MODEL)
    if system_prompt is not None:
        current[SYSTEM_PROMPT_KEY] = (system_prompt.strip() or DEFAULT_SYSTEM_PROMPT)
    if thinking_enabled is not None:
        current[THINKING_ENABLED_KEY] = bool(thinking_enabled)
    if stream_enabled is not None:
        current[STREAM_ENABLED_KEY] = bool(stream_enabled)

    payload = {
        API_KEY_KEY: current[API_KEY_KEY],
        BASE_URL_KEY: current[BASE_URL_KEY],
        MODEL_KEY: current[MODEL_KEY],
        SYSTEM_PROMPT_KEY: current[SYSTEM_PROMPT_KEY],
        THINKING_ENABLED_KEY: current.get(THINKING_ENABLED_KEY, False),
        STREAM_ENABLED_KEY: current.get(STREAM_ENABLED_KEY, True),
        VISION_MODEL_KEY: current.get(VISION_MODEL_KEY, DEFAULT_VISION_MODEL),
        VISION_API_KEY_KEY: current.get(VISION_API_KEY_KEY, ""),
        VISION_MODEL_NAME_KEY: current.get(VISION_MODEL_NAME_KEY, DEFAULT_VISION_MODEL_NAME),
        UPDATED_AT_KEY: datetime.now().isoformat(timespec="seconds"),
    }
    save_xiaotai_config_section(SECTION_CREDENTIALS, payload)
