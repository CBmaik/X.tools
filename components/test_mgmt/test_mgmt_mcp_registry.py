"""MCP 工具注册表：内存 handler + JSON 配置加载。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

_MCP_HANDLERS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {}
_MCP_SERVERS: dict[str, dict[str, Any]] = {}
_MCP_LOAD_ERRORS: list[str] = []


def list_mcp_tools() -> list[str]:
    """返回已注册的 MCP 工具名。"""
    return sorted(_MCP_HANDLERS.keys())


def list_mcp_servers() -> list[dict[str, Any]]:
    """已加载的 server 配置快照。"""
    out: list[dict[str, Any]] = []
    for name, info in sorted(_MCP_SERVERS.items()):
        out.append(
            {
                "name": name,
                "command": info.get("command"),
                "args": list(info.get("args") or []),
                "url": info.get("url"),
                "tools": list(info.get("tools") or []),
                "error": info.get("error"),
                "status": info.get("status", "loaded"),
            }
        )
    return out


def mcp_load_errors() -> list[str]:
    return list(_MCP_LOAD_ERRORS)


def register_mcp_tool(
    name: str,
    handler: Callable[[dict[str, Any]], dict[str, Any]],
) -> None:
    """注册 MCP 工具 handler(args) -> result dict。"""
    key = str(name or "").strip()
    if not key:
        raise ValueError("MCP 工具名不能为空")
    if key.startswith("mcp__"):
        key = key[5:]
    _MCP_HANDLERS[key] = handler


def clear_mcp_registry() -> None:
    _MCP_HANDLERS.clear()
    _MCP_SERVERS.clear()
    _MCP_LOAD_ERRORS.clear()


def execute_mcp_tool(name: str, args: dict[str, Any] | None) -> dict[str, Any]:
    """执行已注册 MCP 工具；name 可不含 mcp__ 前缀。"""
    tool = str(name or "").strip()
    if tool.startswith("mcp__"):
        tool = tool[5:]
    handler = _MCP_HANDLERS.get(tool)
    if handler is None:
        return {
            "ok": False,
            "tool": f"mcp__{tool}",
            "error": f"未注册的 MCP 工具: {tool}",
        }
    payload = args if isinstance(args, dict) else {}
    try:
        result = handler(payload)
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "tool": f"mcp__{tool}",
            "error": str(exc),
        }
    if not isinstance(result, dict):
        return {
            "ok": False,
            "tool": f"mcp__{tool}",
            "error": "MCP handler 必须返回 dict",
        }
    out = dict(result)
    out.setdefault("tool", f"mcp__{tool}")
    out.setdefault("ok", bool(out.get("ok", True)))
    return out


def _default_config_path() -> Path:
    # 仓库 config/mcp_servers.json；相对本文件上溯到项目根
    here = Path(__file__).resolve()
    root = here.parents[2]
    return root / "config" / "mcp_servers.json"


def load_mcp_servers_from_json(
    path: str | Path | None = None,
    *,
    clear: bool = False,
) -> dict[str, Any]:
    """从 JSON 加载 MCP server 列表并注册占位/静态 tools。

    JSON 形状::
        {
          "mcpServers": {
            "demo": {
              "command": "npx",
              "args": ["-y", "server"],
              "env": {},
              "tools": [{"name": "ping", "description": "..."}]
            },
            "remote": {"url": "http://127.0.0.1:3100", "tools": []}
          }
        }

    当前不拉起真实 MCP 进程；若配置含 tools 则注册返回「未连接」的 stub，
    失败写入 mcp_load_errors 供 UI 展示。
    """
    if clear:
        clear_mcp_registry()
    cfg_path = Path(path) if path else _default_config_path()
    summary: dict[str, Any] = {
        "path": str(cfg_path),
        "servers": 0,
        "tools": 0,
        "errors": [],
    }
    if not cfg_path.is_file():
        msg = f"MCP 配置不存在: {cfg_path}"
        _MCP_LOAD_ERRORS.append(msg)
        summary["errors"].append(msg)
        return summary
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        msg = f"MCP 配置解析失败: {exc}"
        _MCP_LOAD_ERRORS.append(msg)
        summary["errors"].append(msg)
        return summary

    servers = data.get("mcpServers") if isinstance(data, dict) else None
    if not isinstance(servers, dict):
        msg = "MCP 配置缺少 mcpServers 对象"
        _MCP_LOAD_ERRORS.append(msg)
        summary["errors"].append(msg)
        return summary

    for server_name, spec in servers.items():
        name = str(server_name or "").strip()
        if not name or not isinstance(spec, dict):
            continue
        info: dict[str, Any] = {
            "command": spec.get("command"),
            "args": list(spec.get("args") or []),
            "env": dict(spec.get("env") or {}) if isinstance(spec.get("env"), dict) else {},
            "url": spec.get("url"),
            "tools": [],
            "status": "configured",
            "error": None,
        }
        tools_spec = spec.get("tools")
        if not isinstance(tools_spec, list):
            tools_spec = []
        if not tools_spec and not info.get("command") and not info.get("url"):
            info["error"] = "缺少 command/url/tools"
            info["status"] = "error"
            _MCP_LOAD_ERRORS.append(f"{name}: {info['error']}")
            summary["errors"].append(info["error"])
        for tool_item in tools_spec:
            if isinstance(tool_item, str):
                tool_name = tool_item.strip()
                desc = ""
            elif isinstance(tool_item, dict):
                tool_name = str(tool_item.get("name") or "").strip()
                desc = str(tool_item.get("description") or "")
            else:
                continue
            if not tool_name:
                continue
            full = f"{name}__{tool_name}" if "__" not in tool_name else tool_name

            def _make_handler(s=name, t=tool_name, d=desc):
                def _handler(args: dict[str, Any]) -> dict[str, Any]:
                    return {
                        "ok": False,
                        "error": (
                            f"MCP server `{s}` 工具 `{t}` 已配置但尚未连接运行时"
                            + (f"（{d}）" if d else "")
                        ),
                        "meta": {"server": s, "tool": t, "args": args},
                    }

                return _handler

            register_mcp_tool(full, _make_handler())
            info["tools"].append(full)
            summary["tools"] += 1
        _MCP_SERVERS[name] = info
        summary["servers"] += 1
    return summary
