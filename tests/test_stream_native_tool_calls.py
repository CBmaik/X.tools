"""流式原生 tool_calls 累积。"""

from __future__ import annotations

from types import SimpleNamespace

from components.ai.deepseek_stream import (
    accumulate_stream_tool_calls,
    consume_chat_completion_stream,
    extract_delta_tool_call_fragments,
    finalize_stream_tool_calls,
)


def test_accumulate_and_finalize_tool_calls():
    buckets: dict[int, dict] = {}
    accumulate_stream_tool_calls(
        buckets,
        [
            {"index": 0, "id": "call_1", "name": "read_file", "arguments": None},
            {"index": 0, "id": None, "name": None, "arguments": '{"path":'},
            {"index": 0, "id": None, "name": None, "arguments": '"a.md"}'},
        ],
    )
    calls = finalize_stream_tool_calls(buckets)
    assert len(calls) == 1
    assert calls[0]["name"] == "read_file"
    assert calls[0]["arguments"]["path"] == "a.md"
    assert calls[0]["id"] == "call_1"


def test_finalize_skips_bad_json():
    buckets = {0: {"id": "x", "name": "grep", "arguments": "{not-json"}}
    assert finalize_stream_tool_calls(buckets) == []


def test_consume_stream_collects_tool_calls():
    def _delta(tool_calls=None, content=None):
        return SimpleNamespace(tool_calls=tool_calls, content=content, reasoning_content=None)

    chunks = [
        SimpleNamespace(
            choices=[
                SimpleNamespace(
                    delta=_delta(
                        tool_calls=[
                            SimpleNamespace(
                                index=0,
                                id="c1",
                                function=SimpleNamespace(name="list_files", arguments=""),
                            )
                        ]
                    )
                )
            ]
        ),
        SimpleNamespace(
            choices=[
                SimpleNamespace(
                    delta=_delta(
                        tool_calls=[
                            SimpleNamespace(
                                index=0,
                                id=None,
                                function=SimpleNamespace(
                                    name=None, arguments='{"pattern":"*.md"}'
                                ),
                            )
                        ]
                    )
                )
            ]
        ),
        SimpleNamespace(choices=[SimpleNamespace(delta=_delta(content="ok"))]),
    ]
    content, reasoning, calls = consume_chat_completion_stream(
        chunks, cancelled=lambda: False
    )
    assert content == "ok"
    assert reasoning == ""
    assert len(calls) == 1
    assert calls[0]["name"] == "list_files"
    assert calls[0]["arguments"]["pattern"] == "*.md"


def test_extract_fragments_from_dict_delta():
    frags = extract_delta_tool_call_fragments(
        {"tool_calls": [{"index": 1, "id": "a", "function": {"name": "grep", "arguments": "{}"}}]}
    )
    assert frags[0]["index"] == 1
    assert frags[0]["name"] == "grep"
