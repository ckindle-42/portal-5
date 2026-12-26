#!/usr/bin/env python3
"""Measure prefill/decode speed on any of the Portal inference paths.

Three engines share one table and one JSON report:

* ``ollama`` — Ollama ``/api/chat``; the response carries the prefill/decode
  split as nanosecond durations.
* ``omlx`` — oMLX's OpenAI-compatible ``/v1/chat/completions``; oMLX reports
  ``prompt_eval_duration`` / ``generation_duration`` in ``usage``. When it
  reports neither, one streamed request is timed client-side and the row is
  marked ``timing_source: measured``.
* ``pipeline`` — the Portal Pipeline (the preferred path for seat decisions):
  streams a workspace reply, reads the ``portal_timings`` frame emitted before
  ``[DONE]`` plus ``x-portal-route``/served ``model``, and verifies the seat hit
  its intended backend and model. It pins the seat's declared backend with
  ``portal_backend`` (``--no-backend-pin`` measures the routed path), skips
  sizes past the seat's declared context, and reports a refusal, a no-answer,
  a budget-exhausted reasoning turn and a multi-hop chain as those — never as
  "wrong engine".

URLs come from ``--host``, else ``OLLAMA_URL`` / ``OMLX_URL`` / ``PIPELINE_URL``,
else the documented localhost defaults; keys from ``--api-key``, else
``OMLX_API_KEY`` / ``PIPELINE_API_KEY``, else the repo ``.env``. Exit status is
non-zero when a request fails or a pipeline row hits the wrong engine/model.

Usage:
    uv run python scripts/speed_bench.py --engine ollama --model qwen3.8:27b
    uv run python scripts/speed_bench.py --engine omlx --model Qwen3.8-27B-oQ4e-mtp
    uv run python scripts/speed_bench.py --engine pipeline --workspace auto-coding
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, cast

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

#: Estimated characters per token, used to size the filler prompt.
CHARS_PER_TOKEN = 4

#: Fixed decode length (tokens) for every benchmark request.
NUM_PREDICT = 128

#: How much of the reply text a pipeline row keeps, for no-answer classification.
CONTENT_CAPTURE_CHARS = 4000

#: Engines this bench can drive.
ENGINES = ("ollama", "omlx", "pipeline")

#: Documented local defaults, overridable by ``--host`` or the env var.
DEFAULT_URLS = {
    "ollama": "http://localhost:11434",
    "omlx": "http://localhost:8085",
    "pipeline": "http://localhost:9099",
}
URL_ENV = {"ollama": "OLLAMA_URL", "omlx": "OMLX_URL", "pipeline": "PIPELINE_URL"}
KEY_ENV = {"ollama": "", "omlx": "OMLX_API_KEY", "pipeline": "PIPELINE_API_KEY"}

_NS_PER_S = 1_000_000_000
_ENV_FILE = _REPO_ROOT / ".env"

_COLUMNS = ("size", "prompt", "prefill tok/s", "decode tok/s", "load s")


def build_filler_prompt(n_tokens: int) -> str:
    """Return a deterministic filler prompt of ``n_tokens * CHARS_PER_TOKEN`` chars."""
    if n_tokens < 1:
        raise ValueError("n_tokens must be at least 1")
    base = n_tokens * CHARS_PER_TOKEN
    word = "bench fill "
    return (word * (base // len(word) + 1))[:base]


def _sampling_fields(
    temperature: float | None, seed: int | None, ignore_eos: bool
) -> dict[str, Any]:
    """Only the explicitly-set controls; absent keys keep the engine's own defaults."""
    fields: dict[str, Any] = {}
    if temperature is not None:
        fields["temperature"] = temperature
    if seed is not None:
        fields["seed"] = seed
    if ignore_eos:
        fields["ignore_eos"] = True
    return fields


def _nonce_prompt(prompt: str, nonce: str | None) -> str:
    """A unique leading nonce busts the engine's prefix cache for this request."""
    return f"[bench-nonce {nonce}]\n{prompt}" if nonce else prompt


def _number(value: object) -> float | None:
    """Return ``value`` as a float, or None when it is absent or unparseable."""
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _count(value: object) -> int | None:
    """Return ``value`` as an int, or None when it is absent or unparseable."""
    try:
        return int(value)  # type: ignore[call-overload, no-any-return]
    except (TypeError, ValueError):
        return None


def _row(
    *,
    prompt_tokens: int | None,
    prefill_tps: float | None,
    decode_tps: float | None,
    load_seconds: float | None,
    ttft_s: float | None,
    total_s: float | None,
    timing_source: str,
    engine_ok: bool = True,
) -> dict[str, Any]:
    """Build one engine-independent result row."""
    return {
        "prompt_tokens": prompt_tokens,
        "prefill_tps": prefill_tps,
        "decode_tps": decode_tps,
        "load_seconds": load_seconds,
        "ttft_s": ttft_s,
        "total_s": total_s,
        "timing_source": timing_source,
        "engine_ok": engine_ok,
    }


def speed_metrics(data: dict[str, Any]) -> dict[str, Any]:
    """Compute prefill/decode tok/s and load seconds from an ``/api/chat`` response.

    Durations are nanoseconds; a missing or zero counter/duration yields 0.0
    rather than a division error.
    """

    def per_second(count: object, ns: object) -> float:
        c = int(count or 0)  # type: ignore[call-overload]
        d = int(ns or 0)  # type: ignore[call-overload]
        return c / (d / _NS_PER_S) if c and d else 0.0

    return _row(
        prompt_tokens=int(data.get("prompt_eval_count") or 0),
        prefill_tps=per_second(data.get("prompt_eval_count"), data.get("prompt_eval_duration")),
        decode_tps=per_second(data.get("eval_count"), data.get("eval_duration")),
        load_seconds=int(data.get("load_duration") or 0) / _NS_PER_S,
        ttft_s=None,
        total_s=None,
        timing_source="engine",
    )


def _cached_tokens(usage: dict[str, Any]) -> int | None:
    """Prefix-cache hits oMLX reports in ``usage.prompt_tokens_details``."""
    details = usage.get("prompt_tokens_details")
    return _count(details.get("cached_tokens")) if isinstance(details, dict) else None


def omlx_metrics(body: dict[str, Any]) -> dict[str, Any]:
    """Read oMLX's OpenAI-shaped ``usage`` timing fields into a result row."""
    usage = body.get("usage") or {}
    prompt_tokens = _count(usage.get("prompt_tokens"))
    completion = _count(usage.get("completion_tokens"))
    prefill_s = _number(usage.get("prompt_eval_duration"))
    decode_s = _number(usage.get("generation_duration"))
    decode_tps = _number(usage.get("generation_tokens_per_second"))
    if decode_tps is None and completion and decode_s:
        decode_tps = completion / decode_s
    row = _row(
        prompt_tokens=prompt_tokens,
        prefill_tps=prompt_tokens / prefill_s if prompt_tokens and prefill_s else None,
        decode_tps=decode_tps,
        load_seconds=_number(usage.get("model_load_duration")),
        ttft_s=_number(usage.get("time_to_first_token")),
        total_s=_number(usage.get("total_time")),
        timing_source="engine",
    )
    row["completion_tokens"] = completion
    row["cached_tokens"] = _cached_tokens(usage)
    return row


def pipeline_metrics(
    timings: dict[str, Any],
    usage: dict[str, Any],
    served_model: str | None = None,
    *,
    route: str = "",
    content: str = "",
) -> dict[str, Any]:
    """Map the Pipeline's ``portal_timings`` frame, usage, and route to one result row."""
    prompt_tokens = _count(usage.get("prompt_tokens"))
    prefill_s = _number(timings.get("prefill_s"))
    row = _row(
        prompt_tokens=prompt_tokens,
        prefill_tps=prompt_tokens / prefill_s if prompt_tokens and prefill_s else None,
        decode_tps=_number(timings.get("answer_tps")),
        load_seconds=_number(usage.get("model_load_duration")),
        ttft_s=_number(timings.get("ttft_s")),
        total_s=_number(timings.get("total_s")),
        timing_source=str(timings.get("timing_source") or "measured"),
    )
    backend: str | None = None
    route_model: str | None = None
    if route:
        parts = route.split(";")
        if len(parts) >= 3:
            backend = parts[1] or None
            route_model = parts[2] or None
    completion = _count(usage.get("completion_tokens"))
    ttft = _number(timings.get("ttft_s"))
    total = _number(timings.get("total_s"))
    decode_s = None if ttft is None or total is None else max(0.0, total - ttft)
    row["backend"] = backend
    # The Pipeline echoes the requested workspace id as the SSE ``model``; the
    # route header names what actually served, so only it can be the served model.
    row["response_model"] = served_model
    row["served_model"] = route_model
    row["completion_tokens"] = completion
    row["reasoning_tokens"] = _count(timings.get("reasoning_tokens"))
    row["answer_tps"] = _number(timings.get("answer_tps"))
    row["raw_decode_tps"] = (
        completion / decode_s if completion and decode_s and decode_s > 0 else None
    )
    if not row["decode_tps"]:
        # A reasoning/tool-only reply has no answer phase: report its raw decode.
        row["decode_tps"] = row["raw_decode_tps"]
    row["content"] = content[:CONTENT_CAPTURE_CHARS]
    return row


def _seat_spec(
    seat: str,
    *,
    portal_config: Any = None,
    personas: Mapping[str, Any] | None = None,
) -> tuple[str, Any, str | None, str | None]:
    """Resolve ``seat`` to ``(base_id, spec, variant_name, model_pin)``.

    Handles personas ("workspace_model::variant") and legacy aliases the same way
    the Pipeline resolves a request, so the bench measures the seat a caller names.
    """
    from portal.platform.inference.config import load_persona_map, load_portal_config

    cfg = portal_config if portal_config is not None else load_portal_config(include_bench=True)
    persona_map = personas if personas is not None else load_persona_map(include_bench=True)

    ws_id = seat
    model_pin: str | None = None
    if ws_id.partition("::")[0] not in cfg.workspaces:
        persona = persona_map.get(ws_id)
        if persona is not None:
            ws_id = (
                f"{persona.workspace_model}::{persona.variant}"
                if persona.variant
                else persona.workspace_model
            )
            model_pin = persona.model_pin
        elif ws_id in cfg.aliases:
            ws_id = cfg.aliases[ws_id].to

    base_id, _, variant_name = ws_id.partition("::")
    spec = cfg.workspaces.get(base_id)
    return base_id, spec, (variant_name or None), model_pin


def _variant_value(spec: Any, variant_name: str | None, field: str) -> Any:
    """A variant override when it declares ``field``, else the workspace value."""
    if spec is not None and variant_name and variant_name in getattr(spec, "variants", {}):
        override = spec.variants[variant_name].get(field)
        if override is not None:
            return override
    return getattr(spec, field, None) if spec is not None else None


def seat_context_limit(
    seat: str,
    *,
    portal_config: Any = None,
    personas: Mapping[str, Any] | None = None,
) -> int | None:
    """The seat's declared context window, or None when the config does not declare one."""
    _base, spec, variant_name, _pin = _seat_spec(
        seat, portal_config=portal_config, personas=personas
    )
    value = _variant_value(spec, variant_name, "context_limit")
    return _count(value)


def seat_is_multi_hop(
    seat: str,
    *,
    portal_config: Any = None,
    personas: Mapping[str, Any] | None = None,
) -> bool:
    """Whether the seat is a chain/council, whose served model is a later hop."""
    _base, spec, variant_name, _pin = _seat_spec(
        seat, portal_config=portal_config, personas=personas
    )
    return bool(
        _variant_value(spec, variant_name, "chain")
        or _variant_value(spec, variant_name, "council")
        or _variant_value(spec, variant_name, "council_models")
        or _variant_value(spec, variant_name, "tool_model")
    )


def _configured_candidates(reg: Any, base_id: str) -> list[Any] | None:
    """Config-ordered candidate backends, independent of live health.

    ``get_backend_candidates`` drops a backend that a transient health probe saw
    down; using it to decide a seat's *intended* engine let one failed probe
    reclassify an oMLX seat as Ollama (2026-11-20 B3).
    """
    routes = getattr(reg, "workspace_routes", None)
    if not isinstance(routes, dict):
        return None
    by_id = {backend.id: backend for backend in reg.list_backends()}
    ordered: list[Any] = []
    seen: set[str] = set()
    for group in routes.get(base_id) or []:
        members = [
            backend
            for backend in by_id.values()
            if backend.group == group and backend.id not in seen
        ]
        members.sort(key=lambda backend: -float(getattr(backend, "priority", 0) or 0))
        ordered.extend(members)
        seen.update(backend.id for backend in members)
    ordered.extend(backend for backend in by_id.values() if backend.id not in seen)
    return ordered


def resolve_intended_seat(
    seat: str,
    *,
    registry: Any = None,
    portal_config: Any = None,
    personas: Mapping[str, Any] | None = None,
) -> tuple[str, str, str] | None:
    """Resolve ``seat`` to ``(backend_id, engine_type, target_model)`` via Pipeline routing."""
    from portal.platform.inference.cluster_backends import BackendRegistry

    reg = registry if registry is not None else BackendRegistry()
    base_id, spec, variant_name, model_pin = _seat_spec(
        seat, portal_config=portal_config, personas=personas
    )
    if spec is None:
        return None
    model_hint = str(spec.model_hint or "")
    if variant_name and variant_name in spec.variants:
        model_hint = str(spec.variants[variant_name].get("model_hint") or model_hint)
    if model_pin:
        model_hint = str(model_pin)

    candidates = _configured_candidates(reg, base_id)
    if candidates is None:
        candidates = reg.get_backend_candidates(base_id)
    if not candidates:
        return None
    if model_hint:
        for backend in candidates:
            resolved = backend.resolve_model(model_hint)
            if resolved is not None:
                return (backend.id, backend.type, resolved)
    first = candidates[0]
    if not first.models:
        return None
    return (first.id, first.type, first.models[0])


def check_pipeline_engine(
    row: dict[str, Any],
    seat: str,
    *,
    intended: tuple[str, str, str] | None,
    backend_types: Mapping[str, str],
) -> str | None:
    """Verify a pipeline row served ``seat``'s intended backend and model.

    Mutates ``row`` with ``engine_ok`` and ``served_engine``; returns a loud
    ``WRONG ENGINE`` error string on mismatch, else ``None``.
    """
    served_backend = row.get("backend")
    served_model = row.get("served_model")
    served_engine = backend_types.get(served_backend) if served_backend else None
    if served_engine is not None:
        row["served_engine"] = served_engine

    if intended is None:
        row["engine_ok"] = False
        row["served_engine"] = served_engine or "unknown"
        return (
            f"WRONG ENGINE: seat {seat!r} could not be resolved in config "
            f"(got {served_backend or 'unknown'} ({row['served_engine']}) / "
            f"{served_model or 'unknown'})"
        )

    exp_backend, exp_engine, exp_model = intended
    if served_backend == exp_backend and served_model == exp_model:
        row["engine_ok"] = True
        return None

    row["engine_ok"] = False
    row["served_engine"] = served_engine or "unknown"
    return (
        f"WRONG ENGINE: seat {seat!r} expected {exp_backend} ({exp_engine}) / {exp_model}, "
        f"got {served_backend or 'unknown'} ({row['served_engine']}) / "
        f"{served_model or 'unknown'}"
    )


#: Pipeline replies that are a refusal/no-answer, not a seat measurement.
CONTEXT_REFUSAL = "exceeds this workspace's context"
NO_ANSWER_NOTICE = "did not produce an answer"


def classify_pipeline_row(
    row: dict[str, Any],
    seat: str,
    *,
    intended: tuple[str, str, str] | None,
    backend_types: Mapping[str, str],
    content: str = "",
    multi_hop: bool = False,
    requested_max_tokens: int | None = None,
) -> tuple[str | None, str | None]:
    """Classify one pipeline row; return ``(failure, note)``.

    A refusal or a no-answer row is not a "wrong engine" row: it never reached a
    model. A chain/council seat's served model is its last hop, not the seat's
    hint, so it cannot be engine-checked. Only a model that answered from an
    unexpected backend/model is ``WRONG ENGINE``. A thinking seat that spent its
    whole ``requested_max_tokens`` on reasoning is a valid decode sample, reported
    as ``reasoning_only`` rather than as a failed answer.
    """
    text = content or ""
    if CONTEXT_REFUSAL in text:
        row["engine_ok"] = None
        row["seat_status"] = "skipped_context"
        return None, f"SKIP: seat {seat!r} beyond its context window: {text.strip()[:160]}"
    if NO_ANSWER_NOTICE in text or (
        not (row.get("completion_tokens") or 0) and not (row.get("prompt_tokens") or 0)
    ):
        row["engine_ok"] = None
        completion = row.get("completion_tokens") or 0
        reasoning = row.get("reasoning_tokens") or 0
        if (
            NO_ANSWER_NOTICE in text
            and requested_max_tokens
            and reasoning
            and completion >= requested_max_tokens
        ):
            row["seat_status"] = "reasoning_only"
            return None, (
                f"NOTE: seat {seat!r} generated its whole {completion}-token output budget "
                f"as reasoning ({reasoning} reasoning tokens); raw decode is the sample"
            )
        row["seat_status"] = "no_answer"
        detail = text.strip()[:160] or "the stream carried no answer and no usage"
        return f"NO ANSWER: seat {seat!r} produced no completion ({detail})", None
    if multi_hop:
        row["engine_ok"] = None
        row["seat_status"] = "multi_hop"
        return (
            None,
            f"NOTE: seat {seat!r} is a multi-hop chain/council; served model is a later hop",
        )
    if not row.get("served_model") and not row.get("backend"):
        row["engine_ok"] = None
        row["seat_status"] = "no_served_model"
        return (
            f"NO SERVED MODEL: seat {seat!r} answered without x-portal-route or a model",
            None,
        )
    mismatch = check_pipeline_engine(row, seat, intended=intended, backend_types=backend_types)
    row["seat_status"] = "ok" if mismatch is None else "wrong_engine"
    return mismatch, None


def stream_wall(lines: Iterable[bytes | str], clock: Any = time.monotonic) -> dict[str, Any]:
    """Time one OpenAI SSE stream client-side; return TTFT, wall time and usage."""
    started = clock()
    first: float | None = None
    last = started
    usage: dict[str, Any] = {}
    for raw in lines:
        line = raw.decode("utf-8") if isinstance(raw, bytes) else raw
        line = line.strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            break
        obj = json.loads(data)
        if isinstance(obj.get("usage"), dict):
            usage = obj["usage"]
        choices = obj.get("choices") or []
        delta = (choices[0].get("delta") or {}) if choices else {}
        now = clock()
        if first is None and (
            delta.get("content") or delta.get("reasoning_content") or delta.get("reasoning")
        ):
            first = now
        last = now
    return {
        "ttft_s": None if first is None else first - started,
        "total_s": last - started,
        "usage": usage,
    }


def parse_sse_timings(
    lines: Iterable[bytes | str],
) -> tuple[dict[str, Any], dict[str, Any], str | None, str]:
    """Return the last ``portal_timings`` frame, the usage chunk, the served model, and reply text."""
    timings: dict[str, Any] = {}
    usage: dict[str, Any] = {}
    model: str | None = None
    content: list[str] = []
    for raw in lines:
        line = raw.decode("utf-8") if isinstance(raw, bytes) else raw
        line = line.strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            break
        try:
            obj = json.loads(data)
        except json.JSONDecodeError:
            continue
        if isinstance(obj.get("portal_timings"), dict):
            timings = obj["portal_timings"]
        if isinstance(obj.get("usage"), dict):
            usage = obj["usage"]
        if isinstance(obj.get("model"), str) and obj["model"]:
            model = obj["model"]
        choices = obj.get("choices") or []
        delta = (choices[0].get("delta") or {}) if choices else {}
        if isinstance(delta.get("content"), str):
            content.append(delta["content"])
    return timings, usage, model, "".join(content)


def _post(
    url: str, payload: dict[str, Any], timeout: float, headers: dict[str, str] | None = None
) -> Any:
    """POST ``payload`` as JSON and return the open response."""
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **(headers or {})},
        method="POST",
    )
    return urllib.request.urlopen(request, timeout=timeout)  # noqa: S310 - documented host URLs


def _bearer(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"} if key else {}


def request_chat(host: str, model: str, prompt: str, timeout: float = 600.0) -> dict[str, Any]:
    """Send one non-streaming chat completion to Ollama and return the JSON body."""
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
        "options": {"num_predict": NUM_PREDICT},
    }
    with _post(host.rstrip("/") + "/api/chat", payload, timeout) as resp:
        body: dict[str, Any] = json.loads(resp.read().decode("utf-8"))
        return body


def request_omlx(
    host: str,
    model: str,
    prompt: str,
    api_key: str = "",
    timeout: float = 600.0,
    *,
    temperature: float | None = None,
    seed: int | None = None,
    ignore_eos: bool = False,
    nonce: str | None = None,
) -> dict[str, Any]:
    """Send one non-streaming completion to oMLX and return the JSON body."""
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": _nonce_prompt(prompt, nonce)}],
        "stream": False,
        "max_tokens": NUM_PREDICT,
        **_sampling_fields(temperature, seed, ignore_eos),
    }
    with _post(
        host.rstrip("/") + "/v1/chat/completions", payload, timeout, _bearer(api_key)
    ) as resp:
        body: dict[str, Any] = json.loads(resp.read().decode("utf-8"))
        return body


def request_omlx_streamed(
    host: str,
    model: str,
    prompt: str,
    api_key: str = "",
    timeout: float = 600.0,
    *,
    temperature: float | None = None,
    seed: int | None = None,
    ignore_eos: bool = False,
    nonce: str | None = None,
) -> dict[str, Any]:
    """Stream one completion and time TTFT/decode client-side (no engine split)."""
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": _nonce_prompt(prompt, nonce)}],
        "stream": True,
        "stream_options": {"include_usage": True},
        "max_tokens": NUM_PREDICT,
        **_sampling_fields(temperature, seed, ignore_eos),
    }
    with _post(
        host.rstrip("/") + "/v1/chat/completions", payload, timeout, _bearer(api_key)
    ) as resp:
        return stream_wall(resp)


def request_pipeline(
    host: str,
    workspace: str,
    prompt: str,
    api_key: str = "",
    timeout: float = 600.0,
    *,
    no_tools: bool = False,
    backend_pin: str | None = None,
    temperature: float | None = None,
    seed: int | None = None,
    ignore_eos: bool = False,
    nonce: str | None = None,
    messages: list[dict[str, Any]] | None = None,
    max_tokens: int | None = NUM_PREDICT,
    request_fields: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any], str | None, str, str]:
    """Stream one workspace reply through the Pipeline.

    Returns ``(timings, usage, served_model, route, content)``: the
    ``portal_timings`` frame, the usage chunk, the SSE chunk ``model``, the
    ``x-portal-route`` header, and the reply text.
    """
    payload: dict[str, Any] = {
        "model": workspace,
        "messages": messages or [{"role": "user", "content": _nonce_prompt(prompt, nonce)}],
        "stream": True,
        "stream_options": {"include_usage": True},
        **_sampling_fields(temperature, seed, ignore_eos),
    }
    if max_tokens is not None:
        payload["max_tokens"] = max_tokens
    payload.update(request_fields or {})
    if no_tools:
        payload["portal_no_tools"] = True
    if backend_pin:
        payload["portal_backend"] = backend_pin
    headers = {**_bearer(api_key), "X-Portal-Client": "api"}
    with _post(host.rstrip("/") + "/v1/chat/completions", payload, timeout, headers) as resp:
        route = str(resp.headers.get("x-portal-route") or "") if hasattr(resp, "headers") else ""
        timings, usage, served_model, content = parse_sse_timings(resp)
        return timings, usage, served_model, route, content


def _measured_omlx(
    host: str,
    model: str,
    prompt: str,
    api_key: str,
    timeout: float,
    *,
    temperature: float | None = None,
    seed: int | None = None,
    ignore_eos: bool = False,
    nonce: str | None = None,
) -> dict[str, Any]:
    """Build a client-side-measured row when oMLX reported no durations."""
    wall = request_omlx_streamed(
        host,
        model,
        prompt,
        api_key,
        timeout,
        temperature=temperature,
        seed=seed,
        ignore_eos=ignore_eos,
        nonce=nonce,
    )
    ttft_s = wall["ttft_s"]
    decode_s = None if ttft_s is None else max(0.0, wall["total_s"] - ttft_s)
    usage = wall["usage"]
    completion = _count(usage.get("completion_tokens"))
    prompt_tokens = _count(usage.get("prompt_tokens"))
    row = _row(
        prompt_tokens=prompt_tokens,
        prefill_tps=prompt_tokens / ttft_s if prompt_tokens and ttft_s else None,
        decode_tps=completion / decode_s if completion and decode_s else None,
        load_seconds=None,
        ttft_s=ttft_s,
        total_s=wall["total_s"],
        timing_source="measured",
    )
    row["completion_tokens"] = completion
    row["cached_tokens"] = _cached_tokens(usage)
    return row


def _measure(
    engine: str,
    host: str,
    target: str,
    prompt: str,
    api_key: str,
    timeout: float,
    *,
    no_tools: bool = False,
    backend_pin: str | None = None,
    temperature: float | None = None,
    seed: int | None = None,
    ignore_eos: bool = False,
    nonce: str | None = None,
) -> dict[str, Any]:
    """Measure one prompt on ``engine``; sampling controls apply to omlx/pipeline."""
    controls: dict[str, Any] = {
        "temperature": temperature,
        "seed": seed,
        "ignore_eos": ignore_eos,
        "nonce": nonce,
    }
    if engine == "ollama":
        return speed_metrics(request_chat(host, target, prompt, timeout))
    if engine == "omlx":
        row = omlx_metrics(request_omlx(host, target, prompt, api_key, timeout, **controls))
        if row["prefill_tps"] is None and row["decode_tps"] is None:
            return _measured_omlx(host, target, prompt, api_key, timeout, **controls)
        return row
    if engine == "pipeline":
        timings, usage, served_model, route, content = request_pipeline(
            host,
            target,
            prompt,
            api_key,
            timeout,
            no_tools=no_tools,
            backend_pin=backend_pin,
            **controls,
        )
        if not timings:
            raise ValueError("stream carried no portal_timings frame")
        return pipeline_metrics(timings, usage, served_model, route=route, content=content)
    raise ValueError(f"unknown engine {engine!r}")


def _cell(value: object, spec: str) -> str:
    """Format a metric, or a dash when the engine did not report it."""
    return "-" if value is None else format(value, spec)


def format_table(rows: list[dict[str, Any]]) -> str:
    """Render one aligned table row per measured size."""
    cells = [
        [
            _cell(row["size_tokens"], "d"),
            _cell(row["prompt_tokens"], "d"),
            _cell(row["prefill_tps"], ".1f"),
            _cell(row["decode_tps"], ".1f"),
            _cell(row["load_seconds"], ".3f"),
        ]
        for row in rows
    ]
    widths = [len(header) for header in _COLUMNS]
    for row in cells:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))
    lines = ["  ".join(h.ljust(w) for h, w in zip(_COLUMNS, widths, strict=True))]
    lines.extend("  ".join(c.ljust(w) for c, w in zip(row, widths, strict=True)) for row in cells)
    return "\n".join(lines)


def _pipeline_seat_context(
    target: str,
    *,
    registry: Any = None,
    portal_config: Any = None,
    personas: Mapping[str, Any] | None = None,
) -> tuple[tuple[str, str, str] | None, dict[str, str]]:
    """Resolve the intended seat and backend id -> engine type map once per run."""
    from portal.platform.inference.cluster_backends import BackendRegistry

    reg = registry if registry is not None else BackendRegistry()
    intended = resolve_intended_seat(
        target, registry=reg, portal_config=portal_config, personas=personas
    )
    backend_types = {b.id: b.type for b in reg.list_backends()}
    return intended, backend_types


def _measure_controls(
    temperature: float | None,
    seed: int | None,
    ignore_eos: bool,
    cache_bust: str | None,
    size: int,
) -> dict[str, Any]:
    """Sampling pins plus a per-size cache-busting nonce for one measured request."""
    return {
        "temperature": temperature,
        "seed": seed,
        "ignore_eos": ignore_eos,
        "nonce": f"{cache_bust}-{size}" if cache_bust else None,
    }


def _controls_fields(
    temperature: float | None, seed: int | None, ignore_eos: bool, cache_bust: str | None
) -> dict[str, Any]:
    """Report fragment naming the applied controls; empty when engine defaults ran."""
    if temperature is None and seed is None and not ignore_eos and not cache_bust:
        return {}
    return {
        "controls": {
            "temperature": temperature,
            "seed": seed,
            "ignore_eos": ignore_eos,
            "cache_bust": cache_bust,
        }
    }


def run_bench(
    engine: str,
    host: str,
    target: str,
    sizes: list[int],
    *,
    out: str | None = None,
    api_key: str = "",
    timeout: float = 600.0,
    no_tools: bool = False,
    pin_backend: bool = True,
    registry: Any = None,
    portal_config: Any = None,
    personas: Mapping[str, Any] | None = None,
    temperature: float | None = None,
    seed: int | None = None,
    ignore_eos: bool = False,
    cache_bust: str | None = None,
) -> int:
    """Benchmark every size; print the table; return 0 on success, 1 on any failure."""
    rows: list[dict[str, Any]] = []
    failures: list[str] = []
    notes: list[str] = []
    intended: tuple[str, str, str] | None = None
    backend_types: dict[str, str] = {}
    context_limit: int | None = None
    multi_hop = False
    if engine == "pipeline":
        intended, backend_types = _pipeline_seat_context(
            target, registry=registry, portal_config=portal_config, personas=personas
        )
        context_limit = seat_context_limit(target, portal_config=portal_config, personas=personas)
        multi_hop = seat_is_multi_hop(target, portal_config=portal_config, personas=personas)

    for size in sizes:
        if context_limit and size >= context_limit:
            notes.append(
                f"SKIP size {size} tokens: beyond seat {target!r} context "
                f"limit {context_limit} tokens"
            )
            continue
        prompt = build_filler_prompt(size)
        try:
            row = _measure(
                engine,
                host,
                target,
                prompt,
                api_key,
                timeout,
                no_tools=no_tools,
                backend_pin=intended[0] if intended and pin_backend else None,
                **_measure_controls(temperature, seed, ignore_eos, cache_bust, size),
            )
        except (OSError, ValueError) as exc:
            failures.append(f"FAILED size {size} tokens: {exc}")
            continue
        if row["timing_source"] == "measured" and engine == "omlx":
            print(
                f"NOTE size {size}: oMLX reported no prefill/decode split; "
                "TTFT and decode measured client-side",
                file=sys.stderr,
            )
        if engine == "pipeline":
            failure, note = classify_pipeline_row(
                row,
                target,
                intended=intended,
                backend_types=backend_types,
                content=str(row.pop("content", "")),
                multi_hop=multi_hop,
                requested_max_tokens=NUM_PREDICT,
            )
            if failure:
                failures.append(f"{failure} [size {size} tokens]")
            if note:
                notes.append(f"{note} [size {size} tokens]")
        rows.append({"size_tokens": size, **row})

    if rows:
        print(format_table(rows))
    for message in failures:
        print(message, file=sys.stderr)
    for message in notes:
        print(message, file=sys.stderr)

    if out is not None:
        report = {
            "engine": engine,
            "host": host,
            "model": target,
            "results": rows,
            "failures": failures,
            "notes": notes,
            **_controls_fields(temperature, seed, ignore_eos, cache_bust),
        }
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        with open(out, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)
            f.write("\n")
    return 1 if failures else 0


def _pipeline_suite_prompts() -> tuple[str, str, list[str]]:
    system = (
        "You are a concise planning agent. Keep each reply usable as context for the next turn; "
        "do not claim to have used tools."
    )
    context = (
        "Read the reference text, then give its main point in one sentence. Reference text:\n"
        + build_filler_prompt(14_000)
    )
    turns = [
        "Plan a staged migration from an old ticketing system to a new one. Start with goals and risks.",
        "The new system has a strict monthly budget and must preserve audit history. Update the plan.",
        "The team has six weeks, two engineers, and one operations lead. Prioritize the milestones.",
        "A pilot found duplicate customer records and missing attachments. Give a containment approach.",
        "The vendor can export attachments only by API and rate limits it to 100 per minute. Revise the cutover steps.",
        "Summarize the agreed plan, unresolved questions, and rollback trigger for the project owner.",
    ]
    return system, context, turns


def _pipeline_suite_fields(args: argparse.Namespace) -> dict[str, Any]:
    fields = {
        "reasoning_effort": args.reasoning_effort,
        "temperature": args.temperature,
        "top_p": args.top_p,
        "top_k": args.top_k,
        "min_p": args.min_p,
        "presence_penalty": args.presence_penalty,
        "repetition_penalty": args.repetition_penalty,
        "seed": args.seed,
    }
    return {key: value for key, value in fields.items() if value is not None}


def _pipeline_suite_busy_reason() -> str | None:
    from scripts import host_quiet

    lines, error = host_quiet._process_lines()
    if error:
        return error
    ancestors = host_quiet._ancestor_pids(lines, os.getpid())
    active = host_quiet._scan_processes(lines, os.getpid(), ancestors)
    active.extend(host_quiet._pid_file_processes(ignore_pids=ancestors))
    active.extend(host_quiet._registry_processes(ignore_pids=ancestors))
    if active:
        return "; ".join(
            f"{row.get('kind', 'busy')} ({row.get('process', 'unknown')})" for row in active
        )
    return None


def _suite_request_payload(
    workspace: str,
    messages: list[dict[str, Any]],
    fields: Mapping[str, Any],
    *,
    max_tokens: int | None,
    backend_pin: str | None,
    nonce: str,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "model": workspace,
        "messages": _suite_nonce_messages(messages, nonce),
        "stream": True,
        "stream_options": {"include_usage": True},
        "portal_no_tools": True,
        **fields,
    }
    if max_tokens is not None:
        payload["max_tokens"] = max_tokens
    if backend_pin:
        payload["portal_backend"] = backend_pin
    return payload


def _suite_nonce_messages(messages: list[dict[str, Any]], nonce: str) -> list[dict[str, Any]]:
    copied = [dict(message) for message in messages]
    for message in copied:
        if message.get("role") == "user":
            message["content"] = f"[bench-nonce {nonce}]\n{message.get('content') or ''}"
            break
    return copied


def _pipeline_suite_manifest(
    workspace: str,
    fields: Mapping[str, Any],
    *,
    max_tokens: int | None,
    backend_pin: str | None,
    nonce: str,
) -> list[dict[str, Any]]:
    system, context, turns = _pipeline_suite_prompts()
    requests = [
        ("short_chat", [{"role": "user", "content": "Explain why backups need restore drills."}]),
        ("context_10k", [{"role": "user", "content": context}]),
    ]
    history = [{"role": "system", "content": system}]
    for index, user_text in enumerate(turns, start=1):
        history.append({"role": "user", "content": user_text})
        requests.append((f"agent_turn_{index}", [*history]))
        if index < len(turns):
            history.append(
                {"role": "assistant", "content": f"[assistant response to turn {index}]"}
            )
    return [
        {
            "scenario": name,
            "method": "POST",
            "url_path": "/v1/chat/completions",
            "payload": _suite_request_payload(
                workspace,
                messages,
                fields,
                max_tokens=max_tokens,
                backend_pin=backend_pin,
                nonce=f"{nonce}-{index}",
            ),
        }
        for index, (name, messages) in enumerate(requests, start=1)
    ]


def _measure_pipeline_suite_turn(
    host: str,
    workspace: str,
    name: str,
    messages: list[dict[str, Any]],
    api_key: str,
    timeout: float,
    fields: Mapping[str, Any],
    *,
    max_tokens: int | None,
    backend_pin: str | None,
    nonce: str,
    intended: tuple[str, str, str] | None,
    backend_types: Mapping[str, str],
) -> tuple[dict[str, Any], str]:
    request_messages = _suite_nonce_messages(messages, nonce)
    timings, usage, served_model, route, content = request_pipeline(
        host,
        workspace,
        "",
        api_key,
        timeout,
        no_tools=True,
        backend_pin=backend_pin,
        messages=request_messages,
        max_tokens=max_tokens,
        request_fields=fields,
    )
    if not timings:
        raise ValueError("stream carried no portal_timings frame")
    row = pipeline_metrics(timings, usage, served_model, route=route, content=content)
    row.update(
        {
            "scenario": name,
            "request_nonce": nonce,
            "prompt_chars": sum(
                len(str(message.get("content") or "")) for message in request_messages
            ),
            "reasoning_chars": _count(timings.get("reasoning_chars")),
            "output_tokens": _count(usage.get("completion_tokens")),
            "generation_tps": row.get("raw_decode_tps") or row.get("decode_tps"),
            "cached_tokens": _cached_tokens(usage),
            "uncached_prefill_tps": (
                max(0, (row.get("prompt_tokens") or 0) - (_cached_tokens(usage) or 0))
                / float(timings["prefill_s"])
                if _number(timings.get("prefill_s"))
                else None
            ),
        }
    )
    mismatch = check_pipeline_engine(row, workspace, intended=intended, backend_types=backend_types)
    row["failure"] = mismatch
    return row, content


def run_pipeline_suite(
    workspace: str,
    host: str,
    *,
    out: str,
    api_key: str = "",
    timeout: float = 600.0,
    pin_backend: bool = True,
    max_tokens: int | None = None,
    fields: Mapping[str, Any] | None = None,
    variant: str = "baseline",
) -> int:
    """Measure short, 10k-context and six-turn prompts through one Pipeline seat."""
    busy = _pipeline_suite_busy_reason()
    if busy:
        raise RuntimeError(f"Pipeline measurement refused: another bench/UAT may be active: {busy}")
    intended, backend_types = _pipeline_seat_context(workspace)
    backend_pin = intended[0] if intended and pin_backend else None
    fields = dict(fields or {})
    system, context, turns = _pipeline_suite_prompts()
    rows: list[dict[str, Any]] = []
    failures: list[str] = []
    nonce = f"{variant}-{time.time_ns()}"
    scenarios = [
        ("short_chat", [{"role": "user", "content": "Explain why backups need restore drills."}]),
        ("context_10k", [{"role": "user", "content": context}]),
    ]
    history: list[dict[str, Any]] = [{"role": "system", "content": system}]
    scenarios.extend((f"agent_turn_{index}", []) for index in range(1, len(turns) + 1))
    for index, (name, messages) in enumerate(scenarios, start=1):
        if name.startswith("agent_turn_"):
            turn = int(name.rsplit("_", 1)[1]) - 1
            history.append({"role": "user", "content": turns[turn]})
            messages = list(history)
        try:
            row, content = _measure_pipeline_suite_turn(
                host,
                workspace,
                name,
                messages,
                api_key,
                timeout,
                fields,
                max_tokens=max_tokens,
                backend_pin=backend_pin,
                nonce=f"{nonce}-{index}",
                intended=intended,
                backend_types=backend_types,
            )
        except (OSError, ValueError, TimeoutError) as exc:
            failures.append(f"{name}: {type(exc).__name__}: {exc}")
            if name.startswith("agent_turn_"):
                break
            continue
        rows.append(row)
        if row["failure"]:
            failures.append(f"{name}: {row['failure']}")
        if name.startswith("agent_turn_"):
            history.append({"role": "assistant", "content": content})

    report = {
        "engine": "pipeline",
        "host": host,
        "workspace": workspace,
        "variant": variant,
        "request_fields": fields,
        "max_tokens": max_tokens,
        "cache_bust": nonce,
        "results": rows,
        "failures": failures,
        "notes": ["This script does not modify engine settings or restart services."],
    }
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
        f.write("\n")
    print(json.dumps(report, indent=2))
    return 1 if failures else 0


def parse_sizes(spec: str) -> list[int]:
    """Parse a comma-separated list of positive prompt sizes."""
    try:
        sizes = [int(part) for part in spec.split(",") if part.strip()]
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"--sizes must be positive integers, got {spec!r}"
        ) from exc
    if not sizes or any(s <= 0 for s in sizes):
        raise argparse.ArgumentTypeError(
            "--sizes must be a comma-separated list of positive integers"
        )
    return sizes


def resolve_url(engine: str, override: str | None = None) -> str:
    """``--host``, else the engine's env var, else its documented local default."""
    url = override or os.environ.get(URL_ENV[engine]) or DEFAULT_URLS[engine]
    return url.rstrip("/")


def _env_file_value(name: str) -> str:
    """Read ``name`` from the repo ``.env`` (host scripts have no exported env)."""
    if not _ENV_FILE.is_file():
        return ""
    for line in _ENV_FILE.read_text(encoding="utf-8").splitlines():
        if line.startswith(name + "="):
            return line.split("=", 1)[1].strip().strip("\"'")
    return ""


def engine_key(engine: str) -> str:
    """The engine's API key from the environment, else the repo ``.env``."""
    name = KEY_ENV[engine]
    return (os.environ.get(name) or _env_file_value(name)) if name else ""


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Measure prefill/decode tok/s per prompt size on Ollama, oMLX or "
        "the Portal Pipeline."
    )
    parser.add_argument("--engine", choices=ENGINES, default="ollama")
    parser.add_argument(
        "--host",
        default=None,
        help="Base URL; default OLLAMA_URL / OMLX_URL / PIPELINE_URL per engine, "
        "else the documented localhost default",
    )
    parser.add_argument("--model", default=None, help="Model name (ollama/omlx) or workspace id")
    parser.add_argument(
        "--workspace", default=None, help="Pipeline workspace id (default: --model)"
    )
    parser.add_argument(
        "--sizes",
        type=parse_sizes,
        default=[2000, 8000, 32000],
        help="Comma-separated prompt sizes in tokens (default: 2000,8000,32000)",
    )
    parser.add_argument(
        "--api-key",
        default=None,
        help="Engine key; default OMLX_API_KEY / PIPELINE_API_KEY, else the repo .env",
    )
    parser.add_argument("--timeout", type=float, default=600.0, help="Per-request seconds")
    parser.add_argument("--out", default=None, help="Optional path to write the JSON results")
    parser.add_argument(
        "--no-tools",
        action="store_true",
        help="Send portal_no_tools=true on pipeline requests (measure raw seat speed)",
    )
    parser.add_argument(
        "--no-backend-pin",
        action="store_true",
        help="Measure the routed path instead of pinning the seat's declared backend",
    )
    parser.add_argument(
        "--suite",
        action="store_true",
        help="Run the Pipeline tuning suite: short chat, ~10k context and six agent turns",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print suite request JSON only")
    parser.add_argument("--variant", default="baseline", help="Human-readable variant label")
    parser.add_argument(
        "--reasoning-effort",
        choices=("none", "low", "medium", "high"),
        default=None,
        help="Pipeline suite effort; overrides the workspace effort and output cap",
    )
    parser.add_argument("--temperature", type=float, default=None, help="Pipeline suite override")
    parser.add_argument("--top-p", type=float, default=None, help="Pipeline suite override")
    parser.add_argument("--top-k", type=int, default=None, help="Pipeline suite override")
    parser.add_argument("--min-p", type=float, default=None, help="Pipeline suite override")
    parser.add_argument(
        "--presence-penalty", type=float, default=None, help="Pipeline suite override"
    )
    parser.add_argument(
        "--repetition-penalty", type=float, default=None, help="Pipeline suite override"
    )
    parser.add_argument("--seed", type=int, default=None, help="Pipeline suite override")
    parser.add_argument(
        "--max-tokens", type=int, default=None, help="Pipeline suite output cap override"
    )
    return parser


def _cli_target(args: argparse.Namespace, parser: argparse.ArgumentParser) -> str:
    target: str
    if args.engine == "pipeline":
        target = args.workspace or args.model
        if not target:
            parser.error("--workspace (or --model) is required for --engine pipeline")
    else:
        target = cast("str", args.model)
        if not target:
            parser.error(f"--model is required for --engine {args.engine}")
    return target


def _run_pipeline_suite_cli(
    args: argparse.Namespace, parser: argparse.ArgumentParser, target: str
) -> int:
    if args.engine != "pipeline":
        parser.error("--suite requires --engine pipeline")
    if args.max_tokens is not None and args.max_tokens < 1:
        parser.error("--max-tokens must be a positive integer")
    fields = _pipeline_suite_fields(args)
    intended, _backend_types = _pipeline_seat_context(target)
    backend_pin = intended[0] if intended and not args.no_backend_pin else None
    if args.dry_run:
        manifest = {
            "engine": "pipeline",
            "host": resolve_url("pipeline", args.host),
            "workspace": target,
            "variant": args.variant,
            "request_fields": fields,
            "requests": _pipeline_suite_manifest(
                target,
                fields,
                max_tokens=args.max_tokens,
                backend_pin=backend_pin,
                nonce="<run-nonce>",
            ),
        }
        print(json.dumps(manifest, indent=2))
        return 0
    if not args.out:
        parser.error("--suite requires --out unless --dry-run is set")
    try:
        return run_pipeline_suite(
            target,
            resolve_url("pipeline", args.host),
            out=args.out,
            api_key=args.api_key if args.api_key is not None else engine_key("pipeline"),
            timeout=args.timeout,
            pin_backend=not args.no_backend_pin,
            max_tokens=args.max_tokens,
            fields=fields,
            variant=args.variant,
        )
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2


def _validate_regular_cli_args(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    if args.dry_run:
        parser.error("--dry-run is available with --suite")
    if any(
        value is not None
        for value in (
            args.reasoning_effort,
            args.temperature,
            args.top_p,
            args.top_k,
            args.min_p,
            args.presence_penalty,
            args.repetition_penalty,
            args.seed,
            args.max_tokens,
        )
    ):
        parser.error("Pipeline tuning flags require --suite")


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    target = _cli_target(args, parser)
    if args.suite:
        return _run_pipeline_suite_cli(args, parser, target)
    _validate_regular_cli_args(args, parser)
    return run_bench(
        args.engine,
        resolve_url(args.engine, args.host),
        target,
        args.sizes,
        out=args.out,
        api_key=args.api_key if args.api_key is not None else engine_key(args.engine),
        timeout=args.timeout,
        no_tools=args.no_tools,
        pin_backend=not args.no_backend_pin,
    )


if __name__ == "__main__":
    raise SystemExit(main())
