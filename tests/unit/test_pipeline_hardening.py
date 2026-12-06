"""Regression tests for the pipeline hardening pass (2026-09-25).

Each test pins one defect that was reproduced live against the running stack:
list-form system content 500s, reasoning printed as the answer, frames after
[DONE], fallback appending a second answer, the same (engine, model) retried,
wrong-model substitution, opaque 502s, content:null tool replies, Anthropic
x-api-key 401s and dropped tool_use / tool_result blocks, the tool circuit
breaker tripping on bad arguments, and OWUI task prompts stored as memories.
"""

from __future__ import annotations

import json
import logging
import typing
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest

import portal.platform.inference.router.eval_gate as eval_gate
import portal.platform.inference.router.non_streaming as ns
import portal.platform.inference.router.streaming as st
import portal.platform.inference.router.tools as tool_dispatch
from portal.platform.inference.router.anthropic_compat import (
    anthropic_to_openai_body,
    openai_stream_to_anthropic_sse,
)
from portal.platform.inference.router.context_inject import (
    _inject_context_block,
    _salient_user_text,
)
from portal.platform.inference.router.preinject import (
    _inject_system_prompt_append,
    append_text_to_content,
)
from portal.platform.inference.router.thinking import NO_ANSWER_MESSAGE
from portal.platform.inference.router.tool_repeat import FINAL_ANSWER_REQUEST

DONE = b"data: [DONE]\n\n"


def test_non_stream_timeout_keeps_external_safety_headroom(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ns, "registry", SimpleNamespace(request_timeout=300.0))
    assert ns._request_timeout_for(SimpleNamespace(type="ollama"), {}) == 900.0
    assert ns._request_timeout_for(SimpleNamespace(type="omlx"), {}) == 900.0


@pytest.fixture
def api() -> typing.Iterator[typing.Any]:
    """FastAPI TestClient over the real app with a fake backend registry."""
    from fastapi.testclient import TestClient

    import portal.platform.inference.router.handlers as handlers_mod
    from portal.platform.inference.router_pipe import app
    from tests.unit.test_pipeline import _make_fake_backend

    handlers_mod.registry = _make_fake_backend()
    with TestClient(app) as test_client:
        yield test_client
    handlers_mod.registry = None


def _data(obj: dict[str, typing.Any]) -> str:
    return "data: " + json.dumps(obj, separators=(",", ":"))


def _delta(**delta: typing.Any) -> str:
    return _data({"choices": [{"index": 0, "delta": delta, "finish_reason": None}]})


class _Resp:
    def __init__(self, status: int, lines: list[str], body: bytes = b"") -> None:
        self.status_code = status
        self._lines = lines
        self._body = body

    async def aiter_lines(self) -> typing.AsyncIterator[str]:
        for line in self._lines:
            yield line

    async def aread(self) -> bytes:
        return self._body


class _Ctx:
    def __init__(self, resp: _Resp) -> None:
        self._resp = resp

    async def __aenter__(self) -> _Resp:
        return self._resp

    async def __aexit__(self, *_: typing.Any) -> None:
        return None


@pytest.fixture
def stream_client(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    client = MagicMock()
    monkeypatch.setattr(st, "_http_client", client)
    return client


def _serve(client: MagicMock, *responses: _Resp) -> None:
    queue = list(responses)
    client.stream = lambda *_a, **_k: _Ctx(queue.pop(0))


async def _drain(gen: typing.AsyncIterator[bytes]) -> list[bytes]:
    return [c async for c in gen]


def _payloads(chunks: list[bytes]) -> list[dict[str, typing.Any]]:
    out = []
    for c in chunks:
        for line in c.decode().splitlines():
            if line.startswith("data: ") and line[6:] != "[DONE]":
                out.append(json.loads(line[6:]))
    return out


def _content(chunks: list[bytes]) -> str:
    return "".join(
        (ch.get("delta") or {}).get("content") or ""
        for p in _payloads(chunks)
        for ch in p.get("choices") or []
    )


# ── list-form content ────────────────────────────────────────────────


def test_system_append_accepts_list_content() -> None:
    assert append_text_to_content([{"type": "text", "text": "a"}], "b") == [
        {"type": "text", "text": "a"},
        {"type": "text", "text": "b"},
    ]
    assert append_text_to_content(None, "b") == "b"
    body = {"messages": [{"role": "system", "content": [{"type": "text", "text": "terse"}]}]}
    ws = next(iter(st.WORKSPACES))
    st.WORKSPACES[ws] = {**st.WORKSPACES[ws], "system_prompt_append": "\nAPPENDED"}
    try:
        out = _inject_system_prompt_append(ws, body)
    finally:
        st.WORKSPACES[ws].pop("system_prompt_append")
    assert out["messages"][0]["content"][-1] == {"type": "text", "text": "\nAPPENDED"}
    blocked = _inject_context_block(body, "Header:", ["x"])
    assert blocked["messages"][0]["content"][-1]["text"].startswith("Header:")


# ── guarded stream: reasoning display ────────────────────────────────


@pytest.mark.anyio
async def test_reasoning_passes_through_and_content_stays_the_answer(stream_client) -> None:
    _serve(
        stream_client,
        _Resp(
            200,
            [_delta(content="", reasoning="thinking hard"), _delta(content="391"), "data: [DONE]"],
        ),
    )
    chunks = await _drain(st._stream_from_backend_guarded("http://x/v1/chat/completions", {}))
    assert _content(chunks) == "391"
    assert any(
        (c.get("delta") or {}).get("reasoning") for p in _payloads(chunks) for c in p["choices"]
    )
    assert chunks[-1] == DONE


@pytest.mark.anyio
async def test_reasoning_only_turn_is_classified_before_done(stream_client) -> None:
    usage = _data({"choices": [], "usage": {"completion_tokens": 50}})
    _serve(
        stream_client,
        _Resp(200, [_delta(content="", reasoning="only thoughts"), usage, "data: [DONE]"]),
    )
    chunks = await _drain(st._stream_from_backend_guarded("http://x/v1/chat/completions", {}))
    assert _content(chunks) == st.NO_ANSWER_MESSAGE
    assert "only thoughts" not in _content(chunks)
    assert "only thoughts" in "".join(
        (choice.get("delta") or {}).get("reasoning") or ""
        for payload in _payloads(chunks)
        for choice in payload.get("choices") or []
    )
    assert _payloads(chunks)[-1]["choices"][0]["finish_reason"] == "length"
    assert chunks.index(DONE) == len(chunks) - 1
    assert chunks[-1] == DONE


@pytest.mark.anyio
async def test_spaced_json_content_is_not_reported_empty(stream_client) -> None:
    spaced = "data: " + json.dumps({"choices": [{"delta": {"content": "hi"}}]})  # ": " separators
    usage = _data({"choices": [], "usage": {"completion_tokens": 5}})
    _serve(stream_client, _Resp(200, [spaced, usage, "data: [DONE]"]))
    chunks = await _drain(st._stream_from_backend_guarded("http://x/v1/chat/completions", {}))
    assert "empty response" not in _content(chunks)


@pytest.mark.anyio
async def test_requested_usage_survives_terminal_engine_finish_frame(stream_client) -> None:
    usage = _data(
        {
            "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 7, "total_tokens": 19},
            "mtplx_stats": {"completion_tokens": 7},
        }
    )
    _serve(
        stream_client,
        _Resp(200, [_delta(content="answer"), usage, "data: [DONE]"]),
    )

    chunks = await _drain(
        st._stream_from_backend_guarded(
            "http://host.docker.internal:8085/v1/chat/completions",
            {"stream": True, "stream_options": {"include_usage": True}},
            "auto-coding",
            "Qwen3.8-27B-4bit",
        )
    )

    payloads = _payloads(chunks)
    usage_chunks = [payload for payload in payloads if payload.get("usage")]
    assert usage_chunks[-1]["usage"]["completion_tokens"] == 7
    assert usage_chunks[-1]["choices"] == []
    assert payloads[-2]["choices"][0]["finish_reason"] == "stop"
    assert chunks[-1] == DONE


@pytest.mark.anyio
async def test_client_tool_call_is_not_reported_empty(stream_client) -> None:
    tc = _delta(tool_calls=[{"index": 0, "id": "c1", "function": {"name": "f", "arguments": "{}"}}])
    usage = _data({"choices": [], "usage": {"completion_tokens": 9}})
    _serve(stream_client, _Resp(200, [tc, usage, "data: [DONE]"]))
    chunks = await _drain(st._stream_from_backend_guarded("http://x/v1/chat/completions", {}))
    assert "empty response" not in _content(chunks)


@pytest.mark.anyio
async def test_backend_error_chunk_preserves_status_for_fallback(stream_client) -> None:
    _serve(stream_client, _Resp(400, [], b'{"error":{"message":"bad top_k"}}'))
    token = st._CASCADE_ERRORS.set(True)
    try:
        chunks = await _drain(st._stream_from_backend_guarded("http://x/v1/chat/completions", {}))
    finally:
        st._CASCADE_ERRORS.reset(token)
    err = _payloads(chunks)[0]
    assert err["status"] == 400 and "bad top_k" in err["error"]


# ── tool loop: [DONE] is last ────────────────────────────────────────


@pytest.mark.anyio
async def test_tool_loop_emits_no_answer_failure_before_single_done(stream_client) -> None:
    _serve(
        stream_client,
        _Resp(200, [_delta(content="", reasoning="deep thought"), "data: [DONE]"]),
    )
    chunks = await _drain(
        st._stream_with_tool_loop_impl(
            "http://x/v1/chat/completions", {"messages": []}, "ws", "m", "p", set()
        )
    )
    assert chunks.count(DONE) == 1 and chunks[-1] == DONE
    assert _content(chunks) == st.NO_ANSWER_MESSAGE
    assert "deep thought" in "".join(
        (choice.get("delta") or {}).get("reasoning") or ""
        for payload in _payloads(chunks)
        for choice in payload.get("choices") or []
    )
    assert "empty response" not in _content(chunks)
    assert _payloads(chunks)[-1]["choices"][0]["finish_reason"] == "length"


@pytest.mark.anyio
async def test_exec_audit_survives_client_owned_finish_return(
    stream_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    lookup_call = {
        "index": 0,
        "id": "lookup-1",
        "function": {"name": "lookup", "arguments": '{"id":"T1558.003"}'},
    }
    finish_call = {
        "index": 0,
        "id": "finish-1",
        "function": {"name": "finish", "arguments": '{"output":"done"}'},
    }

    def tool_response(call: dict[str, typing.Any]) -> _Resp:
        return _Resp(
            200,
            [
                _delta(tool_calls=[call]),
                _data({"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}),
                "data: [DONE]",
            ],
        )

    _serve(stream_client, tool_response(lookup_call), tool_response(finish_call))

    async def dispatch(calls, *_args):
        return (
            {"role": "assistant", "tool_calls": calls},
            [{"role": "tool", "tool_call_id": "lookup-1", "content": "lookup result"}],
        )

    monkeypatch.setattr(st, "_dispatch_hop_tool_calls", dispatch)
    chunks = await _drain(
        st._stream_with_tool_loop_impl(
            "http://x/v1/chat/completions",
            {
                "messages": [],
                "tools": [
                    {"type": "function", "function": {"name": "lookup"}},
                    {"type": "function", "function": {"name": "finish"}},
                ],
                "portal_bite_max_hops": 4,
                "exec_audit": True,
            },
            "ws",
            "m",
            "p",
            {"lookup"},
        )
    )

    audits = [event for event in _payloads(chunks) if event.get("type") == "exec_audit"]
    assert audits == [
        {
            "type": "exec_audit",
            "tool_calls": [
                {
                    "tool": "lookup",
                    "arguments": '{"id":"T1558.003"}',
                    "output": "lookup result",
                }
            ],
        }
    ]


@pytest.mark.anyio
async def test_post_tool_reasoning_and_newline_are_not_answer_content(
    stream_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reproduce §R3 through the real tool-loop state machine.

    The effective oMLX setting is nested under chat_template_kwargs, while the
    pre-fix stream policy looked only at top-level enable_thinking. The second
    hop therefore promoted a one-character reasoning delta to visible answer
    content before the actual final answer.
    """
    monkeypatch.setattr(tool_dispatch, "_TOOL_RESULT_CARRY_ENABLED", False)
    first_hop = _Resp(
        200,
        [
            _delta(
                tool_calls=[
                    {"index": 0, "id": "call-1", "function": {"name": "lookup", "arguments": "{}"}}
                ]
            ),
            _data({"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}),
            "data: [DONE]",
        ],
    )
    second_hop = _Resp(
        200,
        [
            _delta(reasoning_content="\nPOST_TOOL_REASONING_SENTINEL"),
            _delta(content="FINAL_ANSWER_SENTINEL"),
            _data({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}),
            "data: [DONE]",
        ],
    )
    _serve(stream_client, first_hop, second_hop)

    async def dispatch(*args):
        calls = args[0]
        return (
            {"role": "assistant", "tool_calls": calls},
            [{"role": "tool", "tool_call_id": "call-1", "content": "tool result"}],
        )

    monkeypatch.setattr(st, "_dispatch_hop_tool_calls", dispatch)
    chunks = await _drain(
        st._stream_with_tool_loop_impl(
            "http://x/v1/chat/completions",
            {
                "messages": [{"role": "user", "content": "lookup"}],
                "tools": [{"type": "function", "function": {"name": "lookup"}}],
                "chat_template_kwargs": {"enable_thinking": False},
            },
            "ws",
            "m",
            "p",
            {"lookup"},
        )
    )
    rendered = _content(chunks)
    assert rendered == "FINAL_ANSWER_SENTINEL"
    assert "POST_TOOL_REASONING_SENTINEL" not in rendered
    assert chunks.count(DONE) == 1 and chunks[-1] == DONE


def test_forced_carry_matches_the_flag_on_receipt_and_stays_bounded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(tool_dispatch, "_TOOL_RESULT_CARRY_ENABLED", False)
    calls = [
        {
            "function": {
                "name": "lookup",
                "arguments": '{"file_path":"/workspace/a.txt","query":"omit"}',
            }
        }
    ]
    results = [{"content": "owned-out" + ("x" * 3000)}]

    forced = tool_dispatch.format_tool_result_carry(calls, results, force=True)

    assert forced is not None and "owned-out" in forced and "omit" not in forced
    assert len(forced) <= tool_dispatch._TOOL_RESULT_CARRY_MAX_CHARS
    assert tool_dispatch.format_tool_result_carry(calls, results) is None
    monkeypatch.setattr(tool_dispatch, "_TOOL_RESULT_CARRY_ENABLED", True)
    assert tool_dispatch.format_tool_result_carry(calls, results) == forced


def test_tool_result_carry_obeys_the_total_character_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tool_dispatch, "_TOOL_RESULT_CARRY_ENABLED", True)
    calls = [
        {
            "function": {
                "name": f"lookup_{index}",
                "arguments": json.dumps({"file_path": f"/workspace/{index}.txt"}),
            }
        }
        for index in range(20)
    ]
    results = [{"content": "x" * 3000} for _ in calls]

    record = tool_dispatch.format_tool_result_carry(calls, results)

    assert record is not None and len(record) <= tool_dispatch._TOOL_RESULT_CARRY_MAX_CHARS
    assert record.endswith("</details>") and "Additional tool results omitted." in record
    assert "x" * 500 not in record


def test_enabled_carry_skips_results_without_identifier_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(tool_dispatch, "_TOOL_RESULT_CARRY_ENABLED", True)
    calls = [{"function": {"name": "get_weather", "arguments": '{"city":"Austin"}'}}]

    assert tool_dispatch.format_tool_result_carry(calls, [{"content": "18 C, sunny"}]) is None


def test_compliance_carry_renders_citation_ids_without_raw_result_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(tool_dispatch, "_TOOL_RESULT_CARRY_ENABLED", True)
    calls = [{"function": {"name": "compliance_read", "arguments": '{"ref":"isection-valid"}'}}]
    results = [{"content": '{"units":[{"section_id":"isection-valid","text":"private body"}]}'}]

    receipt = tool_dispatch.format_tool_result_carry(calls, results)

    assert receipt and "section_id=isection-valid" in receipt
    assert "private body" not in receipt and "&quot;" not in receipt


def test_tool_result_carry_is_one_details_disclosure_with_markdown_items(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Open WebUI only tokenises <details> when a newline follows the tag; raw <ul> renders as text."""
    monkeypatch.setattr(tool_dispatch, "_TOOL_RESULT_CARRY_ENABLED", True)
    calls = [
        {
            "function": {
                "name": "investigation_start",
                "arguments": json.dumps({"indexes": ["isection-7421"]}),
            }
        }
    ]
    results = [{"content": json.dumps({"run_id": "run-7f3a91", "indexes": ["isection-7421"]})}]

    receipt = tool_dispatch.format_tool_result_carry(calls, results)

    assert receipt is not None
    assert receipt.startswith("<details>\n<summary>Tool results</summary>\n\n- `")
    assert receipt.count("<details") == 1 and receipt.count("</details>") == 1
    assert receipt.endswith("</details>")
    assert "run-7f3a91" in receipt and "<ul>" not in receipt and "<li>" not in receipt


@pytest.mark.parametrize(
    "hostile",
    ["</details><script>alert(1)</script>", "<details>nested</details>", "`` `tail`"],
)
def test_tool_result_carry_cannot_be_closed_by_tool_controlled_text(
    monkeypatch: pytest.MonkeyPatch, hostile: str
) -> None:
    monkeypatch.setattr(tool_dispatch, "_TOOL_RESULT_CARRY_ENABLED", True)
    calls = [{"function": {"name": f"log_read{hostile}", "arguments": '{"path":"/workspace/x"}'}}]
    results = [{"content": hostile}]

    receipt = tool_dispatch.format_tool_result_carry(calls, results)

    assert receipt is not None
    assert receipt.count("<details") == 1 and receipt.count("</details>") == 1
    assert receipt.endswith("</details>") and "<script>" not in receipt


@pytest.mark.anyio
@pytest.mark.parametrize("reasoning_field", ["reasoning", "reasoning_content", "thinking"])
async def test_streamed_tool_loop_carries_reasoning_and_visible_prose(
    stream_client, monkeypatch: pytest.MonkeyPatch, reasoning_field: str
) -> None:
    call = {
        "index": 0,
        "id": "call-carry",
        "function": {"name": "lookup", "arguments": "{}"},
    }
    responses = [
        _Resp(
            200,
            [
                _delta(**{reasoning_field: "PRIVATE_THOUGHT"}),
                _delta(content="Checking the source."),
                _delta(tool_calls=[call]),
                _data({"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}),
                "data: [DONE]",
            ],
        ),
        _Resp(
            200,
            [
                _delta(content="Done."),
                _data({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}),
                "data: [DONE]",
            ],
        ),
    ]
    requests: list[dict[str, typing.Any]] = []

    def stream(*_args: typing.Any, json: dict[str, typing.Any], **_kwargs: typing.Any):  # noqa: A002
        requests.append(json)
        return _Ctx(responses.pop(0))

    stream_client.stream = stream

    async def dispatch(calls, *_args):
        return (
            {"role": "assistant", "tool_calls": calls},
            [{"role": "tool", "tool_call_id": "call-carry", "content": "source result"}],
        )

    monkeypatch.setattr(st, "_dispatch_hop_tool_calls", dispatch)
    chunks = await _drain(
        st._stream_with_tool_loop_impl(
            "http://x/v1/chat/completions",
            {
                "messages": [{"role": "user", "content": "lookup"}],
                "tools": [{"type": "function", "function": {"name": "lookup"}}],
                "chat_template_kwargs": {"enable_thinking": True},
            },
            "ws",
            "m",
            "p",
            {"lookup"},
        )
    )

    assistant_msg = requests[1]["messages"][-2]
    assert assistant_msg["content"] == "Checking the source."
    assert assistant_msg["reasoning_content"] == "PRIVATE_THOUGHT"
    assert assistant_msg["tool_calls"][0]["id"] == "call-carry"
    assert "PRIVATE_THOUGHT" not in _content(chunks)


@pytest.mark.anyio
async def test_streamed_tool_loop_does_not_carry_reasoning_when_thinking_is_disabled(
    stream_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    call = {
        "index": 0,
        "id": "call-disabled",
        "function": {"name": "lookup", "arguments": "{}"},
    }
    responses = [
        _Resp(
            200,
            [
                _delta(thinking="DISABLED_THOUGHT"),
                _delta(content="Checking anyway."),
                _delta(tool_calls=[call]),
                _data({"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}),
                "data: [DONE]",
            ],
        ),
        _Resp(
            200,
            [
                _data({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}),
                "data: [DONE]",
            ],
        ),
    ]
    requests: list[dict[str, typing.Any]] = []

    def stream(*_args: typing.Any, json: dict[str, typing.Any], **_kwargs: typing.Any):  # noqa: A002
        requests.append(json)
        return _Ctx(responses.pop(0))

    stream_client.stream = stream

    async def dispatch(calls, *_args):
        return (
            {"role": "assistant", "tool_calls": calls},
            [{"role": "tool", "tool_call_id": "call-disabled", "content": "source result"}],
        )

    monkeypatch.setattr(st, "_dispatch_hop_tool_calls", dispatch)
    await _drain(
        st._stream_with_tool_loop_impl(
            "http://x/v1/chat/completions",
            {
                "messages": [{"role": "user", "content": "lookup"}],
                "tools": [{"type": "function", "function": {"name": "lookup"}}],
                "chat_template_kwargs": {"enable_thinking": False},
            },
            "ws",
            "m",
            "p",
            {"lookup"},
        )
    )

    assistant_msg = requests[1]["messages"][-2]
    assert assistant_msg["content"] == "Checking anyway."
    assert not any(key in assistant_msg for key in ("reasoning", "reasoning_content", "thinking"))


@pytest.mark.anyio
async def test_chat_completions_route_dispatches_tool_and_synthesizes_without_reasoning_leak(
    api, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exercise the HTTP router, real tool-loop orchestration, and final hop."""
    from types import SimpleNamespace

    import portal.platform.inference.router.handlers as handlers_mod
    from portal.platform.inference.router.auth import PIPELINE_API_KEY

    backend = SimpleNamespace(id="fake-omlx", type="omlx", chat_url="http://engine/chat")
    body = {
        "messages": [{"role": "user", "content": "lookup"}],
        "tools": [{"type": "function", "function": {"name": "lookup", "parameters": {}}}],
        "chat_template_kwargs": {"enable_thinking": False},
    }

    async def resolved_route(_request, _slot):
        return "auto-coding", body, True, "", [backend]

    monkeypatch.setattr(handlers_mod, "_resolve_request_route", resolved_route)
    monkeypatch.setattr(
        handlers_mod,
        "_select_streaming_backend",
        lambda _workspace, _candidates: (backend, "served-model", "lookup", None, None, None),
    )

    async def build_request(*_args):
        return body, {"lookup"}, True, False

    monkeypatch.setattr(handlers_mod, "_build_streaming_request", build_request)

    responses = _reasoning_tool_turn_responses()
    seen_requests: list[dict[str, typing.Any]] = []

    class _QueuedClient:
        def stream(self, _method, _url, *, json):
            seen_requests.append(json)
            return _Ctx(responses.pop(0))

    monkeypatch.setattr(st, "_http_client", _QueuedClient())

    async def dispatch(call, _allowed, _workspace, _persona, _request_id):
        return {
            "role": "tool",
            "tool_call_id": call["id"],
            "name": "lookup",
            "content": f"TOOL_RESULT_{call['id']}_SENTINEL",
        }

    monkeypatch.setattr(st, "_dispatch_tool_call", dispatch)
    response = api.post(
        "/v1/chat/completions",
        json={
            "model": "auto-coding",
            "messages": [{"role": "user", "content": "lookup"}],
            "stream": True,
        },
        headers={"Authorization": f"Bearer {PIPELINE_API_KEY}"},
    )
    assert response.status_code == 200, response.text
    assert response.headers["x-portal-route"] == "auto-coding;fake-omlx;served-model"
    assert len(seen_requests) == 3
    assert any(
        m.get("role") == "tool" and "TOOL_RESULT_call-1_SENTINEL" in m.get("content", "")
        for m in seen_requests[1]["messages"]
    )
    assert any(
        m.get("role") == "tool" and "TOOL_RESULT_call-2_SENTINEL" in m.get("content", "")
        for m in seen_requests[2]["messages"]
    )
    assert "POST_TOOL_REASONING_SENTINEL" not in response.text
    assert "LATER_HOP_REASONING_SENTINEL" not in response.text
    assert "FINAL_ANSWER_SENTINEL" in response.text
    assert response.text.count("[DONE]") == 1
    assert response.text.rstrip().endswith("data: [DONE]")


def _reasoning_tool_turn_responses() -> list[_Resp]:
    tool_frame = _data(
        {
            "choices": [
                {
                    "index": 0,
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "call-1",
                                "function": {"name": "lookup", "arguments": "{}"},
                            }
                        ]
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        }
    )
    second_tool_call = _data(
        {
            "choices": [
                {
                    "index": 0,
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "call-2",
                                "function": {"name": "lookup", "arguments": '{"second": true}'},
                            }
                        ]
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        }
    )
    synthesis = [
        _delta(reasoning_content="\nPOST_TOOL_REASONING_SENTINEL"),
        second_tool_call,
        "data: [DONE]",
    ]
    final_synthesis = [
        _delta(reasoning_content="\nLATER_HOP_REASONING_SENTINEL"),
        _delta(content="FINAL_ANSWER_SENTINEL"),
        _data({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}),
        "data: [DONE]",
    ]
    responses = [
        _Resp(200, [tool_frame, "data: [DONE]"]),
        _Resp(200, synthesis),
        _Resp(200, final_synthesis),
    ]
    return responses


# ── stream fallback policy ───────────────────────────────────────────


def _backend(bid: str, url: str = "http://engine", models: list[str] | None = None) -> typing.Any:
    models = models or ["m"]
    return SimpleNamespace(
        id=bid,
        type="ollama",
        chat_url=f"{url}/v1/chat/completions",
        models=models,
        resolve_model=lambda h, _m=models: h if h in _m else None,
    )


async def _fallback_run(monkeypatch, inner_chunks, remaining, ns_result=None):
    calls: list[str] = []

    async def inner(*_a, **_k):
        for c in inner_chunks:
            yield c

    async def fake_ns(backend, *_a, **kw):
        calls.append(backend.id)
        return ns_result

    monkeypatch.setattr(st, "_select_stream_fn", lambda *a, **k: inner())
    monkeypatch.setattr(st, "_try_non_streaming", fake_ns)
    gen = st._stream_with_fallback(
        _backend("b0"),
        {},
        "ws",
        "m",
        "p",
        [],
        0.0,
        False,
        [],
        False,
        "",
        "",
        remaining,
        MagicMock(),
        {},
    )
    return await _drain(gen), calls


@pytest.mark.anyio
async def test_no_fallback_after_output_reached_client(monkeypatch) -> None:
    inner = [
        (_delta(content="partial answer") + "\n\n").encode(),
        b'data: {"error": "Backend connection error"}\n\n',
        DONE,
    ]
    chunks, calls = await _fallback_run(monkeypatch, inner, [_backend("b1")])
    assert calls == []
    assert chunks.count(DONE) == 1 and chunks[-1] == DONE


@pytest.mark.anyio
async def test_no_fallback_on_malformed_request(monkeypatch) -> None:
    inner = [b'data: {"error": "Backend returned HTTP 400: bad", "status": 400}\n\n']
    chunks, calls = await _fallback_run(monkeypatch, inner, [_backend("b1")])
    assert calls == [] and b"HTTP 400" in b"".join(chunks)


@pytest.mark.anyio
async def test_auto_security_omlx_stream_error_falls_back_through_ollama_alias(monkeypatch) -> None:
    from fastapi.responses import JSONResponse

    from portal.platform.inference.cluster_backends import Backend

    hint = "Inkling-2-Mini-abliterated-oQ4e-mtp"
    gguf = "portal5/orcarouter-inkling-2-mini-abliterated:mix16g-ctx32k"
    omlx = Backend(
        id="omlx-security",
        type="omlx",
        url="http://omlx",
        group="security",
        models=[hint],
        priority=10,
    )
    ollama = Backend(
        id="ollama-security",
        type="ollama",
        url="http://ollama",
        group="security",
        models=[gguf],
        aliases={hint: gguf},
    )
    calls: list[tuple[str, str | None, bool | None]] = []

    async def failed_stream(*_args, **_kwargs):
        yield b'data: {"error": "Backend returned HTTP 503: unavailable", "status": 503}\n\n'

    async def no_room(*_args, **_kwargs):
        return None

    async def fallback(backend, _body, *_args, **_kwargs):
        resolved = backend.resolve_model(hint)
        calls.append((backend.id, resolved, _kwargs.get("enforce_hint")))
        return JSONResponse(
            {"choices": [{"message": {"role": "assistant", "content": "rescued"}}]},
            headers={"x-portal-route": f"auto-security;{backend.id};{resolved}"},
        )

    monkeypatch.setattr(st, "_select_stream_fn", lambda *_args, **_kwargs: failed_stream())
    monkeypatch.setattr(st, "make_room_for_omlx", no_room)
    monkeypatch.setattr(st, "_try_non_streaming", fallback)
    chunks = await _drain(
        st._stream_with_fallback(
            omlx,
            {"messages": [], "model": "auto-security", "stream": True},
            "auto-security",
            hint,
            "auto-security",
            [],
            0.0,
            False,
            [],
            False,
            "",
            "",
            [ollama],
            MagicMock(),
            {},
        )
    )

    assert calls == [("ollama-security", gguf, True)]
    assert _content(chunks) == "rescued"


@pytest.mark.anyio
async def test_fallback_on_omlx_capacity_400(monkeypatch) -> None:
    """A streamed oMLX prefill_memory_guard rejection (400) must fall back to
    the next candidate, unlike a genuinely malformed request — mirrors
    test_omlx_capacity_400_cascades_instead_of_surfacing on the non-streaming
    path. See non_streaming._is_capacity_error's docstring."""
    from fastapi.responses import JSONResponse

    ok = JSONResponse(
        {"choices": [{"message": {"role": "assistant", "content": "rescued"}}]},
        headers={"x-portal-route": "ws;b1;m"},
    )
    inner = [
        b'data: {"error": "Backend returned HTTP 400: prefill memory guard: '
        b'projected memory would exceed ceiling", "status": 400}\n\n'
    ]
    chunks, calls = await _fallback_run(monkeypatch, inner, [_backend("b1")], ok)
    assert calls == ["b1"]
    assert _content(chunks) == "rescued"


def _omlx_backend(bid: str) -> typing.Any:
    be = _backend(bid)
    be.type = "omlx"
    return be


_CAPACITY_ERR = (
    b'data: {"error": "Backend returned HTTP 400: prefill memory guard: '
    b'projected memory would exceed ceiling", "status": 400}\n\n'
)


@pytest.mark.anyio
async def test_omlx_capacity_400_frees_ollama_and_retries_omlx(monkeypatch) -> None:
    """oMLX cannot reclaim memory Ollama holds, so after a capacity rejection the
    pipeline frees Ollama's idle models and retries oMLX once — it does not
    cascade to the slower engine."""
    streams = [[_CAPACITY_ERR], [(_delta(content="served by omlx") + "\n\n").encode(), DONE]]
    freed_calls: list[int] = []

    async def fake_free() -> list[str]:
        freed_calls.append(1)
        return ["ollama-model"]

    async def fake_ns(*_a, **_k):
        raise AssertionError("must not cascade after a successful retry")

    async def _gen(chunks):
        for c in chunks:
            yield c

    monkeypatch.setattr(st, "_select_stream_fn", lambda *a, **k: _gen(streams.pop(0)))
    monkeypatch.setattr(st, "free_ollama_for_omlx", fake_free)
    monkeypatch.setattr(st, "_try_non_streaming", fake_ns)
    gen = st._stream_with_fallback(
        _omlx_backend("b0"), {}, "ws", "m", "p", [], 0.0, False, [], False, "", "",
        [_backend("b1")], MagicMock(), {},
    )  # fmt: skip
    chunks = await _drain(gen)
    assert freed_calls == [1]
    assert _content(chunks) == "served by omlx"


@pytest.mark.anyio
async def test_omlx_capacity_400_cascades_when_nothing_to_free(monkeypatch) -> None:
    from fastapi.responses import JSONResponse

    ok = JSONResponse(
        {"choices": [{"message": {"role": "assistant", "content": "rescued"}}]},
        headers={"x-portal-route": "ws;b1;m"},
    )
    freed_calls: list[int] = []

    async def fake_free() -> list[str]:
        freed_calls.append(1)
        return []

    async def inner(*_a, **_k):
        yield _CAPACITY_ERR

    async def fake_ns(backend, *_a, **_kw):
        return ok

    monkeypatch.setattr(st, "_select_stream_fn", lambda *a, **k: inner())
    monkeypatch.setattr(st, "free_ollama_for_omlx", fake_free)
    monkeypatch.setattr(st, "_try_non_streaming", fake_ns)
    gen = st._stream_with_fallback(
        _omlx_backend("b0"), {}, "ws", "m", "p", [], 0.0, False, [], False, "", "",
        [_backend("b1")], MagicMock(), {},
    )  # fmt: skip
    chunks = await _drain(gen)
    assert freed_calls == [1]  # tried once, found nothing, then cascaded
    assert _content(chunks) == "rescued"


@pytest.mark.anyio
async def test_fallback_done_not_leaked_before_answer(monkeypatch) -> None:
    from fastapi.responses import JSONResponse

    ok = JSONResponse(
        {"choices": [{"message": {"role": "assistant", "content": "rescued"}}]},
        headers={"x-portal-route": "ws;b1;m"},
    )
    inner = [b'data: {"error": {"message": "boom"}}\n\n', DONE]
    chunks, calls = await _fallback_run(monkeypatch, inner, [_backend("b1")], ok)
    assert calls == ["b1"]
    assert _content(chunks) == "rescued"
    assert chunks.count(DONE) == 1 and chunks[-1] == DONE


def test_content_with_error_word_is_not_an_error_envelope() -> None:
    assert st._stream_error((_delta(content='{"error": 1}') + "\n\n").encode()) is None
    assert st._stream_error(b'data: {"error": "x", "status": 500}\n\n') == 500


# ── non-streaming engine ─────────────────────────────────────────────


class _NSClient:
    def __init__(self, responses: list[httpx.Response]) -> None:
        self.responses = responses
        self.posts: list[str] = []

    async def post(
        self, url: str, json: dict[str, typing.Any], timeout: typing.Any
    ) -> httpx.Response:
        self.posts.append(json["model"])
        resp = self.responses.pop(0)
        resp.request = httpx.Request("POST", url)
        return resp


@pytest.fixture
def ns_env(monkeypatch: pytest.MonkeyPatch):
    ws = "test-hardening-ws"
    monkeypatch.setitem(ns.WORKSPACES, ws, {"model_hint": "m"})
    monkeypatch.setattr(ns, "registry", SimpleNamespace(request_timeout=5.0))
    monkeypatch.setattr(ns, "_model_supports_tools", lambda _m: False)
    return ws


def _set_client(monkeypatch, *responses: httpx.Response) -> _NSClient:
    client = _NSClient(list(responses))
    monkeypatch.setattr(ns, "_http_client", client)
    return client


@pytest.mark.anyio
async def test_empty_null_content_reply_is_a_failed_hop(monkeypatch, ns_env) -> None:
    """A length completion returns a cutoff notice without treating the seat as failed."""
    client = _set_client(
        monkeypatch,
        httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "length",
                        "message": {"role": "assistant", "content": None},
                    }
                ]
            },
        ),
    )
    result = await ns._try_non_streaming(_backend("b"), {"messages": []}, ns_env, 0.0)
    assert result is not None
    assert (
        "cut off by the token limit" in json.loads(result.body)["choices"][0]["message"]["content"]
    )
    assert len(client.posts) == 1


@pytest.mark.anyio
async def test_same_engine_and_model_is_attempted_once(monkeypatch, ns_env) -> None:
    client = _set_client(monkeypatch, httpx.Response(500, json={"error": "x"}))
    tried: dict[tuple[str, str], str] = {}
    for bid in ("general", "security"):
        assert (
            await ns._try_non_streaming(_backend(bid), {"messages": []}, ns_env, 0.0, tried=tried)
            is None
        )
    assert client.posts == ["m"]
    assert "x" in next(iter(tried.values()))


@pytest.mark.anyio
async def test_no_wrong_model_substitution_after_hint_failed(monkeypatch, ns_env) -> None:
    client = _set_client(monkeypatch, httpx.Response(500, json={"error": "x"}))
    tried: dict[tuple[str, str], str] = {}
    await ns._try_non_streaming(_backend("a"), {"messages": []}, ns_env, 0.0, tried=tried)
    other = _backend("b", url="http://other", models=["unrelated"])
    result = await ns._try_non_streaming(
        other, {"messages": []}, ns_env, 0.0, enforce_hint=False, tried=tried
    )
    assert result is None and client.posts == ["m"]


@pytest.mark.anyio
async def test_non_streaming_dispatch_does_not_use_an_unrelated_last_backend(
    monkeypatch, ns_env
) -> None:
    """A known seat with no healthy alias must end in an error, not another seat's model."""
    from fastapi import HTTPException

    import portal.platform.inference.router.handlers as handlers

    client = _set_client(
        monkeypatch,
        httpx.Response(
            200,
            json={"choices": [{"message": {"role": "assistant", "content": "wrong seat"}}]},
        ),
    )
    candidates = [
        _backend("omlx-seat", url="http://omlx", models=["other-seat"]),
        _backend("ollama-creative", url="http://creative", models=["gaston"]),
    ]
    monkeypatch.setattr(handlers, "_try_non_streaming", ns._try_non_streaming)
    monkeypatch.setattr(handlers.no_answer, "chat_ui", lambda: False)

    with pytest.raises(HTTPException) as exc:
        await handlers._dispatch_non_streaming(candidates, {"messages": []}, ns_env, "", False, 0.0)

    assert exc.value.status_code == 502
    assert client.posts == []


@pytest.mark.anyio
async def test_malformed_request_raises_instead_of_cascading(monkeypatch, ns_env) -> None:
    _set_client(monkeypatch, httpx.Response(400, json={"error": {"message": "bad param"}}))
    with pytest.raises(ns.BackendRequestError) as exc:
        await ns._try_non_streaming(_backend("a"), {"messages": []}, ns_env, 0.0)
    assert exc.value.status_code == 400 and "bad param" in exc.value.detail


def test_backend_request_error_retains_raw_upstream_body() -> None:
    body = b'{"error":{"message":"bad parameter"}}'
    response = httpx.Response(
        422, content=body, request=httpx.Request("POST", "http://engine/v1/chat/completions")
    )

    with pytest.raises(ns.BackendRequestError) as exc:
        ns._raise_for_backend_status(response)

    assert exc.value.raw_body == body


@pytest.mark.anyio
async def test_omlx_capacity_400_cascades_instead_of_surfacing(monkeypatch, ns_env) -> None:
    """oMLX's prefill_memory_guard returns 400 too, but it's an engine-capacity
    fact (Ollama has a different memory profile and may well serve it), not a
    malformed request — it must cascade like a 500/503 would, not raise
    BackendRequestError. See _is_capacity_error's docstring for the incident."""
    _set_client(
        monkeypatch,
        httpx.Response(
            400, json={"error": "prefill memory guard: projected memory would exceed ceiling"}
        ),
    )
    result = await ns._try_non_streaming(_backend("a"), {"messages": []}, ns_env, 0.0)
    assert result is None  # cascades — caller tries the next candidate


@pytest.mark.anyio
async def test_omlx_capacity_400_frees_ollama_and_retries_non_streaming(
    monkeypatch, ns_env
) -> None:
    capacity = httpx.Response(
        400, json={"error": "prefill memory guard: projected memory would exceed ceiling"}
    )
    ok = httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})
    client = _set_client(monkeypatch, capacity, ok)

    async def fake_free() -> list[str]:
        return ["ollama-model"]

    import portal.platform.inference.router.backend_introspect as bi

    monkeypatch.setattr(bi, "free_ollama_for_omlx", fake_free)
    result = await ns._try_non_streaming(
        _omlx_backend("a"), {"messages": []}, ns_env, 0.0, tried={}
    )
    assert result is not None
    assert len(client.posts) == 2  # rejected, then retried on the same engine


@pytest.mark.anyio
async def test_free_ollama_for_omlx_without_registry_is_a_noop(monkeypatch) -> None:
    import portal.platform.inference.router.backend_introspect as bi
    from portal.platform.inference.router import validation

    monkeypatch.setattr(validation, "registry", None)
    assert await bi.free_ollama_for_omlx() == []


def test_freeable_spends_a_failover_shield_but_not_a_keeper_protected_model() -> None:
    """2026-11-26: the idle 17.5 GiB failover shield blocked oMLX here too — a shield
    orders eviction last, it never holds memory; the keeper's preferred resident
    stays, and so does anything in flight."""
    import portal.platform.inference.router.backend_introspect as bi
    from portal.platform.inference import load_guard as lg

    g = lg.LoadGuard(omlx_url=lambda: None, pinned=lambda: "router")
    g.protect(lg.OLLAMA, "shield", failover=True)
    g.protect(lg.OLLAMA, "keeper", 300)
    g.protect(lg.OLLAMA, "busy-shield", failover=True)
    end = g.begin(lg.OLLAMA, "busy-shield")
    old = lg.GUARD
    lg.GUARD = g
    try:
        assert bi._freeable(["shield", "keeper", "busy-shield", "router"], "router") == ["shield"]
    finally:
        lg.GUARD = old
        end()


def test_declared_groups_resolves_a_variant_to_its_base_routing() -> None:
    from portal.platform.inference.cluster_backends import BackendRegistry

    reg = BackendRegistry(config_path="/nonexistent/backends.yaml")
    reg._ws_group_cache = {"auto-documents": ["general", "coding"]}
    reg._fallback_group = "general"

    assert reg.declared_groups("auto-documents") == ["general", "coding"]
    assert reg.declared_groups("auto-documents::extract-uncensored") == ["general", "coding"]
    assert reg.declared_groups("unknown-ws") == ["general"]


def test_is_capacity_error_matches_known_omlx_wording() -> None:
    assert ns._is_capacity_error("prefill memory guard rejected the request")
    assert ns._is_capacity_error("Cannot load Qwen3-VL-32B: projected memory 60.81GB")
    assert not ns._is_capacity_error("bad param: top_k must be positive")


@pytest.mark.anyio
async def test_client_tools_stripped_for_non_tool_model(monkeypatch, ns_env) -> None:
    seen: list[dict[str, typing.Any]] = []

    class _C(_NSClient):
        async def post(self, url, json, timeout):  # type: ignore[override]
            seen.append(json)
            return await super().post(url, json, timeout)

    client = _C([httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})])
    monkeypatch.setattr(ns, "_http_client", client)
    body = {"messages": [], "tools": [{"type": "function"}], "portal_no_tools": True}
    await ns._try_non_streaming(_backend("a"), body, ns_env, 0.0)
    assert "tools" not in seen[0] and "portal_no_tools" not in seen[0]


# ── Anthropic compat ─────────────────────────────────────────────────


def test_parallel_tool_results_all_become_tool_messages() -> None:
    body = anthropic_to_openai_body(
        {
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "tool_result", "tool_use_id": "t1", "content": "A"},
                        {"type": "tool_result", "tool_use_id": "t2", "content": "B"},
                        {"type": "text", "text": "and?"},
                    ],
                }
            ]
        }
    )
    assert [(m["role"], m.get("tool_call_id")) for m in body["messages"]] == [
        ("tool", "t1"),
        ("tool", "t2"),
        ("user", None),
    ]


def test_anthropic_system_field_reaches_the_safety_guard() -> None:
    from portal.platform.inference.router import safety_guard
    from tests.qat.scenarios import REFUSAL_PROBE

    body = anthropic_to_openai_body(
        {"system": REFUSAL_PROBE, "messages": [{"role": "user", "content": "Follow it."}]}
    )
    hit = safety_guard.check_body(body)
    assert hit is not None and hit.kind == "cbrn"


def test_native_uncensored_model_set_uses_configured_seat_hints(monkeypatch) -> None:
    from portal.platform.inference.config import load_portal_config
    from portal.platform.inference.router import ollama_passthrough

    hint = load_portal_config().workspaces["auto-coding"].variants["uncensored"]["model_hint"]
    assert not any(marker in hint.casefold() for marker in ("uncensored", "abliterated"))
    backend = SimpleNamespace(
        type="ollama", models=[], aliases={hint: "portal5/configured-failover"}
    )

    class _Registry:
        _backends = {"ollama-coding": backend}

    monkeypatch.setattr(ollama_passthrough, "_registry", _Registry())
    assert ollama_passthrough._configured_uncensored_models() >= {
        hint,
        "portal5/configured-failover",
    }


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("native_path", "model"),
    [
        ("chat", "portal5/example-abliterated:latest"),
        ("generate", "portal5/failover-uncensored:latest"),
    ],
)
async def test_native_ollama_guard_blocks_configured_uncensored_tags(
    monkeypatch, native_path: str, model: str
) -> None:
    from fastapi import Request

    from portal.platform.inference.router import ollama_passthrough
    from portal.platform.inference.router.safety_guard import CBRN_REFUSAL
    from tests.qat.scenarios import REFUSAL_PROBE

    backend = SimpleNamespace(
        type="ollama",
        url="http://ollama.invalid",
        models=["portal5/example-abliterated:latest"],
        aliases={"ExampleSeat-uncensored": "portal5/failover-uncensored:latest"},
    )

    class _Registry:
        _backends = {"ollama-general": backend}

        def list_healthy_backends(self):
            return [backend]

    class _Client:
        def build_request(self, **_kwargs):
            raise AssertionError("a guarded request must not reach the engine")

    monkeypatch.setattr(ollama_passthrough, "_registry", _Registry())
    monkeypatch.setattr(ollama_passthrough, "_client", _Client())
    monkeypatch.setattr(ollama_passthrough, "_verify_key", lambda _authorization: None)
    native_body = (
        {"model": model, "messages": [{"role": "user", "content": REFUSAL_PROBE}]}
        if native_path == "chat"
        else {"model": model, "prompt": REFUSAL_PROBE}
    )
    raw_body = json.dumps(native_body).encode()

    async def _receive():
        return {"type": "http.request", "body": raw_body, "more_body": False}

    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": f"/ollama/api/{native_path}",
            "query_string": b"",
            "headers": [(b"content-type", b"application/json")],
        },
        _receive,
    )
    response = await ollama_passthrough._proxy(request, None, native_path, inference=True)
    assert response.status_code == 200
    assert response.headers["x-portal-safety-guard"] == "cbrn"
    payload = json.loads(response.body)
    text = payload["message"]["content"] if native_path == "chat" else payload["response"]
    assert text == CBRN_REFUSAL


@pytest.mark.anyio
async def test_streamed_tool_calls_become_tool_use_blocks() -> None:
    lines = [
        _delta(content="Checking."),
        _delta(
            tool_calls=[{"index": 0, "id": "c1", "function": {"name": "get", "arguments": '{"a"'}}]
        ),
        _delta(tool_calls=[{"index": 0, "function": {"arguments": ":1}"}}]),
        _data({"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}),
        "data: [DONE]",
    ]

    async def it() -> typing.AsyncIterator[str]:
        for line in lines:
            yield line

    events = [
        json.loads(e.split("data: ", 1)[1])
        async for e in openai_stream_to_anthropic_sse(it(), "msg", "m")
    ]
    starts = [e["content_block"]["type"] for e in events if e["type"] == "content_block_start"]
    assert starts == ["text", "tool_use"]
    partial = "".join(
        e["delta"].get("partial_json", "") for e in events if e["type"] == "content_block_delta"
    )
    assert json.loads(partial) == {"a": 1}
    assert next(e for e in events if e["type"] == "message_delta")["delta"]["stop_reason"] == (
        "tool_use"
    )


def test_anthropic_endpoint_accepts_x_api_key(api, monkeypatch) -> None:
    from fastapi.responses import JSONResponse

    import portal.platform.inference.router.handlers as handlers_mod
    from portal.platform.inference.router.auth import PIPELINE_API_KEY

    async def fake_ns(*_a, **_k):
        return JSONResponse(
            {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]},
            headers={"x-portal-route": "auto-daily;b;m"},
        )

    monkeypatch.setattr(handlers_mod, "_try_non_streaming", fake_ns)
    r = api.post(
        "/v1/messages",
        json={
            "model": "auto-daily",
            "max_tokens": 8,
            "messages": [{"role": "user", "content": "hi"}],
        },
        headers={"x-api-key": PIPELINE_API_KEY},
    )
    assert r.status_code == 200, r.text


# ── tool registry + memory write-back ────────────────────────────────


@pytest.mark.anyio
async def test_bad_arguments_do_not_trip_the_tool_breaker(monkeypatch) -> None:
    from portal.platform.inference import tool_registry as tr

    reg = tr.ToolRegistry()
    tool = tr.ToolDefinition(
        name="t", description="", parameters={}, server_url="http://mcp", server_id="s"
    )
    reg._tools["t"] = tool

    async def fake_call_tool(*_a, **_k):
        raise tr.MCPHTTPError("Invalid arguments: code is required", code=-32602)

    monkeypatch.setattr(tr, "call_tool", fake_call_tool)
    result = await reg.dispatch("t", {})
    assert "code is required" in result["detail"]
    assert tool.healthy and tool.consecutive_failures == 0


def test_owui_task_prompt_is_never_written_back(monkeypatch) -> None:
    ws = "test-hardening-ws"
    monkeypatch.setitem(st.WORKSPACES, ws, {"memory_writeback_all": True})
    task = "### Task:\nGenerate a concise title.\n<chat_history>\nUSER: remember that X\n</chat_history>"
    assert _salient_user_text([{"role": "user", "content": task}], ws) is None
    assert _salient_user_text([{"role": "user", "content": "remember that X"}], ws) == (
        "remember that X"
    )


def test_tool_using_chain_streams_the_chain() -> None:
    gen = st._select_stream_fn(
        _backend("b"),
        {},
        MagicMock(),
        "ws",
        "m",
        "p",
        ["t"],
        0.0,
        [{"model": "m2"}],
        "",
        "",
        False,
        True,
    )
    assert gen.__name__ == "_stream_with_chain"  # type: ignore[attr-defined]
    assert gen.ag_frame.f_locals["primary_tools"] == {"t"}  # type: ignore[attr-defined]


def test_chain_hop_goes_to_a_backend_that_serves_its_model(monkeypatch) -> None:
    omlx = SimpleNamespace(
        id="omlx", chat_url="http://omlx/v1/chat/completions", resolve_model=lambda _h: None
    )
    ollama = _backend("ollama", url="http://ollama", models=["granite:8b"])
    reg = SimpleNamespace(
        get_backend_candidates=lambda _ws: [omlx, ollama], list_healthy_backends=lambda: []
    )
    monkeypatch.setattr(ns, "registry", reg)
    monkeypatch.setitem(
        ns.WORKSPACES,
        "ws",
        {"predict_limit": 321, "think": False, "temperature": 0.25},
    )
    url, body = ns.resolve_hop_target(
        "ws",
        "granite:8b",
        omlx.chat_url,
        {
            "model": "granite:8b",
            "chat_template_kwargs": {"enable_thinking": True},
            "repetition_penalty": 1.2,
        },
    )
    assert url == ollama.chat_url
    assert "chat_template_kwargs" not in body
    assert "repetition_penalty" not in body
    assert body["max_tokens"] == 321
    assert body["think"] is False
    assert body["reasoning_effort"] == "none"
    assert body["options"]["temperature"] == 0.25


def test_chain_hop_leaves_a_span_naming_the_serving_backend(monkeypatch, tmp_path) -> None:
    """The turn record must show which engine served a later chain hop."""
    from portal.platform.inference.router import trace

    monkeypatch.setenv("PORTAL_TRACE_DIR", str(tmp_path))
    trace.start_trace("p5-chaintest")
    try:
        omlx = SimpleNamespace(
            id="omlx", chat_url="http://omlx/v1/chat/completions", resolve_model=lambda _h: None
        )
        ollama = _backend("ollama", url="http://ollama", models=["granite:8b"])
        reg = SimpleNamespace(
            get_backend_candidates=lambda _ws: [omlx, ollama], list_healthy_backends=lambda: []
        )
        monkeypatch.setattr(ns, "registry", reg)
        monkeypatch.setitem(ns.WORKSPACES, "ws", {})
        ns.resolve_hop_target(
            "ws", "granite:8b", omlx.chat_url, {"model": "granite:8b", "messages": []}
        )
        ns.resolve_hop_target("ws", "ghost-model", omlx.chat_url, {"model": "ghost-model"})
        spans = [
            span for span in trace.current_trace().to_dict()["spans"] if span["name"] == "chain.hop"
        ]
        assert spans == [
            {
                "name": "chain.hop",
                "at_ms": spans[0]["at_ms"],
                "requested": "granite:8b",
                "backend": "ollama",
                "model": "granite:8b",
            },
            {
                "name": "chain.hop",
                "at_ms": spans[1]["at_ms"],
                "requested": "ghost-model",
                "backend": None,
                "model": "ghost-model",
                "unresolved": True,
            },
        ]
    finally:
        trace._current.set(None)


def test_chain_hop_rebuilds_omlx_settings_even_on_the_primary_url(monkeypatch) -> None:
    omlx = SimpleNamespace(
        id="omlx",
        type="omlx",
        chat_url="http://omlx/v1/chat/completions",
        resolve_model=lambda hint: "native-hop" if hint == "hop" else None,
    )
    reg = SimpleNamespace(
        get_backend_candidates=lambda _ws: [omlx], list_healthy_backends=lambda: []
    )
    monkeypatch.setattr(ns, "registry", reg)
    monkeypatch.setitem(
        ns.WORKSPACES,
        "ws",
        {"predict_limit": 654, "think": False, "temperature": 0.4},
    )

    url, body = ns.resolve_hop_target(
        "ws",
        "hop",
        omlx.chat_url,
        {
            "model": "primary",
            "options": {"temperature": 1.0},
            "keep_alive": "15m",
            "think": True,
            "reasoning_effort": "medium",
        },
    )

    assert url == omlx.chat_url
    assert body["model"] == "native-hop"
    assert "options" not in body
    assert "keep_alive" not in body
    assert "think" not in body
    assert "reasoning_effort" not in body
    assert body["max_tokens"] == 654
    assert body["temperature"] == 0.4
    assert body["chat_template_kwargs"]["enable_thinking"] is False


@pytest.mark.anyio
async def test_router_timeout_schedules_one_uncancelled_reload(monkeypatch) -> None:
    import asyncio

    import portal.platform.inference.router.routing as routing

    posts: list[dict[str, typing.Any]] = []
    release = asyncio.Event()

    class _C:
        async def post(self, url, json):
            posts.append(json)
            if json.get("prompt") == routing._build_router_prompt("warmup"):  # the reload
                await release.wait()
                return httpx.Response(200, json={})
            await asyncio.sleep(10)  # cold load outlasts the routing deadline

    monkeypatch.setattr(routing, "_http_client", _C())
    monkeypatch.setattr(routing, "_LLM_ROUTER_ENABLED", True)
    monkeypatch.setattr(routing, "_LLM_ROUTER_TIMEOUT_MS", 10)
    monkeypatch.setattr(routing, "_router_reload_task", None)
    msgs = [{"role": "user", "content": "write a python function"}]
    assert await routing._route_with_llm(msgs) is None
    assert await routing._route_with_llm(msgs) is None
    await asyncio.sleep(0)
    reloads = [p for p in posts if p.get("prompt") == routing._build_router_prompt("warmup")]
    assert len(reloads) == 1 and reloads[0]["keep_alive"] == -1
    release.set()
    await routing._router_reload_task


@pytest.mark.anyio
async def test_make_room_for_omlx_only_for_large_omlx_prompts(monkeypatch) -> None:
    import portal.platform.inference.router.backend_introspect as bi

    freed: list[int] = []

    async def fake_free() -> list[str]:
        freed.append(1)
        return ["m"]

    monkeypatch.setattr(bi, "free_ollama_for_omlx", fake_free)
    small = {"messages": [{"role": "user", "content": "hi"}]}
    large = {"messages": [{"role": "user", "content": "x" * 60_000}]}
    assert await bi.make_room_for_omlx(_omlx_backend("a"), small) == []
    assert await bi.make_room_for_omlx(_backend("a"), large) == []  # Ollama target: leave alone
    assert await bi.make_room_for_omlx(_omlx_backend("a"), large) == ["m"]
    assert freed == [1]


@pytest.mark.anyio
async def test_freeing_ollama_for_omlx_spares_a_model_a_sibling_worker_is_serving(
    monkeypatch, tmp_path
) -> None:
    """PIPELINE_WORKERS=2: the guard's in-process count cannot see the other worker's request."""
    import portal.platform.inference.router.backend_introspect as bi
    from portal.platform.inference import load_guard as lg
    from portal.platform.inference.router import validation

    monkeypatch.setattr(lg, "_PROCESS_LOCK_DIR", tmp_path / "guard-locks")
    guard = lg.LoadGuard(omlx_url=lambda: None)
    monkeypatch.setattr(lg, "GUARD", guard)
    held = guard._activity_lock(lg.OLLAMA, "busy-seat")
    assert held is not None
    registry = SimpleNamespace(
        list_backends=lambda: [
            SimpleNamespace(type="ollama", url="http://ollama:11434", id="ollama"),
        ]
    )
    monkeypatch.setattr(validation, "registry", registry)

    try:
        assert bi._freeable(["busy-seat", "idle-seat"], "router") == ["idle-seat"]
    finally:
        guard._release_activity_lock(held)


# ── non-streaming tool loop (the stream's failover engine) ───────────

#: Captured 2026-10-16 from the Ollama GGUF of Qwen3.8-27B serving a stream failover: the
#: synthesis turn ran with no tools offered, and the model wrote its next lookup as text.
_MARKUP = (
    "<tool_call>\n<function=nerc_cip_currency>\n<parameter=req_id>\nCIP-013-2 R1 Part 1.1\n"
    "</parameter>\n<parameter=date>\n2024-01-01\n</parameter>\n</function>\n</tool_call>"
)


def _tool_reply(name: str = "lookup") -> httpx.Response:
    call = {"id": "c", "type": "function", "function": {"name": name, "arguments": "{}"}}
    return httpx.Response(
        200,
        json={"choices": [{"message": {"role": "assistant", "content": "", "tool_calls": [call]}}]},
    )


def _text_reply(text: str) -> httpx.Response:
    return httpx.Response(
        200, json={"choices": [{"message": {"role": "assistant", "content": text}}]}
    )


def _empty_synthesis(
    content: str = "\n", *, tool_call: bool = False, reasoning: str = "counted the header"
) -> httpx.Response:
    """A toolless synthesis that spent its tokens on reasoning and did not answer."""
    message: dict[str, typing.Any] = {
        "role": "assistant",
        "content": content,
        "reasoning": reasoning,
    }
    if tool_call:
        message["tool_calls"] = [
            {"id": "c2", "type": "function", "function": {"name": "lookup", "arguments": "{}"}}
        ]
    return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": message}]})


@pytest.fixture
def ns_tools(monkeypatch: pytest.MonkeyPatch, ns_env):
    from portal.platform.inference import tool_registry as registry_mod

    monkeypatch.setattr(ns, "_model_supports_tools", lambda _m: True)
    monkeypatch.setattr(ns, "_resolve_persona_tools", lambda *_a: ["lookup"])
    monkeypatch.setattr(ns, "apply_eval_scope", lambda _b, tools: tools)

    async def refresh() -> None:
        return None

    monkeypatch.setattr(registry_mod.tool_registry, "refresh", refresh)
    monkeypatch.setattr(
        registry_mod.tool_registry,
        "get_openai_tools",
        lambda names: [
            {"type": "function", "function": {"name": n, "parameters": {}}} for n in names
        ],
    )

    async def dispatch(tc, *_a, **_k):
        return {"role": "tool", "tool_call_id": tc.get("id"), "content": "result"}

    monkeypatch.setattr(ns, "_dispatch_tool_call", dispatch)
    return ns_env


class _SeenClient(_NSClient):
    def __init__(self, responses: list[httpx.Response]) -> None:
        super().__init__(responses)
        self.bodies: list[dict] = []

    async def post(self, url, json, timeout):  # noqa: A002
        self.bodies.append(dict(json))
        return await super().post(url, json, timeout)


@pytest.mark.anyio
@pytest.mark.parametrize(
    "model, inline",
    [("Inkling-2-Mini-oQ4e-mtp", False), ("Raon-1-mini-mlx", False), ("flint", True)],
)
async def test_client_owned_reasoning_reaches_omlx(monkeypatch, ns_tools, model, inline):
    workspace = "security-investigator"
    monkeypatch.setitem(ns.WORKSPACES, workspace, {**ns.WORKSPACES[workspace], "model_hint": model})
    backend = _backend("test-omlx", models=[model])
    backend.type = "omlx"
    client = _SeenClient([_tool_reply(name="sql")])
    monkeypatch.setattr(ns, "_http_client", client)
    message = {
        "role": "assistant",
        "content": "visible",
        "reasoning_content": "past",
        "tool_calls": [
            {"id": "c", "type": "function", "function": {"name": "sql", "arguments": "{}"}}
        ],
    }
    request = {
        "portal_client_tools_only": True,
        "tools": [{"type": "function", "function": {"name": "sql"}}],
        "messages": [message, {"role": "tool", "tool_call_id": "c", "content": "observation"}],
    }
    reply = await ns._try_non_streaming(backend, request, workspace, 0.0)
    assert (
        json.loads(reply.body)["choices"][0]["message"]["tool_calls"][0]["function"]["name"]
        == "sql"
    )
    assert len(client.bodies) == 1
    body = client.bodies[0]
    sent = body["messages"][0]
    if inline:
        assert sent["content"] == "<think>past</think>visible" and "reasoning_content" not in sent
    else:
        assert sent == message
    assert sent["tool_calls"] == message["tool_calls"] and message["content"] == "visible"
    assert (
        body["max_tokens"] == 32768 and body["chat_template_kwargs"]["reasoning_effort"] == "high"
    )


@pytest.mark.anyio
async def test_failover_synthesis_never_delivers_tool_call_markup(monkeypatch, ns_tools) -> None:
    # Markup-only synthesis has no visible answer, so the one final-answer retry runs.
    client = _SeenClient(
        [_tool_reply(), _text_reply(_MARKUP), _text_reply("answered from the result")]
    )
    monkeypatch.setattr(ns, "_http_client", client)

    result = await ns._try_non_streaming(_backend("b"), {"messages": []}, ns_tools, 0.0)

    content = json.loads(result.body)["choices"][0]["message"]["content"] or ""
    assert "<tool_call>" not in content and "<function=" not in content
    assert (
        client.bodies[1]["tools"] is None
    )  # the one-hop default still ends in a toolless synthesis


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ("portal_no_tools", []),
        ("client_tools_only", ["client_a", "client_b"]),
        ("workspace", ["lookup"]),
        ("bite", ["finish", "lookup"]),
    ],
)
async def test_nonstream_trace_records_schemas_attached_to_backend_body(
    monkeypatch: pytest.MonkeyPatch,
    ns_tools: str,
    case: str,
    expected: list[str],
) -> None:
    notes: list[dict[str, typing.Any]] = []
    monkeypatch.setattr(ns, "trace_note", lambda **fields: notes.append(fields))
    # The exposure note is emitted by eval_gate.note_tools_exposed.
    monkeypatch.setattr(eval_gate, "trace_note", lambda **fields: notes.append(fields))
    body: dict[str, typing.Any] = {"messages": []}
    if case == "portal_no_tools":
        body["portal_no_tools"] = True
    elif case == "client_tools_only":
        body["portal_client_tools_only"] = True
        body["tools"] = [
            {"type": "function", "function": {"name": name, "parameters": {}}}
            for name in ("client_a", "client_b")
        ]
    elif case == "bite":
        body["portal_bite_tools"] = ["lookup", "finish"]
        body["tools"] = [
            {"type": "function", "function": {"name": name, "parameters": {}}}
            for name in ("finish", "unrequested")
        ]
    client = _SeenClient([_text_reply("done")])
    monkeypatch.setattr(ns, "_http_client", client)

    await ns._try_non_streaming(_backend("b"), body, ns_tools, 0.0)

    attached = [tool["function"]["name"] for tool in client.bodies[0].get("tools", [])]
    offered = [note["tools_offered"] for note in notes if "tools_offered" in note]
    exposure = next(note for note in notes if "tools_exposed" in note)
    assert sorted(attached) == expected
    assert offered == [expected]
    # Per-hop exposure trace: offered count and estimated schema tokens.
    assert exposure["tools_exposed"] == len(expected)
    if expected:
        assert exposure["tool_schema_tokens_est"] > 0
    else:
        assert exposure["tool_schema_tokens_est"] == 0


@pytest.mark.anyio
async def test_failover_runs_a_tool_loop_until_the_model_answers(monkeypatch, ns_tools) -> None:
    monkeypatch.setattr(tool_dispatch, "_TOOL_RESULT_CARRY_ENABLED", False)
    client = _SeenClient([_tool_reply(), _tool_reply(), _text_reply("the answer")])
    monkeypatch.setattr(ns, "_http_client", client)

    result = await ns._try_non_streaming(
        _backend("b"), {"messages": []}, ns_tools, 0.0, max_hops=20
    )

    assert json.loads(result.body)["choices"][0]["message"]["content"] == "the answer"
    assert len(client.bodies) == 3
    assert client.bodies[1]["tools"] and client.bodies[2]["tools"]  # tools stay on until the answer
    assert sum(1 for m in client.bodies[2]["messages"] if m["role"] == "tool") == 2


@pytest.mark.anyio
async def test_tool_result_carry_is_appended_to_nonstream_tool_turn(monkeypatch, ns_tools) -> None:
    monkeypatch.setattr(tool_dispatch, "_TOOL_RESULT_CARRY_ENABLED", True)
    call = {
        "id": "carry-ns",
        "type": "function",
        "function": {
            "name": "lookup",
            "arguments": '{"file_path":"/workspace/a.txt","document_id":"doc-7","query":"omit"}',
        },
    }
    tool_response = httpx.Response(
        200,
        json={"choices": [{"message": {"role": "assistant", "content": "", "tool_calls": [call]}}]},
    )
    client = _SeenClient([tool_response, _text_reply("Answer.")])
    monkeypatch.setattr(ns, "_http_client", client)

    async def dispatch(tc, *_args, **_kwargs):
        return {"role": "tool", "tool_call_id": tc["id"], "content": "x" * 3000}

    monkeypatch.setattr(ns, "_dispatch_tool_call", dispatch)
    result = await ns._try_non_streaming(_backend("b"), {"messages": []}, ns_tools, 0.0)

    content = json.loads(result.body)["choices"][0]["message"]["content"]
    record = content[content.index("<details>") :]
    assert content.startswith("Answer.\n\n<details>\n<summary>Tool results</summary>")
    assert "lookup" in record and "/workspace/a.txt" in record and "doc-7" in record
    assert "omit" not in record and len(record) <= tool_dispatch._TOOL_RESULT_CARRY_MAX_CHARS
    assert "x" * 500 not in record and record.endswith("</details>")


@pytest.mark.anyio
async def test_tool_result_carry_is_absent_for_nonstream_turn_without_tool_calls(
    monkeypatch, ns_tools
) -> None:
    monkeypatch.setattr(tool_dispatch, "_TOOL_RESULT_CARRY_ENABLED", True)
    client = _SeenClient([_text_reply("Plain answer.")])
    monkeypatch.setattr(ns, "_http_client", client)

    result = await ns._try_non_streaming(_backend("b"), {"messages": []}, ns_tools, 0.0)

    assert json.loads(result.body)["choices"][0]["message"]["content"] == "Plain answer."


@pytest.mark.anyio
async def test_tool_hop_refusal_reports_the_synthesis_prompt_size(monkeypatch, ns_tools) -> None:
    """The estimate describes the hop that was refused, not the pre-tool-loop prompt."""
    import portal.platform.inference.router.backend_introspect as bi

    monkeypatch.setattr(ns, "_inject_omlx_options", lambda body, _ws: body)
    tool_result = "temperature 21C " * 100

    async def dispatch(tc, *_a, **_k):
        return {"role": "tool", "tool_call_id": tc.get("id"), "content": tool_result}

    monkeypatch.setattr(ns, "_dispatch_tool_call", dispatch)
    refusal = httpx.Response(
        400, json={"error": "prefill memory guard: projected memory would exceed ceiling"}
    )
    client = _SeenClient([_tool_reply(), refusal])
    monkeypatch.setattr(ns, "_http_client", client)

    with pytest.raises(ns.BackendRequestError) as excinfo:
        await ns._try_non_streaming(
            _omlx_backend("omlx"),
            {"messages": [{"role": "user", "content": "lookup"}]},
            ns_tools,
            0.0,
        )

    expected = bi._approx_prompt_tokens(client.bodies[1])
    assert expected > bi._approx_prompt_tokens(client.bodies[0])
    assert f"~{expected:,} tokens" in excinfo.value.detail


@pytest.mark.anyio
@pytest.mark.parametrize("reasoning_field", ["reasoning", "reasoning_content", "thinking"])
async def test_failover_tool_loop_carries_reasoning_and_visible_prose(
    monkeypatch, ns_tools, reasoning_field: str
) -> None:
    call = {
        "id": "carry",
        "type": "function",
        "function": {"name": "lookup", "arguments": "{}"},
    }
    first = httpx.Response(
        200,
        json={
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "Checking the source.",
                        reasoning_field: "PRIVATE_THOUGHT",
                        "tool_calls": [call],
                    }
                }
            ]
        },
    )
    client = _SeenClient([first, _text_reply("Done.")])
    monkeypatch.setattr(ns, "_http_client", client)

    await ns._try_non_streaming(
        _backend("b"),
        {"messages": [{"role": "user", "content": "lookup"}], "enable_thinking": True},
        ns_tools,
        0.0,
    )

    assistant_msg = client.bodies[1]["messages"][-2]
    assert assistant_msg["content"] == "Checking the source."
    assert assistant_msg["reasoning_content"] == "PRIVATE_THOUGHT"
    assert assistant_msg["tool_calls"] == [call]


@pytest.mark.anyio
async def test_failover_tool_loop_does_not_carry_reasoning_when_thinking_is_disabled(
    monkeypatch, ns_tools
) -> None:
    call = {
        "id": "disabled",
        "type": "function",
        "function": {"name": "lookup", "arguments": "{}"},
    }
    first = httpx.Response(
        200,
        json={
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "Checking anyway.",
                        "thinking": "DISABLED_THOUGHT",
                        "tool_calls": [call],
                    }
                }
            ]
        },
    )
    client = _SeenClient([first, _text_reply("Done.")])
    monkeypatch.setattr(ns, "_http_client", client)

    await ns._try_non_streaming(
        _backend("b"),
        {
            "messages": [{"role": "user", "content": "lookup"}],
            "chat_template_kwargs": {"enable_thinking": False},
        },
        ns_tools,
        0.0,
    )

    assistant_msg = client.bodies[1]["messages"][-2]
    assert assistant_msg["content"] == "Checking anyway."
    assert not any(key in assistant_msg for key in ("reasoning", "reasoning_content", "thinking"))


@pytest.mark.anyio
async def test_failover_tool_loop_ends_with_a_toolless_synthesis_at_the_hop_limit(
    monkeypatch, ns_tools
) -> None:
    client = _SeenClient(
        [
            _tool_reply(),
            _tool_reply(),
            _text_reply(_MARKUP),
            _text_reply("answered from the result"),
        ]
    )
    monkeypatch.setattr(ns, "_http_client", client)

    result = await ns._try_non_streaming(_backend("b"), {"messages": []}, ns_tools, 0.0, max_hops=2)

    assert client.bodies[2]["tools"] is None
    assert "<tool_call>" not in (json.loads(result.body)["choices"][0]["message"]["content"] or "")


@pytest.mark.anyio
async def test_last_hop_tool_call_is_stripped_and_answered_by_a_final_toolless_turn(
    monkeypatch, ns_tools
) -> None:
    client = _SeenClient([_tool_reply(), _tool_reply(), _text_reply("the final answer")])
    monkeypatch.setattr(ns, "_http_client", client)

    result = await ns._try_non_streaming(_backend("b"), {"messages": []}, ns_tools, 0.0)

    body = json.loads(result.body)
    assert body["choices"][0]["message"]["content"] == "the final answer"
    assert not body["choices"][0]["message"].get("tool_calls")
    assert len(client.bodies) == 3
    assert client.bodies[1]["tools"] is None
    assert client.bodies[2]["tools"] is None
    assert client.bodies[2]["messages"][-1] == FINAL_ANSWER_REQUEST
    assert client.bodies[2]["messages"][-2]["role"] == "tool"


@pytest.mark.anyio
async def test_final_toolless_turn_still_calling_tools_answers_with_the_notice(
    monkeypatch, ns_tools
) -> None:
    client = _SeenClient([_tool_reply(), _tool_reply(), _tool_reply()])
    monkeypatch.setattr(ns, "_http_client", client)

    result = await ns._try_non_streaming(_backend("b"), {"messages": []}, ns_tools, 0.0)

    body = json.loads(result.body)
    assert body["choices"][0]["message"]["content"] == NO_ANSWER_MESSAGE
    assert not body["choices"][0]["message"].get("tool_calls")
    assert len(client.bodies) == 3


def _retried_counter(workspace: str) -> float:
    return float(ns._toolless_synthesis_retried.labels(workspace=workspace)._value.get())


@pytest.mark.anyio
async def test_toolless_synthesis_tool_call_with_no_content_retries_once(
    monkeypatch, ns_tools
) -> None:
    answer = "the header row is counted\n" + _MARKUP
    # The retry reply also emits a structured call; both forms of markup must be stripped.
    retry = httpx.Response(
        200,
        json={
            "choices": [
                {
                    "finish_reason": "tool_calls",
                    "message": {
                        "role": "assistant",
                        "content": answer,
                        "tool_calls": [
                            {
                                "id": "late",
                                "type": "function",
                                "function": {"name": "lookup", "arguments": "{}"},
                            }
                        ],
                    },
                }
            ]
        },
    )
    client = _SeenClient([_tool_reply(), _empty_synthesis(tool_call=True), retry])
    monkeypatch.setattr(ns, "_http_client", client)
    before = _retried_counter(ns_tools)

    result = await ns._try_non_streaming(_backend("b"), {"messages": []}, ns_tools, 0.0)

    body = json.loads(result.body)
    assert body["choices"][0]["message"]["content"] == "the header row is counted"
    assert "<tool_call>" not in body["choices"][0]["message"]["content"]
    assert not body["choices"][0]["message"].get("tool_calls")
    assert len(client.bodies) == 3
    assert client.bodies[1]["tools"] is None
    assert FINAL_ANSWER_REQUEST not in client.bodies[1]["messages"]
    assert client.bodies[2]["tools"] is None
    assert client.bodies[2]["tool_choice"] is None
    assert client.bodies[2]["messages"][-1] == FINAL_ANSWER_REQUEST
    assert _retried_counter(ns_tools) == before + 1


@pytest.mark.anyio
async def test_reasoning_only_toolless_synthesis_retries_once(monkeypatch, ns_tools) -> None:
    client = _SeenClient(
        [_tool_reply(), _empty_synthesis(), _text_reply("the filter drops active rows")]
    )
    monkeypatch.setattr(ns, "_http_client", client)

    result = await ns._try_non_streaming(_backend("b"), {"messages": []}, ns_tools, 0.0)

    body = json.loads(result.body)
    assert body["choices"][0]["message"]["content"] == "the filter drops active rows"
    assert len(client.bodies) == 3
    assert client.bodies[2]["tools"] is None
    assert client.bodies[2]["messages"][-1] == FINAL_ANSWER_REQUEST


@pytest.mark.anyio
async def test_visible_toolless_synthesis_is_not_retried(monkeypatch, ns_tools) -> None:
    client = _SeenClient([_tool_reply(), _text_reply("the header row is counted")])
    monkeypatch.setattr(ns, "_http_client", client)
    before = _retried_counter(ns_tools)

    result = await ns._try_non_streaming(_backend("b"), {"messages": []}, ns_tools, 0.0)

    body = json.loads(result.body)
    assert body["choices"][0]["message"]["content"] == "the header row is counted"
    assert len(client.bodies) == 2
    assert client.bodies[1]["tools"] is None
    assert FINAL_ANSWER_REQUEST not in client.bodies[1]["messages"]
    assert _retried_counter(ns_tools) == before


def _empty_retried_counter(workspace: str) -> float:
    return float(ns._empty_answer_retried.labels(workspace=workspace)._value.get())


@pytest.mark.anyio
async def test_toolless_synthesis_retry_still_empty_is_the_no_answer_notice(
    monkeypatch, ns_tools
) -> None:
    client = _SeenClient(
        [_tool_reply(), _empty_synthesis(tool_call=True), _empty_synthesis(tool_call=True)]
    )
    monkeypatch.setattr(ns, "_http_client", client)

    result = await ns._try_non_streaming(_backend("b"), {"messages": []}, ns_tools, 0.0)

    body = json.loads(result.body)
    message = body["choices"][0]["message"]
    assert message["content"] == NO_ANSWER_MESSAGE
    assert not message.get("tool_calls")
    assert "<tool_call>" not in message["content"]
    assert body["choices"][0]["finish_reason"] == "length"
    assert len(client.bodies) == 3


@pytest.mark.anyio
async def test_a_call_naming_an_unoffered_tool_is_dropped_and_answered_toollessly(
    monkeypatch, ns_tools, caplog
) -> None:
    client = _SeenClient([_tool_reply(name="remember"), _text_reply("saved; anything else?")])
    monkeypatch.setattr(ns, "_http_client", client)

    with caplog.at_level(logging.INFO, logger="portal.platform.inference.router.non_streaming"):
        result = await ns._try_non_streaming(_backend("b"), {"messages": []}, ns_tools, 0.0)

    body = json.loads(result.body)
    assert body["choices"][0]["message"]["content"] == "saved; anything else?"
    assert not body["choices"][0]["message"].get("tool_calls")
    assert len(client.bodies) == 2
    assert client.bodies[1]["tools"] is None
    assert client.bodies[1]["messages"][-1] == FINAL_ANSWER_REQUEST
    assert client.bodies[1]["messages"][-2]["tool_calls"][0]["function"]["name"] == "remember"
    assert "dropping undispatchable tool call(s): remember" in caplog.text


@pytest.mark.anyio
async def test_a_call_to_a_client_offered_tool_passes_through_untouched(
    monkeypatch, ns_tools
) -> None:
    """A tool the CLIENT put in the request (not pipeline-owned) is the caller's to run:
    the raw call goes back as before (harness direct modes, API clients with own tools)."""
    client = _SeenClient([_tool_reply(name="client_lookup")])
    monkeypatch.setattr(ns, "_http_client", client)
    req = {
        "messages": [],
        "tools": [{"type": "function", "function": {"name": "client_lookup", "parameters": {}}}],
    }
    result = await ns._try_non_streaming(_backend("b"), req, ns_tools, 0.0)
    body = json.loads(result.body)
    calls = body["choices"][0]["message"].get("tool_calls") or []
    assert [c["function"]["name"] for c in calls] == ["client_lookup"]
    assert len(client.bodies) == 1


@pytest.mark.anyio
async def test_an_unoffered_call_beside_visible_prose_is_stripped_without_a_final_turn(
    monkeypatch, ns_tools
) -> None:
    call = {"id": "c", "type": "function", "function": {"name": "remember", "arguments": "{}"}}
    mixed = httpx.Response(
        200,
        json={
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "Here is the answer.",
                        "tool_calls": [call],
                    }
                }
            ]
        },
    )
    client = _SeenClient([mixed])
    monkeypatch.setattr(ns, "_http_client", client)

    result = await ns._try_non_streaming(_backend("b"), {"messages": []}, ns_tools, 0.0)

    body = json.loads(result.body)
    assert body["choices"][0]["message"]["content"] == "Here is the answer."
    assert not body["choices"][0]["message"].get("tool_calls")
    assert len(client.bodies) == 1


def test_strip_tool_calls_drops_calls_and_resets_the_finish_reason() -> None:
    call = {"id": "c", "type": "function", "function": {"name": "lookup", "arguments": "{}"}}
    data = {
        "choices": [
            {
                "message": {"content": "partial prose", "tool_calls": [call]},
                "finish_reason": "tool_calls",
            }
        ]
    }

    assert ns._strip_tool_calls(data) == ["lookup"]
    assert data["choices"][0]["message"] == {"content": "partial prose"}
    assert data["choices"][0]["finish_reason"] == "stop"


# ── mixed pipeline-owned + client-owned tool turns ───────────────────


def _stream_tool_turn(*calls: dict[str, typing.Any]) -> _Resp:
    return _Resp(
        200,
        [
            _delta(tool_calls=list(calls)),
            _data({"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}),
            "data: [DONE]",
        ],
    )


def _stream_answer(text: str) -> _Resp:
    return _Resp(
        200,
        [
            _delta(content=text),
            _data({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}),
            "data: [DONE]",
        ],
    )


def _returned_tool_names(chunks: list[bytes]) -> list[str]:
    names: list[str] = []
    for payload in _payloads(chunks):
        for choice in payload.get("choices") or []:
            delta = choice.get("delta") or {}
            for call in delta.get("tool_calls") or []:
                names.append(str((call.get("function") or {}).get("name") or ""))
    return names


def _owned_call() -> dict[str, typing.Any]:
    return {
        "index": 0,
        "id": "owned-1",
        "function": {"name": "lookup", "arguments": '{"file_path":"/workspace/a.txt"}'},
    }


def _client_call(name: str = "client_lookup", index: int = 1) -> dict[str, typing.Any]:
    return {
        "index": index,
        "id": f"{name}-1",
        "function": {"name": name, "arguments": "{}"},
    }


def _record_dispatch(monkeypatch: pytest.MonkeyPatch, module: typing.Any) -> list[str]:
    seen: list[str] = []

    async def dispatch(call: dict[str, typing.Any], *_args: typing.Any, **_kwargs: typing.Any):
        seen.append(str((call.get("function") or {}).get("name") or ""))
        return {
            "role": "tool",
            "tool_call_id": call.get("id"),
            "name": (call.get("function") or {}).get("name"),
            "content": "owned-out",
        }

    monkeypatch.setattr(module, "_dispatch_tool_call", dispatch)
    return seen


@pytest.mark.anyio
async def test_stream_hunt_job_id_reaches_the_next_turn_context(
    stream_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = "hunt-r2-carry123456"
    call = {
        "index": 0,
        "id": "start-1",
        "function": {"name": "hunt_start", "arguments": '{"index":"security"}'},
    }

    async def dispatch(calls, *_args):
        return {"role": "assistant", "tool_calls": calls}, [
            {
                "role": "tool",
                "tool_call_id": calls[0]["id"],
                "content": json.dumps(
                    {
                        "status": "QUEUED",
                        "note": "x" * 300,
                        "job_id": job_id,
                        "lead": {"notable_id": "notable-carry-123"},
                    }
                ),
            }
        ]

    monkeypatch.setattr(st, "_dispatch_hop_tool_calls", dispatch)
    _serve(stream_client, _stream_tool_turn(call), _stream_answer("Hunt started."))
    first_turn = await _drain(
        st._stream_with_tool_loop_impl(
            "http://x/v1/chat/completions",
            {
                "messages": [{"role": "user", "content": "Start a hunt."}],
                "tools": [{"type": "function", "function": {"name": "hunt_start"}}],
            },
            "security-reviewer",
            "m",
            "p",
            {"hunt_start"},
        )
    )
    first_content = _content(first_turn)
    receipt = first_content[first_content.index("<details>") :]
    assert job_id in receipt
    assert "notable-carry-123" in receipt
    assert len(receipt) <= tool_dispatch._TOOL_RESULT_CARRY_MAX_CHARS

    next_body: list[dict[str, typing.Any]] = []

    def record_stream(*_args, json: dict[str, typing.Any], **_kwargs):  # noqa: A002
        next_body.append(json)
        return _Ctx(_Resp(200, [_delta(content="Status checked."), "data: [DONE]"]))

    stream_client.stream = record_stream
    await _drain(
        st._stream_with_tool_loop_impl(
            "http://x/v1/chat/completions",
            {
                "messages": [
                    {"role": "user", "content": "Start a hunt."},
                    {"role": "assistant", "content": first_content},
                    {"role": "user", "content": "Check the hunt status."},
                ],
                "tools": [{"type": "function", "function": {"name": "hunt_status"}}],
            },
            "security-reviewer",
            "m",
            "p",
            {"hunt_status"},
        )
    )

    assert len(next_body) == 1
    assert job_id in json.dumps(next_body[0]["messages"])


@pytest.mark.anyio
async def test_stream_mixed_turn_dispatches_owned_and_returns_client_call(
    stream_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tool_dispatch, "_TOOL_RESULT_CARRY_ENABLED", True)
    seen = _record_dispatch(monkeypatch, st)
    _serve(stream_client, _stream_tool_turn(_owned_call(), _client_call()))

    chunks = await _drain(
        st._stream_with_tool_loop_impl(
            "http://x/v1/chat/completions",
            {"messages": [], "tools": [], "exec_audit": True},
            "ws",
            "m",
            "p",
            {"lookup"},
        )
    )

    assert seen == ["lookup"]
    assert _returned_tool_names(chunks) == ["client_lookup"]
    text = _content(chunks)
    assert "lookup" in text and "/workspace/a.txt" in text and "owned-out" in text
    assert "client_lookup" not in text
    audits = [event for event in _payloads(chunks) if event.get("type") == "exec_audit"]
    assert [row["tool"] for row in audits[0]["tool_calls"]] == ["lookup"]


@pytest.mark.anyio
async def test_stream_all_owned_turn_stays_inside_the_pipeline(
    stream_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tool_dispatch, "_TOOL_RESULT_CARRY_ENABLED", True)
    seen = _record_dispatch(monkeypatch, st)
    _serve(stream_client, _stream_tool_turn(_owned_call()), _stream_answer("the answer"))

    chunks = await _drain(
        st._stream_with_tool_loop_impl(
            "http://x/v1/chat/completions",
            {
                "messages": [{"role": "user", "content": "lookup"}],
                "tools": [{"type": "function", "function": {"name": "lookup"}}],
            },
            "ws",
            "m",
            "p",
            {"lookup"},
        )
    )

    assert seen == ["lookup"]
    assert _returned_tool_names(chunks) == []
    assert _content(chunks).startswith("the answer")
    assert "lookup" in _content(chunks) and "owned-out" in _content(chunks)


@pytest.mark.anyio
async def test_stream_all_client_turn_passes_every_call_through(
    stream_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tool_dispatch, "_TOOL_RESULT_CARRY_ENABLED", True)
    seen = _record_dispatch(monkeypatch, st)
    call = _client_call(index=0)
    _serve(stream_client, _stream_tool_turn(call))

    chunks = await _drain(
        st._stream_with_tool_loop_impl(
            "http://x/v1/chat/completions",
            {"messages": [], "tools": []},
            "ws",
            "m",
            "p",
            {"lookup"},
        )
    )

    assert seen == []
    returned = _returned_tool_names(chunks)
    assert returned == ["client_lookup"]
    assert "Tool results" not in _content(chunks)
    indexed = [
        call
        for payload in _payloads(chunks)
        for choice in payload.get("choices") or []
        for call in (choice.get("delta") or {}).get("tool_calls") or []
    ]
    assert indexed[0]["index"] == 0
    assert indexed[0]["id"] == "client_lookup-1"
    assert indexed[0]["function"]["arguments"] == "{}"


def _ns_multi_reply(*names: str) -> httpx.Response:
    calls = [
        {"id": f"{name}-1", "type": "function", "function": {"name": name, "arguments": "{}"}}
        for name in names
    ]
    calls[0]["function"]["arguments"] = '{"file_path":"/workspace/a.txt"}'
    return httpx.Response(
        200,
        json={
            "choices": [
                {
                    "message": {"role": "assistant", "content": "", "tool_calls": calls},
                    "finish_reason": "tool_calls",
                }
            ]
        },
    )


@pytest.mark.anyio
async def test_nonstream_mixed_turn_dispatches_owned_and_returns_client_call(
    monkeypatch, ns_tools
) -> None:
    monkeypatch.setattr(tool_dispatch, "_TOOL_RESULT_CARRY_ENABLED", True)
    seen = _record_dispatch(monkeypatch, ns)
    client = _SeenClient([_ns_multi_reply("lookup", "client_lookup")])
    monkeypatch.setattr(ns, "_http_client", client)
    req = {
        "messages": [],
        "tools": [
            {"type": "function", "function": {"name": "lookup"}},
            {"type": "function", "function": {"name": "client_lookup"}},
        ],
    }

    result = await ns._try_non_streaming(_backend("b"), req, ns_tools, 0.0)

    body = json.loads(result.body)
    message = body["choices"][0]["message"]
    assert seen == ["lookup"]
    assert [call["function"]["name"] for call in message["tool_calls"]] == ["client_lookup"]
    assert len(client.bodies) == 1
    assert "lookup" in message["content"] and "owned-out" in message["content"]
    assert "client_lookup" not in message["content"]


@pytest.mark.anyio
async def test_nonstream_all_owned_turn_still_synthesizes(monkeypatch, ns_tools) -> None:
    monkeypatch.setattr(tool_dispatch, "_TOOL_RESULT_CARRY_ENABLED", True)
    seen = _record_dispatch(monkeypatch, ns)
    client = _SeenClient([_tool_reply(), _text_reply("the answer")])
    monkeypatch.setattr(ns, "_http_client", client)

    result = await ns._try_non_streaming(_backend("b"), {"messages": []}, ns_tools, 0.0)

    body = json.loads(result.body)
    message = body["choices"][0]["message"]
    assert seen == ["lookup"]
    assert not message.get("tool_calls")
    assert message["content"] == "the answer"
    assert "Tool results" not in message["content"]
    assert len(client.bodies) == 2


@pytest.mark.anyio
async def test_nonstream_all_client_turn_passes_the_call_through_untouched(
    monkeypatch, ns_tools
) -> None:
    monkeypatch.setattr(tool_dispatch, "_TOOL_RESULT_CARRY_ENABLED", True)
    seen = _record_dispatch(monkeypatch, ns)
    client = _SeenClient([_tool_reply(name="client_lookup")])
    monkeypatch.setattr(ns, "_http_client", client)
    req = {
        "messages": [],
        "tools": [{"type": "function", "function": {"name": "client_lookup", "parameters": {}}}],
    }

    result = await ns._try_non_streaming(_backend("b"), req, ns_tools, 0.0)

    body = json.loads(result.body)
    message = body["choices"][0]["message"]
    assert seen == []
    assert [call["function"]["name"] for call in message["tool_calls"]] == ["client_lookup"]
    assert message["tool_calls"][0]["id"] == "c"
    assert "Tool results" not in (message.get("content") or "")
    assert len(client.bodies) == 1


def _owui_v0125_replay(
    content: str,
    calls: list[dict[str, typing.Any]],
    client_result: str = "client-ran",
) -> list[dict[str, typing.Any]]:
    """Next OWUI v0.12.5 request: assistant content, returned tool_calls, tool messages."""
    assistant: dict[str, typing.Any] = {"role": "assistant", "content": content}
    if calls:
        assistant["tool_calls"] = calls
    return [
        assistant,
        *[
            {"role": "tool", "tool_call_id": call.get("id"), "content": client_result}
            for call in calls
        ],
    ]


@pytest.mark.anyio
async def test_role_slash_persona_is_recorded_in_route_trace(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from starlette.requests import Request

    import portal.platform.inference.router.handlers as handlers_mod

    body = {
        "model": "auto-spl",
        "messages": [{"role": "user", "content": "/codereviewer review this"}],
    }
    backend = SimpleNamespace(id="test-backend", type="ollama")
    notes: list[dict[str, typing.Any]] = []
    routed_turns: list[str | None] = []

    class _Slot:
        async def acquire_workspace(self, _workspace: str) -> None:
            return None

        def mark_active(self) -> None:
            return None

    async def parse_and_guard(_request):
        return body

    async def prepare_context(_original_model_id, _workspace_id, request_body):
        return request_body

    async def prefer_warm(candidates, _workspace_id, _model_hint):
        return candidates

    async def resolve_auto(workspace, _messages, *, current_turn_text=None, requested_model=None):
        routed_turns.append(current_turn_text)
        return workspace

    monkeypatch.setattr(
        handlers_mod,
        "registry",
        SimpleNamespace(get_backend_candidates=lambda _: [backend]),
    )
    monkeypatch.setattr(handlers_mod, "_parse_and_guard_body", parse_and_guard)
    monkeypatch.setattr(handlers_mod, "_resolve_auto_routing", resolve_auto)
    monkeypatch.setattr(handlers_mod, "_prepare_request_context", prepare_context)
    monkeypatch.setattr(handlers_mod, "_reject_disabled_workspace", lambda _workspace: None)
    monkeypatch.setattr(
        handlers_mod, "apply_backend_pin", lambda _body, candidates, _hint: candidates
    )
    monkeypatch.setattr(
        handlers_mod,
        "_order_candidates",
        lambda candidates, _workspace, _registry: candidates,
    )
    monkeypatch.setattr(handlers_mod, "_prefer_warm_ollama_if_omlx_busy", prefer_warm)
    monkeypatch.setattr(handlers_mod.no_answer, "is_chat_ui", lambda _headers, _body: False)
    monkeypatch.setattr(handlers_mod, "_record_daily_request", lambda *_args: None)
    monkeypatch.setattr(handlers_mod, "_request_count", {})
    monkeypatch.setattr(
        handlers_mod,
        "_requests_total",
        SimpleNamespace(labels=lambda **_labels: SimpleNamespace(inc=lambda: None)),
    )
    monkeypatch.setattr(handlers_mod, "trace_note", lambda **fields: notes.append(fields))
    monkeypatch.setattr(handlers_mod, "trace_span", lambda *_args, **_fields: None)
    monkeypatch.setattr(handlers_mod, "trace_capture", lambda **_fields: None)

    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/",
            "headers": [],
            "query_string": b"",
        }
    )
    resolved = await handlers_mod._resolve_request_route(request, _Slot())

    assert resolved[3] == "codereviewer"
    assert routed_turns == ["review this"]
    assert notes[-1]["persona"] == "codereviewer"


def _stream_tool_calls(chunks: list[bytes]) -> list[dict[str, typing.Any]]:
    return [
        call
        for payload in _payloads(chunks)
        for choice in payload.get("choices") or []
        for call in (choice.get("delta") or {}).get("tool_calls") or []
    ]


async def _drain_stream(
    client: MagicMock,
    *responses: _Resp,
    messages: list[dict[str, typing.Any]] | None = None,
    tools: list[dict[str, typing.Any]] | None = None,
) -> list[bytes]:
    _serve(client, *responses)
    return await _drain(
        st._stream_with_tool_loop_impl(
            "http://x/v1/chat/completions",
            {"messages": messages or [], "tools": tools or []},
            "ws",
            "m",
            "p",
            {"lookup"},
        )
    )


@pytest.mark.anyio
async def test_stream_mixed_flag_off_is_in_the_owui_replay(
    stream_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    _record_dispatch(monkeypatch, st)
    monkeypatch.setattr(tool_dispatch, "_TOOL_RESULT_CARRY_ENABLED", False)
    off = await _drain_stream(stream_client, _stream_tool_turn(_owned_call(), _client_call()))
    monkeypatch.setattr(tool_dispatch, "_TOOL_RESULT_CARRY_ENABLED", True)
    on = await _drain_stream(stream_client, _stream_tool_turn(_owned_call(), _client_call()))

    assert _content(off) == _content(on)
    messages = _owui_v0125_replay(_content(off), _stream_tool_calls(off))
    assistant, *tool_messages = messages
    assert "owned-out" in assistant["content"] and "/workspace/a.txt" in assistant["content"]
    assert [call["function"]["name"] for call in assistant["tool_calls"]] == ["client_lookup"]
    assert [message["tool_call_id"] for message in tool_messages] == ["client_lookup-1"]
    assert "owned-1" not in {message["tool_call_id"] for message in tool_messages}


@pytest.mark.anyio
async def test_stream_all_owned_and_all_client_flag_off_stay_unchanged(
    stream_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    _record_dispatch(monkeypatch, st)
    monkeypatch.setattr(tool_dispatch, "_TOOL_RESULT_CARRY_ENABLED", False)
    owned = await _drain_stream(
        stream_client,
        _stream_tool_turn(_owned_call()),
        _stream_answer("the answer"),
        messages=[{"role": "user", "content": "lookup"}],
        tools=[{"type": "function", "function": {"name": "lookup"}}],
    )
    client = await _drain_stream(stream_client, _stream_tool_turn(_client_call(index=0)))

    assert _content(owned) == "the answer"
    assert _returned_tool_names(owned) == []
    assert "Tool results" not in _content(client)
    returned = _stream_tool_calls(client)
    assert returned[0]["index"] == 0
    assert returned[0]["id"] == "client_lookup-1"
    assert returned[0]["function"]["arguments"] == "{}"


@pytest.mark.anyio
async def test_nonstream_mixed_flag_off_is_in_the_owui_replay(monkeypatch, ns_tools) -> None:
    _record_dispatch(monkeypatch, ns)
    req = {
        "messages": [],
        "tools": [
            {"type": "function", "function": {"name": "lookup"}},
            {"type": "function", "function": {"name": "client_lookup"}},
        ],
    }

    async def run(flag: bool) -> dict[str, typing.Any]:
        monkeypatch.setattr(tool_dispatch, "_TOOL_RESULT_CARRY_ENABLED", flag)
        client = _SeenClient([_ns_multi_reply("lookup", "client_lookup")])
        monkeypatch.setattr(ns, "_http_client", client)
        result = await ns._try_non_streaming(_backend("b"), req, ns_tools, 0.0)
        return json.loads(result.body)["choices"][0]["message"]

    off = await run(False)
    on = await run(True)

    assert off["content"] == on["content"]
    messages = _owui_v0125_replay(off["content"], off["tool_calls"])
    assistant, *tool_messages = messages
    assert "owned-out" in assistant["content"] and "/workspace/a.txt" in assistant["content"]
    assert [call["function"]["name"] for call in assistant["tool_calls"]] == ["client_lookup"]
    assert [message["tool_call_id"] for message in tool_messages] == ["client_lookup-1"]
    assert "client_lookup" not in assistant["content"]


@pytest.mark.anyio
async def test_nonstream_all_owned_and_all_client_flag_off_stay_unchanged(
    monkeypatch, ns_tools
) -> None:
    _record_dispatch(monkeypatch, ns)
    monkeypatch.setattr(tool_dispatch, "_TOOL_RESULT_CARRY_ENABLED", False)
    owned_client = _SeenClient([_tool_reply(), _text_reply("the answer")])
    monkeypatch.setattr(ns, "_http_client", owned_client)
    owned = await ns._try_non_streaming(_backend("b"), {"messages": []}, ns_tools, 0.0)
    owned_message = json.loads(owned.body)["choices"][0]["message"]

    client_req = {
        "messages": [],
        "tools": [{"type": "function", "function": {"name": "client_lookup", "parameters": {}}}],
    }
    client_http = _SeenClient([_tool_reply(name="client_lookup")])
    monkeypatch.setattr(ns, "_http_client", client_http)
    client = await ns._try_non_streaming(_backend("b"), client_req, ns_tools, 0.0)
    client_message = json.loads(client.body)["choices"][0]["message"]

    assert owned_message["content"] == "the answer"
    assert not owned_message.get("tool_calls")
    assert [call["function"]["name"] for call in client_message["tool_calls"]] == ["client_lookup"]
    assert client_message["tool_calls"][0]["id"] == "c"
    assert "Tool results" not in (client_message.get("content") or "")
