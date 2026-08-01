"""TOOL_SPECS registry consistency: schemas, handlers, no phantoms."""

from __future__ import annotations

from components.test_mgmt.test_mgmt_agent_tools import (
    AGENT_OPENAI_TOOLS,
    AGENT_TOOLS_SYSTEM_EXTRA,
    BROWSER_TRACE_ACTION_TOOLS,
    BROWSER_TRACE_COMMENT_TOOLS,
    BROWSER_UI_TOOLS,
    IMPLEMENTED_TOOL_NAMES,
    TOOL_NAME_ALIASES,
    TOOL_SPECS,
    execute_tool,
)


def _openai_names() -> set[str]:
    return {item["function"]["name"] for item in AGENT_OPENAI_TOOLS}


def test_openai_tools_generated_from_specs():
    names = _openai_names()
    assert "move_file" in names
    assert "copy_file" in names
    assert "glob" not in names  # alias, not native schema
    assert "task" not in names  # fail-closed stub, not advertised to API
    for name in names:
        assert name in IMPLEMENTED_TOOL_NAMES


def test_system_extra_lists_registered_tools():
    assert "`list_files`" in AGENT_TOOLS_SYSTEM_EXTRA
    assert "`move_file`" in AGENT_TOOLS_SYSTEM_EXTRA
    assert "`browser_navigate`" in AGENT_TOOLS_SYSTEM_EXTRA
    assert "search_replace" in AGENT_TOOLS_SYSTEM_EXTRA


def test_browser_ui_matches_trace_sets():
    assert BROWSER_TRACE_ACTION_TOOLS | BROWSER_TRACE_COMMENT_TOOLS == BROWSER_UI_TOOLS
    assert BROWSER_TRACE_ACTION_TOOLS.isdisjoint(BROWSER_TRACE_COMMENT_TOOLS)


def test_timeline_tool_ui_subset_of_registry():
    from components.test_mgmt.test_mgmt_timeline import (
        STEP_TOOL_ATTACH,
        STEP_TOOL_PREFETCH,
        TOOL_UI,
    )

    host_only = {STEP_TOOL_ATTACH, STEP_TOOL_PREFETCH, "read", "search"}
    for key in TOOL_UI:
        if key in host_only:
            continue
        assert key in IMPLEMENTED_TOOL_NAMES, f"TOOL_UI phantom: {key}"


def test_registry_covers_handlers_no_phantoms(tmp_path):
    """Every non-alias registry tool has a handler; OpenAI tools are not phantoms."""
    root = tmp_path / "p"
    root.mkdir()
    openai_names = _openai_names()
    # Handlers exist for all openai + task + aliases' targets
    for name in sorted(openai_names | {"task"}):
        result = execute_tool(name, {}, project_root=str(root))
        assert isinstance(result, dict)
        assert result.get("tool") == name or result.get("ok") is not None
        # Must not be "unknown tool"
        err = str(result.get("error") or "")
        assert not err.startswith("未知工具"), (name, err)

    # Aliases resolve (glob → list_files)
    for alias, target in TOOL_NAME_ALIASES.items():
        assert target in IMPLEMENTED_TOOL_NAMES
        r = execute_tool(alias, {"pattern": "*.md"}, project_root=str(root))
        assert r.get("tool") == target
        assert "未知工具" not in str(r.get("error") or "")

    # Spec names without openai/alias still handled (task)
    for spec in TOOL_SPECS:
        name = str(spec["name"])
        if spec.get("alias_of"):
            continue
        r = execute_tool(name, {}, project_root=str(root))
        assert "未知工具" not in str(r.get("error") or ""), name
