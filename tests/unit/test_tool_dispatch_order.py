"""A hop's tool calls run one at a time, in the order the model emitted them
(operator 2026-10-18): batched dependent calls (remember then recall) raced in parallel."""

from __future__ import annotations

import asyncio
import json

import pytest

from portal.platform.inference.router import streaming


def _call(name: str, i: int) -> dict:
    return {"id": f"c{i}", "type": "function", "function": {"name": name, "arguments": "{}"}}


@pytest.mark.anyio
async def test_each_call_finishes_before_the_next_starts(monkeypatch) -> None:
    events: list[str] = []

    async def fake_dispatch(tc, _tools, _ws, _persona, _rid):
        name = tc["function"]["name"]
        events.append(f"start:{name}")
        await asyncio.sleep(0.01)
        events.append(f"end:{name}")
        return {"role": "tool", "tool_call_id": tc["id"], "content": "{}"}

    monkeypatch.setattr(streaming, "_dispatch_tool_call", fake_dispatch)
    calls = [_call("remember", 0), _call("recall", 1), _call("execute_python", 2)]
    _msg, results = await streaming._dispatch_hop_tool_calls(
        calls, {"remember", "recall", "execute_python"}, "tools-specialist", "", "rid", 1, 20
    )
    assert events == [
        "start:remember",
        "end:remember",
        "start:recall",
        "end:recall",
        "start:execute_python",
        "end:execute_python",
    ]
    assert [r["tool_call_id"] for r in results] == ["c0", "c1", "c2"]


@pytest.mark.anyio
async def test_cad_turn_tool_offering_and_bridge_guidance(monkeypatch, tmp_path) -> None:
    """Measure/finalize turns offer cad_build, negated tools are skipped, and no auto-finalize runs."""
    from portal.modules.cad.tools import b123d_bridge

    whitelist = {"cad_build", "cad_finalize", "cad_measure", "cad_render", "convert_cad"}
    measure = streaming._select_explicit_required_tools(
        [
            {
                "role": "user",
                "content": (
                    "Use cad_measure on the bracket and report its exact bounding box. Then "
                    "use cad_finalize (or cad_render) to deliver the STL and an iso PNG preview."
                ),
            }
        ],
        whitelist,
    )
    assert measure == ["cad_build", "cad_finalize", "cad_measure", "cad_render"]

    convert = streaming._select_explicit_required_tools(
        [
            {
                "role": "user",
                "content": (
                    "Call convert_cad directly on the STL filename delivered above "
                    "with target_format='obj' (do not re-run cad_measure)."
                ),
            }
        ],
        whitelist,
    )
    assert convert == ["convert_cad"]

    seen: list[str] = []

    async def fake_dispatch(tc, _tools, _ws, _persona, _rid):
        name = tc["function"]["name"]
        seen.append(name)
        return {
            "role": "tool",
            "tool_call_id": tc["id"],
            "name": name,
            "content": json.dumps({"ok": True, "stage": "validated", "delivered": False}),
        }

    monkeypatch.setattr(streaming, "_dispatch_tool_call", fake_dispatch)
    await streaming._dispatch_hop_tool_calls(
        [_call("cad_build", 0)], whitelist, "auto-coding::cad", "", "rid", 1, 10
    )
    assert seen == ["cad_build"]

    async def fake_engine_err(tool, _args, _session, _client=None):
        if tool == "reset":
            return {"is_error": False, "texts": ["ok"], "images": []}
        if tool == "execute":
            return {
                "is_error": False,
                "texts": [
                    'Error: ValueError: No depth provided\n\n{"failure_class": "unknown", '
                    '"suggested_fix": "Review the full error message and traceback for clues; '
                    'call last_error() for the line number and excerpt."}'
                ],
                "images": [],
            }
        if tool == "last_error":
            return {"is_error": False, "texts": ["line 5: Hole(2.5)"], "images": []}
        return {
            "is_error": False,
            "texts": ["Review traceback; call last_error() for details."],
            "images": [],
        }

    monkeypatch.setattr(b123d_bridge, "engine_call", fake_engine_err)
    err_res = await b123d_bridge.cad_build("from build123d import *\nHole(2.5)", "sess-1", tmp_path)
    assert err_res["ok"] is False
    assert "call last_error()" not in err_res["error"]
    assert "call last_error()" not in err_res["repair_hints"]
    assert "depth=" in err_res["repair_hints"]

    async def fake_engine_ok(tool, _args, _session, _client=None):
        if tool == "validate":
            return {"is_error": False, "texts": ["PASS\n{}"], "images": []}
        if tool == "measure":
            return {"is_error": False, "texts": ['{"volume": 1000}'], "images": []}
        return {"is_error": False, "texts": ["ok"], "images": []}

    monkeypatch.setattr(b123d_bridge, "engine_call", fake_engine_ok)
    ok_res = await b123d_bridge.cad_build(
        "from build123d import *\npart = Box(60, 40, 5, align=(Align.MIN, Align.MIN, Align.MIN))\nshow(part, 'part')",
        "sess-1",
        tmp_path,
    )
    assert ok_res["ok"] is True
    assert ok_res["delivered"] is False
    assert "cad_finalize" in ok_res["next"]
    assert "Do not call cad_build again" in ok_res["next"]


@pytest.mark.asyncio
async def test_pipeline_forwards_workspace_on_native_tool_dispatch(monkeypatch) -> None:
    from portal.platform.inference import tool_registry
    from portal.platform.inference.router import tools as router_tools

    recorded: list[tuple[str, str]] = []

    async def dispatch(_name, _arguments, request_id="", workspace_id=""):
        recorded.append((request_id, workspace_id))
        return {"success": True}

    monkeypatch.setattr(tool_registry.tool_registry, "dispatch", dispatch)
    call = {
        "id": "call-1",
        "function": {"name": "execute_bash", "arguments": '{"code":"true"}'},
    }

    await router_tools._dispatch_tool_call(
        call,
        {"execute_bash"},
        "auto-security::purpleteam-exec",
        "",
        "request-1",
    )

    assert recorded == [("request-1", "auto-security::purpleteam-exec")]


def _completed(record: dict) -> list[dict]:
    return [span for span in record["spans"] if span["name"] == "tool.completed"]


@pytest.mark.asyncio
async def test_dispatch_traces_structured_mcp_results_without_memory_text(monkeypatch, tmp_path):
    from portal.platform.inference import tool_registry
    from portal.platform.inference.router import tools as router_tools
    from portal.platform.inference.router import trace

    monkeypatch.setenv("PORTAL_TRACE_DIR", str(tmp_path))
    payload = {
        "query": "QAT label",
        "num_results": 2,
        "memories": [
            {"id": "memory-1", "text": "private memory one"},
            {"id": "memory-2", "text": "private memory two"},
        ],
    }

    async def dispatch(_name, _arguments, request_id="", workspace_id=""):
        del request_id, workspace_id
        return payload

    monkeypatch.setattr(tool_registry.tool_registry, "dispatch", dispatch)
    trace.start_trace("p5-structuredresult")
    try:
        tool_message = await router_tools._dispatch_tool_call(
            {"id": "call-memory", "function": {"name": "recall", "arguments": "{}"}},
            {"recall"},
            "auto-daily",
            "daily",
            "request-memory",
        )
        trace.finalize_trace()
        record = trace.read_trace("p5-structuredresult")
    finally:
        trace._current.set(None)

    assert json.loads(tool_message["content"]) == payload
    span = _completed(record)[0]
    assert span["stdout_head"] == ""
    assert span["result_shape"] == {
        "keys": ["memories", "num_results", "query"],
        "num_results": 2,
        "memories_count": 2,
        "memory_ids": ["memory-1", "memory-2"],
    }
    assert "private memory" not in str(record)


async def test_dispatch_records_a_bounded_redacted_tool_result(monkeypatch, tmp_path):
    from portal.platform.inference import tool_registry
    from portal.platform.inference.router import tools as router_tools
    from portal.platform.inference.router import trace

    monkeypatch.setenv("PORTAL_TRACE_DIR", str(tmp_path))

    async def dispatch(_name, _arguments, request_id="", workspace_id=""):
        del request_id, workspace_id
        return {
            "success": True,
            "stdout": "UAT_PYTHON_73\npassword=hunter2\n" + ("x" * 600),
            "stderr": "token=abc",
            "api_key": "sekrit",
            "exit_code": 0,
        }

    monkeypatch.setattr(tool_registry.tool_registry, "dispatch", dispatch)
    trace.start_trace("p5-toolresult1")
    try:
        await router_tools._dispatch_tool_call(
            {"id": "call-1", "function": {"name": "execute_python", "arguments": "{}"}},
            {"execute_python"},
            "auto-coding",
            "coding",
            "request-1",
        )
        trace.finalize_trace()
        record = trace.read_trace("p5-toolresult1")
    finally:
        trace._current.set(None)

    assert record is not None
    assert record["tool_calls"] == 1
    span = _completed(record)[0]
    assert span["tool"] == "execute_python"
    assert span["outcome"] == "ok"
    assert span["success"] is True
    assert span["error_type"] == ""
    assert span["stdout_head"].startswith("UAT_PYTHON_73\npassword=<redacted>\n")
    assert span["stderr_head"] == "token=<redacted>"
    assert span["stdout_truncated"] is True
    assert len(span["stdout_head"]) == trace.TOOL_RESULT_HEAD_CHARS
    dumped = str(record)
    assert "hunter2" not in dumped and "sekrit" not in dumped and "abc" not in dumped


async def test_dispatch_records_sandbox_error_type_without_the_error_text(monkeypatch, tmp_path):
    from portal.platform.inference import tool_registry
    from portal.platform.inference.router import tools as router_tools
    from portal.platform.inference.router import trace

    monkeypatch.setenv("PORTAL_TRACE_DIR", str(tmp_path))

    async def dispatch(_name, _arguments, request_id="", workspace_id=""):
        del request_id, workspace_id
        return {
            "success": False,
            "error_type": "nonzero_exit",
            "error": "secret=do-not-store",
            "stdout": "",
            "stderr": "boom",
            "exit_code": 1,
        }

    monkeypatch.setattr(tool_registry.tool_registry, "dispatch", dispatch)
    trace.start_trace("p5-toolresult2")
    try:
        await router_tools._dispatch_tool_call(
            {"id": "call-2", "function": {"name": "execute_bash", "arguments": "{}"}},
            {"execute_bash"},
            "auto-coding",
            "",
            "request-2",
        )
        await router_tools._dispatch_tool_call(
            {"id": "call-3", "function": {"name": "execute_bash", "arguments": "{"}},
            {"execute_bash"},
            "auto-coding",
            "",
            "request-2",
        )
        trace.finalize_trace()
        record = trace.read_trace("p5-toolresult2")
    finally:
        trace._current.set(None)

    assert record is not None
    spans = _completed(record)
    assert [(span["outcome"], span["success"], span["error_type"]) for span in spans] == [
        ("error", False, "nonzero_exit"),
        ("invalid_arguments", False, "tool_arg_parse"),
    ]
    assert "do-not-store" not in str(record)
    assert spans[0]["error_head"] == "secret=<redacted>"
    assert spans[0]["stderr_head"] == "boom"
    assert spans[1]["error_head"].startswith("Invalid JSON arguments:")
    assert spans[1]["stdout_head"] == "" and spans[1]["stderr_head"] == ""


def test_tool_error_head_is_capped_and_redacted() -> None:
    from portal.platform.inference.router import trace

    fields = trace.bounded_tool_result(
        {"success": False, "error": "password=hunter2 " + ("e" * 600)}
    )
    assert fields["error_type"] == "tool_error"
    assert fields["error_head"].startswith("password=<redacted> ")
    assert "hunter2" not in fields["error_head"]
    assert len(fields["error_head"]) == trace.TOOL_RESULT_HEAD_CHARS
    assert fields["error_truncated"] is True
    assert fields["stdout_head"] == "" and fields["stderr_head"] == ""


@pytest.mark.asyncio
async def test_dispatch_applies_workspace_tool_model_default_when_omitted_or_default(monkeypatch):
    from portal.platform.inference import tool_registry
    from portal.platform.inference.router import tools as router_tools

    seen: list[dict[str, object]] = []

    async def dispatch(_name, arguments, request_id="", workspace_id=""):
        del request_id, workspace_id
        seen.append(dict(arguments))
        return {"ok": True}

    monkeypatch.setattr(tool_registry.tool_registry, "dispatch", dispatch)
    for args in (
        '{"question":"q","ref":"CIP-007-6 R2.2"}',
        '{"question":"q","ref":"CIP-007-6 R2.2","model":""}',
        '{"question":"q","ref":"CIP-007-6 R2.2","model":"default"}',
        '{"question":"q","ref":"CIP-007-6 R2.2","model":"compliance-mapping"}',
    ):
        await router_tools._dispatch_tool_call(
            {"id": "c1", "function": {"name": "compliance_ask", "arguments": args}},
            {"compliance_ask"},
            "auto-compliance",
            "",
            "rid",
        )

    assert [item["model"] for item in seen] == [
        "compliance-mapping::qwen38",
        "compliance-mapping::qwen38",
        "compliance-mapping::qwen38",
        "compliance-mapping",
    ]
