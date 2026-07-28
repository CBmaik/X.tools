"""Thin HTTP client for the perf-server sidecar API (v1)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Optional


class PerfHttpClient:
    def __init__(self, base_url: str, timeout: float = 5.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _request(
        self,
        method: str,
        path: str,
        body: Optional[dict] = None,
        timeout: Optional[float] = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        data = None
        headers = {"Accept": "application/json"}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:
                raw = resp.read().decode("utf-8")
                if not raw:
                    return {}
                return json.loads(raw)
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")
            try:
                payload = json.loads(detail) if detail else {}
            except Exception:
                payload = {"error": detail or str(e)}
            raise RuntimeError(payload.get("error") or payload.get("message") or str(e)) from e
        except urllib.error.URLError as e:
            raise RuntimeError(f"无法连接性能服务: {e.reason}") from e

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health", timeout=2.0)

    @staticmethod
    def health_ok(data: dict[str, Any]) -> bool:
        return bool(data.get("ok"))

    @staticmethod
    def health_supports_auth(data: dict[str, Any]) -> bool:
        """True when a /health payload advertises auth with API build >= 5."""
        features = data.get("features") or {}
        try:
            build = int(features.get("build") or 0)
        except (TypeError, ValueError):
            build = 0
        return bool(data.get("ok")) and bool(features.get("auth")) and build >= 5

    def is_healthy(self) -> bool:
        try:
            return self.health_ok(self.health())
        except Exception:
            return False

    def supports_auth(self, health_data: Optional[dict[str, Any]] = None) -> bool:
        """True when sidecar advertises auth with API build >= 5.

        Pass health_data to reuse an already-fetched /health response.
        """
        try:
            data = health_data if health_data is not None else self.health()
            return self.health_supports_auth(data)
        except Exception:
            return False

    def submit_audit(
        self,
        urls: list[str],
        *,
        runs: int = 1,
        network: str = "4g",
        form_factor: str = "mobile",
        lighthouse: bool = True,
        trace: bool = True,
        headless: bool = True,
        browser_channel: str = "auto",
        auth_auto: bool = True,
        auth: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "urls": urls,
            "runs": runs,
            "network": network,
            "formFactor": form_factor,
            "lighthouse": lighthouse,
            "trace": trace,
            "headless": bool(headless),
            "browserChannel": str(browser_channel or "auto"),
            "authAuto": bool(auth_auto),
            "ignoreThresholds": False,
        }
        if auth:
            body["auth"] = auth
        return self._request(
            "POST",
            "/v1/audits",
            body,
            timeout=15.0,
        )

    def get_job(self, job_id: str) -> dict[str, Any]:
        return self._request("GET", f"/v1/audits/{job_id}", timeout=10.0)

    def report_url(self, job_id: str) -> str:
        return f"{self.base_url}/v1/audits/{job_id}/report"
