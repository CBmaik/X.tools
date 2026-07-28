"""IoT edge autoDiscover API: request signing and async activation task."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import uuid
from typing import Any, Dict, Optional, Tuple

from utils.async_task import AsyncTask
from utils.crypto_utils import decrypt_dev_sec
from utils.locust_http_client import LocustHttpClient
from utils.logger import global_logger

from .gateway_register import GatewayRegisterSignal

EDGE_SIGN_PEPPER = "#chint@edge"
DEFAULT_MODEL = "SMGGate"
GATEWAY_MODEL_OPTIONS = ("SMGGate", "VegaGate", "TitanGate")
AUTO_DISCOVER_PATH = "/api/iotCloudGateway/v1/edge/autoDiscover"

# 菜单顺序：测试 → 开发 → 预发 → 生产（dict 插入序即展示序）
GATEWAY_PLATFORM_ADDRESS_OPTIONS = {
    "https://test-workbench.chintx.com:443": "测试环境-平台",
    "https://test-iot-gateway.chintx.com:31191": "测试环境-解决方案",
    "https://dev-workbench.chintx.com:443": "开发环境-平台",
    "https://test-workbench.chintx.com:30005": "开发环境-解决方案",
    "https://uat-workbench.chintx.com:8443": "预发环境-平台",
    "https://uat-iot-auth.chintx.com:9010": "预发环境-解决方案",
    "https://iot-gateway.chintx.com:8009": "生产环境-平台",
    "https://iot-gateway.chintx.com:9010": "生产环境-解决方案",
}

MANUAL_REGISTER_FIELD_ALIASES: Dict[str, Tuple[str, ...]] = {
    "device_key": ("device_key", "deviceKey", "devKey"),
    "product_key": ("product_key", "productKey", "prodKey", "pid"),
    "prod_secret": ("prod_secret", "prodSecret", "productSecret", "product_secret"),
    "platform_address": ("platform_address", "platformAddress"),
}

REQUIRED_MANUAL_REGISTER_FIELDS = (
    "device_key",
    "product_key",
    "prod_secret",
    "platform_address",
)


def manual_register_credentials_complete(credentials: dict | None) -> bool:
    """手动注册三要素 + 平台地址是否已齐备（可跳过 autoDiscover）。"""
    if not credentials:
        return False
    return all(
        str(credentials.get(field) or "").strip()
        for field in REQUIRED_MANUAL_REGISTER_FIELDS
    )


def _first_non_empty_str(data: dict, keys: Tuple[str, ...]) -> Optional[str]:
    for key in keys:
        value = data.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return None


def _normalize_payload_dict(data: dict) -> dict:
    if "deviceKey" not in data and isinstance(data.get("devs"), list):
        devs = data.get("devs") or []
        if devs and isinstance(devs[0], dict):
            return devs[0]
    return data


def _build_manual_prefill(data: dict, platform_address_fallback: str) -> Optional[dict]:
    """Map decrypted autoDiscover JSON to manual-register form fields."""
    result: dict = {}
    for field, aliases in MANUAL_REGISTER_FIELD_ALIASES.items():
        value = _first_non_empty_str(data, aliases)
        if value:
            result[field] = value

    device_key = result.get("device_key")
    if not result.get("product_key") and device_key and len(device_key) >= 5:
        result["product_key"] = device_key[:5]

    if not result.get("platform_address") and platform_address_fallback:
        result["platform_address"] = platform_address_fallback.strip()

    missing = [field for field in REQUIRED_MANUAL_REGISTER_FIELDS if not result.get(field)]
    if missing:
        global_logger.warning(
            f"autoDiscover 解密 JSON 缺少手动注册字段: {', '.join(missing)}；"
            f"可用键: {list(data.keys())}"
        )
        return None
    return result


def _build_display_content(data: dict, prefill: dict) -> str:
    """Format result panel text from API payload and resolved prefill."""
    lines = [
        f"{key}：{value}"
        for key, value in data.items()
        if key not in ("prodKey", "productKey") and value is not None and str(value).strip()
    ]
    device_key = prefill.get("device_key")
    product_key = prefill.get("product_key")
    if device_key and product_key:
        report_topic = f"persistent://aiot/mqtt/iot/{product_key}/{device_key}/report"
        lines.append(f"ReportTopic：{report_topic}")
        lines.append(f"SetTopic：{report_topic.replace('/report', '/set')}")
    return "\n".join(lines)


def resolve_auto_discover_payload(
    data: Any,
    platform_address_fallback: str,
) -> Tuple[str, Optional[dict]]:
    """Return (result panel text, manual-register prefill or None)."""
    if data is None:
        return "", None
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except json.JSONDecodeError:
            return data, None

    if not isinstance(data, dict):
        return json.dumps(data, ensure_ascii=False, indent=2), None

    data = _normalize_payload_dict(data)
    prefill = _build_manual_prefill(data, platform_address_fallback)
    if not prefill:
        return _build_display_content(data, {}), None
    return _build_display_content(data, prefill), prefill


def extract_manual_register_fields(
    data: Any,
    platform_address_fallback: Optional[str] = None,
) -> Optional[dict]:
    """Thin wrapper for tests and callers that only need prefill."""
    _, prefill = resolve_auto_discover_payload(data, platform_address_fallback or "")
    return prefill


def _emit_result(
    signal: GatewayRegisterSignal,
    success: bool,
    message: str,
    display: str = "",
    prefill: Optional[dict] = None,
) -> None:
    signal.register_result.emit(success, message, display, prefill or {})


def format_mac_from_dev_sn(dev_sn: str) -> str:
    """Derive MAC from the last 12 characters of gateway SN (colon every 2 chars, uppercased)."""
    sn = (dev_sn or "").strip()
    if len(sn) < 12:
        raise ValueError(f"网关 SN 长度不足 12 位，无法生成 MAC：{dev_sn!r}")
    tail = sn[-12:].upper()
    return ":".join(tail[i : i + 2] for i in range(0, 12, 2))


def _info_json(info: Optional[dict]) -> str:
    if not info:
        return ""
    return json.dumps(info, separators=(",", ":"), ensure_ascii=False)


def build_sign_plaintext(
    dev_sn: str,
    model: str,
    rand: str,
    time_ms: int,
    info: Optional[dict] = None,
) -> str:
    """Build the plaintext string signed by the edge autoDiscover API."""
    parts = [f"devSn{dev_sn}"]
    if info:
        parts.append(f"info{_info_json(info)}")
    parts.extend(
        [
            f"model{model}",
            f"rand{rand}",
            f"time{time_ms}",
            EDGE_SIGN_PEPPER,
        ]
    )
    return "".join(parts)


def compute_sign(
    dev_sn: str,
    model: str,
    rand: str,
    time_ms: int,
    info: Optional[dict] = None,
) -> str:
    """HMAC-SHA256(dev_sn, plaintext) encoded as standard Base64."""
    plaintext = build_sign_plaintext(dev_sn, model, rand, time_ms, info)
    digest = hmac.new(
        dev_sn.encode("utf-8"),
        plaintext.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    return base64.b64encode(digest).decode("utf-8")


def build_request_body(
    dev_sn: str,
    model: str = DEFAULT_MODEL,
    rand: Optional[str] = None,
    time_ms: Optional[int] = None,
) -> dict:
    """Build a signed autoDiscover POST body."""
    mac = format_mac_from_dev_sn(dev_sn)
    info = {"mac": mac}
    rand_value = rand or str(uuid.uuid4())
    time_value = time_ms if time_ms is not None else int(time.time() * 1000)
    sign = compute_sign(dev_sn, model, rand_value, time_value, info)
    return {
        "time": time_value,
        "devSn": dev_sn,
        "model": model,
        "rand": rand_value,
        "info": info,
        "sign": sign,
    }


def _looks_like_encrypted_hex(value: str) -> bool:
    text = (value or "").strip()
    if len(text) < 32 or len(text) % 2 != 0:
        return False
    try:
        int(text, 16)
        return True
    except ValueError:
        return False


def _extract_encrypted_info(data: dict) -> Optional[str]:
    """Read encrypted info hex from autoDiscover / triadAuth-style payloads."""
    info = data.get("info")
    if isinstance(info, str) and info.strip():
        return info.strip()

    devs = data.get("devs")
    if isinstance(devs, list) and devs and isinstance(devs[0], dict):
        nested = devs[0].get("info")
        if isinstance(nested, str) and nested.strip():
            return nested.strip()
    return None


def _parse_auto_discover_data(data: Any, dev_sn: str) -> Any:
    """Decrypt response info with devSn when ciphertext is present."""
    if data is None:
        return None
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except json.JSONDecodeError:
            return data

    if not isinstance(data, dict):
        return data

    if any(k in data for k in ("deviceKey", "host", "port", "clientId")):
        return data

    encrypted_info = _extract_encrypted_info(data)
    if not encrypted_info or not _looks_like_encrypted_hex(encrypted_info):
        return data

    global_logger.info(f"autoDiscover 获取到 info 密文：{encrypted_info[:80]}...")
    decrypted_info = decrypt_dev_sec(encrypted_info, dev_sn)
    global_logger.info(f"autoDiscover 解密后的 info：{decrypted_info}")

    try:
        return json.loads(decrypted_info)
    except json.JSONDecodeError:
        return decrypted_info


class GatewayAutoDiscoverTask(AsyncTask):
    """Async task: POST edge/autoDiscover for automatic gateway activation."""

    def __init__(
        self,
        signal: GatewayRegisterSignal,
        dev_sn: str,
        platform_address: str,
        model: str = DEFAULT_MODEL,
    ):
        super().__init__(signal)
        self.signal = signal
        self.dev_sn = (dev_sn or "").strip()
        self.platform_address = (platform_address or "").rstrip("/")
        self.model = model

    def _run(self):
        try:
            request_body = build_request_body(self.dev_sn, self.model)
            url = f"{self.platform_address}{AUTO_DISCOVER_PATH}"
            client = LocustHttpClient()

            global_logger.info(
                f"autoDiscover 请求: devSn={self.dev_sn}, url={url}, "
                f"body={json.dumps(request_body, ensure_ascii=False)}"
            )

            response = client.post(url, data=request_body)
            status_code = response.get("status_code")
            response_json = response.get("json") or {}

            if status_code != 200:
                error_msg = response.get("content") or str(response_json) or "未知错误"
                global_logger.error(f"autoDiscover HTTP 失败: {error_msg}")
                _emit_result(
                    self.signal,
                    False,
                    f"自动发现请求失败（HTTP {status_code}）：{error_msg}",
                )
                return

            if not response_json.get("success"):
                message = response_json.get("message") or str(response_json)
                global_logger.error(f"autoDiscover 业务失败: {response_json}")
                _emit_result(self.signal, False, f"自动发现失败：{message}（非自组网；若已有 DeviceKey 请切到「手动连接」激活）")
                return

            raw_data = response_json.get("data")
            global_logger.info(f"autoDiscover 成功，原始 data: {raw_data}")
            try:
                parsed_data = _parse_auto_discover_data(raw_data, self.dev_sn)
            except Exception as e:
                error_msg = f"解密响应 info 失败：{e}"
                global_logger.error(error_msg, exc_info=True)
                _emit_result(self.signal, False, error_msg)
                return

            display_content, prefill = resolve_auto_discover_payload(
                parsed_data, self.platform_address
            )
            if not prefill:
                _emit_result(
                    self.signal,
                    False,
                    "自动发现成功，但响应缺少手动注册所需字段"
                    "（device_key、product_key、prod_secret、platform_address）。",
                    display_content,
                )
                return

            _emit_result(
                self.signal,
                True,
                "自动发现成功，正在执行注册认证...",
                display_content,
                prefill,
            )
        except ValueError as e:
            global_logger.error(f"autoDiscover 参数错误: {e}")
            _emit_result(self.signal, False, str(e))
        except Exception as e:
            error_msg = f"自动发现异常：{e}"
            global_logger.error(error_msg, exc_info=True)
            _emit_result(self.signal, False, error_msg)
