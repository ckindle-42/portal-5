"""Only successful file creation may justify a Download link in the answer."""

from __future__ import annotations

import json
import time
import typing
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from portal.platform.inference.router import non_streaming, streaming
from portal.platform.inference.router.download_links import (
    DownloadLineFilter,
    PublishedLinkGuard,
    canonicalize_published_links,
    published_url_map,
)

URL = "https://files.mocki.io/downloads/report.docx"

# Captured from results/qat/focused_cad_features_921ef2179/results.jsonl: the
# cad_build receipt URLs and the duplicated-host STL link in the answer prose.
CAD_STEP = (
    "https://chat.intoodeep.systems/api/v1/files/"
    "bbdb69a7-aa35-4351-8e95-18a03c3e27b3/content/part_6d72db.step"
)
CAD_STL = (
    "https://chat.intoodeep.systems/api/v1/files/"
    "20757e93-bc82-4283-8d15-d3c2cc5984dd/content/part_6d72db.stl"
)
CAD_STL_MALFORMED = (
    "https://chat.chat.intoodeep.systems/api/v1/files/"
    "20757e93-bc82-4283-8d15-d3c2cc5984dd/content/part_6d72db.stl"
)
CAD_RESULT = {
    "role": "tool",
    "tool_call_id": "call-cad",
    "name": "cad_build",
    "content": json.dumps(
        {
            "ok": True,
            "stage": "delivered",
            "delivered": True,
            "step_url": CAD_STEP,
            "stl_url": CAD_STL,
        }
    ),
}


def _non_stream_answer(content: str, *, created: bool) -> str:
    response = non_streaming._apply_non_stream_response(
        {"choices": [{"message": {"role": "assistant", "content": content}}]},
        SimpleNamespace(id="offline-test"),
        "general-fast",
        "model",
        time.monotonic(),
        successful_creation=created,
    )
    return json.loads(response.body)["choices"][0]["message"]["content"]


def test_non_stream_create_turn_keeps_download_link() -> None:
    answer = f"Created it.\n**Download:** {URL}"
    assert _non_stream_answer(answer, created=True) == answer


def test_non_stream_read_turn_removes_fabricated_download_link() -> None:
    answer = _non_stream_answer(f"The document says hello.\nDownload: {URL}", created=False)
    assert answer.rstrip("\n") == "The document says hello."
    assert URL not in answer


def test_non_stream_ordinary_download_word_without_link_stays() -> None:
    answer = "The word download appears in the source text."
    assert _non_stream_answer(answer, created=False) == answer


def _frame(delta: dict, finish: str | None = None) -> str:
    return "data: " + json.dumps(
        {"choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
    )


class _Ctx:
    def __init__(self, lines: list[str]):
        self._lines = lines

    async def __aenter__(self):
        ctx = self

        class _Resp:
            status_code = 200

            async def aiter_lines(self):
                for line in ctx._lines:
                    yield line

        return _Resp()

    async def __aexit__(self, *_: typing.Any):
        pass


async def _stream_answer(
    monkeypatch,
    hops: list[list[str]],
    *,
    tool_name: str,
    offered: tuple[str, ...] = (),
    result_payload: dict[str, typing.Any] | None = None,
) -> str:
    client = MagicMock()
    client.stream = MagicMock(side_effect=[_Ctx(hop) for hop in hops])
    monkeypatch.setattr(streaming, "_http_client", client)
    # auto-documents offers read and create tools together; the filter only runs then
    names = dict.fromkeys((tool_name, *(offered or ("create_word_document",))))
    tools = [
        {"type": "function", "function": {"name": n, "parameters": {"type": "object"}}}
        for n in names
    ]

    if tool_name.startswith("create_") or result_payload is not None:

        async def dispatch(calls, *args):
            return {"role": "assistant", "content": None, "tool_calls": calls}, [
                {
                    "role": "tool",
                    "tool_call_id": calls[0]["id"],
                    "name": tool_name,
                    "content": json.dumps(result_payload or {"success": True, "download_url": URL}),
                }
            ]

        monkeypatch.setattr(streaming, "_dispatch_hop_tool_calls", dispatch)

    body = {"model": "m", "messages": [], "tools": tools}
    frames = [
        chunk
        async for chunk in streaming._stream_with_tool_loop_impl(
            backend_url="http://offline.test/v1/chat/completions",
            body=body,
            workspace_id="general-fast",
            model="m",
            persona="",
            effective_tools={tool_name},
        )
    ]
    return b"".join(frames).decode()


@pytest.mark.anyio
async def test_stream_create_turn_keeps_download_link(monkeypatch) -> None:
    tool_call = {
        "index": 0,
        "id": "call-create",
        "type": "function",
        "function": {"name": "create_word_document", "arguments": "{}"},
    }
    hops = [
        [_frame({"tool_calls": [tool_call]}, "tool_calls"), "data: [DONE]"],
        [
            _frame({"content": f"Created it.\nDownload: {URL}\n"}),
            _frame({}, "stop"),
            "data: [DONE]",
        ],
    ]
    out = await _stream_answer(monkeypatch, hops, tool_name="create_word_document")
    assert URL in out


@pytest.mark.anyio
async def test_stream_read_turn_removes_fabricated_download_link(monkeypatch) -> None:
    hops = [
        [
            _frame({"content": "The document says hello.\nDown"}),
            _frame({"content": f"load: {URL}\n"}),
            _frame({}, "stop"),
            "data: [DONE]",
        ]
    ]
    out = await _stream_answer(monkeypatch, hops, tool_name="read_word_document")
    assert "The document says hello." in out
    assert URL not in out


@pytest.mark.anyio
async def test_stream_without_file_tools_keeps_an_honest_download_link(monkeypatch) -> None:
    hops = [
        [
            _frame({"content": f"Download: {URL}\n"}),
            _frame({}, "stop"),
            "data: [DONE]",
        ]
    ]
    out = await _stream_answer(
        monkeypatch, hops, tool_name="read_word_document", offered=("read_word_document",)
    )
    assert URL in out


def test_stream_filter_does_not_buffer_ordinary_download_text() -> None:
    filt = DownloadLineFilter()
    text = "This sentence contains the word download, with no link."
    assert filt.feed(text) == text
    assert filt.finish() == ""


def test_only_turns_offering_a_file_tool_are_filtered():
    from portal.platform.inference.router.download_links import offers_file_creation

    create = {"type": "function", "function": {"name": "create_word_document"}}
    read = {"type": "function", "function": {"name": "read_pdf"}}
    assert offers_file_creation([read, create])
    assert offers_file_creation([{"name": "convert_document"}])
    # auto-daily may honestly answer "Download VS Code from https://code.visualstudio.com"
    assert not offers_file_creation([read])
    assert not offers_file_creation(None)


# ── published-link canonicalisation (CAD answer links) ───────────────────────

#: The captured heatsink answer, split the way a token stream splits a URL.
CAD_ANSWER_PARTS = (
    "Here is the heatsink.\nSTEP File: https://chat.intoodeep.systems/api/v1/files/bbdb69a7",
    "-aa35-4351-8e95-18a03c3e27b3/content/part_6d72db.step\nSTL File: https",
    "://chat.chat.intoodeep.systems/api/v1/files/20757e93-bc82-4283-8d15-d3c2cc5984dd"
    "/content/part_6d72db.stl\nAll five artifacts delivered.\n",
)


def _streamed_content(raw: str) -> str:
    """The user-visible answer: every content delta, decoded and concatenated."""
    parts: list[str] = []
    for frame in raw.split("\n\n"):
        if not frame.startswith("data: {"):
            continue
        obj = json.loads(frame[6:])
        content = (obj.get("choices") or [{}])[0].get("delta", {}).get("content")
        if content:
            parts.append(content)
    return "".join(parts)


def _guard(trusted: dict[str, str] | None = None) -> PublishedLinkGuard:
    if trusted is None:
        trusted = published_url_map([CAD_RESULT])
    return PublishedLinkGuard(lambda: trusted)


def test_guard_rewrites_duplicated_host_across_deltas() -> None:
    filt = _guard()
    out = "".join(filt.feed(part) for part in CAD_ANSWER_PARTS) + filt.finish()
    assert CAD_STL_MALFORMED not in out
    assert out.count(CAD_STL) == 1
    assert f"STL File: {CAD_STL}\n" in out
    assert CAD_STEP in out and "All five artifacts delivered.\n" in out


def test_guard_passes_untrusted_and_exact_urls_through() -> None:
    filt = _guard({})
    text = f"Download VS Code from https://code.visualstudio.com/ and the STL at {CAD_STL} now.\n"
    assert "".join(filt.feed(part) for part in (text,)) + filt.finish() == text


def test_guard_rewrites_relative_link_to_the_trusted_url() -> None:
    filt = _guard()
    relative = "/api/v1/files/20757e93-bc82-4283-8d15-d3c2cc5984dd/content/part_6d72db.stl"
    out = filt.feed(f"STL: {relative}\n")
    assert out == f"STL: {CAD_STL}\n"
    assert filt.finish() == ""


def test_guard_preserves_trailing_punctuation() -> None:
    filt = _guard()
    out = filt.feed(f"Get the STL: {CAD_STL_MALFORMED}.\n")
    assert out == f"Get the STL: {CAD_STL}.\n"


def test_guard_finish_flushes_a_held_url() -> None:
    filt = _guard()
    assert filt.feed(f"Get the STL: {CAD_STL_MALFORMED}") == "Get the STL: "
    assert filt.finish() == CAD_STL


def test_guard_emits_every_byte_of_plain_text() -> None:
    filt = _guard()
    text = "with which both protocols and nothing else\n"
    chunks = [text[i : i + 7] for i in range(0, len(text), 7)]
    out = "".join(filt.feed(part) for part in chunks) + filt.finish()
    assert out == text


def test_guard_releases_an_unbroken_run_over_the_cap() -> None:
    filt = _guard()
    blob = "https://" + "a" * 5000
    assert filt.feed(blob) == blob
    assert filt.finish() == ""


def test_canonicalize_published_links_rewrites_completed_answer() -> None:
    answer = f"STEP File: {CAD_STEP}\nSTL File: {CAD_STL_MALFORMED}\n"
    assert canonicalize_published_links(answer, [CAD_RESULT]) == (
        f"STEP File: {CAD_STEP}\nSTL File: {CAD_STL}\n"
    )
    assert canonicalize_published_links(answer, None) == answer


def test_non_stream_rewrites_malformed_link_and_appends_missing() -> None:
    data = {
        "choices": [{"message": {"role": "assistant", "content": f"STL: {CAD_STL_MALFORMED}\n"}}]
    }
    non_streaming._attach_published_links(data, [CAD_RESULT])
    content = data["choices"][0]["message"]["content"]
    assert CAD_STL_MALFORMED not in content
    assert f"STL: {CAD_STL}\n" in content
    assert CAD_STEP in content  # missing artifact links are still appended


@pytest.mark.anyio
async def test_stream_cad_answer_rewrites_malformed_stl_link(monkeypatch) -> None:
    tool_call = {
        "index": 0,
        "id": "call-cad",
        "type": "function",
        "function": {"name": "cad_build", "arguments": "{}"},
    }
    hops = [
        [_frame({"tool_calls": [tool_call]}, "tool_calls"), "data: [DONE]"],
        [
            *[_frame({"content": part}) for part in CAD_ANSWER_PARTS],
            _frame({}, "stop"),
            "data: [DONE]",
        ],
    ]
    answer = _streamed_content(
        await _stream_answer(
            monkeypatch,
            hops,
            tool_name="cad_build",
            offered=("cad_build",),
            result_payload={
                "ok": True,
                "stage": "delivered",
                "step_url": CAD_STEP,
                "stl_url": CAD_STL,
            },
        )
    )
    assert CAD_STL_MALFORMED not in answer
    assert answer.count(CAD_STL) == 1
    assert f"STL File: {CAD_STL}\n" in answer
    assert CAD_STEP in answer
    assert "All five artifacts delivered." in answer
