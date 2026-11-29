"""The tool-call keepalive contract: the SSE-comment heartbeat flows while any
pipeline tool call is in flight, it is never model output, and the turn deadline
extends across a long dispatch instead of killing it (the CAD single-call chain
runs minutes inside one tool call on an engine that holds nothing meanwhile).
"""

from __future__ import annotations

import asyncio
import json
import typing

import pytest

import portal.platform.inference.router.backend_introspect as bi
import portal.platform.inference.router.handlers as handlers
import portal.platform.inference.router.streaming as st
from portal.platform.inference.router.correlation import set_correlation_id
from portal.platform.inference.tool_registry import (
    dispatch_in_flight,
    note_dispatch_finished,
    note_dispatch_started,
)

DONE = b"data: [DONE]\n\n"


def _data(obj: dict[str, typing.Any]) -> str:
    return "data: " + json.dumps(obj, separators=(",", ":"))


def _delta(**delta: typing.Any) -> str:
    return _data({"choices": [{"index": 0, "delta": delta, "finish_reason": None}]})


class _Resp:
    def __init__(self, lines: list[str]) -> None:
        self.status_code = 200
        self._lines = lines

    async def aiter_lines(self) -> typing.AsyncIterator[str]:
        for line in self._lines:
            yield line


class _Ctx:
    def __init__(self, resp: _Resp) -> None:
        self._resp = resp

    async def __aenter__(self) -> _Resp:
        return self._resp

    async def __aexit__(self, *_a: typing.Any) -> None:
        return None


async def _drain(gen: typing.AsyncIterator[bytes]) -> list[bytes]:
    return [c async for c in gen]


def test_dispatch_in_flight_registration_round_trips() -> None:
    note_dispatch_started("rid-1")
    assert dispatch_in_flight("rid-1") is True
    note_dispatch_finished("rid-1")
    assert dispatch_in_flight("rid-1") is False
    note_dispatch_started("")
    assert dispatch_in_flight("") is False


def test_heartbeat_comment_is_not_model_output() -> None:
    comment = b": portal tool hop in progress\n\n"
    assert st._chunk_has_output(comment) is False
    parts: list[str] = []
    st._collect_text(comment, parts)
    assert parts == []


@pytest.mark.anyio
async def test_heartbeat_flows_while_a_tool_call_is_in_flight(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The generic wrapper keeps the client stream alive during the dispatch."""
    monkeypatch.setattr(st, "_STREAM_HEARTBEAT_S", 0.02)
    client = typing.cast(typing.Any, MagicMockStream())
    monkeypatch.setattr(st, "_http_client", client)
    call_hop = [
        _delta(
            tool_calls=[
                {"index": 0, "id": "c1", "function": {"name": "cad_build", "arguments": "{}"}}
            ]
        ),
        _data({"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}),
        "data: [DONE]",
    ]
    final_hop = [_delta(content="delivered"), "data: [DONE]"]
    responses = [_Resp(call_hop), _Resp(final_hop)]
    client.stream = lambda *_a, **_k: _Ctx(responses.pop(0))

    async def slow_dispatch(calls, *_args):
        await asyncio.sleep(0.08)  # ≥4 heartbeat intervals while cad_build "runs"
        return ({"role": "assistant", "tool_calls": calls}, [])

    monkeypatch.setattr(st, "_dispatch_hop_tool_calls", slow_dispatch)
    chunks = await _drain(
        st._tool_loop_frames(
            "http://x/v1/chat/completions",
            {"messages": []},
            "auto-coding::cad",
            "m",
            "p",
            {"cad_build"},
        )
    )
    comments = [c for c in chunks if c.lstrip().startswith(b":")]
    assert comments, "no SSE comment flowed while the tool call was in flight"
    assert all(b"portal tool hop in progress" in c for c in comments)
    assert len(comments) >= 2
    assert b"turn deadline" not in b"".join(chunks)


@pytest.mark.anyio
async def test_turn_deadline_extends_while_a_tool_dispatch_is_in_flight(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A dispatch for this request is the pipeline working: the lapsed window
    extends (no engine probe, no deadline kill) until the dispatch completes."""

    async def no_probe(*_a: typing.Any, **_k: typing.Any) -> bool:
        raise AssertionError("deadline must extend on the in-flight dispatch, not probe the engine")

    monkeypatch.setattr(bi, "turn_engine_alive", no_probe)
    set_correlation_id("corr-inflight")

    async def turn() -> typing.AsyncIterator[bytes]:
        yield _delta(content="building").encode() + b"\n\n"
        note_dispatch_started("corr-inflight")
        await asyncio.sleep(0.12)  # the "cad chain": two 0.05s windows pass in flight
        note_dispatch_finished("corr-inflight")
        yield DONE

    chunks = await _drain(handlers._with_stream_deadline(turn(), 0.05))
    joined = b"".join(chunks)
    assert b"building" in joined
    assert DONE in chunks


@pytest.mark.anyio
async def test_turn_deadline_still_kills_a_stall_without_a_dispatch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Control: the same silent turn with no dispatch in flight still stalls."""

    async def turn() -> typing.AsyncIterator[bytes]:
        yield _delta(content="building").encode() + b"\n\n"
        await asyncio.sleep(0.12)
        yield DONE

    with pytest.raises(handlers._TurnDeadlineExceededError):
        async for _frame in handlers._with_stream_deadline(turn(), 0.05):
            pass


class MagicMockStream:
    """Minimal stand-in for the module's shared httpx client."""

    def __init__(self) -> None:
        self.stream = lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("not served"))
