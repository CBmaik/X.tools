"""MCP JSON 配置加载。"""

from __future__ import annotations

import json
from pathlib import Path

from components.test_mgmt.test_mgmt_mcp_registry import (
    clear_mcp_registry,
    list_mcp_servers,
    list_mcp_tools,
    load_mcp_servers_from_json,
    mcp_load_errors,
)


def test_load_mcp_servers_from_json(tmp_path: Path):
    clear_mcp_registry()
    cfg = tmp_path / "mcp_servers.json"
    cfg.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "demo": {
                        "command": "echo",
                        "args": ["hi"],
                        "tools": [{"name": "ping", "description": "ping"}],
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    summary = load_mcp_servers_from_json(cfg, clear=True)
    assert summary["servers"] == 1
    assert summary["tools"] == 1
    assert "demo__ping" in list_mcp_tools()
    servers = list_mcp_servers()
    assert servers[0]["name"] == "demo"
    # stub 未连接
    from components.test_mgmt.test_mgmt_mcp_registry import execute_mcp_tool

    r = execute_mcp_tool("demo__ping", {})
    assert r["ok"] is False
    assert "尚未连接" in str(r.get("error") or "")


def test_load_missing_config(tmp_path: Path):
    clear_mcp_registry()
    summary = load_mcp_servers_from_json(tmp_path / "nope.json", clear=True)
    assert summary["errors"]
    assert mcp_load_errors()
