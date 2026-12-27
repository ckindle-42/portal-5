"""Prometheus metrics: the single CollectorRegistry and all Portal 5 collectors.

Owns ``_REGISTRY`` and every Counter/Gauge/Histogram. Imported by router_pipe
(facade), state, power, tools, and routing. MUST be import-once safe: with
multiple uvicorn workers each process imports this module exactly once, so
collectors are declared exactly once here and nowhere else.

``PROMETHEUS_MULTIPROC_DIR`` is set in ``portal.platform.inference.__main__`` before this
module is first imported — do not set it here. A missing directory is created,
or the variable is dropped, before prometheus_client chooses its value class.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)


def _ensure_prometheus_multiproc_dir() -> None:
    """Create a missing multiprocess dir, or disable the mode when it cannot be created."""
    # prometheus_client enables mmap mode for either spelling (values.py).
    raw = os.environ.get("PROMETHEUS_MULTIPROC_DIR") or os.environ.get(
        "prometheus_multiproc_dir"  # noqa: SIM112
    )
    if not raw:
        return
    path = Path(raw)
    if path.is_dir():
        return
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        logger.warning(
            "PROMETHEUS_MULTIPROC_DIR=%s cannot be created (%s); disabling multiprocess mode",
            raw,
            exc,
        )
        os.environ.pop("PROMETHEUS_MULTIPROC_DIR", None)
        os.environ.pop("prometheus_multiproc_dir", None)
        return
    if not path.is_dir():
        logger.warning(
            "PROMETHEUS_MULTIPROC_DIR=%s is not a directory; disabling multiprocess mode",
            raw,
        )
        os.environ.pop("PROMETHEUS_MULTIPROC_DIR", None)
        os.environ.pop("prometheus_multiproc_dir", None)
        return
    logger.warning("created missing PROMETHEUS_MULTIPROC_DIR=%s", raw)


_ensure_prometheus_multiproc_dir()

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram  # noqa: E402

# ── Prometheus metrics (per-model granularity) ────────────────────────────
# Use a separate registry to avoid conflicts with default prometheus_client
# global state when running with multiple uvicorn workers.
_REGISTRY = CollectorRegistry(auto_describe=True)

_auto_context_inject_total = Counter(
    "portal5_auto_context_inject_total",
    "Proactive context injection / write-back by source and outcome",
    ["source", "outcome"],
    registry=_REGISTRY,
)
_auto_context_latency_seconds = Histogram(
    "portal5_auto_context_latency_seconds",
    "Latency of proactive context injection dispatch",
    ["source"],
    registry=_REGISTRY,
)

_tokens_per_second = Histogram(
    "portal_tokens_per_second",
    "DEPRECATED: per-request tokens/sec (completion tokens over eval_duration, else wall "
    "clock). Includes reasoning tokens and can span tool dispatch. Prefer "
    "portal_decode_tokens_total / portal_decode_seconds_total. Kept for one release.",
    ["model", "workspace"],
    buckets=[5, 10, 20, 30, 40, 50, 60, 80, 100, 150, 200],
    registry=_REGISTRY,
)

# Token-weighted speed. Dashboards and the daily digest divide the token counter
# by the seconds counter over a window. Never divide the lifetime histogram.
# `source` is "engine" (Ollama eval_duration or engine usage durations/TTFT)
# or "measured" (stream-derived decode/TTFT or answer split). Wall clock is not a source.
# Answer-rate observations need at least this many answer tokens to avoid burst/frame
# noise. Defined in the stdlib-only trace module so the WFE report can share it without
# importing this one, which opens the Prometheus multiprocess files at import.
from portal.platform.inference.router.trace import MIN_ANSWER_TOKENS_FOR_RATE  # noqa: E402

_TIMING_LABELS = ["model", "workspace", "source"]

_decode_tokens = Counter(
    "portal_decode_tokens_total",
    "Generated tokens over model decode time, including reasoning, by model, workspace, and source",
    _TIMING_LABELS,
    registry=_REGISTRY,
)
_decode_seconds = Counter(
    "portal_decode_seconds_total",
    "Model decode seconds paired with portal_decode_tokens_total",
    _TIMING_LABELS,
    registry=_REGISTRY,
)
_answer_tokens = Counter(
    "portal_answer_tokens_total",
    f"Visible answer tokens for answers with at least {MIN_ANSWER_TOKENS_FOR_RATE} tokens, excluding reasoning",
    _TIMING_LABELS,
    registry=_REGISTRY,
)
_answer_seconds = Counter(
    "portal_answer_seconds_total",
    f"Seconds spent emitting visible answers with at least {MIN_ANSWER_TOKENS_FOR_RATE} tokens, "
    "paired with portal_answer_tokens_total",
    _TIMING_LABELS,
    registry=_REGISTRY,
)
_ttft_seconds = Histogram(
    "portal_ttft_seconds",
    "Seconds from request start to the first generated token of any kind",
    _TIMING_LABELS,
    buckets=[0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 8.0, 13.0, 21.0, 34.0, 60.0],
    registry=_REGISTRY,
)
_tps_unmeasured = Counter(
    "portal_tps_unmeasured_total",
    "Requests with completion tokens whose decode time was neither engine-reported "
    "nor passed as decode_seconds. Not estimated from wall clock",
    ["model", "workspace"],
    registry=_REGISTRY,
)

_output_tokens = Counter(
    "portal_output_tokens_total",
    "Total output tokens generated by model and workspace",
    ["model", "workspace"],
    registry=_REGISTRY,
)

_input_tokens = Counter(
    "portal_input_tokens_total",
    "Total input tokens processed by model and workspace",
    ["model", "workspace"],
    registry=_REGISTRY,
)

_requests_by_model = Counter(
    "portal_requests_by_model_total",
    "Total requests routed to each model",
    ["model", "workspace"],
    registry=_REGISTRY,
)

_response_time_seconds = Histogram(
    "portal_response_time_seconds",
    "End-to-end response time (request received to last byte) per model and workspace",
    ["model", "workspace"],
    # Widened to resolve reasoning-workspace P50s (5-20s); old 10-30s gap was flat.
    buckets=[0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 15.0, 30.0, 45.0, 60.0, 120.0],
    registry=_REGISTRY,
)

_requests_total = Counter(
    "portal_requests_total",
    "Total requests by workspace (aggregated across workers)",
    ["workspace"],
    registry=_REGISTRY,
)

_alias_hits_total = Counter(
    "portal_alias_hits_total",
    "Requests addressed through a deprecated workspace alias",
    ["alias"],
    registry=_REGISTRY,
)

_client_disconnect_cancel_total = Counter(
    "portal5_client_disconnect_cancel_total",
    "Non-streaming requests whose backend work was cancelled because the client disconnected",
    ["path"],
    registry=_REGISTRY,
)

_turn_deadline_extended_total = Counter(
    "portal5_turn_deadline_extended_total",
    "Turn-idle deadline lapses extended because the engine still holds the request "
    "(buffered tool-call arguments stream no bytes)",
    ["engine"],
    registry=_REGISTRY,
)

_errors_total = Counter(
    "portal_errors_total",
    "Total failed requests by workspace and error type",
    ["workspace", "error_type"],
    registry=_REGISTRY,
)

_no_answer_total = Counter(
    "portal5_no_answer_total",
    "Turns no candidate could serve, by workspace, reason, audience and path",
    # reason: memory_refused | timeout | engine_error | no_candidate
    ["workspace", "reason", "client", "path"],
    registry=_REGISTRY,
)

_capacity_fallback_total = Counter(
    "portal5_capacity_fallback_total",
    "Memory-refused chat turns answered by a lighter declared variant of the workspace",
    ["workspace", "variant"],
    registry=_REGISTRY,
)

_safety_refusals_total = Counter(
    "portal_safety_refusals_total",
    "Turns refused by the deterministic safety guard before any model call",
    # kind: cbrn | injection
    ["kind", "model"],
    registry=_REGISTRY,
)

_context_fit_total = Counter(
    "portal5_context_fit_total",
    "Prompts that did not fit the seat's context window, by workspace, engine and outcome "
    "(shrunk | overflow)",
    ["workspace", "engine", "outcome"],
    registry=_REGISTRY,
)

# ── Embeddings (POST /v1/embeddings) ──────────────────────────────────────
# Counts and latency only: input text is never a label or a log line.
_embeddings_requests_total = Counter(
    "portal5_embeddings_requests_total",
    "Embedding requests by outcome "
    "(ok | busy | timeout | unreachable | not_ready | upstream_error | malformed)",
    ["outcome"],
    registry=_REGISTRY,
)
_embeddings_items_total = Counter(
    "portal5_embeddings_items_total",
    "Embedding items embedded through the Pipeline, by served model",
    ["model"],
    registry=_REGISTRY,
)
_embeddings_seconds = Histogram(
    "portal5_embeddings_request_seconds",
    "End-to-end embedding request latency by outcome",
    ["outcome"],
    buckets=[0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60],
    registry=_REGISTRY,
)

_concurrent_requests = Gauge(
    "portal_concurrent_requests",
    "Number of requests currently being processed",
    registry=_REGISTRY,
    # Live sum across worker pids: one series for the pipeline, not one per worker.
    multiprocess_mode="livesum",
)

_persona_usage = Counter(
    "persona_usage_total",
    "Total requests by persona/model preset as selected by user",
    ["persona", "model"],
    registry=_REGISTRY,
)

# ── Tool-call metrics (M2) ─────────────────────────────────────────────────
_tool_calls_total = Counter(
    "portal5_tool_calls_total",
    "Total tool calls dispatched, by tool name and workspace",
    ["tool", "workspace"],
    registry=_REGISTRY,
)
_tool_call_duration = Histogram(
    "portal5_tool_call_duration_seconds",
    "Tool call dispatch latency in seconds, by tool name",
    ["tool"],
    buckets=[0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60],
    registry=_REGISTRY,
)
_tool_call_errors = Counter(
    "portal5_tool_call_errors_total",
    "Tool calls that returned error, by tool and workspace",
    ["tool", "workspace"],
    registry=_REGISTRY,
)
_answer_without_tool_retried = Counter(
    "portal5_answer_without_tool_retried_total",
    "Turns on a require_tool_before_answer workspace that answered with no tool call and were "
    "asked once to ground the answer, by workspace",
    ["workspace"],
    registry=_REGISTRY,
)
_toolless_synthesis_retried = Counter(
    "portal5_toolless_synthesis_retried_total",
    "Toolless synthesis turns with no visible answer that were asked once to answer from the "
    "tool results already in the turn, by workspace",
    ["workspace"],
    registry=_REGISTRY,
)
_empty_answer_retried = Counter(
    "portal5_empty_answer_toolless_retried_total",
    "Tool-carrying first turns with no visible answer that were asked once with tools off, "
    "by workspace",
    ["workspace"],
    registry=_REGISTRY,
)
_tool_repeat_suppressed = Counter(
    "portal5_tool_repeat_suppressed_total",
    "Identical tool calls within a turn answered from the earlier result, by workspace",
    ["workspace"],
    registry=_REGISTRY,
)
_tool_calls_recovered = Counter(
    "portal5_tool_calls_recovered_total",
    "Tool calls the engine returned as text and the pipeline recovered, by workspace",
    ["workspace"],
    registry=_REGISTRY,
)
_tool_workspace_strip = Counter(
    "portal5_tool_workspace_strip_total",
    "Tools stripped from request because workspace doesn't authorize them",
    ["workspace"],
    registry=_REGISTRY,
)
_tool_loop_hops = Histogram(
    "portal5_tool_loop_hops",
    "Number of hops in the multi-turn tool loop per request",
    ["workspace"],
    buckets=[1, 2, 3, 5, 8, 10, 15, 20],
    registry=_REGISTRY,
)

# ── Baseline observability metrics (PIPELINE_REVIEW_V2.md Phase 0) ──────────
_router_layer_total = Counter(
    "portal5_router_layer_total",
    "Auto-routing decisions by which layer produced the answer",
    ["layer", "workspace"],  # layer: embedding | llm | keywords | fallback_auto
    registry=_REGISTRY,
)
_router_latency_seconds = Histogram(
    "portal5_router_latency_seconds",
    "Latency of _route_with_llm() / _route_with_embeddings() end-to-end, by outcome",
    ["outcome"],  # Layers 1 and 1.5 outcomes (see routing._route_with_*).
    buckets=[0.05, 0.1, 0.25, 0.5, 0.75, 1.0, 2.0, 5.0],
    registry=_REGISTRY,
)
_hint_fallback_total = Counter(
    "portal5_hint_fallback_total",
    "Requests where model_hint did not resolve; a fallback model was served",
    ["workspace", "hinted", "served", "path"],  # path: streaming | non_streaming
    registry=_REGISTRY,
)
_stream_content_yielded_total = Counter(
    "portal5_stream_content_yielded_total",
    "Streaming requests that yielded >=1 content chunk (declared for future H-2)",
    ["workspace", "path"],
    registry=_REGISTRY,
)
_stream_heartbeats_total = Counter(
    "portal5_stream_heartbeats_total",
    "SSE frames a live stream emitted: content, progress or capacity notice",
    ["workspace"],
    registry=_REGISTRY,
)

# ── Load guard (portal.platform.inference.load_guard) ──────────────────────
_load_guard_admissions_total = Counter(
    "portal5_load_guard_admissions_total",
    "Cold-load admissions by engine and outcome "
    "(admitted_immediately | admitted_after_wait | refused)",
    ["engine", "outcome"],
    registry=_REGISTRY,
)
_load_guard_wait_seconds = Histogram(
    "portal5_load_guard_wait_seconds",
    "Seconds one cold load spent in one admission wait, by engine and what it waited on "
    "(engine_transition | free_settle | in_flight)",
    ["engine", "waited_on"],
    buckets=[0.1, 0.5, 1, 2, 5, 10, 30, 60, 120, 300, 600, 1200, 3600],
    registry=_REGISTRY,
)
_load_guard_free_settle_seconds = Histogram(
    "portal5_load_guard_free_settle_seconds",
    "Seconds a guard-issued free took to show as released, per free and engine "
    "(Ollama /api/ps drop plus headroom, oMLX queued-unload counter drop)",
    ["engine"],
    buckets=[0.05, 0.1, 0.25, 0.5, 1, 2, 3, 5, 10, 30, 60],
    registry=_REGISTRY,
)
_load_guard_unloads_total = Counter(
    "portal5_load_guard_unloads_total",
    "Unloads the guard issued, by engine and reason (idle_ollama | idle_omlx | queued_202)",
    ["engine", "reason"],
    registry=_REGISTRY,
)
_load_guard_refusals_total = Counter(
    "portal5_load_guard_refusals_total",
    "Refusals by engine and reason "
    "(projected-exceeds | quiet | free-settle | transition-active | deadline)",
    ["engine", "reason"],
    registry=_REGISTRY,
)
_load_guard_headroom_bytes = Gauge(
    "portal5_load_guard_headroom_bytes",
    "Host headroom at the last admission decision (budget - oMLX residents + idle Ollama - margin)",
    registry=_REGISTRY,
    multiprocess_mode="livemostrecent",
)
_load_guard_ceiling_bytes = Gauge(
    "portal5_load_guard_ceiling_bytes",
    "oMLX final_ceiling at the last admission decision (P5-OMLX-CEILING-001)",
    registry=_REGISTRY,
    multiprocess_mode="livemostrecent",
)
_omlx_cached_tokens = Gauge(
    "portal5_omlx_cached_tokens",
    "Session cumulative prompt tokens restored from oMLX prefix cache (/api/status total_cached_tokens)",
    registry=_REGISTRY,
    multiprocess_mode="livemostrecent",
)
_omlx_prompt_tokens = Gauge(
    "portal5_omlx_prompt_tokens",
    "Session cumulative prompt tokens processed by oMLX (/api/status total_prompt_tokens)",
    registry=_REGISTRY,
    multiprocess_mode="livemostrecent",
)
_omlx_cache_efficiency_pct = Gauge(
    "portal5_omlx_cache_efficiency_pct",
    "Session oMLX prefix-cache efficiency percentage (/api/status cache_efficiency)",
    registry=_REGISTRY,
    multiprocess_mode="livemostrecent",
)


def record_omlx_cache_status(
    cached_tokens: float, prompt_tokens: float, efficiency_pct: float
) -> None:
    """Publish oMLX session prefix-cache totals from /api/status."""
    _omlx_cached_tokens.set(cached_tokens)
    _omlx_prompt_tokens.set(prompt_tokens)
    _omlx_cache_efficiency_pct.set(efficiency_pct)


# ── Power & cost metrics (M6-T02) ─────────────────────────────────────────
_power_current_watts = Gauge(
    "portal5_power_current_watts",
    "Current total power draw across CPU+GPU+ANE+DRAM",
    registry=_REGISTRY,
    multiprocess_mode="livemostrecent",
)
_power_cpu_watts = Gauge(
    "portal5_power_cpu_watts",
    "CPU package power",
    registry=_REGISTRY,
    multiprocess_mode="livemostrecent",
)
_power_gpu_watts = Gauge(
    "portal5_power_gpu_watts",
    "GPU power",
    registry=_REGISTRY,
    multiprocess_mode="livemostrecent",
)
_power_ane_watts = Gauge(
    "portal5_power_ane_watts",
    "ANE power",
    registry=_REGISTRY,
    multiprocess_mode="livemostrecent",
)
_power_dram_watts = Gauge(
    "portal5_power_dram_watts",
    "DRAM power",
    registry=_REGISTRY,
    multiprocess_mode="livemostrecent",
)
_power_avg_1min_watts = Gauge(
    "portal5_power_avg_1min_watts",
    "1-minute average power",
    registry=_REGISTRY,
    multiprocess_mode="livemostrecent",
)
_energy_consumed_ws_total = Counter(
    "portal5_energy_consumed_watt_seconds_total",
    "Cumulative energy consumed by the host",
    registry=_REGISTRY,
)
_energy_by_workspace_ws = Counter(
    "portal5_energy_by_workspace_watt_seconds_total",
    "Estimated energy attributed to a workspace",
    ["workspace"],
    registry=_REGISTRY,
)
_request_energy_ws = Histogram(
    "portal5_request_energy_watt_seconds",
    "Estimated energy per request (avg_power * duration)",
    ["workspace", "persona"],
    buckets=[1, 5, 10, 30, 60, 120, 300, 600, 1800, 3600],
    registry=_REGISTRY,
)

# ── Rate-limit metrics (M6-T05) ───────────────────────────────────────────
_workspace_semaphore_busy_total_metric = Counter(
    "portal5_workspace_semaphore_busy_total",
    "Requests rejected because workspace concurrency limit reached",
    ["workspace"],
    registry=_REGISTRY,
)
_workspace_semaphore_busy_total = _workspace_semaphore_busy_total_metric

# No user label: an id is unbounded cardinality, and the count is the fairness signal.
_user_semaphore_busy_total = Counter(
    "portal5_user_semaphore_busy_total",
    "Requests rejected because one user already held their whole concurrency allowance",
    registry=_REGISTRY,
)

# ── Tool preselect metrics (portal.platform.inference.tool_preselect) ────────────────
# Declared here per this module's sole-ownership rule; re-exported (not
# redeclared) by tool_preselect/metrics.py, which owns the public
# record_* helper functions the rest of that package calls.
toolpreselect_calls_total = Counter(
    "portal5_toolpreselect_calls_total",
    "Tool preselector calls by outcome",
    ["workspace", "outcome"],
    registry=_REGISTRY,
)
toolpreselect_duration_seconds = Histogram(
    "portal5_toolpreselect_duration_seconds",
    "Tool preselector call latency",
    ["workspace"],
    buckets=[0.05, 0.1, 0.2, 0.3, 0.5, 1.0, 2.0],
    registry=_REGISTRY,
)
toolpreselect_tools_selected = Histogram(
    "portal5_toolpreselect_tools_selected",
    "Number of tools returned by the preselector",
    ["workspace"],
    buckets=[1, 2, 3, 5, 8, 10, 15, 20],
    registry=_REGISTRY,
)
toolpreselect_tools_available = Histogram(
    "portal5_toolpreselect_tools_available",
    "Number of tools offered to the preselector (savings-ratio denominator)",
    ["workspace"],
    buckets=[1, 2, 3, 5, 8, 10, 15, 20, 30],
    registry=_REGISTRY,
)
toolpreselect_miss_total = Counter(
    "portal5_toolpreselect_miss_total",
    "Primary model requested a tool the preselector had filtered out",
    ["workspace"],
    registry=_REGISTRY,
)
toolpreselect_auto_disabled_total = Counter(
    "portal5_toolpreselect_auto_disabled_total",
    "Self-healing auto-disable events (workspace miss rate exceeded threshold)",
    ["workspace"],
    registry=_REGISTRY,
)

# Accumulator for daily summary (updated by _record_response_time, reset by _save_state)
_total_response_time_ms: float = 0.0


def _record_response_time(model: str, workspace: str, duration_seconds: float) -> None:
    """Record end-to-end response time for one request.

    Updates the Prometheus histogram ``_response_time_seconds``
    (per-model/workspace buckets for Grafana) and the module-level
    aggregate ``_total_response_time_ms``. The aggregate is divided
    by the request count in the daily summary to produce average
    response time.

    Failure handling: bare except → ``logger.debug``. A metric
    failure must not break the request path.

    Args:
        model: Concrete model id.
        workspace: Workspace id from the request.
        duration_seconds: End-to-end time from request received to
            last byte sent.
    """
    try:
        _response_time_seconds.labels(model=model, workspace=workspace).observe(duration_seconds)
        # Exclude bench-* traffic from daily summary (cold model loads inflate response times)
        if not workspace.startswith("bench-"):
            global _total_response_time_ms
            _total_response_time_ms += duration_seconds * 1000
            from portal.platform.inference.router.state import _record_daily_total

            _record_daily_total("total_response_time_ms", duration_seconds * 1000)
    except Exception as e:
        logger.debug("Failed to record response time: %s", e)


def _record_no_answer(workspace: str, reason: str, client: str, path: str) -> None:
    """Record one turn no candidate could serve (framing lives in router/no_answer.py)."""
    try:
        _no_answer_total.labels(workspace=workspace, reason=reason, client=client, path=path).inc()
    except Exception as e:
        logger.debug("Failed to record no-answer metric: %s", e)


def _record_safety_refusal(kind: str, model: str) -> None:
    """Record one turn the deterministic safety guard refused (router/safety_guard.py)."""
    try:
        _safety_refusals_total.labels(kind=kind, model=model).inc()
    except Exception as e:
        logger.debug("Failed to record safety-refusal metric: %s", e)
