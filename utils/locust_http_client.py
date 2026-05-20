"""同步 HTTP 客户端，供网关注册、自动发现、模型导入等后台任务使用。"""

from __future__ import annotations

from typing import Any, Dict, Mapping, Optional, Union

import requests

JsonData = Union[Mapping[str, Any], list, str, int, float, bool, None]


class LocustHttpClient:
    """基于 requests 的轻量 HTTP 客户端（GET / POST，JSON 请求体）。"""

    def __init__(self, timeout: float = 30) -> None:
        self._timeout = timeout
        self._session = requests.Session()
        self._session.headers.setdefault(
            "Content-Type", "application/json; charset=utf-8"
        )
        self._session.headers.setdefault("Accept", "application/json")

    def get(
        self,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        return self._request("GET", url, headers=headers, **kwargs)

    def post(
        self,
        url: str,
        data: Optional[JsonData] = None,
        headers: Optional[Dict[str, str]] = None,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        return self._request("POST", url, headers=headers, json_body=data, **kwargs)

    def _request(
        self,
        method: str,
        url: str,
        *,
        headers: Optional[Dict[str, str]] = None,
        json_body: Optional[JsonData] = None,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        try:
            response = self._session.request(
                method,
                url,
                headers=headers,
                json=json_body,
                timeout=self._timeout,
                **kwargs,
            )
            content = response.text
            parsed_json: Any = None
            if content:
                try:
                    parsed_json = response.json()
                except ValueError:
                    parsed_json = None
            return {
                "status_code": response.status_code,
                "content": content,
                "json": parsed_json,
            }
        except requests.RequestException as exc:
            message = str(exc)
            return {
                "status_code": None,
                "content": message,
                "json": None,
                "error": message,
            }
