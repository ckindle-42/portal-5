"""Proof: the compliance intent classifier records its served seat on the turn trace."""

from __future__ import annotations

import pytest
from fastapi.responses import JSONResponse

from portal.platform.inference.router import handlers
from portal.platform.inference.router.trace import start_trace


def _serve(monkeypatch: pytest.MonkeyPatch, response: JSONResponse | None) -> None:
    async def _fake_try(backend, body, workspace_id, start_time, **kwargs):
        return response

    monkeypatch.setattr(handlers, "_try_non_streaming", _fake_try)


def _response(intent: str, route: str) -> JSONResponse:
    return JSONResponse(
        content={"choices": [{"message": {"content": f'{{"intent": "{intent}"}}'}}]},
        headers={"x-portal-route": route},
    )


@pytest.mark.parametrize("intent", ["judgment", "conversation"])
async def test_classifier_records_serving_seat(monkeypatch: pytest.MonkeyPatch, intent: str):
    _serve(monkeypatch, _response(intent, "auto-compliance;omlx-seat;Qwen3.8-27B"))
    trace = start_trace("proof-compliance-seat")
    assert trace is not None
    result = await handlers._classify_compliance_judgment(
        "Does our practice satisfy CIP-007-6 R2 Part 2.2?",
        {"messages": []},
        "auto-compliance",
        "",
        candidates=[object()],
        start_time=0.0,
    )
    assert result is (intent == "judgment")
    record = trace.to_dict()
    assert record["backend"] == "omlx-seat"
    assert record["model"] == "Qwen3.8-27B"
    assert any(
        span.get("name") == "backend.selected" and span.get("model") == "Qwen3.8-27B"
        for span in record["spans"]
    )


async def test_classifier_no_serve_leaves_model_unset(monkeypatch: pytest.MonkeyPatch):
    _serve(monkeypatch, None)
    trace = start_trace("proof-compliance-noserve")
    assert trace is not None
    result = await handlers._classify_compliance_judgment(
        "question",
        {"messages": []},
        "auto-compliance",
        "",
        candidates=[object()],
        start_time=0.0,
    )
    assert result is False
    record = trace.to_dict()
    assert not record.get("model")
    assert not record.get("backend")
