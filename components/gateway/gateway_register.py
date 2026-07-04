import base64
import hashlib
import hmac
import json
import time
from typing import Any

from PyQt6.QtCore import pyqtSignal

from utils.async_task import AsyncTask, AsyncTaskFinishedSignal
from utils.crypto_utils import decrypt_dev_sec
from utils.locust_http_client import LocustHttpClient
from utils.logger import global_logger


class GatewayRegisterSignal(AsyncTaskFinishedSignal):
    """Gateway register result signal."""

    register_result = pyqtSignal(bool, str, str, dict)


class GatewayRegisterTask(AsyncTask):
    """Run gateway register + triadAuth in a background task."""

    _SUCCESS_MESSAGE = "认证注册成功"

    def __init__(
        self,
        signal: GatewayRegisterSignal,
        device_key,
        product_key,
        prod_secret,
        platform_address,
    ):
        super().__init__(signal)
        self.signal = signal
        self.device_key = device_key
        self.product_key = product_key
        self.prod_secret = prod_secret
        self.platform_address = platform_address

    @staticmethod
    def _preview(value: Any, limit: int = 500) -> str:
        if value is None:
            return "无"
        if isinstance(value, (dict, list)):
            text = json.dumps(value, ensure_ascii=False)
        else:
            text = str(value)
        text = text.strip()
        if len(text) > limit:
            return text[:limit] + "..."
        return text or "无"

    @staticmethod
    def _response_message(response: dict | None) -> str:
        payload = response.get("json") if isinstance(response, dict) else None
        if isinstance(payload, dict):
            for key in ("message", "msg", "error", "errorMessage"):
                value = payload.get(key)
                if value:
                    return str(value)
            code = payload.get("code")
            if code not in (None, ""):
                return f"code={code}"
        content = response.get("content") if isinstance(response, dict) else None
        return GatewayRegisterTask._preview(content)

    @staticmethod
    def _detail(
        *,
        stage: str,
        reason: str,
        suggestion: str,
        status_code: Any = None,
        platform_message: Any = None,
        exception: Exception | None = None,
    ) -> str:
        lines = [
            f"当前阶段：{stage}",
            f"失败原因：{reason}",
            f"建议处理：{suggestion}",
        ]
        tech_parts = []
        if status_code is not None:
            tech_parts.append(f"HTTP {status_code}")
        if platform_message not in (None, ""):
            tech_parts.append(f"平台返回：{GatewayRegisterTask._preview(platform_message)}")
        if exception is not None:
            tech_parts.append(f"异常摘要：{type(exception).__name__}: {exception}")
        if tech_parts:
            lines.append("技术详情：" + "；".join(tech_parts))
        return "\n".join(lines)

    def _emit_failure(
        self,
        message: str,
        *,
        stage: str,
        reason: str,
        suggestion: str,
        response: dict | None = None,
        exception: Exception | None = None,
    ) -> None:
        detail = self._detail(
            stage=stage,
            reason=reason,
            suggestion=suggestion,
            status_code=response.get("status_code") if isinstance(response, dict) else None,
            platform_message=self._response_message(response) if response else None,
            exception=exception,
        )
        self.signal.register_result.emit(False, message, detail, {})

    def _emit_incomplete_register(self, reason: str, response: dict | None = None) -> None:
        self._emit_failure(
            "认证注册失败：平台返回的注册结果不完整。",
            stage="设备注册",
            reason=reason,
            suggestion=(
                "请确认 ProductKey、DeviceKey、ProdSecret 与平台设备信息一致，"
                "并确认设备未被禁用或已被其他产品占用。"
            ),
            response=response,
        )

    def _emit_incomplete_triad(self, reason: str, response: dict | None = None) -> None:
        self._emit_failure(
            "认证注册失败：未获取到 MQTT 连接信息。",
            stage="三端认证",
            reason=reason,
            suggestion="请检查设备是否已在平台启用，并确认协议类型为 MQTT。",
            response=response,
        )

    @staticmethod
    def _sign(params: dict, secret: str) -> str:
        sorted_params = sorted([(k, v) for k, v in params.items() if v], key=lambda x: x[0])
        sign_data = "".join([f"{k}{v}" for k, v in sorted_params])
        digest = hmac.new(
            secret.encode("utf-8"),
            sign_data.encode("utf-8"),
            hashlib.sha256,
        ).digest()
        return base64.b64encode(digest).decode("utf-8")

    @staticmethod
    def _first_dev(response_json: Any, *, field_path: str) -> tuple[dict | None, str | None]:
        if not isinstance(response_json, dict):
            return None, f"平台响应不是 JSON 对象，无法读取 {field_path}"
        data = response_json.get("data")
        if not isinstance(data, dict):
            return None, f"平台响应缺少 data 对象，无法读取 {field_path}"
        devs = data.get("devs")
        if not isinstance(devs, list) or not devs:
            return None, f"平台响应缺少 data.devs 数组，无法读取 {field_path}"
        first = devs[0]
        if not isinstance(first, dict):
            return None, f"平台响应 data.devs[0] 不是对象，无法读取 {field_path}"
        return first, None

    def _format_success_content(self, decrypted_info: str) -> str:
        try:
            info_dict = json.loads(decrypted_info)
            if isinstance(info_dict, dict):
                display_content = "\n".join([f"{key}：{value}" for key, value in info_dict.items()])
            else:
                display_content = decrypted_info
        except json.JSONDecodeError:
            display_content = decrypted_info

        report_topic = (
            f"persistent://aiot/mqtt/iot/{self.product_key}/{self.device_key}/report"
        )
        set_topic = report_topic.replace("/report", "/set")
        return (
            "认证注册成功\n"
            "可点击右上角同步按钮，将以下连接参数写入当前 MQTT 页签配置。\n"
            f"{display_content}\n"
            f"ReportTopic：{report_topic}\n"
            f"SetTopic：{set_topic}"
        )

    def _run(self):
        try:
            client = LocustHttpClient()
            current_time = int(time.time() * 1000)

            register_request_body = {
                "devs": [
                    {
                        "prodKey": self.product_key,
                        "devKey": self.device_key,
                        "time": current_time,
                        "sign": self._sign(
                            {
                                "devKey": self.device_key,
                                "prodKey": self.product_key,
                                "time": current_time,
                            },
                            self.prod_secret,
                        ),
                    }
                ]
            }

            register_url = f"{self.platform_address}/api/iotCloudGateway/v1/register"
            register_response = client.post(register_url, data=register_request_body)

            if register_response.get("status_code") != 200:
                global_logger.error(f"注册失败：{self._response_message(register_response)}")
                self._emit_failure(
                    "认证注册失败：无法访问平台接口。",
                    stage="设备注册",
                    reason="注册接口请求失败或平台返回非成功状态。",
                    suggestion="请检查平台地址、网络连接、接口服务状态。若平台返回错误码，请根据 code/message 排查。",
                    response=register_response,
                )
                return

            register_dev, reason = self._first_dev(
                register_response.get("json"),
                field_path="data.devs[0].devSec",
            )
            if reason:
                global_logger.warning(reason)
                self._emit_incomplete_register(reason, register_response)
                return

            dev_sec = register_dev.get("devSec")
            if not dev_sec:
                reason = "平台响应缺少 data.devs[0].devSec"
                global_logger.warning(reason)
                self._emit_incomplete_register(reason, register_response)
                return

            try:
                decrypted_dev_sec = decrypt_dev_sec(dev_sec, self.prod_secret)
            except Exception as exc:
                global_logger.error("解密 devSec 失败", exc_info=True)
                self._emit_failure(
                    "认证注册失败：平台返回的数据无法解密。",
                    stage="设备注册",
                    reason="注册接口返回的 devSec 无法使用当前 ProdSecret 解密。",
                    suggestion="请重点检查 ProdSecret 是否正确，或设备密钥是否与当前产品匹配。",
                    response=register_response,
                    exception=exc,
                )
                return

            triad_auth_time = int(time.time() * 1000)
            triad_request_body = {
                "devs": [
                    {
                        "prodKey": self.product_key,
                        "devKey": self.device_key,
                        "protoc": "MQTT",
                        "protoCntVer": "3.1.1",
                        "time": triad_auth_time,
                        "sign": self._sign(
                            {
                                "devKey": self.device_key,
                                "prodKey": self.product_key,
                                "protoc": "MQTT",
                                "protoCntVer": "3.1.1",
                                "time": triad_auth_time,
                            },
                            decrypted_dev_sec,
                        ),
                    }
                ]
            }

            triad_url = f"{self.platform_address}/api/iotCloudGateway/v1/triadAuth"
            triad_response = client.post(triad_url, data=triad_request_body)

            if triad_response.get("status_code") != 200:
                global_logger.error(f"三端认证失败：{self._response_message(triad_response)}")
                self._emit_failure(
                    "认证注册失败：无法获取 MQTT 连接信息。",
                    stage="三端认证",
                    reason="三端认证接口请求失败或平台返回非成功状态。",
                    suggestion="请检查设备是否已在平台启用，并确认协议类型为 MQTT。",
                    response=triad_response,
                )
                return

            triad_dev, reason = self._first_dev(
                triad_response.get("json"),
                field_path="data.devs[0].info",
            )
            if reason:
                global_logger.warning(reason)
                self._emit_incomplete_triad(reason, triad_response)
                return

            info = triad_dev.get("info")
            if not info:
                reason = "平台响应缺少 data.devs[0].info"
                global_logger.warning(reason)
                self._emit_incomplete_triad(reason, triad_response)
                return

            try:
                decrypted_info = decrypt_dev_sec(info, decrypted_dev_sec)
            except Exception as exc:
                global_logger.error("解密 info 失败", exc_info=True)
                self._emit_failure(
                    "认证注册失败：平台返回的数据无法解密。",
                    stage="三端认证",
                    reason="三端认证返回的 info 无法使用设备密钥解密。",
                    suggestion="请重点检查 ProdSecret 是否正确，或设备密钥是否与当前产品匹配。",
                    response=triad_response,
                    exception=exc,
                )
                return

            display_content = self._format_success_content(decrypted_info)
            self.signal.register_result.emit(
                True,
                self._SUCCESS_MESSAGE,
                display_content,
                {},
            )
        except Exception as exc:
            global_logger.error("认证流程异常", exc_info=True)
            self._emit_failure(
                "认证注册失败：处理认证结果时发生异常。",
                stage="认证流程",
                reason="认证流程异常，未能完成设备注册或三端认证。",
                suggestion="请重试；如果持续失败，请查看日志中的异常详情。",
                exception=exc,
            )
