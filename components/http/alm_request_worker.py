from __future__ import annotations

import gzip
import http.client
import json
import ssl
import zlib
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from PyQt6.QtCore import QObject, QRunnable, pyqtSignal

from .alm_session_store import derive_authorization_from_cookie, normalize_cookie_header


ALM_POST_URL = "https://alm.chint.com/project/api/project/team/CRAtQDGm/items/graphql?t=group-task-data"
ALM_POST_BODY = {
    "query": "{\n    buckets (\n      groupBy: $groupBy\n      orderBy: $groupOrderBy\n      pagination: $pagination\n      filter: $groupFilter\n    ) {\n      key\n      \n      tasks (\n        filterGroup: $filterGroup\n        orderBy: $orderBy\n        limit: 5000\n        \n      ) {\n        \n    key\n    name\n    uuid\n    serverUpdateStamp\n    number\n    path\n    subTaskCount\n    subTaskDoneCount\n    position\n    status {\n      uuid\n      name\n      category\n    }\n    deadline(unit: ONESDATE)\n    subTasks {\n      uuid\n    }\n    issueType {\n      uuid\n      manhourStatisticMode\n    }\n    subIssueType {\n      uuid\n      manhourStatisticMode\n    }\n    project {\n      uuid\n    }\n    parent {\n      uuid\n    }\n    estimatedHours\n    remainingManhour\n    totalEstimatedHours\n    totalRemainingHours\n    issueTypeScope {\n      uuid\n    }\n\n        \n        name\n      \n        \n    sprint {\n      key\n      uuid\n      name\n    }\n  \n      \n        \n    project {\n      key\n      uuid\n      name\n    }\n  \n      \n        \n    priority {\n      bgColor\n      color\n      uuid\n      value\n      position\n    }\n  \n      \n        \n    status {\n      uuid\n      name\n    }\n  \n      \n        \n    assign {\n      key\n      uuid\n      name\n      avatar\n    }\n  \n      \n        \n    owner {\n      key\n      uuid\n      name\n      avatar\n    }\n  \n      \n        createTime\n      deadline(unit: ONESDATE)\n        totalManhour\n      \n      }\n      pageInfo {\n        count\n        totalCount\n        startPos\n        startCursor\n        endPos\n        endCursor\n        hasNextPage\n        preciseCount\n      }\n    }\n    __extensions\n  }",
    "variables": {
        "groupBy": {"tasks": {}},
        "groupOrderBy": None,
        "orderBy": {"assign": {"namePinyin": "ASC"}, "createTime": "DESC"},
        "filterGroup": [
            {
                "issueType_in": ["HRHZf2hJ", "Lr6qJkkf"],
                "statusCategory_in": ["to_do", "in_progress"],
                "assign_in": ["$*userGroup:BY8qzaBF"],
                "createTime_range": {"gte": "2026-01-01"},
            }
        ],
        "search": None,
        "pagination": {"limit": 50, "preciseCount": False},
    },
}


def normalize_authorization_header(value: str | None) -> str | None:
    if value is None:
        return None

    normalized = value.strip()
    if not normalized:
        return None

    if normalized.lower().startswith("authorization:"):
        normalized = normalized.split(":", 1)[1].strip()

    if normalized.startswith("Bearer "):
        return normalized

    if normalized.startswith("Bearer"):
        token = normalized[len("Bearer"):].strip()
        return f"Bearer {token}" if token else "Bearer"

    if " " not in normalized and "\t" not in normalized:
        return f"Bearer {normalized}"

    return normalized


class AlmRequestSignals(QObject):
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)


class AlmRequestTask(QRunnable):
    def __init__(
        self,
        url: str = ALM_POST_URL,
        payload: dict[str, Any] | None = None,
        authorization: str | None = None,
        cookie: str | None = None,
    ):
        super().__init__()
        self.url = url
        self.payload = payload if payload is not None else ALM_POST_BODY
        self.authorization = authorization
        self.cookie = cookie
        self.credential_type = "cookie" if cookie else "authorization"
        self.signals = AlmRequestSignals()

    def run(self) -> None:
        conn = None
        try:
            request_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            parsed = urlsplit(self.url)
            if parsed.scheme != "https" or not parsed.hostname:
                raise ValueError(f"Unsupported URL: {self.url}")

            conn = http.client.HTTPSConnection(
                parsed.hostname,
                parsed.port or 443,
                timeout=30,
                context=ssl.create_default_context(),
            )

            body_bytes = json.dumps(self.payload, ensure_ascii=False).encode("utf-8")
            headers = {
                "Content-Type": "application/json;charset=UTF-8",
            }
            cookie_header = normalize_cookie_header(self.cookie)
            if cookie_header:
                headers["Cookie"] = cookie_header
            auth_header = normalize_authorization_header(self.authorization)
            if not auth_header and cookie_header:
                auth_header = normalize_authorization_header(derive_authorization_from_cookie(cookie_header))
            if auth_header:
                headers["Authorization"] = auth_header

            path = parsed.path or "/"
            if parsed.query:
                path = f"{path}?{parsed.query}"

            conn.request("POST", path, body=body_bytes, headers=headers)
            response = conn.getresponse()
            response_body = response.read()
            self.signals.finished.emit(self._build_result(response, response_body, request_time))
        except Exception as exc:
            self.signals.error.emit(str(exc))
        finally:
            if conn is not None:
                conn.close()

    def _build_result(
        self,
        response: http.client.HTTPResponse,
        response_body: bytes,
        request_time: str,
    ) -> dict[str, str]:
        response_preview = self._format_response_preview(response, response_body)
        return {
            "method": "POST",
            "url": self.url,
            "request_body": json.dumps(self.payload, ensure_ascii=False, indent=2),
            "status": str(response.status),
            "request_time": request_time,
            "response_preview": response_preview,
            "credential_type": self.credential_type,
        }

    def _format_response_preview(self, response: http.client.HTTPResponse, response_body: bytes) -> str:
        raw = self._decode_response_body(response, response_body)
        try:
            data = json.loads(raw)
            return json.dumps(data, ensure_ascii=False, indent=2)
        except Exception:
            text = raw.strip()
            return text if text else "(empty response)"

    def _decode_response_body(self, response: http.client.HTTPResponse, response_body: bytes) -> str:
        encoding = (response.getheader("Content-Encoding") or "").lower().strip()
        data = response_body
        try:
            if encoding == "gzip":
                data = gzip.decompress(response_body)
            elif encoding == "deflate":
                data = zlib.decompress(response_body)
            elif encoding == "br":
                try:
                    import brotli  # type: ignore

                    data = brotli.decompress(response_body)
                except Exception:
                    data = response_body
            elif encoding == "zstd":
                try:
                    import zstandard  # type: ignore

                    data = zstandard.ZstdDecompressor().decompress(response_body)
                except Exception:
                    data = response_body
        except Exception:
            data = response_body

        charset = "utf-8"
        content_type = response.getheader("Content-Type") or ""
        if "charset=" in content_type:
            charset = content_type.split("charset=", 1)[1].split(";", 1)[0].strip() or "utf-8"

        try:
            return data.decode(charset, errors="replace")
        except Exception:
            return data.decode("utf-8", errors="replace")
