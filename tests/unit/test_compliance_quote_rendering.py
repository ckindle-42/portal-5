from __future__ import annotations

import json
from collections.abc import AsyncGenerator

import pytest

from portal.platform.inference.router.compliance_quotes import ComplianceQuotes


@pytest.mark.asyncio
async def test_quote_rendering_uses_source_text_across_stream_deltas() -> None:
    quotes = ComplianceQuotes()
    quotes.add_results(
        [
            {
                "name": "compliance_read",
                "content": json.dumps(
                    {
                        "sections": [{"text": "Document the evaluation within thirty days."}],
                        "title": "Operational policy title",
                    }
                ),
            }
        ]
    )

    async def stream() -> AsyncGenerator[bytes, None]:
        for content in (
            'The policy says "Document the',
            ' evaluation within thirty days."\n',
            'The label "Operational policy title" is a heading.',
        ):
            event = {"choices": [{"index": 0, "delta": {"content": content}}]}
            yield f"data: {json.dumps(event)}\n\n".encode()
        yield b'data: {"choices":[{"index":0,"delta":{},"finish_reason":"stop"}]}\n\n'
        yield b"data: [DONE]\n\n"

    frames = [frame async for frame in quotes.frames(stream())]
    events = [json.loads(frame[6:]) for frame in frames[:-1]]
    answer = "".join(event["choices"][0]["delta"].get("content", "") for event in events)
    assert answer.startswith(
        'The policy says "Document the evaluation within thirty days."\n'
        "The label Operational policy title is a heading."
    )
    assert "could not be verified" in answer
    assert events[-1]["choices"][0]["finish_reason"] == "stop"
    assert frames[-1] == b"data: [DONE]\n\n"
