"""Vision model config routing tests."""

from __future__ import annotations

from components.ai.deepseek_config_store import (
    API_KEY_KEY,
    MODEL_KEY,
    THINKING_ENABLED_KEY,
    VISION_API_KEY_KEY,
    VISION_MODEL_KEY,
    apply_vision_model_if_needed,
)


def test_apply_vision_switches_model_and_key():
    cfg = {
        MODEL_KEY: "deepseek-v4",
        API_KEY_KEY: "sk-text",
        VISION_MODEL_KEY: "qwen-vl",
        VISION_API_KEY_KEY: "sk-vision",
        THINKING_ENABLED_KEY: True,
    }
    out = apply_vision_model_if_needed(cfg, has_images=True)
    assert out[MODEL_KEY] == "qwen-vl"
    assert out[API_KEY_KEY] == "sk-vision"
    assert out[THINKING_ENABLED_KEY] is False
    # original untouched
    assert cfg[MODEL_KEY] == "deepseek-v4"


def test_apply_vision_noop_without_images():
    cfg = {
        MODEL_KEY: "deepseek-v4",
        API_KEY_KEY: "sk-text",
        VISION_MODEL_KEY: "qwen-vl",
        VISION_API_KEY_KEY: "sk-vision",
        THINKING_ENABLED_KEY: True,
    }
    out = apply_vision_model_if_needed(cfg, has_images=False)
    assert out[MODEL_KEY] == "deepseek-v4"
    assert out[API_KEY_KEY] == "sk-text"
    assert out[THINKING_ENABLED_KEY] is True
