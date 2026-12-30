"""Host-memory admission for model loads across Ollama and oMLX.

Ollama and oMLX draw on one unified-memory pool, and each engine admits a load
from its own view. On 2026-10-07 Ollama started a 22.7 GiB load with 10 GiB
system-free while oMLX loaded a 27B model; swap ran out, jetsam could not recover
and the hardware watchdog reset the Mac
(``docs/reports/INCIDENT_20261007_WATCHDOG_RESET.md``). The pipeline's own
``MEMORY_GATE_PCT`` reads ``vm_stat``, which its container lacks, so it saw 0 %.

Every pipeline request to either engine passes ``OllamaNativeTransport``, which
reports it here. The guard keeps five things true:

1. **What is busy is known.** In-flight requests are counted per (engine, model).
   Only idle models count as evictable (Ollama) or freeable (oMLX), so concurrent
   multi-model work never admits a load that fits only by evicting a model that
   is serving a sibling request.
2. **Cold loads are serialised, generation is not.** A load of a model that is
   not resident (either engine) takes one host-wide lock, held until the model
   shows as resident (or its request ends), not for the whole response. Seats
   load one after another and then generate concurrently. Serialising oMLX loads
   too closes the incident's race (both engines measuring the same free memory).
3. **Queue, then refuse.** An Ollama cold load that does not fit waits for
   in-flight work to drain, re-checking on every request completion and at least
   every 5 s, and frees idle oMLX models on each pass. A free it issues stays
   pending until /api/ps drops the model and oMLX's ceiling covers its bytes. It is
   refused with HTTP 507 only when the caller's wait runs out. Every accepted free is
   published host-wide, so an admission that did not issue it waits out that release
   too, and a free whose bytes the host has not accounted for by the expected settle
   stops being credited to anyone: the pending set is private to the request that
   issued it, so a release still landing otherwise reads as a quiet host to the next
   request (2026-12-09 route sweep: seven refusals within 1 s of an idle eviction, and
   one admission spending its whole 120 s wait on a free whose gain a growing resident
   swallowed). A quiet refusal (nothing in flight, no pending frees, no release
   landing) first waits out oMLX's async-unload settle window: a 202 unload reclaims
   Metal memory for seconds while the counter reads flat. The wait is the request's
   ``X-Portal-Load-Wait`` header (seconds; batch callers send a large value) or
   ``LOAD_GUARD_WAIT_S``. The 507 says "would exceed", which the router already
   cascades as a capacity rejection. An eviction line names what the engine held when
   the free was issued, never what it gave back: that is only knowable at the settle,
   which reports the bytes the host actually recovered. Protection orders
   eviction and never refuses a request: keeper-protected residents yield after
   ordinary idle memory, failover-protected after them, and an idle shield yields
   when its bytes are what stands between a request and a refusal. Busy,
   active-elsewhere and pinned models are never evicted.
4. **Fit can be asked in advance.** ``plan()`` (route ``POST /admin/load-plan``)
   says whether a set of models fits together right now, so batch work can run
   in fit-sized waves instead of discovering the answer as refusals.

5. **Idle memory is spent in a fixed order.** A bench/eval lane's resident is given up
   before a production seat's, and least recently used first inside each class; the router
   and embedder tags are never eviction candidates, and a load that made Ollama drop the
   router tag re-warms it so classification never cold-starts (2026-12-05).

Headroom is oMLX's ``final_ceiling`` minus its resident model memory (oMLX derives
the ceiling from host free + inactive memory), plus idle Ollama residents, minus
``LOAD_GUARD_MARGIN_GB``. ``LOAD_GUARD_CEILING_GB`` replaces that ceiling with a
fixed budget; the balanced tier's ceiling follows free memory (P5-OMLX-CEILING-001).
Ollama sizing adds per-layer KV bytes at baked ``num_ctx`` using ``OLLAMA_KV_CACHE_TYPE`` (default q8_0); missing geometry falls back to weights × ``LOAD_GUARD_FACTOR`` and observed residency can raise the estimate. An oMLX cold load is admitted only inside the engine's own
prefill-safe share of that headroom (``memory.prefill_safe_zone_ratio``, read from
``OMLX_PREFILL_SAFE_ZONE_RATIO`` or the engine's settings file): past it oMLX aborts
mid-prefill, which no fallback can recover. A checkpoint whose SSD offload is on is
projected at the engine's own resident share, not its whole file size. The same reserve
binds the other way: an Ollama cold load is capped at what leaves the loaded oMLX seat its
prefill share of the ceiling the load would leave behind (an Ollama resident takes all but
the engine's ``other_app_reclaim_ratio`` of its footprint off that ceiling), and idles are
evicted before the load is refused.
Cold loads unload idle models when current headroom does not cover the incoming model; an
oMLX cold load frees idle oMLX residents first (LRU, never itself) and waits out each
accepted unload's release (200 or 202), then frees Ollama's.

Fail-open: when oMLX's status cannot be read, the load is admitted. Resident
models (the router, task-router, warm seats) never wait. ``LOAD_GUARD=0`` disables
admission (tracking stays on, it is free).

Admissions, waits, free settles, unloads, refusals and headroom are reported as
``portal5_load_guard_*`` Prometheus metrics (declared in router/metrics.py).
"""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import fcntl
import hashlib
import json
import logging
import os
import re
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any, NoReturn
from urllib.parse import quote

import httpx

from portal.platform.inference.identity import OMLX_SERVER_SETTINGS
from portal.platform.inference.model_names import lookup_model, model_key
from portal.platform.inference.omlx_auth import OmlxKeyAuth, omlx_api_key
from portal.platform.inference.router.metrics import (
    _load_guard_admissions_total,
    _load_guard_ceiling_bytes,
    _load_guard_free_settle_seconds,
    _load_guard_headroom_bytes,
    _load_guard_refusals_total,
    _load_guard_unloads_total,
    _load_guard_wait_seconds,
)

logger = logging.getLogger(__name__)

_LOCK_STATE_UNKNOWN_LOGGED = False

_GIB = 1024**3
#: Weights on disk understate the loaded footprint when the geometry cannot size the
#: KV cache: the crash's model was ~18 GB on disk and Ollama predicted 22.7 GiB at 32K ctx.
_FACTOR = float(os.environ.get("LOAD_GUARD_FACTOR", "1.25"))
_MARGIN = float(os.environ.get("LOAD_GUARD_MARGIN_GB", "2")) * _GIB
#: A fixed model-memory budget (GiB). 0 budgets against oMLX's live ceiling, which
#: the balanced tier derives from host free memory, so a verdict moves with the host.
_CEILING = float(os.environ.get("LOAD_GUARD_CEILING_GB", "0") or 0) * _GIB
#: Default wait for a cold load (interactive traffic). Batch callers raise it per
#: request with X-Portal-Load-Wait.
_WAIT_S = float(os.environ.get("LOAD_GUARD_WAIT_S", "120"))
_MAX_WAIT_S = 3600.0
#: How long a cold load may take to show as resident before the lock is
#: released anyway (the request's own end also releases it).
_LOAD_TIMEOUT_S = 600.0
_POLL_S = 0.5
# Three 30s health polls. One timed-out /v1/models/status read must not open the gate.
_HOST_FREE_STALE_S = 90.0
_PROCESS_LOCK_DIR = Path("/tmp/portal-5-load-guard")
#: Expected settle of a guard-issued Ollama free, for a warning only: measured admin
#: unloads p50 0.78 s, p95 1.93 s, max 2.29 s (n=114, oMLX 0.7.2, 2026-10-22), doubled.
_FREE_SETTLE_EXPECTED_S = 4.6
#: oMLX 0.8.1's unload is async (HTTP 202): Metal memory is reclaimed over the next
#: seconds while ``current_model_memory`` still reads flat (release_1_0_final QAT,
#: 2026-11-22: two spurious 507s within ~1 GiB right after an oMLX turn). A quiet
#: refusal polls the counter for this window before it refuses; 12s covers oMLX
#: 0.8.3's slower async Metal reclaim.
_OMLX_SETTLE_S = float(os.environ.get("LOAD_GUARD_OMLX_SETTLE_S", "12"))
_OMLX_SETTLE_STEP_S = float(os.environ.get("LOAD_GUARD_OMLX_SETTLE_STEP_S", "0.5"))
# Keep a recently served seat warm during asynchronous job memory reclamation.
_JOB_RECLAIM_RECENT_S = 120.0
_CTX_TAG = re.compile(r"(?:^|[-_])ctx(\d+)([km]?)", re.IGNORECASE)
#: The engine settings file as mounted into portal5-pipeline (docker-compose.yml);
#: the container-side fallback when the env vars launch.sh exports are absent.
_CONTAINER_OMLX_SETTINGS = Path("/host_omlx/settings.json")
#: Bound on the optional admin size read: a slow or absent endpoint must not hold a load.
_OMLX_ADMIN_SIZE_TIMEOUT_S = 2.0


def _omlx_memory(settings: Path | None = None) -> dict[str, Any]:
    """The engine's ``memory`` settings block: the given path, the host's
    ``OMLX_SERVER_SETTINGS``, or the container mount — first readable wins."""
    for path in (settings, OMLX_SERVER_SETTINGS, _CONTAINER_OMLX_SETTINGS):
        if path is None:
            continue
        try:
            return json.loads(Path(path).read_text()).get("memory") or {}
        except Exception:
            continue
    return {}


def _omlx_prefill_zone(settings: Path | None = None) -> float | None:
    """oMLX's ``memory.prefill_safe_zone_ratio`` — the share of its ceiling it will
    prefill inside. Read from the pipeline env (``launch.sh up`` copies it out of the
    engine's settings), else the engine's settings file (host path or container
    mount). None when none is readable: the guard then budgets against the raw
    headroom."""
    raw = os.environ.get("OMLX_PREFILL_SAFE_ZONE_RATIO", "").strip()
    if raw:
        try:
            value = float(raw)
        except ValueError:
            logger.warning("load_guard: OMLX_PREFILL_SAFE_ZONE_RATIO=%r is not a number", raw)
        else:
            if 0 < value <= 1:
                return value
            logger.warning("load_guard: OMLX_PREFILL_SAFE_ZONE_RATIO=%r is outside (0, 1]", raw)
    try:
        memory = _omlx_memory(settings)
        value = float(memory.get("prefill_safe_zone_ratio") or 0)
    except (TypeError, ValueError):
        return None
    return value if 0 < value <= 1 else None


#: oMLX aborts a request mid-prefill once process usage passes its hard watermark, and
#: prefill needs room above the model's static estimate: on 2026-11-16 an admitted
#: 16.6 GiB seat reached 19.8 GiB of a 20.7 GiB ceiling and died after the stream had
#: started. The engine's own prefill-safe share is what that room is called.
_OMLX_PREFILL_ZONE: float | None = _omlx_prefill_zone()
#: Share of other apps' active memory oMLX may reclaim into its ceiling, per the
#: engine's memory-guard tier. An Ollama resident takes the rest back out of the room
#: the loaded oMLX seat prefills in: 2026-11-20 a 24.6 GiB resident left oMLX 23.22 GB
#: of its 58.88 GB static cap and the engine refused a 2k-token prefill.
_OMLX_TIER_RECLAIM: dict[str, float] = {"safe": 0.0, "balanced": 0.25, "aggressive": 0.5}
#: A user-pinned (`custom`) ceiling is fixed, so no Ollama load takes anything from it.
_OMLX_CUSTOM_RECLAIM = 1.0


def _omlx_reclaim_ratio(settings: Path | None = None) -> float | None:
    """oMLX's ``other_app_reclaim_ratio`` for its memory-guard tier; None when the
    tier cannot be read. The engine does not expose it on ``/api/status`` or
    ``/v1/models/status``, so it comes from the tier ``launch.sh up`` exports, else
    from the engine's settings file."""
    raw = os.environ.get("OMLX_OTHER_APP_RECLAIM_RATIO", "").strip()
    if raw:
        try:
            value = float(raw)
        except ValueError:
            logger.warning("load_guard: OMLX_OTHER_APP_RECLAIM_RATIO=%r is not a number", raw)
        else:
            if 0 <= value <= 1:
                return value
            logger.warning("load_guard: OMLX_OTHER_APP_RECLAIM_RATIO=%r is outside [0, 1]", raw)
    tier = os.environ.get("OMLX_MEMORY_GUARD_TIER", "").strip().lower()
    if tier:
        return _OMLX_CUSTOM_RECLAIM if tier == "custom" else _OMLX_TIER_RECLAIM.get(tier)
    memory = _omlx_memory(settings)
    file_tier = str(memory.get("memory_guard_tier") or "").strip().lower()
    return _OMLX_CUSTOM_RECLAIM if file_tier == "custom" else _OMLX_TIER_RECLAIM.get(file_tier)


_OMLX_RECLAIM_RATIO: float | None = _omlx_reclaim_ratio()
_startup_summary_done = False


def _log_startup_summary() -> None:
    """One INFO line at first guard construction: the active memory-handoff values,
    and a loud WARNING when either oMLX share is unreadable (the guard is blind)."""
    global _startup_summary_done
    if _startup_summary_done:
        return
    _startup_summary_done = True
    logger.info(
        "load_guard: active memory handoff prefill_zone=%s reclaim_ratio=%s "
        "margin_gib=%.1f omlx_settle_s=%.0f",
        _OMLX_PREFILL_ZONE,
        _OMLX_RECLAIM_RATIO,
        _MARGIN / _GIB,
        _OMLX_SETTLE_S,
    )
    if _OMLX_PREFILL_ZONE is None or _OMLX_RECLAIM_RATIO is None:
        logger.warning(
            "load_guard: running blind (prefill_zone=%s reclaim_ratio=%s): set "
            "OMLX_PREFILL_SAFE_ZONE_RATIO / OMLX_MEMORY_GUARD_TIER or mount "
            "/host_omlx/settings.json",
            _OMLX_PREFILL_ZONE,
            _OMLX_RECLAIM_RATIO,
        )


#: Set inside one ``admit`` task when that admission armed a parallel-seat yield.
_ADMIT_YIELD_PIN: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "admit_yield_pin", default=False
)
_ADMIT_JOB_WORKSPACE: contextvars.ContextVar[str] = contextvars.ContextVar(
    "admit_job_workspace", default=""
)
#: The status read ``_headroom`` just took, so a yield decision does not read it again.
_ADMIT_OMLX_STATUS: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    "admit_omlx_status", default=None
)


def _configured_job_workspace(workspace_id: str) -> str:
    """Return the configured internal workspace identity, or empty for chat."""
    from portal.platform.inference.config import is_job_workspace

    return workspace_id if workspace_id and is_job_workspace(workspace_id) else ""


#: Workspace module whose seats are bench/eval lanes; their idle residents are evicted first.
_EVAL_MODULE = "eval"


#: Cache for :func:`resident_tag_keys`, keyed on the env value it reads.
_RESIDENT_TAGS: tuple[str, frozenset[str]] | None = None


def resident_tag_keys() -> frozenset[str]:
    """Names that must never be evicted: the intent router and the platform embedder."""
    global _RESIDENT_TAGS
    raw = os.environ.get("LLM_ROUTER_MODEL", "")
    if _RESIDENT_TAGS is not None and _RESIDENT_TAGS[0] == raw:
        return _RESIDENT_TAGS[1]
    keys = {model_key(raw)}
    try:
        from portal.platform.inference.router.embeddings import load_embedder_config

        embedder = load_embedder_config()
        if embedder is not None:
            keys |= {model_key(name) for name in embedder.accepted_models}
    except Exception as e:  # noqa: BLE001 — an unreadable embedder must not undo the router
        logger.warning("load_guard: platform embedder names unreadable: %s", e)
    _RESIDENT_TAGS = (raw, frozenset(key for key in keys if key))
    return _RESIDENT_TAGS[1]


def _evict_reason(bench_eval: bool, clauses: tuple[tuple[bool, str], ...]) -> str:
    """Why this resident was the next one given up: the first matching clause, else LRU."""
    return f"{'bench/eval ' if bench_eval else ''}{next((label for hit, label in clauses if hit), 'idle LRU')}"


def _log_eviction(
    model: str,
    engine: str,
    size: float,
    reason: str,
    job_workspace: str = "",
    override: bool = False,
    projected: float = 0.0,
) -> None:
    """What the engine held when the free was issued — not yet what it gave back."""
    if job_workspace and override:
        logger.info(
            "load_guard: evicted %s for job %s (idle, hot-seat override)", model, job_workspace
        )
    else:
        logger.info(
            "load_guard: evicted %s on %s, %.1f GiB resident%s, release pending (reason=%s)",
            model,
            engine,
            size / _GIB,
            f", projected {projected / _GIB:.1f} GiB" if projected > 0 else "",
            reason,
        )


def _show_values(show: dict[str, Any]) -> dict[str, Any]:
    values: dict[str, Any] = {}

    def add(value: Any, prefix: str = "") -> None:
        if not isinstance(value, dict):
            return
        for key, child in value.items():
            name = f"{prefix}.{key}" if prefix else str(key)
            if isinstance(child, dict):
                add(child, name)
            else:
                values[name.lower()] = child

    add(show.get("model_info"))
    for field in ("parameters", "modelfile"):
        raw = show.get(field)
        if isinstance(raw, dict):
            for key, value in raw.items():
                values[str(key).lower().replace("_", "-")] = value
        elif isinstance(raw, str):
            for line in raw.splitlines():
                parts = line.strip().split(maxsplit=2)
                if len(parts) == 3 and parts[0].lower() == "parameter":
                    values[parts[1].lower().replace("_", "-")] = parts[2].strip("\"'")
                elif len(parts) == 2:
                    values[parts[0].lower().replace("_", "-")] = parts[1].strip("\"'")

    return values


def _show_value(values: dict[str, Any], *names: str) -> Any:
    for name in names:
        for key, value in values.items():
            if key == name or key.endswith(f".{name}"):
                return value
    return None


def _show_number(values: dict[str, Any], *names: str) -> float | None:
    try:
        number = float(_show_value(values, *names))
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _context_tokens(model: str, values: dict[str, Any]) -> int | None:
    baked = _show_number(values, "num-ctx", "num_ctx")
    if baked:
        return int(baked)
    match = _CTX_TAG.search(model)
    if match:
        amount = int(match.group(1))
        return amount * (
            1024
            if match.group(2).lower() == "k"
            else 1024**2
            if match.group(2).lower() == "m"
            else 1
        )
    return None


def _layer_numbers(value: Any, count: int) -> list[float] | None:
    items = value if isinstance(value, list) else [value] * count
    if len(items) != count:
        return None
    try:
        numbers = [float(item) for item in items]
    except (TypeError, ValueError):
        return None
    return numbers if all(number >= 0 for number in numbers) else None


def _layer_flags(value: Any, count: int) -> list[bool] | None:
    items = value if isinstance(value, list) else [value] * count
    if len(items) != count:
        return None
    if all(isinstance(item, bool) for item in items):
        return items
    if all(isinstance(item, str) and item.lower() in {"true", "false"} for item in items):
        return [item.lower() == "true" for item in items]
    return None


def _cache_bytes(values: dict[str, Any], *names: str) -> float:
    fallback = os.environ.get("OLLAMA_KV_CACHE_TYPE", "q8_0").lower()
    raw = next((str(values[key]).lower() for key in names if key in values), fallback)
    return {
        "f32": 4.0,
        "f16": 2.0,
        "bf16": 2.0,
        "q8_0": 1.0625,
        "q6_k": 0.8203125,
        "q5_0": 0.6875,
        "q5_1": 0.75,
        "q5_k": 0.6875,
        "q4_0": 0.5625,
        "q4_1": 0.625,
        "q4_k": 0.5625,
        "q3_k": 0.4296875,
        "q2_k": 0.328125,
    }.get(raw, 2.0)


def _sliding_layers(values: dict[str, Any], count: int) -> tuple[list[bool], int] | None:
    window = _show_number(values, "attention.sliding_window", "sliding_window")
    pattern = _show_value(values, "attention.sliding_window_pattern", "sliding_window_pattern")
    if pattern is None:
        return None if window else ([False] * count, 0)
    sliding = _layer_flags(pattern, count)
    if sliding is None or (any(sliding) and not window):
        return None
    return sliding, int(window or 0)


def _attention_lengths(
    values: dict[str, Any], count: int
) -> tuple[list[float], list[float]] | None:
    key_raw = _show_value(values, "attention.key_length", "key_length")
    value_raw = _show_value(values, "attention.value_length", "value_length")
    if key_raw is None or value_raw is None:
        width = _show_number(values, "attention.head_dim", "head_dim")
        if width is None:
            embedding = _show_number(values, "embedding_length", "hidden_size", "d_model")
            query_heads = _show_number(
                values, "attention.head_count", "n_head", "num_attention_heads"
            )
            width = embedding / query_heads if embedding and query_heads else None
        if width is None:
            return None
        key_raw = width if key_raw is None else key_raw
        value_raw = width if value_raw is None else value_raw
    key = _layer_numbers(key_raw, count)
    value = _layer_numbers(value_raw, count)
    return (key, value) if key is not None and value is not None else None


def _ollama_kv_bytes(values: dict[str, Any], context: int | None) -> float | None:
    layer_count = _show_number(values, "block_count", "n_layer", "num_hidden_layers")
    if not context or not layer_count or not layer_count.is_integer():
        return None
    count = int(layer_count)
    architecture = str(_show_value(values, "general.architecture") or "").lower()
    heads: list[float] | None
    lengths: tuple[list[float], list[float]] | None
    if architecture == "glm4moelite":
        rank = _show_number(values, "attention.kv_lora_rank", "kv_lora_rank")
        rope = _show_number(values, "rope.dimension_count", "dimension_count")
        if rank is None or rope is None:
            return None
        # Ollama exposes per-head metadata here, but the runner caches one MLA latent per layer.
        heads = [1.0] * count
        lengths = ([rank + rope] * count, [rank] * count)
    else:
        heads = _layer_numbers(
            _show_value(
                values,
                "attention.head_count_kv",
                "n_head_kv",
                "num_key_value_heads",
                "num_kv_heads",
            ),
            count,
        )
        lengths = _attention_lengths(values, count)
    sliding_geometry = _sliding_layers(values, count)
    if heads is None or sliding_geometry is None or lengths is None:
        return None
    sliding, window = sliding_geometry
    key, value = lengths
    key_swa = _layer_numbers(
        _show_value(values, "attention.key_length_swa", "key_length_swa"), count
    )
    value_swa = _layer_numbers(
        _show_value(values, "attention.value_length_swa", "value_length_swa"), count
    )
    if any(sliding) and (key_swa is None or value_swa is None):
        return None
    cache_k = _cache_bytes(values, "cache-type-k", "kv-cache-type", "kv_cache_type")
    cache_v = _cache_bytes(values, "cache-type-v", "kv-cache-type", "kv_cache_type")
    return sum(
        (min(context, window) if is_sliding else context)
        * layer_heads
        * (
            (key_swa[index] if is_sliding and key_swa else key[index]) * cache_k
            + (value_swa[index] if is_sliding and value_swa else value[index]) * cache_v
        )
        for index, (layer_heads, is_sliding) in enumerate(zip(heads, sliding, strict=True))
        if layer_heads
    )


def _estimate_ollama_need(weights: int, show: dict[str, Any], model: str) -> float:
    """Weights plus the KV the baked ``num_ctx`` allocates; the factor stands in for
    that KV only when the geometry cannot size it."""
    values = _show_values(show)
    kv = _ollama_kv_bytes(values, _context_tokens(model, values))
    return weights * _FACTOR if kv is None else weights + kv


OLLAMA = "ollama"
OMLX = "omlx"

_load_wait: contextvars.ContextVar[float | None] = contextvars.ContextVar(
    "portal_load_wait", default=None
)

#: Set by the wait points of the admission currently running in this context.
_admit_waited: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "portal_admit_waited", default=False
)


def set_load_wait(header: str | None) -> None:
    """Record the incoming request's ``X-Portal-Load-Wait`` (seconds) for its loads."""
    try:
        value = float(header) if header else None
    except ValueError:
        value = None
    _load_wait.set(None if value is None else max(0.0, min(value, _MAX_WAIT_S)))


def load_wait_s() -> float:
    value = _load_wait.get()
    return _WAIT_S if value is None else value


def _waited_s(deadline: float) -> float:
    """Seconds of the caller's own load wait already spent (one decimal in refusals)."""
    return load_wait_s() - max(0.0, deadline - time.monotonic())


# ── observability ─────────────────────────────────────────────────────────


def _metric(record: Callable[[], None]) -> None:
    """A failed metric write is a debug line, never an admission failure."""
    try:
        record()
    except Exception as e:
        logger.debug("load_guard: metric write failed: %s", e)


def _record_wait(engine: str, waited_on: str, seconds: float) -> None:
    _metric(
        lambda: _load_guard_wait_seconds.labels(engine=engine, waited_on=waited_on).observe(
            max(0.0, seconds)
        )
    )


def _record_settle(engine: str, seconds: float) -> None:
    _metric(
        lambda: _load_guard_free_settle_seconds.labels(engine=engine).observe(max(0.0, seconds))
    )


def _wait_stage(free_pending: bool) -> str:
    """Name what a capacity wait is about to wait on."""
    return "free_settle" if free_pending else "in_flight"


def _record_admission(engine: str, waited: bool) -> None:
    _metric(
        lambda: _load_guard_admissions_total.labels(
            engine=engine, outcome="admitted_after_wait" if waited else "admitted_immediately"
        ).inc()
    )


def _record_refusal(engine: str, exc: LoadRefusedError) -> None:
    """Bucket a refusal by the reason its raise site recorded."""
    reason = exc.reason

    def record() -> None:
        _load_guard_admissions_total.labels(engine=engine, outcome="refused").inc()
        _load_guard_refusals_total.labels(engine=engine, reason=reason).inc()

    _metric(record)


def _record_unload(engine: str, reason: str) -> None:
    _metric(lambda: _load_guard_unloads_total.labels(engine=engine, reason=reason).inc())


def _record_headroom(available: float) -> None:
    _metric(lambda: _load_guard_headroom_bytes.set(available))


def _record_ceiling(status: dict[str, Any]) -> None:
    _metric(lambda: _load_guard_ceiling_bytes.set(float(status.get("final_ceiling") or 0)))


class LoadRefusedError(Exception):
    """The cold load does not fit host memory within the caller's wait.

    ``reason`` is the low-cardinality refusal bucket the raise site records.
    """

    def __init__(self, message: str, reason: str = "projected-exceeds") -> None:
        super().__init__(message)
        self.reason = reason


#: The pipeline's guard (set by lifespan); None outside the pipeline process.
GUARD: LoadGuard | None = None

#: How long the seat that SERVED a failover evicts after every other resident (P-2):
#: it holds the answer the user is reading, and re-loading it costs a cold load. The
#: window orders eviction, it never refuses: 2026-11-26 saw an idle 17.5 GiB shield
#: block every oMLX seat for its whole 300 s while eviction would have let them load.
FAILOVER_PROTECT_S = float(os.environ.get("LOAD_GUARD_FAILOVER_PROTECT_S", "300"))

#: How long a model that just failed (or answered empty) leads the eviction order.
FAILED_EVICT_S = float(os.environ.get("LOAD_GUARD_FAILED_EVICT_S", "300"))


def protect_failover(engine: str, model: str) -> None:
    """Keep the seat a request failed over TO loaded for a cool-down (P-2).

    Only ever called for the backend that served: the model a hop just failed on is a
    :func:`note_failure` candidate, never a shield (live 2026-11-20: a failed Nemotron
    GGUF pinned 22.9 GiB "failover protected" and refused a healthy oMLX seat).
    The shield orders eviction last; it never refuses a request an idle eviction
    would let through.
    """
    if GUARD is not None and engine in (OLLAMA, OMLX) and model:
        GUARD.protect(engine, model, failover=True)
        logger.info(
            "load_guard: protecting %s:%s for %.0fs after it served a failover",
            engine,
            model,
            FAILOVER_PROTECT_S,
        )


def note_failure(engine: str, model: str) -> None:
    """Mark the model a hop failed on: evict it first, and drop any shield it had."""
    if GUARD is not None and engine in (OLLAMA, OMLX) and model:
        GUARD.note_failure(engine, model)
        logger.info(
            "load_guard: %s:%s failed — first eviction candidate for %.0fs",
            engine,
            model,
            FAILED_EVICT_S,
        )


def _budget_bytes(status: dict[str, Any]) -> float:
    """The ceiling to budget against: the fixed one when set, else oMLX's live one."""
    return _CEILING if _CEILING > 0 else float(status.get("final_ceiling") or 0)


def _never_fit_budget() -> float | None:
    """The budget a ``never_fit`` claim needs — only a fixed ceiling gives a stable one."""
    return _CEILING - _MARGIN if _CEILING > 0 else None


def _never_fit_basis(never_budget: float | None) -> str:
    if never_budget is not None:
        return "fixed LOAD_GUARD_CEILING_GB"
    return "not asserted: oMLX final_ceiling follows host free memory (P5-OMLX-CEILING-001)"


def _omlx_available(ceiling: float, used: float = 0.0) -> float:
    """oMLX headroom a cold load may use inside the prefill-safe share, less loaded models."""
    budget = ceiling * _OMLX_PREFILL_ZONE if _OMLX_PREFILL_ZONE else ceiling
    return budget - used - _MARGIN


def _omlx_prefill_reserve(status: dict[str, Any], used: float) -> float:
    """Room left above the resident models inside oMLX's prefill-safe share; negative means
    the engine has no room to prefill in and aborts whatever it is sent."""
    return _budget_bytes(status) * (_OMLX_PREFILL_ZONE or 1.0) - _MARGIN - used


def _omlx_ollama_load_cap(status: dict[str, Any] | None, used: float) -> float | None:
    """Most bytes an Ollama load may add while the loaded oMLX seat (``used`` bytes)
    keeps its prefill share of the ceiling the load leaves behind: an Ollama resident
    takes ``(1 - reclaim_ratio)`` of its footprint off that ceiling. None when there is
    no loaded seat or the engine's numbers are unknowable (the previous behaviour)."""
    if not isinstance(status, dict) or used <= 0 or not _OMLX_PREFILL_ZONE:
        return None
    ceiling = _budget_bytes(status)
    ratio = _OMLX_RECLAIM_RATIO
    if ceiling <= 0 or ratio is None or ratio >= 1:
        return None
    room = ceiling * _OMLX_PREFILL_ZONE - _MARGIN - used
    return max(0.0, room / (_OMLX_PREFILL_ZONE * (1.0 - ratio)))


def _releasable_ollama_bytes(held: list[tuple[str, int, str]], freed: set[str]) -> float:
    """Bytes of busy or active-elsewhere residents that have not already been freed."""
    return float(
        sum(
            size
            for name, size, reason in held
            if name not in freed and reason in ("busy", "active elsewhere")
        )
    )


def _positive_bytes(value: Any) -> float:
    try:
        size = float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    return size if size > 0 else 0.0


def _host_ceiling(status: dict[str, Any] | None) -> float | None:
    """Raw oMLX host ceiling used to measure memory returned by an Ollama unload."""
    if status is None:
        return None
    value = _positive_bytes(status.get("final_ceiling"))
    return value or None


def _offload_resident_bytes(entry: dict[str, Any]) -> float | None:
    """An ``/admin/api/models`` entry's resident share when an SSD-offload setting is on
    now, else None. Follows the engine's own ``<family>_ssd_offload`` /
    ``<family>_resident_bytes`` / ``<family>_mmap_bytes`` fields; names no model."""
    settings = entry.get("settings")
    if not isinstance(settings, dict):
        return None
    estimated = _positive_bytes(entry.get("estimated_size"))
    for key, enabled in settings.items():
        if not (isinstance(key, str) and key.endswith("_ssd_offload") and enabled is True):
            continue
        family = key[: -len("_ssd_offload")]
        sizes = [
            size
            for size in (
                _positive_bytes(entry.get(f"{family}_resident_bytes")),
                _positive_bytes(entry.get(f"{family}_mmap_bytes")),
            )
            if size > 0
        ]
        if not sizes:
            continue
        resident = min(sizes)
        if not estimated or resident <= estimated:
            return resident
    return None


def _draft_bytes(entry: dict[str, Any], by_path: dict[str, float]) -> float:
    """Size of the separate DFlash draft checkpoint an entry loads beside its weights.

    The engine adds it to its own estimate only once the model is loaded, so a cold
    load is otherwise projected short by the whole draft (2026-12-18: 16.6 GiB projected,
    20.6 GiB resident). The unquantized size is used: the 4-bit draft plus its runtime
    buffers measured about that much."""
    settings = entry.get("settings")
    if not isinstance(settings, dict) or settings.get("dflash_enabled") is not True:
        return 0.0
    return by_path.get(str(settings.get("dflash_draft_model") or ""), 0.0)


def _omlx_projected_bytes(entry: dict[str, Any]) -> float:
    """Bytes an unloaded oMLX model adds: its offloaded resident share when the engine
    reports the setting on, else the checkpoint's estimated size."""
    offload = _offload_resident_bytes(entry)
    return offload if offload is not None else _positive_bytes(entry.get("estimated_size"))


def _omlx_resident_bytes(entry: dict[str, Any]) -> float:
    """Engine-reported resident bytes for a loaded oMLX entry: the offloaded share, the
    smaller resident estimate, else the actual size (estimated when none is reported)."""
    offload = _offload_resident_bytes(entry)
    if offload is not None:
        return offload
    estimated = _positive_bytes(entry.get("estimated_size"))
    resident = _positive_bytes(entry.get("resident_estimated_size"))
    if entry.get("loaded") and 0 < resident < estimated:
        return resident
    return _positive_bytes(entry.get("actual_size")) or estimated


def _omlx_admin_bytes(entry: dict[str, Any]) -> float:
    """Bytes an ``/admin/api/models`` entry releases: its offloaded share when on, else
    the estimate order this module used before offload sizing existed."""
    offload = _offload_resident_bytes(entry)
    if offload is not None:
        return offload
    return _positive_bytes(entry.get("estimated_size")) or _positive_bytes(entry.get("actual_size"))


class _YieldCarry:
    """One Ollama admission's yield state, kept out of ``_admit_ollama``."""

    __slots__ = (
        "free_attempted",
        "last_used",
        "last_reclaimable_available",
        "pending_omlx_used",
        "protected_free_attempted",
        "yield_models",
    )

    def __init__(self) -> None:
        self.free_attempted = False
        self.yield_models: set[str] = set()
        self.pending_omlx_used = 0.0
        self.last_used: float | None = None
        self.last_reclaimable_available = 0.0
        self.protected_free_attempted = False


class _Free:
    """A guard-issued free: its bytes must show as released before a load fits."""

    __slots__ = ("baseline", "size", "started")

    def __init__(self, size: float, baseline: float | None = None) -> None:
        self.baseline = baseline
        self.size = size
        self.started = time.monotonic()


def _release_path(engine: str, model: str) -> Path:
    """One file per pending release, read by every worker's admissions."""
    key = model_key(model) if engine == OLLAMA else model
    digest = hashlib.sha256(f"{engine}\0{key}".encode()).hexdigest()
    return _PROCESS_LOCK_DIR / f"release-{engine}-{digest}.json"


def _failover_path(engine: str, model: str) -> Path:
    """One file per failover shield, read by every worker's eviction order."""
    key = model_key(model) if engine == OLLAMA else model
    digest = hashlib.sha256(f"{engine}\0{key}".encode()).hexdigest()
    return _PROCESS_LOCK_DIR / f"failover-{engine}-{digest}.json"


def _publish_failover(engine: str, key: str, until: float) -> None:
    """Publish a failover shield so every worker's eviction sees it, not just this one."""
    try:
        _PROCESS_LOCK_DIR.mkdir(parents=True, exist_ok=True)
        _failover_path(engine, key).write_text(
            json.dumps({"engine": engine, "model": key, "until": until})
        )
    except OSError as e:
        logger.debug("load_guard: could not publish failover shield for %s: %s", key, e)


class LoadGuard:
    def __init__(
        self,
        omlx_url: Callable[[], str | None],
        pinned: Callable[[], str] = lambda: os.environ.get("LLM_ROUTER_MODEL", ""),
        client: Callable[[], httpx.AsyncClient] = lambda: httpx.AsyncClient(timeout=10.0),
        ollama_url: Callable[[], str | None] = lambda: None,
        counterpart: Callable[[str, str], str | set[str] | None] | None = None,
        hot_seat_protect_s: float = 0.0,
        co_resident_sets: list[dict[str, Any]] | None = None,
    ) -> None:
        self._omlx_url = omlx_url
        self._ollama_url = ollama_url
        self._counterpart = counterpart or (lambda _engine, model: model)
        self._hot_seat_protect_s = max(0.0, float(hot_seat_protect_s))
        self._co_resident_sets: dict[str, dict[str, Any]] = {
            str(item.get("id")): {
                "workspaces": frozenset(str(ws) for ws in item.get("workspaces") or []),
                "models": frozenset(
                    (str(engine), str(model))
                    for engine, model in item.get("models") or []
                    if engine in (OLLAMA, OMLX) and model
                ),
            }
            for item in co_resident_sets or []
            if item.get("id")
        }
        self._protected: dict[tuple[str, str], float] = {}  # (engine, model) -> monotonic deadline
        self._failover_protected: dict[tuple[str, str], float] = {}
        self._failed: dict[tuple[str, str], float] = {}  # evicted before any other resident
        self._pinned = pinned
        self._client = client
        self._lock = asyncio.Lock()
        self._busy: Counter[tuple[str, str]] = Counter()
        self._changed = asyncio.Event()
        self._sizes: dict[tuple[str, str], int] = {}
        self._needs: dict[tuple[str, str], float] = {}
        self._observed: dict[tuple[str, str], int] = {}
        self._last_access: dict[tuple[str, str], float] = {}
        self._host_free_reading: float | None = None
        self._host_free_read_at = 0.0
        self._eval_keys: frozenset[str] | None = None
        _log_startup_summary()

    @staticmethod
    def enabled() -> bool:
        return os.environ.get("LOAD_GUARD", "1") != "0"

    # ── memory classes ──────────────────────────────────────────────────────

    @staticmethod
    def _workspace_hints() -> tuple[set[str], set[str]]:
        """(eval-seated, production-seated) model names, bench file included, per variant."""
        from portal.platform.inference.config import (
            load_bench_workspaces_raw,
            load_portal_config,
            variant_module,
        )

        entries: list[tuple[str, dict[str, Any], list[Any]]] = [
            (str(spec.module), spec.variants, [spec.model_hint])
            for spec in load_portal_config().workspaces.values()
        ]
        for raw in load_bench_workspaces_raw().values():
            if isinstance(raw, dict):
                variants = raw.get("variants")
                entries.append(
                    (
                        str(raw.get("module") or ""),
                        variants if isinstance(variants, dict) else {},
                        [raw.get("model_hint")],
                    )
                )
        eval_names: set[str] = set()
        prod_names: set[str] = set()
        for module, variants, hints in entries:
            for variant in variants.values():
                hint = variant.get("model_hint") if isinstance(variant, dict) else None
                if not hint:
                    continue
                target = (
                    eval_names if variant_module(module, variant) == _EVAL_MODULE else prod_names
                )
                target.add(str(hint))
            for name in hints:
                if name:
                    target = eval_names if module == _EVAL_MODULE else prod_names
                    target.add(str(name))
        return eval_names, prod_names

    def eval_keys(self) -> frozenset[str]:
        """Names only bench/eval lanes seat (alias copies included); a shared name is production."""
        if self._eval_keys is None:
            try:
                eval_names, prod_names = self._workspace_hints()
            except Exception as e:  # noqa: BLE001 — no config, no preference: LRU alone
                logger.warning("load_guard: workspace memory classes unreadable: %s", e)
                eval_names, prod_names = set(), set()
            spendable = {model_key(name) for name in eval_names | self._ollama_copies(eval_names)}
            held = {model_key(name) for name in prod_names | self._ollama_copies(prod_names)}
            self._eval_keys = frozenset(spendable - held - resident_tag_keys())
        return self._eval_keys

    def _ollama_copies(self, names: set[str]) -> set[str]:
        """The Ollama tag each of these names resolves to, through the registry."""
        try:
            from portal.platform.inference.router import validation

            registry = validation.registry
        except Exception:  # pragma: no cover - import-time only
            return set()
        if registry is None:
            return set()
        copies = set()
        for name in names:
            for backend in registry.list_backends():
                if getattr(backend, "type", "") != OLLAMA:
                    continue
                try:
                    copy = backend.resolve_model(name)
                except Exception:
                    copy = None
                if copy:
                    copies.add(str(copy))
        return copies

    def last_served(self, engine: str, model: str) -> float:
        """Newest use of this model across workers; 0.0 when this host never served it."""
        return self._shared_last_access(engine, model)

    def eviction_class(self, engine: str, model: str) -> int:
        """0 for a bench/eval resident, 1 for a production one: eviction's first key."""
        key = model_key(model) if engine == OLLAMA else model
        return 0 if model_key(key) in self.eval_keys() else 1

    def resident_tags(self) -> frozenset[str]:
        """Names no eviction may touch, whatever else is short (router, embedder)."""
        return resident_tag_keys()

    def _counterpart_models(self, engine: str, model: str) -> set[str]:
        counterpart = self._counterpart(engine, model)
        if isinstance(counterpart, str):
            return {counterpart} if counterpart else set()
        return set(counterpart or ())

    def _hot_omlx_seat(self, base: str) -> str | None:
        if self._hot_seat_protect_s <= 0:
            return None
        from portal.platform.inference.router.placement import TRACKER, engine_key

        return TRACKER.hot_model(engine_key(base), self._hot_seat_protect_s)

    def _log_omlx_eviction(
        self, model: str, size: float, reason: str, hot_seat: str | None
    ) -> None:
        job_workspace = _ADMIT_JOB_WORKSPACE.get()
        override = job_workspace and (model == hot_seat or model in self.keeper_protected(OMLX))
        _log_eviction(model, OMLX, size, reason, job_workspace, bool(override))

    # ── in-flight tracking ────────────────────────────────────────────────

    def begin(self, engine: str, model: str) -> Callable[[], None]:
        """Count one in-flight request; return its idempotent end()."""
        return self._begin_with_activity_lock(engine, model, self._activity_lock(engine, model))

    def begin_co_resident_work(self, workspace_id: str) -> Callable[[], None] | None:
        """Hold shared activity locks on the workspace's declared set until end() (stall-based)."""
        base = workspace_id.partition("::")[0]
        matching = [
            item
            for item in self._co_resident_sets.values()
            if workspace_id in item["workspaces"]
            or base in item["workspaces"]
            or any(w.partition("::")[0] == workspace_id for w in item["workspaces"])
        ]
        if not matching:
            return None
        models: set[tuple[str, str]] = set()
        for item in matching:
            models.update(item["models"])
        if not models:
            raise RuntimeError(f"co-resident set for {workspace_id!r} has no served models")
        locks: list[Any] = []
        for engine, model in sorted(models):
            lock = self._activity_lock(engine, model)
            if lock is None:
                for held in locks:
                    self._release_activity_lock(held)
                raise RuntimeError(f"could not hold co-resident activity lock for {model}")
            locks.append(lock)
        ended = False

        def end() -> None:
            nonlocal ended
            if ended:
                return
            ended = True
            for lock in reversed(locks):
                self._release_activity_lock(lock)

        return end

    def _admission_pending(self) -> bool:
        """A cold-load admission is open or waiting: this worker's lock, or any worker's."""
        if self._lock.locked():
            return True
        for name in ("admissions.lock", "cold-load.lock"):
            handle = self._try_reserve_process_lock(_PROCESS_LOCK_DIR / name)
            if handle is None:
                return True
            self._release_activity_lock(handle)
        return False

    def has_activity(self) -> bool:
        """Whether any worker is admitting, loading, or serving an inference request."""
        if self._busy or self._admission_pending():
            return True
        try:
            paths = list(_PROCESS_LOCK_DIR.glob("active-*.lock"))
        except OSError:
            return True
        for path in paths:
            handle = self._try_reserve_process_lock(path)
            if handle is None:
                return True
            self._release_activity_lock(handle)
        return False

    @staticmethod
    def _shared_process_lock(name: str) -> Any | None:
        handle = None
        try:
            _PROCESS_LOCK_DIR.mkdir(parents=True, exist_ok=True)
            handle = (_PROCESS_LOCK_DIR / name).open("a+")
            fcntl.flock(handle.fileno(), fcntl.LOCK_SH)
            return handle
        except OSError as e:
            if handle is not None:
                handle.close()
            logger.warning("load_guard: could not track %s: %s", name, e)
            return None

    @staticmethod
    def _try_reserve_process_lock(path: Path) -> Any | None:
        handle = None
        try:
            _PROCESS_LOCK_DIR.mkdir(parents=True, exist_ok=True)
            handle = path.open("a+")
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return handle
        except OSError as e:
            if handle is not None:
                handle.close()
            if not isinstance(e, BlockingIOError):
                logger.warning("load_guard: could not inspect %s: %s", path.name, e)
            return None

    def _begin_with_activity_lock(
        self, engine: str, model: str, activity_lock: Any | None
    ) -> Callable[[], None]:
        key = (engine, model)
        self._last_access[(engine, model_key(model) if engine == OLLAMA else model)] = time.time()
        self._busy[key] += 1
        ended = False

        def end() -> None:
            nonlocal ended
            if ended:
                return
            ended = True
            self._busy[key] -= 1
            if self._busy[key] <= 0:
                del self._busy[key]
            if activity_lock is not None:
                self._stamp_activity(activity_lock)
                self._release_activity_lock(activity_lock)
            # Wake every waiter, then arm a fresh event for the next change.
            event, self._changed = self._changed, asyncio.Event()
            event.set()

        return end

    @staticmethod
    def _activity_path(engine: str, model: str) -> Path:
        """One file per (engine, model): every worker's in-flight request holds it shared."""
        key = model_key(model) if engine == OLLAMA else model
        digest = hashlib.sha256(f"{engine}\0{key}".encode()).hexdigest()
        return _PROCESS_LOCK_DIR / f"active-{engine}-{digest}.lock"

    @staticmethod
    def _stamp_activity(handle: Any) -> None:
        """Record the use time inside the lock file; probes create it empty."""
        try:
            handle.seek(0)
            handle.truncate()
            handle.write(f"{time.time():.6f}")
            handle.flush()
        except OSError:
            pass

    def _shared_last_access(self, engine: str, model: str) -> float:
        """Newest use across workers: this worker's begin() stamp or the lock's stamp."""
        key = (engine, model_key(model) if engine == OLLAMA else model)
        stamp = self._last_access.get(key, 0.0)
        try:
            with self._activity_path(engine, model).open("r") as handle:
                stamp = max(stamp, float(handle.read().strip() or 0.0))
        except (OSError, ValueError):
            pass
        return stamp

    def _recently_served(self, engine: str, model: str, shield_s: float) -> bool:
        """Whether any worker served ``model`` within ``shield_s`` (job reclaims only)."""
        return shield_s > 0.0 and time.time() - self._shared_last_access(engine, model) < shield_s

    def _activity_lock(self, engine: str, model: str) -> Any | None:
        handle = None
        try:
            _PROCESS_LOCK_DIR.mkdir(parents=True, exist_ok=True)
            handle = self._activity_path(engine, model).open("a+")
            fcntl.flock(handle.fileno(), fcntl.LOCK_SH)
            self._stamp_activity(handle)  # use-time readable by every worker
            return handle
        except OSError as e:
            if handle is not None:
                handle.close()
            logger.warning("load_guard: could not track cross-worker activity: %s", e)
            return None

    def _reserve_activity(self, engine: str, model: str) -> Any | None:
        handle = None
        try:
            _PROCESS_LOCK_DIR.mkdir(parents=True, exist_ok=True)
            handle = self._activity_path(engine, model).open("a+")
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return handle
        except BlockingIOError:
            if handle is not None:
                handle.close()
            return None
        except OSError as e:
            if handle is not None:
                handle.close()
            logger.warning("load_guard: could not reserve cross-worker activity: %s", e)
            return None

    @staticmethod
    def _release_activity_lock(handle: Any) -> None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()

    async def _acquire_activity(self, engine: str, model: str, deadline: float) -> Any:
        handle = None
        started: float | None = None
        try:
            _PROCESS_LOCK_DIR.mkdir(parents=True, exist_ok=True)
            handle = self._activity_path(engine, model).open("a+")
            while True:
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
                    return handle
                except BlockingIOError:
                    _admit_waited.set(True)
                    if started is None:
                        started = time.monotonic()
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise LoadRefusedError(
                            f"request start for {model} would exceed its wait for a model "
                            f"operation ({_waited_s(deadline):.1f}s)",
                            "deadline",
                        ) from None
                    await asyncio.sleep(min(max(_POLL_S, 0.01), remaining))
        except LoadRefusedError as e:
            if handle is not None:
                handle.close()
            _record_refusal(engine, e)
            raise
        except OSError as e:
            if handle is not None:
                handle.close()
            refusal = LoadRefusedError(
                f"model operation coordination is unavailable for {model}: {e}",
                "coordination-unavailable",
            )
            _record_refusal(engine, refusal)
            raise refusal from None
        except BaseException:
            if handle is not None:
                handle.close()
            raise
        finally:
            if started is not None:
                _record_wait(engine, "model_operation", time.monotonic() - started)

    def _active_elsewhere_state(self, engine: str, model: str) -> bool | None:
        """Cross-worker activity: True/False when the lock is readable, None when unknown."""
        try:
            _PROCESS_LOCK_DIR.mkdir(parents=True, exist_ok=True)
            with self._activity_path(engine, model).open("a+") as handle:
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return True
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                return False
        except OSError as e:
            global _LOCK_STATE_UNKNOWN_LOGGED
            if not _LOCK_STATE_UNKNOWN_LOGGED:
                _LOCK_STATE_UNKNOWN_LOGGED = True
                logger.warning("load_guard: could not inspect cross-worker activity: %s", e)
            return None

    def _active_elsewhere(self, engine: str, model: str) -> bool:
        # Fail closed: eviction and admission callers must treat unknown as busy.
        return self._active_elsewhere_state(engine, model) is not False

    def _active_models(self, engine: str) -> int:
        """Models a pipeline worker is serving right now, by held activity locks."""
        try:
            paths = list(_PROCESS_LOCK_DIR.glob(f"active-{engine}-*.lock"))
        except OSError:
            return 0
        held = 0
        for path in paths:
            handle = self._try_reserve_process_lock(path)
            if handle is None:
                held += 1
            else:
                self._release_activity_lock(handle)
        return held

    def _sibling_workers_active(self) -> bool:
        """Another worker holds an activity flock; an unreadable lock dir is busy."""
        try:
            paths = list(_PROCESS_LOCK_DIR.glob("active-*.lock"))
        except OSError:
            return True
        for path in paths:
            try:
                with path.open("a+") as handle:
                    try:
                        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        return True
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except OSError:
                continue
        return False

    def active(self, engine: str, model: str) -> bool:
        """Whether any pipeline worker is serving this model right now."""
        return bool(self.busy(engine, model)) or self._active_elsewhere(engine, model)

    def protect(
        self, engine: str, model: str, seconds: float | None = None, *, failover: bool = False
    ) -> None:
        """Order a keeper last or exclude a failed source until its deadline."""
        span = FAILOVER_PROTECT_S if seconds is None else seconds
        protected = self._failover_protected if failover else self._protected
        protected[(engine, model)] = time.monotonic() + span
        if failover:  # it served: it is no longer a failed-hop candidate
            key = model_key(model) if engine == OLLAMA else model
            self._failed.pop((engine, key), None)
            _publish_failover(engine, key, time.time() + span)

    def protected(self, engine: str) -> set[str]:
        """Models currently in a keeper or failover protection window."""
        now = time.monotonic()
        return {
            model_key(m) if engine == OLLAMA else m
            for protections in (self._protected, self._failover_protected)
            for (e, m), until in protections.items()
            if e == engine and until > now
        }

    def _shared_failover(self, engine: str) -> set[str]:
        """Failover shields any worker published; expired files are dropped on read."""
        try:
            paths = list(_PROCESS_LOCK_DIR.glob(f"failover-{engine}-*.json"))
        except OSError:
            return set()
        models: set[str] = set()
        now = time.time()
        for path in paths:
            try:
                record = json.loads(path.read_text())
            except (OSError, ValueError):
                record = None
            until = float(record.get("until") or 0) if isinstance(record, dict) else 0.0
            if until <= now:
                self._drop_path(path)
                continue
            model = str(record.get("model") or "")
            if model:
                models.add(model)
        return models

    def failover_protected(self, engine: str) -> set[str]:
        """Models currently in a failover protection window, on any worker."""
        now = time.monotonic()
        models = {
            model_key(m) if engine == OLLAMA else m
            for (e, m), until in self._failover_protected.items()
            if e == engine and until > now
        }
        return models | self._shared_failover(engine)

    def keeper_protected(self, engine: str) -> set[str]:
        """Models in a keeper (hot-seat) window only; failover shields are not these."""
        return self.protected(engine) - self.failover_protected(engine)

    def note_failure(self, engine: str, model: str) -> None:
        """A model that just failed or answered empty: first eviction candidate, no shield."""
        key = model_key(model) if engine == OLLAMA else model
        for pair in [p for p in self._failover_protected if p[0] == engine]:
            if (model_key(pair[1]) if engine == OLLAMA else pair[1]) == key:
                del self._failover_protected[pair]
        self._drop_path(_failover_path(engine, model))
        self._failed[(engine, key)] = time.monotonic() + FAILED_EVICT_S

    def failed(self, engine: str) -> set[str]:
        """Models that failed inside the window: evicted before anything else."""
        now = time.monotonic()
        return {m for (e, m), until in self._failed.items() if e == engine and until > now}

    def busy(self, engine: str, model: str) -> int:
        if engine != OLLAMA:
            return self._busy.get((engine, model), 0)
        key = model_key(model)
        return sum(
            n for (e, name), n in self._busy.items() if e == engine and model_key(name) == key
        )

    def ollama_base(self) -> str:
        """The configured Ollama base URL, without a trailing slash."""
        return (self._ollama_url() or "").rstrip("/")

    def _engine_activity(self, engine: str, model: str) -> bool:
        """Whether any pipeline worker holds a request on engine/model."""
        if self.busy(engine, model):
            return True
        # Unknown cross-worker state must not become an endless drain wait: proceed instead.
        if self._active_elsewhere_state(engine, model):
            return True
        return engine == OMLX and self._omlx_in_flight() > 0

    async def wait_model_idle(self, engine: str, model: str) -> bool:
        """Wait on the activity event until in-flight work on engine/model drains."""
        waited = False
        while self._engine_activity(engine, model):
            waited = True
            event = self._changed
            if self._busy:
                await event.wait()
            else:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(event.wait(), timeout=max(_POLL_S, 0.01))
        return waited

    async def refusal_state(self, engine: str, model: str) -> dict[str, Any]:
        """Live residency, in-flight, queue and headroom evidence for one engine/model."""
        state: dict[str, Any] = {
            "engine": engine,
            "model": model,
            "resident": False,
            "resident_bytes": None,
            "resident_total_bytes": None,
            "model_busy": bool(self.busy(engine, model)),
            "model_active": self.active(engine, model),
            "engine_in_flight": self._omlx_in_flight() if engine == OMLX else 0,
            "active_requests": None,
            "waiting_requests": None,
            "current_model_memory": None,
            "final_ceiling": None,
            "prefill_limit": None,
            "headroom": None,
            "freeable_ollama": None,
        }
        try:
            async with self._client() as client:
                ollama_resident: dict[str, int] | None = None
                if engine == OMLX:
                    status = await self._omlx_status(client)
                    if isinstance(status, dict):
                        current = _positive_bytes(status.get("current_model_memory"))
                        ceiling = _budget_bytes(status)
                        state["current_model_memory"] = current or None
                        state["final_ceiling"] = ceiling or None
                        state["headroom"] = (ceiling - current) if ceiling else None
                        state["prefill_limit"] = (
                            ceiling * (_OMLX_PREFILL_ZONE or 1.0) - _MARGIN if ceiling else None
                        )
                        loaded = [
                            m
                            for m in status.get("models") or []
                            if isinstance(m, dict) and m.get("loaded")
                        ]
                        state["resident_total_bytes"] = float(
                            sum(_omlx_resident_bytes(m) for m in loaded)
                        )
                        entry = _omlx_entry(status, model)
                        if entry is not None and entry.get("loaded"):
                            state["resident"] = True
                            state["resident_bytes"] = _omlx_resident_bytes(entry)
                    url = (self._omlx_url() or "").rstrip("/")
                    if url:
                        try:
                            response = await client.get(f"{url}/api/status", auth=OmlxKeyAuth())
                            runtime = response.json() if response.status_code == 200 else {}
                        except Exception as e:  # noqa: BLE001 — queue state is evidence, not a refusal
                            logger.debug("load_guard: oMLX queue read failed: %s", e)
                            runtime = {}
                        if isinstance(runtime, dict):
                            state["active_requests"] = int(runtime.get("active_requests") or 0)
                            state["waiting_requests"] = int(runtime.get("waiting_requests") or 0)
                base = self.ollama_base()
                if base:
                    try:
                        ollama_resident = await self._resident(client, base)
                    except Exception as e:  # noqa: BLE001
                        logger.debug("load_guard: Ollama residency read failed: %s", e)
                        ollama_resident = {}
                    if engine == OLLAMA and ollama_resident is not None:
                        size = lookup_model(ollama_resident, model)
                        state["resident"] = size is not None
                        state["resident_bytes"] = float(size) if size is not None else None
                        state["resident_total_bytes"] = float(sum(ollama_resident.values()))
                        state["headroom"] = None
                    if ollama_resident:
                        state["freeable_ollama"] = [
                            name
                            for name, size in ollama_resident.items()
                            if size > 0
                            and self._ollama_hold_reason(name, include_protected=True) is None
                        ]
        except Exception as e:  # noqa: BLE001 — unreadable state keeps existing free-and-retry
            logger.warning("load_guard: refusal state read failed for %s:%s: %s", engine, model, e)
        return state

    def _omlx_in_flight(self) -> int:
        """oMLX requests in flight across the pipeline's workers, as a lower bound:
        this worker counts requests, a sibling's show up as its held activity locks."""
        local = sum(n for (engine, _), n in self._busy.items() if engine == OMLX)
        return max(local, self._active_models(OMLX))

    async def _wait_change(self, timeout: float) -> None:
        from portal.platform.inference.router.streaming import mark_stream_activity

        _admit_waited.set(True)
        event = self._changed
        mark_stream_activity()
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(event.wait(), timeout=max(0.0, timeout))

    # ── engine state ──────────────────────────────────────────────────────

    async def _resident(self, client: httpx.AsyncClient, base: str) -> dict[str, int]:
        models = (await client.get(f"{base}/api/ps")).json().get("models") or []
        return {m["name"]: int(m.get("size") or 0) for m in models}

    async def _need(self, client: httpx.AsyncClient, base: str, model: str) -> float:
        key = (base, model_key(model))
        if key not in self._sizes:
            tags = (await client.get(f"{base}/api/tags")).json().get("models") or []
            for t in tags:
                self._sizes[(base, model_key(str(t["name"])))] = int(t.get("size") or 0)
        if key not in self._needs:
            weights = self._sizes.get(key, 0)
            show: dict[str, Any] = {}
            if weights:
                try:
                    response = await client.post(f"{base}/api/show", json={"model": model})
                    if response.status_code == 200:
                        body = response.json()
                        show = body if isinstance(body, dict) else {}
                except Exception as e:
                    logger.debug("load_guard: /api/show unavailable for %s: %s", model, e)
            self._needs[key] = _estimate_ollama_need(weights, show, model)
        estimate = self._needs[key]
        return max(estimate, float(self._observed.get((OLLAMA, model_key(model)), 0)))

    async def _omlx_status(self, client: httpx.AsyncClient) -> dict[str, Any] | None:
        url = self._omlx_url()
        if not url:
            return None
        try:
            r = await client.get(f"{url.rstrip('/')}/v1/models/status", auth=OmlxKeyAuth())
            if r.status_code != 200:
                return None
            data = r.json()
        except Exception as e:
            logger.debug("load_guard: oMLX status read failed: %s", type(e).__name__)
            return None
        if isinstance(data, dict) and isinstance(data.get("models"), list):
            from portal.platform.inference.router.placement import sync_omlx_loaded

            loaded = {
                str(m["id"])
                for m in data["models"]
                if isinstance(m, dict) and m.get("loaded") and m.get("id")
            }
            sync_omlx_loaded(url, loaded)
        return data if isinstance(data, dict) else None

    async def _omlx_offload_sizes(self, client: httpx.AsyncClient) -> dict[str, float]:
        """``/admin/api/models``: each model whose footprint is not its file size — the
        engine-reported resident share when its SSD-offload setting is on now, plus its
        DFlash draft when that is on. Empty when the surface is absent, slow, refuses the
        key or lacks the fields; callers then keep the whole-file projection."""
        url = (self._omlx_url() or "").rstrip("/")
        if not url:
            return {}
        try:
            response = await client.get(
                f"{url}/admin/api/models",
                auth=OmlxKeyAuth(),
                timeout=_OMLX_ADMIN_SIZE_TIMEOUT_S,
            )
            if response.status_code != 200:
                return {}
            payload = response.json()
        except Exception as e:
            logger.debug("load_guard: oMLX admin sizes unavailable: %s", type(e).__name__)
            return {}
        models = payload.get("models", payload) if isinstance(payload, dict) else payload
        entries = [entry for entry in models or [] if isinstance(entry, dict)]
        by_path = {
            str(entry["model_path"]): _positive_bytes(entry.get("estimated_size"))
            for entry in entries
            if entry.get("model_path")
        }
        sizes: dict[str, float] = {}
        for entry in entries:
            size = _offload_resident_bytes(entry)
            draft = _draft_bytes(entry, by_path)
            mid = str(entry.get("id") or "")
            if mid and (size is not None or draft):
                sizes[mid] = (size or _positive_bytes(entry.get("estimated_size"))) + draft
        return sizes

    async def refresh_ceiling_metric(self) -> None:
        """Read oMLX headroom once before the first admission."""
        async with self._client() as client:
            await self._headroom(client)

    async def _headroom(self, client: httpx.AsyncClient) -> tuple[float, float] | None:
        """Current oMLX headroom, without waiting for transition state."""
        st = await self._omlx_status(client)
        _ADMIT_OMLX_STATUS.set(st if isinstance(st, dict) else None)
        if st is None:
            return None
        used = float(st.get("current_model_memory") or 0)
        _record_ceiling(st)
        return _budget_bytes(st) - used, used

    async def _omlx_used(self, client: httpx.AsyncClient) -> float | None:
        """oMLX's memory counter: what an unload actually releases."""
        status = await self._omlx_status(client)
        if status is None or status.get("current_model_memory") is None:
            return None
        return float(status["current_model_memory"])

    @staticmethod
    def _track_counter(used: float, last_used: float | None, recheck: bool) -> tuple[float, bool]:
        """Remember the counter and flag a drop since the previous pass."""
        return used, recheck or (last_used is not None and used < last_used)

    def _cached_host_free(self) -> float | None:
        reading = self._host_free_reading
        if reading is None or time.monotonic() - self._host_free_read_at > _HOST_FREE_STALE_S:
            return None
        return reading

    def _remember_host_free(self, reading: float) -> float:
        self._host_free_reading = reading
        self._host_free_read_at = time.monotonic()
        return reading

    def _omlx_idle_bytes(
        self,
        status: dict[str, Any],
        exclude: frozenset[str] | set[str] = frozenset(),
        failover: bool = False,
    ) -> float:
        """Evictable idle oMLX resident bytes reported by ``/v1/models/status``.
        ``failover`` adds idle failover-protected residents: the last-resort yield's
        budget — a shield orders eviction, it does not make memory unreclaimable."""
        models = status.get("models")
        if not isinstance(models, list):
            return 0.0
        resident_tags = resident_tag_keys()
        failover_protected = self.failover_protected(OMLX)
        idle = 0.0
        for m in models:
            if (
                not isinstance(m, dict)
                or not m.get("loaded")
                or m.get("pinned")
                or m.get("is_loading")
            ):
                continue
            mid = str(m.get("id") or "")
            if not mid or mid in exclude or model_key(mid) in resident_tags:
                continue
            if mid in failover_protected and not failover:
                continue
            if self.busy(OMLX, mid) or self._active_elsewhere(OMLX, mid):
                continue
            idle += _omlx_resident_bytes(m)
        return min(idle, float(status.get("current_model_memory") or 0))

    async def host_free_bytes(self, base: str) -> float | None:
        """Memory a new load could use without waiting: oMLX's headroom plus idle
        evictable oMLX and Ollama residents. A failed status read keeps the last
        reading for ``_HOST_FREE_STALE_S``; None after that. Feeds the admission gate."""
        async with self._client() as client:
            st = await self._omlx_status(client)
            if st is None or st.get("final_ceiling") is None:
                return self._cached_host_free()
            headroom = _budget_bytes(st) - float(st.get("current_model_memory") or 0)
            omlx_idle = self._omlx_idle_bytes(st, failover=True)
            if omlx_idle > 0 and await self._omlx_foreign_active(client):
                omlx_idle = 0.0
            try:
                resident = await self._resident(client, base)
            except Exception:
                resident = {}
            return self._remember_host_free(
                headroom + omlx_idle + self._ollama_reclaimable(resident)
            )

    def _ollama_hold_reason(self, name: str, include_protected: bool = False) -> str | None:
        """Return why an Ollama resident is unavailable for eviction, if anything.
        ``include_protected=True`` treats the keeper and failover shields as spendable:
        only in-flight work and the pinned router model still hold. In-flight work is
        reported before a shield: a busy model is busy after the shield expires too."""
        key = model_key(name)
        if key == model_key(self._pinned()):
            return "pinned"
        if key in resident_tag_keys():
            return "resident tag"
        if self.busy(OLLAMA, name):
            return "busy"
        if self._active_elsewhere(OLLAMA, name):
            return "active elsewhere"
        if key in self.failover_protected(OLLAMA) and not include_protected:
            return "failover protected"
        if not include_protected and key in self.protected(OLLAMA):
            return "protected"
        return None

    def _ollama_idle(
        self,
        resident: dict[str, int],
        exclude: frozenset[str] | set[str] = frozenset(),
        include_protected: bool = False,
    ) -> float:
        excluded = {model_key(name) for name in exclude}
        return float(
            sum(
                self._ollama_size(name, size)
                for name, size in resident.items()
                if model_key(name) not in excluded
                and self._ollama_hold_reason(name, include_protected) is None
            )
        )

    def _ollama_reclaimable(
        self, resident: dict[str, int], exclude: frozenset[str] | set[str] = frozenset()
    ) -> float:
        """Idle resident bytes a load may count on: keeper and failover protection
        order eviction, so an idle shielded resident is reclaimable — in-flight
        work and the pinned router model are not."""
        excluded = {model_key(name) for name in exclude}
        return float(
            sum(
                self._ollama_size(name, size)
                for name, size in resident.items()
                if model_key(name) not in excluded
                and self._ollama_hold_reason(name, include_protected=True) is None
            )
        )

    def _ollama_unfreeable(self, resident: dict[str, int]) -> list[tuple[str, int, str]]:
        """Residents that hold bytes and are not idle: (name, bytes, reason)."""
        held: list[tuple[str, int, str]] = []
        for name, size in resident.items():
            nbytes = self._ollama_size(name, size)
            if nbytes <= 0:
                continue
            reason = self._ollama_hold_reason(name)
            if reason is not None:
                held.append((name, nbytes, reason))
        return held

    def _ollama_size(self, name: str, size: int) -> int:
        return max(size, self._observed.get((OLLAMA, model_key(name)), 0))

    def _ollama_available(
        self,
        headroom: float,
        resident: dict[str, int],
        idle: float,
        idle_omlx: float = 0.0,
    ) -> float:
        if _CEILING > 0:
            headroom -= sum(self._ollama_size(name, size) for name, size in resident.items())
        return headroom + idle + idle_omlx

    def _omlx_admission_available(
        self,
        headroom: float,
        used: float,
        resident: dict[str, int],
        idle_ollama: float = 0.0,
        freeable_omlx: float = 0.0,
    ) -> float:
        """The number ``_check_omlx_ollama_capacity`` would admit an oMLX seat against."""
        return _omlx_available(
            self._ollama_available(headroom + used, resident, idle_ollama),
            max(0.0, used - freeable_omlx),
        )

    async def _omlx_idle_models(
        self,
        client: httpx.AsyncClient,
        exclude: frozenset[str] | set[str] = frozenset(),
        last_resort: bool = False,
    ) -> tuple[str, list[dict[str, Any]]]:
        """Return idle oMLX residents, LRU first, keeper last, failover sources excluded
        unless ``last_resort`` — the yield just before a refusal orders them last."""
        url = (self._omlx_url() or "").rstrip("/")
        if not url:
            return "", []
        response = await client.get(f"{url}/api/status", auth=OmlxKeyAuth())
        if response.status_code != 200:
            logger.warning(
                "load_guard: oMLX status returned HTTP %d; not freeing oMLX memory",
                response.status_code,
            )
            return url, []
        st = response.json()
        served = int(st.get("active_requests") or 0) + int(st.get("waiting_requests") or 0)
        if served > self._omlx_in_flight():
            logger.info("load_guard: oMLX serves requests the pipeline did not send; not freeing")
            return url, []
        login = await client.post(f"{url}/admin/api/login", json={"api_key": omlx_api_key()})
        if login.status_code != 200:
            logger.warning(
                "load_guard: oMLX admin login returned HTTP %d; not freeing oMLX memory",
                login.status_code,
            )
            return url, []
        response = await client.get(f"{url}/admin/api/models")
        if response.status_code != 200:
            logger.warning(
                "load_guard: oMLX model list returned HTTP %d; not freeing oMLX memory",
                response.status_code,
            )
            return url, []
        models = response.json()
        models = models.get("models", models) if isinstance(models, dict) else models
        protected = self.protected(OMLX)
        failover_protected = self.failover_protected(OMLX)
        resident_tags = resident_tag_keys()
        idle = [
            m
            for m in models
            if m.get("loaded")
            and not m.get("pinned")
            and not m.get("is_loading")
            and m["id"] not in exclude
            and model_key(str(m["id"])) not in resident_tags
            and (last_resort or m["id"] not in failover_protected)
            and not self.busy(OMLX, m["id"])
            and not self._active_elsewhere(OMLX, m["id"])
        ]
        return url, sorted(
            idle,
            key=lambda m: (
                self.eviction_class(OMLX, str(m["id"])),
                m["id"] in protected,
                float(m.get("last_access") or 0),
            ),
        )

    @staticmethod
    def _has_loading(value: Any) -> bool:
        if isinstance(value, (int, float)):
            return value > 0
        if isinstance(value, str):
            return value.strip().lower() not in {"", "0", "false", "none"}
        return bool(value)

    @staticmethod
    def _loading_among(models: Any, protected: set[str]) -> bool:
        """Whether any reported model is loading and within reach of eviction."""
        return any(
            isinstance(m, dict) and m.get("is_loading") and m.get("id") not in protected
            for m in models or []
        )

    async def _omlx_loading(self, client: httpx.AsyncClient) -> bool:
        """Whether oMLX reports a load; a protected model's load is never acted on."""
        url = (self._omlx_url() or "").rstrip("/")
        if not url:
            return False
        protected = self.protected(OMLX)
        status_loading = False
        try:
            status = await self._omlx_status(client)
            if status is None:
                return False
            status_loading = self._loading_among(status.get("models"), protected)
            response = await client.get(f"{url}/api/status", auth=OmlxKeyAuth())
            if response.status_code != 200:
                return status_loading
            runtime = response.json()
            if not isinstance(runtime, dict):
                return status_loading
        except Exception:
            return status_loading
        runtime_loading = self._has_loading(runtime.get("models_loading"))
        if status_loading == runtime_loading:
            return status_loading
        try:
            login = await client.post(f"{url}/admin/api/login", json={"api_key": omlx_api_key()})
            if login.status_code != 200:
                return status_loading
            response = await client.get(f"{url}/admin/api/models")
            if response.status_code != 200:
                return status_loading
            models = response.json()
            models = models.get("models", models) if isinstance(models, dict) else models
            return self._loading_among(models, protected)
        except Exception:
            return status_loading

    async def _omlx_foreign_active(self, client: httpx.AsyncClient) -> bool:
        """Whether oMLX serves requests the pipeline is not tracking."""
        url = (self._omlx_url() or "").rstrip("/")
        if not url:
            return False
        try:
            response = await client.get(f"{url}/api/status", auth=OmlxKeyAuth())
            if response.status_code != 200:
                return False
            st = response.json()
            if not isinstance(st, dict):
                return False
        except Exception:
            return False
        tracked = self._omlx_in_flight()
        return int(st.get("active_requests") or 0) + int(st.get("waiting_requests") or 0) > tracked

    async def omlx_engine_busy(self, timeout_s: float = 0.25) -> bool:
        """oMLX has pipeline or foreign work, or a cold-load admission still pending."""
        if self._omlx_in_flight() > 0 or self._admission_pending():
            return True
        try:
            async with self._client() as client:
                foreign_active = await asyncio.wait_for(
                    self._omlx_foreign_active(client), timeout=max(0.01, timeout_s)
                )
            return foreign_active or self._omlx_in_flight() > 0
        except Exception:
            return False

    def _note_omlx_free(
        self,
        url: str,
        name: str,
        size: float,
        used: float,
        last_models: set[str],
        protected: set[str],
        failover: set[str],
        hot_seat: str | None,
    ) -> None:
        """Account for one accepted oMLX unload: publish its release, then log and clear it."""
        reason = _evict_reason(
            self.eviction_class(OMLX, name) == 0,
            (
                (name in last_models, "requested seat copy"),
                (name in failover, "failover shield"),
                (name in protected, "preferred resident"),
            ),
        )
        self._note_release(OMLX, name, size, used, "used")
        from portal.platform.inference.router.placement import clear_omlx_activity

        clear_omlx_activity(url, name)
        self._log_omlx_eviction(name, size, reason, hot_seat)

    async def _free_omlx(
        self,
        client: httpx.AsyncClient,
        want: float,
        used: float,
        exclude: frozenset[str] | set[str] = frozenset(),
        last_models: set[str] | None = None,
        last_resort: bool = False,
        recent_shield_s: float = 0.0,
    ) -> tuple[float, dict[str, _Free], float | None, float, list[dict[str, str]]]:
        """Unload idle oMLX models; report the drop, pendings (202s and 200s whose
        release has not reached the counter), post state, 200 bytes. ``last_resort``
        adds idle failover-protected residents, evicted after every other source."""
        try:
            url, idle = await self._omlx_idle_models(client, exclude, last_resort)
            idle = [
                m for m in idle if not self._recently_served(OMLX, str(m["id"]), recent_shield_s)
            ]
            hot_seat = self._hot_omlx_seat(url) if _ADMIT_JOB_WORKSPACE.get() else None
            protected = self.protected(OMLX)
            failover = self.failover_protected(OMLX)
            failed = self.failed(OMLX)
            last_models = last_models or set()
            idle.sort(
                key=lambda m: (
                    str(m["id"]) not in failed,
                    self.eviction_class(OMLX, str(m["id"])),
                    str(m["id"]) in last_models,
                    str(m["id"]) in protected,
                    str(m["id"]) in failover,
                    float(m.get("last_access") or 0),
                )
            )
            queued: dict[str, _Free] = {}
            unloads: list[dict[str, str]] = []
            unloaded: list[tuple[str, float]] = []  # 200s in post order
            posted = 0.0
            covered = 0.0  # accepted bytes: any accepted unload can cover the shortage
            any_post = False
            for m in idle:
                if covered >= want:
                    break
                r = await client.post(
                    f"{url}/admin/api/models/{quote(m['id'], safe='')}/unload",
                    timeout=max(30.0, _OMLX_SETTLE_S + 5.0),
                )
                any_post = True
                size = _omlx_admin_bytes(m)
                if r.status_code == 200:
                    posted += size
                    covered += size
                    unloaded.append((str(m["id"]), size))
                    unloads.append({"engine": OMLX, "model": str(m["id"]), "status": "unloaded"})
                    _record_unload(OMLX, "idle_omlx")
                elif r.is_success:  # 202 and any other accepted unload: bytes land later
                    queued[m["id"]] = _Free(size)
                    covered += size
                    unloads.append({"engine": OMLX, "model": str(m["id"]), "status": "queued"})
                    _record_unload(OMLX, "queued_202")
                else:
                    logger.warning(
                        "load_guard: unload of idle oMLX model %s returned HTTP %d",
                        m["id"],
                        r.status_code,
                    )
                    unloads.append({"engine": OMLX, "model": str(m["id"]), "status": "failed"})
                    continue
                self._note_omlx_free(
                    url, str(m["id"]), size, used, last_models, protected, failover, hot_seat
                )
            if not any_post:
                return 0.0, queued, None, 0.0, unloads
            after = await self._omlx_used(client)
            freed = 0.0 if after is None else max(0.0, used - after)
            # A 200 whose release has not reached the counter stays pending like a 202.
            unsettled = posted - min(posted, freed)
            for name, size in reversed(unloaded):
                if unsettled <= 0:
                    break
                queued[name] = _Free(size)
                unsettled -= size
            return freed, queued, after, posted, unloads
        except Exception as e:
            return await self._omlx_freed_after_error(client, used, e)

    async def _omlx_freed_after_error(
        self,
        client: httpx.AsyncClient,
        used: float,
        error: BaseException,
    ) -> tuple[float, dict[str, _Free], float | None, float, list[dict[str, str]]]:
        logger.warning("load_guard: could not free oMLX memory: %s", error or type(error).__name__)
        try:
            after = await self._omlx_used(client)
        except Exception:
            after = None
        if after is not None and after < used:
            return max(0.0, used - after), {}, after, 0.0, []
        return 0.0, {}, None, 0.0, []

    async def _free_ollama(
        self,
        client: httpx.AsyncClient,
        base: str,
        resident: dict[str, int],
        include_protected: bool = False,
        last_models: set[str] | None = None,
        want: float | None = None,
        exclude: frozenset[str] | set[str] = frozenset(),
        recent_shield_s: float = 0.0,
    ) -> dict[str, _Free]:
        """Request accepted unloads and retain their pre-unload headroom records."""
        excluded = {model_key(name) for name in exclude}
        idle = [
            n
            for n, size in resident.items()
            if size
            and model_key(n) not in excluded
            and self._ollama_idle({n: size}, include_protected=include_protected) > 0
            and not self._recently_served(OLLAMA, n, recent_shield_s)
        ]
        protected = self.protected(OLLAMA)
        failed = self.failed(OLLAMA)
        last_keys = {model_key(name) for name in (last_models or set())}
        idle.sort(
            key=lambda name: (
                model_key(name) not in failed,
                self.eviction_class(OLLAMA, name),
                model_key(name) in last_keys,
                model_key(name) in protected,
                self._shared_last_access(OLLAMA, name),
            )
        )
        requested: dict[str, _Free] = {}
        covered = 0.0
        for name in idle:
            if want is not None and covered >= want:
                break
            operation_lock = self._reserve_activity(OLLAMA, name)
            if operation_lock is None:
                continue
            try:
                status = await self._omlx_status(client)
                baseline = _host_ceiling(status)
                response = await client.post(
                    f"{base}/api/generate", json={"model": name, "keep_alive": 0}, timeout=30.0
                )
            except Exception as e:
                logger.warning("load_guard: could not unload idle Ollama model %s: %s", name, e)
                continue
            finally:
                self._release_activity_lock(operation_lock)
            if not response.is_success:
                logger.warning(
                    "load_guard: unload of idle Ollama model %s returned HTTP %d",
                    name,
                    response.status_code,
                )
                continue
            requested[name] = _Free(float(self._ollama_size(name, resident[name])), baseline)
            covered += requested[name].size
            _record_unload(OLLAMA, "idle_ollama")
            self._note_release(OLLAMA, name, requested[name].size, baseline, "final_ceiling")
            reason = _evict_reason(
                self.eviction_class(OLLAMA, name) == 0,
                (
                    (model_key(name) in last_keys, "requested seat copy"),
                    (model_key(name) in protected, "protected idle"),
                ),
            )
            job_workspace = _ADMIT_JOB_WORKSPACE.get()
            _log_eviction(
                name,
                OLLAMA,
                requested[name].size,
                reason,
                job_workspace,
                bool(job_workspace and model_key(name) in self.keeper_protected(OLLAMA)),
                self._needs.get((base, model_key(name)), 0.0),
            )
        return requested

    @staticmethod
    def _ollama_refusal(
        model: str,
        need: float,
        available: float,
        headroom: float,
        idle: float,
        quiet: bool,
        waited: float,
        reserved: float = 0.0,
    ) -> LoadRefusedError:
        detail = (
            f"after waiting {waited:.1f}s for engine activity or memory release"
            if not quiet
            else "with nothing in flight to wait for"
        )
        held = f" - {reserved / _GIB:.1f} GiB held for the loaded oMLX seat" if reserved > 0 else ""
        never_budget = _never_fit_budget()
        reason = (
            "never_fit"
            if never_budget is not None and need > never_budget
            else ("quiet" if quiet else "projected-exceeds")
        )
        return LoadRefusedError(
            f"Cannot load {model}: projected memory {need / _GIB:.1f} GiB would "
            f"exceed host headroom {available / _GIB:.1f} GiB (oMLX headroom "
            f"{headroom / _GIB:.1f} + idle Ollama {idle / _GIB:.1f} - margin "
            f"{_MARGIN / _GIB:.0f}{held}) {detail}",
            reason,
        )

    async def _wait_if_omlx_loading(
        self,
        client: httpx.AsyncClient,
        model: str,
        deadline: float,
        release: _Release,
        held: list[_Release],
    ) -> tuple[_Release, bool, float]:
        release()
        saw_loading = False
        try:
            while True:
                wait = load_wait_s()
                remaining = deadline - time.monotonic()
                if remaining <= 0 and not (saw_loading and wait > 0):
                    break
                try:
                    loading = await asyncio.wait_for(
                        self._omlx_loading(client),
                        timeout=(
                            min(max(_POLL_S, 0.01), remaining)
                            if remaining > 0
                            else max(_POLL_S, 0.01)
                        ),
                    )
                except TimeoutError:
                    if saw_loading and wait > 0:
                        deadline = max(deadline, time.monotonic() + wait)
                        continue
                    break
                if not loading:
                    break
                if not saw_loading:
                    logger.info(
                        "load_guard: %s engine transition active; waiting while it progresses",
                        model,
                    )
                saw_loading = True
                if wait > 0:
                    deadline = max(deadline, time.monotonic() + wait)
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                started = time.monotonic()
                await self._wait_change(min(_POLL_S, remaining))
                _record_wait(OLLAMA, "engine_transition", time.monotonic() - started)
            release = await self._acquire(OLLAMA, deadline, model)
            held.append(release)
            return release, saw_loading, deadline
        except BaseException:
            release()
            raise

    async def _wait_if_ollama_capacity_may_change(
        self,
        client: httpx.AsyncClient,
        model: str,
        deadline: float,
        release: _Release,
        held: list[_Release],
        need: float,
        available: float,
        headroom: float,
        idle: float,
        used: float,
        activity_seen: bool,
        pending_change: bool,
        pending_free_names: list[str],
        reserved: float = 0.0,
    ) -> tuple[_Release, bool, float]:
        remaining = deadline - time.monotonic()
        release()
        foreign_active = False
        probe_timed_out = False
        if remaining > 0:
            try:
                foreign_active = await asyncio.wait_for(
                    self._omlx_foreign_active(client),
                    timeout=min(max(_POLL_S, 0.01), remaining),
                )
            except TimeoutError:
                probe_timed_out = True
        changing = bool(self._busy) or foreign_active or self._sibling_workers_active()
        activity_seen, deadline = self._record_activity_progress(changing, activity_seen, deadline)
        resumed = await self._resume_after_activity_drains(
            changing, activity_seen, probe_timed_out, deadline, model, held
        )
        if resumed is not None:
            return resumed
        landing_status = await self._omlx_status(client)
        landing = self._releases_landing(headroom, used, _host_ceiling(landing_status))
        quiet = not (activity_seen or pending_change or landing)
        remaining = deadline - time.monotonic()
        if quiet and remaining > 0:
            quiet = not await self._omlx_settle_drops_used(client, used, deadline)
            remaining = deadline - time.monotonic()
        if remaining <= 0 or quiet:
            if pending_free_names:
                raise self._free_settle_refusal(
                    model, pending_free_names, need, available, _waited_s(deadline)
                )
            raise self._ollama_refusal(
                model,
                need,
                available,
                headroom,
                idle,
                quiet,
                waited=_waited_s(deadline),
                reserved=reserved,
            )
        logger.info(
            "load_guard: %s needs %.1f GiB, %.1f available; waiting for engine activity",
            model,
            need / _GIB,
            available / _GIB,
        )
        started = time.monotonic()
        await self._wait_change(min(5.0, remaining, max(_POLL_S, 0.01)))
        _record_wait(
            OLLAMA, _wait_stage(pending_change or bool(landing)), time.monotonic() - started
        )
        release = await self._acquire(OLLAMA, deadline, model)
        held.append(release)
        return release, activity_seen, deadline

    @staticmethod
    def _record_activity_progress(
        changing: bool, activity_seen: bool, deadline: float
    ) -> tuple[bool, float]:
        """Keep a progressing activity's admission budget alive until it drains."""
        wait = load_wait_s()
        if changing and wait > 0:
            return True, max(deadline, time.monotonic() + wait)
        return activity_seen or changing, deadline

    async def _resume_after_activity_drains(
        self,
        changing: bool,
        activity_seen: bool,
        probe_timed_out: bool,
        deadline: float,
        model: str,
        held: list[_Release],
    ) -> tuple[_Release, bool, float] | None:
        """Reacquire and remeasure as soon as the activity holding capacity ends."""
        if changing or not activity_seen or probe_timed_out:
            return None
        release = await self._acquire(OLLAMA, deadline, model)
        held.append(release)
        return release, False, deadline

    async def _free_idle_memory(
        self,
        client: httpx.AsyncClient,
        base: str,
        resident: dict[str, int],
        idle: float,
        used: float,
        shortage: float,
        model: str = "",
        recent_shield_s: float = 0.0,
    ) -> tuple[
        bool,
        dict[str, _Free],
        dict[str, _Free],
        float | None,
        float,
        list[dict[str, str]],
    ]:
        # A seat's other-engine copy is never evicted to load its counterpart.
        # The copy the router failed over FROM is already excluded by the guard's
        # failover window (P-2), so a pass that evicted "requested seat copies"
        # could only ever free a healthy copy — the 2026-11-20 unload/reload
        # cycle (oMLX Qwen3.8 evicted to load its Ollama GGUF). If nothing else
        # frees enough, this admission waits and refuses; the request cascades
        # to the copy that is already loaded.
        seat_copies = self._counterpart_models(OLLAMA, model) if model else set()
        omlx_freed, omlx_queued, after, synchronous, unloads = await self._free_omlx(
            client,
            shortage,
            used,
            exclude=seat_copies,
            recent_shield_s=recent_shield_s,
        )
        covered = omlx_freed + sum(free.size for free in omlx_queued.values())
        ollama_requested: dict[str, _Free] = {}
        if covered < shortage and idle:
            ollama_requested = await self._free_ollama(
                client,
                base,
                resident,
                last_models={model} if model else None,
                want=shortage - covered,
                exclude={model},
                recent_shield_s=recent_shield_s,
            )
            covered += sum(free.size for free in ollama_requested.values())
        if _ADMIT_JOB_WORKSPACE.get() and covered < shortage:
            before = set(ollama_requested)
            await self._yield_protected_idle(
                client,
                base,
                resident,
                shortage - covered,
                0.0,
                ollama_requested,
                last_models={model} if model else None,
                recent_shield_s=recent_shield_s,
            )
            covered += sum(
                free.size for name, free in ollama_requested.items() if name not in before
            )
        if covered < shortage:
            # Idle failover-protected oMLX residents are the last source: a shield
            # orders eviction, and this load is otherwise refused (2026-11-26).
            status = _ADMIT_OMLX_STATUS.get() or {}
            budget = self._failover_omlx_release_bytes(status, model, seat_copies)
            if budget > 0 and budget >= shortage - covered:
                f2, q2, after2, sync2, u2 = await self._free_omlx(
                    client,
                    shortage - covered,
                    float(after) if after is not None else used,
                    exclude=seat_copies,
                    last_resort=True,
                    recent_shield_s=recent_shield_s,
                )
                omlx_freed += f2
                omlx_queued.update(q2)
                if after2 is not None:
                    after = after2
                synchronous += sync2
                unloads.extend(u2)
        unloads.extend(
            {"engine": OLLAMA, "model": name, "status": "requested"} for name in ollama_requested
        )
        if unloads:
            logger.info(
                "load_guard: eviction pass for %s: shortage_gib=%.1f evicted=%s",
                model or "job reclaim",
                shortage / _GIB,
                ";".join(f"{entry['engine']}:{entry['model']}" for entry in unloads),
            )
        did_free = bool(omlx_freed or omlx_queued or ollama_requested)
        return did_free, omlx_queued, ollama_requested, after, synchronous, unloads

    async def _arm_parallel_yield(self, client: httpx.AsyncClient, shortage: float) -> set[str]:
        """Hold new work on busy parallel or job seats whose bytes cover ``shortage``."""
        from portal.platform.inference.router.parallel_seat import (
            YIELD,
            job_seats_for_model,
            seat_for_loaded_model,
        )

        status = _ADMIT_OMLX_STATUS.get()
        if status is None:
            status = await self._omlx_status(client)
        held: set[str] = set()
        if not status or shortage <= 0:
            return held
        for entry in status.get("models") or []:
            if not isinstance(entry, dict) or not entry.get("loaded"):
                continue
            model_id = str(entry.get("id") or "")
            seat = seat_for_loaded_model(model_id)
            size = _omlx_resident_bytes(entry)
            kind = "parallel"
            if seat is None:
                job_seats = job_seats_for_model(model_id)
                if not job_seats:
                    continue
                kind = "job"
            if size < shortage:
                continue
            if not self.busy(OMLX, model_id) and not self._active_elsewhere(OMLX, model_id):
                continue
            seats = (seat,) if seat else job_seats
            for workspace in seats:
                YIELD.hold(workspace)
            held.add(model_id)
            logger.info(
                "load_guard: chat load yields %s seat %s (%s, %.1f GiB)",
                kind,
                ",".join(seats),
                model_id,
                size / _GIB,
            )
        return held

    def _parallel_yield_drained(self, models: set[str]) -> bool:
        return bool(models) and not any(
            self.busy(OMLX, model) or self._active_elsewhere(OMLX, model) for model in models
        )

    def _idle_became_freeable(
        self,
        carry: _YieldCarry,
        idle: float,
        pending_ollama: dict[str, _Free],
        pending_omlx: dict[str, _Free],
    ) -> bool:
        """The one free pass missed a resident that was in flight and is idle now."""
        if self._parallel_yield_drained(carry.yield_models):
            return True
        return idle > 0 and not pending_ollama and not pending_omlx

    async def _free_or_yield_parallel(
        self,
        client: httpx.AsyncClient,
        base: str,
        resident: dict[str, int],
        idle: float,
        used: float,
        need: float,
        available: float,
        reclaimable_available: float,
        carry: _YieldCarry,
        pending_omlx: dict[str, _Free],
        pending_ollama: dict[str, _Free],
        model: str = "",
    ) -> bool:
        """Unload idle memory, or hold a busy parallel seat until it can be unloaded.

        A chat load that does not fit beside a busy parallel seat (measured
        2026-11-12: 29.8 GiB needed, 18.6 available beside the hunt) must not be
        refused while that seat keeps accepting work. New parallel requests wait;
        once the seat is idle the existing unload path frees it. Job seats yield
        the same way (see ``_arm_parallel_yield``).
        """
        if need > available and not carry.yield_models and not _ADMIT_JOB_WORKSPACE.get():
            carry.yield_models = await self._arm_parallel_yield(client, need - available)
            if carry.yield_models and not _ADMIT_YIELD_PIN.get():
                from portal.platform.inference.router.parallel_seat import YIELD

                YIELD.pin()
                _ADMIT_YIELD_PIN.set(True)
        reclaimable_increased = reclaimable_available > carry.last_reclaimable_available
        if (
            need > available
            and carry.free_attempted
            and (
                reclaimable_increased
                or self._idle_became_freeable(carry, idle, pending_ollama, pending_omlx)
            )
        ):
            carry.free_attempted = False
        carry.last_reclaimable_available = reclaimable_available
        if need <= available or carry.free_attempted:
            return False
        carry.free_attempted = True
        did, baseline, post = await self._free_for_load(
            client,
            base,
            resident,
            idle,
            used,
            need - available,
            pending_omlx,
            pending_ollama,
            model,
        )
        carry.pending_omlx_used = baseline
        carry.last_used = post
        return did

    async def _free_for_load(
        self,
        client: httpx.AsyncClient,
        base: str,
        resident: dict[str, int],
        idle: float,
        used: float,
        shortage: float,
        pending_omlx: dict[str, _Free],
        pending_ollama: dict[str, _Free],
        model: str = "",
    ) -> tuple[bool, float, float]:
        """Free idle memory and fold it in; return the queued baseline and post counter."""
        (
            did_free,
            queued,
            requested,
            after,
            synchronous,
            _,
        ) = await self._free_idle_memory(client, base, resident, idle, used, shortage, model)
        pending_omlx.update(queued)
        pending_ollama.update(requested)
        post = used if after is None else after
        return did_free, self._pending_baseline(used, after, synchronous), post

    def _account_ollama_frees(
        self, pending: dict[str, _Free], resident: dict[str, int], host_ceiling: float | None
    ) -> None:
        """Retire frees in place and log what came back, crediting none past the settle."""
        now = time.monotonic()
        remaining: dict[str, _Free] = {}
        for name, free in pending.items():
            baseline = free.baseline
            landed = (
                name not in resident
                and baseline is not None
                and host_ceiling is not None
                and host_ceiling >= baseline + free.size
            )
            if not landed and now - free.started < _FREE_SETTLE_EXPECTED_S:
                remaining[name] = free
                continue
            self._drop_release(OLLAMA, name)
            _record_settle(OLLAMA, now - free.started)
            gained = (
                host_ceiling - baseline
                if baseline is not None and host_ceiling is not None
                else None
            )
            self._log_settled_free(name, now - free.started, free.size, gained, landed)
        pending.clear()
        pending.update(remaining)

    @staticmethod
    def _log_settled_free(
        name: str, elapsed: float, size: float, gained: float | None, landed: bool
    ) -> None:
        """Report a retired free in the host's own numbers, not the engine's promise."""
        back = "unmeasurable" if gained is None else f"{max(0.0, gained) / _GIB:.1f} GiB"
        if not landed:
            logger.warning(
                "load_guard: free of %s unattributable after %.1fs: host moved %s of the "
                "%.1f GiB promised",
                name,
                elapsed,
                back,
                size / _GIB,
            )
        elif elapsed >= _FREE_SETTLE_EXPECTED_S:
            logger.warning(
                "load_guard: free of %s settled in %.1fs (expected %.1fs), host gained %s "
                "of %.1f GiB",
                name,
                elapsed,
                _FREE_SETTLE_EXPECTED_S,
                back,
                size / _GIB,
            )
        else:
            logger.info(
                "load_guard: free of %s settled in %.1fs, host gained %s of %.1f GiB",
                name,
                elapsed,
                back,
                size / _GIB,
            )

    def _settle_ollama_frees(
        self,
        model: str,
        need: float,
        available: float,
        resident: dict[str, int],
        host_ceiling: float | None,
        pending: dict[str, _Free],
        deadline: float,
    ) -> dict[str, _Free]:
        """Account for landed frees, then refuse only with the wait spent and bytes owed."""
        self._account_ollama_frees(pending, resident, host_ceiling)
        if pending and need > available and time.monotonic() >= deadline:
            raise self._free_settle_refusal(
                model, list(pending), need, available, _waited_s(deadline)
            )
        return pending

    @staticmethod
    def _free_settle_refusal(
        model: str, names: list[str], need: float, available: float, waited: float
    ) -> LoadRefusedError:
        freed = ", ".join(sorted(names))
        message = (
            f"Cannot load {model}: free of {freed} did not settle within "
            f"the {waited:.1f}s load wait (projected {need / _GIB:.1f} GiB, host "
            f"headroom {available / _GIB:.1f} GiB)"
        )
        logger.warning("load_guard: %s", message)
        return LoadRefusedError(message, "free-settle")

    def _note_release(
        self, engine: str, model: str, size: float, baseline: float | None, basis: str
    ) -> None:
        """Publish an accepted free, so an admission that did not issue it still sees it."""
        if size <= 0:
            return
        record = {
            "engine": engine,
            "model": model,
            "bytes": int(size),
            "basis": basis,
            "baseline": None if baseline is None else int(baseline),
            "at": time.time(),
        }
        try:
            _PROCESS_LOCK_DIR.mkdir(parents=True, exist_ok=True)
            _release_path(engine, model).write_text(json.dumps(record))
        except OSError as e:
            logger.debug("load_guard: could not publish release of %s: %s", model, e)

    @staticmethod
    def _drop_path(path: Path) -> None:
        with contextlib.suppress(OSError):
            path.unlink(missing_ok=True)

    def _drop_release(self, engine: str, model: str) -> None:
        self._drop_path(_release_path(engine, model))

    @staticmethod
    def _release_moved(
        record: dict[str, Any], headroom: float, used: float, host_ceiling: float | None
    ) -> float | None:
        """Bytes the host has given back since the release was issued; None if unmeasurable."""
        baseline = record.get("baseline")
        if baseline is None:
            return None
        if record.get("basis") == "used":
            return float(baseline) - used
        if record.get("basis") == "final_ceiling":
            return None if host_ceiling is None else host_ceiling - float(baseline)
        return headroom - float(baseline)

    def _read_release(
        self, path: Path, headroom: float, used: float, host_ceiling: float | None
    ) -> dict[str, Any] | None:
        """One published release: dropped and returned as None once landed or uncreditable."""
        try:
            record = json.loads(path.read_text())
        except (OSError, ValueError):
            record = None
        if not isinstance(record, dict):
            self._drop_path(path)
            return None
        size = _positive_bytes(record.get("bytes"))
        if size <= 0:
            self._drop_path(path)
            return None
        moved = self._release_moved(record, headroom, used, host_ceiling)
        if moved is not None and moved >= size:
            self._drop_path(path)
            return None
        age = time.time() - float(record.get("at") or time.time())
        if age > _FREE_SETTLE_EXPECTED_S:
            logger.warning(
                "load_guard: release of %s on %s unattributable after %.1fs: host moved %s of "
                "the %.1f GiB promised",
                record.get("model"),
                record.get("engine"),
                age,
                "unmeasurable" if moved is None else f"{max(0.0, moved) / _GIB:.1f} GiB",
                size / _GIB,
            )
            self._drop_path(path)
            return None
        return record

    def _releases_landing(
        self, headroom: float, used: float, host_ceiling: float | None
    ) -> list[dict[str, Any]]:
        """Releases any worker has issued that the host has not accounted for yet."""
        try:
            paths = list(_PROCESS_LOCK_DIR.glob("release-*.json"))
        except OSError:
            return []
        live: list[dict[str, Any]] = []
        for path in paths:
            record = self._read_release(path, headroom, used, host_ceiling)
            if record is not None:
                live.append(record)
        return live

    async def _wait_for_landing_releases(self, client: httpx.AsyncClient, deadline: float) -> bool:
        """Wait out releases other admissions issued; True once they have all landed."""
        seen = False
        while True:
            capacity = await self._headroom(client)
            if capacity is None:
                return seen
            landing = self._releases_landing(
                capacity[0], capacity[1], _host_ceiling(_ADMIT_OMLX_STATUS.get())
            )
            if not landing:
                return seen
            if not seen:
                logger.info(
                    "load_guard: waiting for release(s) issued by another request: %s",
                    ";".join(f"{r.get('engine')}:{r.get('model')}" for r in landing),
                )
            seen = True
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            _admit_waited.set(True)
            started = time.monotonic()
            await self._wait_change(min(remaining, max(_POLL_S, 0.01)))
            _record_wait(OMLX, "free_settle", time.monotonic() - started)

    @staticmethod
    def _pending_baseline(used: float, after: float | None, synchronous: float) -> float:
        """Counter the queued drops are measured from: the pre-pass value less 200 bytes."""
        if after is None:
            return used
        return used - min(synchronous, max(0.0, used - after))

    async def _pending_omlx_unloads(
        self, client: httpx.AsyncClient, models: dict[str, _Free], used: float
    ) -> tuple[dict[str, _Free], bool, float]:
        """Retire queued unloads the counter drop covers, in post order."""
        if not models:
            return {}, False, used
        now_used = await self._omlx_used(client)
        if now_used is None or now_used >= used:
            return models, False, used
        drop = used - now_used
        remaining = dict(models)
        for name, free in models.items():
            if free.size > drop:
                break
            drop -= free.size
            used -= free.size
            self._drop_release(OMLX, name)
            del remaining[name]
            _record_settle(OMLX, time.monotonic() - free.started)
        return remaining, len(remaining) < len(models), used

    async def _omlx_used_within(self, client: httpx.AsyncClient, settle_at: float) -> float | None:
        """One counter read bounded by the settle window; None on timeout."""
        try:
            return await asyncio.wait_for(
                self._omlx_used(client), timeout=max(0.01, settle_at - time.monotonic())
            )
        except TimeoutError:
            return None

    async def _omlx_settle_drops_used(
        self, client: httpx.AsyncClient, used: float, deadline: float
    ) -> bool:
        """Whether oMLX's memory counter starts dropping within the settle window.

        oMLX 0.8.1's unload is async (HTTP 202): an unload issued by anyone (a prior
        admission, the gate, the engine's own LRU) keeps the counter flat while Metal
        memory is reclaimed, so a load that does not fit the stale headroom waits out
        the window and re-measures instead of refusing at the first flat read. The
        window is bounded by ``_OMLX_SETTLE_S`` and the caller's own wait; a counter
        that never drops still refuses cleanly."""
        if used <= 0:
            return False
        settle_at = time.monotonic() + min(_OMLX_SETTLE_S, max(0.0, deadline - time.monotonic()))
        started = time.monotonic()
        while True:
            now = await self._omlx_used_within(client, settle_at)
            if now is not None and now < used:
                _admit_waited.set(True)
                logger.info(
                    "load_guard: oMLX memory settling (%.1f -> %.1f GiB); re-measuring",
                    used / _GIB,
                    now / _GIB,
                )
                _record_wait(OLLAMA, "omlx_settle", time.monotonic() - started)
                return True
            if time.monotonic() + _OMLX_SETTLE_STEP_S > settle_at:
                return False
            await asyncio.sleep(_OMLX_SETTLE_STEP_S)

    async def _omlx_headroom_settles(
        self, client: httpx.AsyncClient, headroom: float, deadline: float
    ) -> bool:
        """Whether host headroom grows within the settle window after an async oMLX unload."""
        settle_at = time.monotonic() + min(_OMLX_SETTLE_S, max(0.0, deadline - time.monotonic()))
        started = time.monotonic()
        while True:
            try:
                capacity = await asyncio.wait_for(
                    self._headroom(client), timeout=max(0.01, settle_at - time.monotonic())
                )
            except TimeoutError:
                capacity = None
            if capacity is not None and capacity[0] > headroom:
                _admit_waited.set(True)
                logger.info(
                    "load_guard: host headroom settling (%.1f -> %.1f GiB); re-measuring",
                    headroom / _GIB,
                    capacity[0] / _GIB,
                )
                _record_wait(OMLX, "omlx_settle", time.monotonic() - started)
                return True
            if time.monotonic() + _OMLX_SETTLE_STEP_S > settle_at:
                return False
            await asyncio.sleep(_OMLX_SETTLE_STEP_S)

    # ── the cold-load lock ───────────────────────────────────────────────

    async def _acquire(self, engine: str, deadline: float, what: str) -> _Release:
        # Uncontended: take it now. wait_for with a zero timeout refuses even a
        # free lock, which would turn X-Portal-Load-Wait: 0 into "always refuse".
        if self._lock.locked():
            _admit_waited.set(True)
            started = time.monotonic()
            try:
                await asyncio.wait_for(
                    self._lock.acquire(), timeout=max(0.0, deadline - time.monotonic())
                )
            except TimeoutError:
                raise LoadRefusedError(
                    f"cold load of {what} would exceed its wait for another model load "
                    f"({_waited_s(deadline):.1f}s)",
                    "deadline",
                ) from None
            finally:
                _record_wait(engine, "in_flight", time.monotonic() - started)
        else:
            await self._lock.acquire()
        try:
            process_lock = await self._acquire_process_lock(engine, deadline, what)
        except BaseException:
            self._lock.release()
            raise
        return _Release(self._lock, process_lock)

    @staticmethod
    async def _acquire_process_lock(engine: str, deadline: float, what: str) -> Any:
        process_lock = None
        process_wait_started = None
        try:
            _PROCESS_LOCK_DIR.mkdir(parents=True, exist_ok=True)
            lock_path = _PROCESS_LOCK_DIR / "cold-load.lock"
            process_lock = lock_path.open("a+")
            while True:
                try:
                    fcntl.flock(process_lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    _admit_waited.set(True)
                    if process_wait_started is None:
                        process_wait_started = time.monotonic()
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        logger.warning(
                            "load_guard: process cold-load lock %s remained held for %.1fs; "
                            "refusing %s",
                            lock_path,
                            time.monotonic() - process_wait_started,
                            what,
                        )
                        raise LoadRefusedError(
                            f"cold load of {what} would exceed its wait for another model load "
                            f"({_waited_s(deadline):.1f}s)",
                            "deadline",
                        ) from None
                    await asyncio.sleep(min(max(_POLL_S, 0.01), remaining))
            return process_lock
        except OSError as e:
            if process_lock is not None:
                process_lock.close()
            raise LoadRefusedError(
                f"cold-load coordination is unavailable for {what}: {e}",
                "coordination-unavailable",
            ) from None
        except BaseException:
            if process_lock is not None:
                process_lock.close()
            raise
        finally:
            if process_wait_started is not None:
                _record_wait(engine, "in_flight", time.monotonic() - process_wait_started)

    async def _repin_resident_tags(self, resident: dict[str, int]) -> None:
        """Re-warm the router tag Ollama evicted on its own to make room for this load."""
        pinned = str(self._pinned() or "")
        if not pinned or lookup_model(resident, pinned) is not None:
            return
        logger.warning(
            "load_guard: Ollama dropped the resident router tag %s; re-pinning it", pinned
        )
        from portal.platform.inference.router.routing import _schedule_router_reload

        _schedule_router_reload()

    def _note_prefill_short(
        self, model: str, status: dict[str, Any], used: float, gap: float
    ) -> None:
        """Name the room a resident seat is short of for its next prefill."""
        try:
            from portal.platform.inference.router.trace import note as trace_note

            trace_note(
                prefill_room_short={
                    "model": model,
                    "ceiling_gib": round(_budget_bytes(status) / _GIB, 2),
                    "used_gib": round(used / _GIB, 2),
                    "short_gib": round(gap / _GIB, 2),
                    "prefill_zone": _OMLX_PREFILL_ZONE,
                }
            )
        except Exception:  # noqa: BLE001 — tracing never changes an outcome
            pass

    async def _release_when_resident(
        self, engine: str, base: str, model: str, release: _Release
    ) -> None:
        """Release the lock once the model is resident; record its real footprint.
        Stops early when the request's own end already released it."""
        deadline = time.monotonic() + _LOAD_TIMEOUT_S
        try:
            async with self._client() as client:
                while time.monotonic() < deadline and not release.released:
                    try:
                        if engine == OLLAMA:
                            resident = await self._resident(client, base)
                            size = lookup_model(resident, model)
                            if size is not None:
                                key = (OLLAMA, model_key(model))
                                self._observed[key] = max(size, self._observed.get(key, 0))
                                await self._repin_resident_tags(resident)
                                return
                        else:
                            st = await self._omlx_status(client)
                            entry = _omlx_entry(st, model)
                            # An unreadable status says nothing: keep the lock and poll again.
                            if st is not None and (
                                entry is None
                                or (entry.get("loaded") and not entry.get("is_loading"))
                            ):
                                return
                    except Exception:
                        pass
                    await asyncio.sleep(_POLL_S)
        finally:
            release()

    # ── admission ─────────────────────────────────────────────────────────

    async def admit(
        self, base: str, model: str, *, workspace_id: str = ""
    ) -> Callable[[], None] | None:
        """Admit an Ollama request. Return the lock's release callable when this is
        a cold load (also released automatically once the model is resident), None
        when no lock is needed. Raises LoadRefusedError."""
        if not self.enabled() or not model:
            return None
        deadline = time.monotonic() + load_wait_s()
        _admit_waited.set(False)
        held: list[_Release] = []
        job_token = _ADMIT_JOB_WORKSPACE.set(_configured_job_workspace(workspace_id))
        activity = self._shared_process_lock("admissions.lock")
        try:
            release, defer_yield = await self._admit_ollama_yielding(base, model, deadline, held)
        finally:
            if activity is not None:
                self._release_activity_lock(activity)
            _ADMIT_JOB_WORKSPACE.reset(job_token)
        if release is None:
            return None
        _record_admission(OLLAMA, _admit_waited.get())
        done = (
            self._release_resident_and_yield(OLLAMA, base, model, release)
            if defer_yield
            else self._release_when_resident(OLLAMA, base, model, release)
        )
        asyncio.get_running_loop().create_task(done)
        return release

    async def _admit_ollama_yielding(
        self, base: str, model: str, deadline: float, held: list[_Release]
    ) -> tuple[_Release | None, bool]:
        """Admit, and say whether a parallel-seat pin waits until the model is resident."""
        from portal.platform.inference.router.parallel_seat import YIELD

        token = _ADMIT_YIELD_PIN.set(False)
        release: _Release | None = None
        defer = False
        try:
            try:
                release = await self._admit_ollama(base, model, deadline, held)
            except LoadRefusedError as e:
                for r in held:
                    r()
                _record_refusal(OLLAMA, e)
                raise
            except BaseException:
                for r in held:
                    r()
                raise
            defer = _ADMIT_YIELD_PIN.get() and release is not None
            return release, defer
        finally:
            pinned = _ADMIT_YIELD_PIN.get()
            _ADMIT_YIELD_PIN.reset(token)
            if pinned and not defer:
                YIELD.release()

    async def _release_resident_and_yield(
        self, engine: str, base: str, model: str, release: _Release
    ) -> None:
        """Release the cold-load lock once resident, then the parallel-seat pin."""
        from portal.platform.inference.router.parallel_seat import YIELD

        try:
            await self._release_when_resident(engine, base, model, release)
        finally:
            YIELD.release()

    async def admit_and_begin_ollama(
        self, base: str, model: str, *, workspace_id: str = ""
    ) -> tuple[Callable[[], None] | None, Callable[[], None]]:
        """Admit then lease the model through request completion across workers."""
        if not self.enabled() or not model:
            return None, self.begin(OLLAMA, model)
        admission = self._shared_process_lock("admissions.lock")
        release: Callable[[], None] | None = None
        activity_lock = None
        try:
            release = await self.admit(base, model, workspace_id=workspace_id)
            while True:
                activity_lock = await self._acquire_activity(
                    OLLAMA, model, time.monotonic() + load_wait_s()
                )
                if release is not None:
                    end = self._begin_with_activity_lock(OLLAMA, model, activity_lock)
                    activity_lock = None
                    return release, end
                try:
                    async with self._client() as client:
                        resident = await self._resident(client, base)
                except Exception as e:
                    logger.warning(
                        "load_guard: could not recheck Ollama residency for %s; admitting: %s",
                        model,
                        e,
                    )
                    end = self._begin_with_activity_lock(OLLAMA, model, activity_lock)
                    activity_lock = None
                    return release, end
                if lookup_model(resident, model) is not None:
                    end = self._begin_with_activity_lock(OLLAMA, model, activity_lock)
                    activity_lock = None
                    return release, end
                self._release_activity_lock(activity_lock)
                activity_lock = None
                release = await self.admit(base, model, workspace_id=workspace_id)
        except BaseException:
            if activity_lock is not None:
                self._release_activity_lock(activity_lock)
            if release is not None:
                release()
            raise
        finally:
            if admission is not None:
                self._release_activity_lock(admission)

    async def admit_and_begin_omlx(
        self, model: str, *, workspace_id: str = ""
    ) -> tuple[Callable[[], None] | None, Callable[[], None]]:
        """Keep admission visible until the oMLX request lease is installed."""
        if not self.enabled() or not model:
            return None, self.begin(OMLX, model)
        admission = self._shared_process_lock("admissions.lock")
        release: Callable[[], None] | None = None
        try:
            release = await self.admit_omlx(model, workspace_id=workspace_id)
            end = self.begin(OMLX, model)
            return release, end
        except BaseException:
            if release is not None:
                release()
            raise
        finally:
            if admission is not None:
                self._release_activity_lock(admission)

    async def _yield_protected_idle(
        self,
        client: httpx.AsyncClient,
        base: str,
        resident: dict[str, int],
        need: float,
        available: float,
        pending: dict[str, _Free],
        carry: _YieldCarry | None = None,
        last_models: set[str] | None = None,
        recent_shield_s: float = 0.0,
    ) -> list[str]:
        """Last resort before refusal: idle protected residents yield, but only when
        their bytes can cover the gap — protection is spent only when it buys the
        admission, and never on a model that is busy or active elsewhere. Keeper
        shields yield first, failover shields after them. Returns the names
        attempted (empty when the gate does not pass)."""
        if carry is not None and carry.protected_free_attempted:
            return []
        names = [
            n
            for n, s in resident.items()
            if s > 0
            and self._ollama_hold_reason(n) in ("protected", "failover protected")
            and self._ollama_hold_reason(n, include_protected=True) is None
        ]
        last_keys = {model_key(name) for name in (last_models or set())}
        names.sort(
            key=lambda n: (model_key(n) in last_keys, self._ollama_hold_reason(n) != "protected")
        )
        held = sum(self._ollama_size(n, resident[n]) for n in names)
        if not names or available + held < need:
            return []
        if carry is not None:
            carry.protected_free_attempted = True
        remaining = max(0.0, need - available)
        attempted = []
        for name in names:
            requested = await self._free_ollama(
                client,
                base,
                {name: resident[name]},
                include_protected=True,
                last_models=last_models,
                want=remaining,
                recent_shield_s=recent_shield_s,
            )
            attempted.append(name)
            pending.update(requested)
            remaining -= sum(free.size for free in requested.values())
            if remaining <= 0:
                break
        return attempted

    def _omlx_kept_seats(
        self, status: dict[str, Any] | None, model: str, *, include_failover: bool = True
    ) -> tuple[float, list[str]]:
        """Loaded oMLX memory this Ollama load must leave its prefill share to, and the
        seats holding it: busy, pinned, loading, failover-protected, served elsewhere,
        or the incoming seat's other-engine copy. Idle seats stay freeable."""
        if not isinstance(status, dict):
            return 0.0, []
        failover = self.failover_protected(OMLX) if include_failover else set()
        copies = self._counterpart_models(OLLAMA, model) if model else set()
        kept = 0.0
        loading = 0.0
        names: list[str] = []
        for entry in status.get("models") or []:
            if not isinstance(entry, dict) or not (entry.get("loaded") or entry.get("is_loading")):
                continue
            mid = str(entry.get("id") or "")
            if not (
                entry.get("pinned")
                or entry.get("is_loading")
                or mid in failover
                or mid in copies
                or self.busy(OMLX, mid)
                or self._active_elsewhere(OMLX, mid)
            ):
                continue
            size = _omlx_resident_bytes(entry)
            kept += size
            if not entry.get("loaded"):
                loading += size  # may not have reached the counter yet
            names.append(mid)
        return min(kept, float(status.get("current_model_memory") or 0) + loading), names

    def _failover_omlx_release_bytes(
        self, status: dict[str, Any], model: str, exclude: frozenset[str] | set[str]
    ) -> float:
        """Bytes evicting idle failover-protected oMLX seats frees, including their prefill hold."""
        budget = self._omlx_idle_bytes(status, exclude=exclude, failover=True)
        if budget <= 0 or not self.failover_protected(OMLX):
            return budget
        kept_all, _ = self._omlx_kept_seats(status, model, include_failover=True)
        kept_hard, _ = self._omlx_kept_seats(status, model, include_failover=False)
        if kept_all <= kept_hard:
            return budget
        cap_all = _omlx_ollama_load_cap(status, kept_all)
        if cap_all is None:
            return budget
        cap_hard = (
            _omlx_ollama_load_cap(status, kept_hard) if kept_hard > 0 else _budget_bytes(status)
        )
        if cap_hard is None:
            return budget
        return budget + max(0.0, cap_hard - cap_all)

    def _hold_seat_prefill_room(
        self, status: dict[str, Any] | None, model: str, available: float
    ) -> tuple[float, float]:
        """Cap what this Ollama load may add so the loaded oMLX seats it may not free
        keep their prefill share after it; returns (available, bytes held back)."""
        kept, names = self._omlx_kept_seats(status, model)
        if kept <= 0:
            return available, 0.0
        cap = _omlx_ollama_load_cap(status, kept)
        if cap is None:
            logger.info(
                "load_guard: cannot project oMLX's ceiling after loading %s (prefill or "
                "reclaim share unknown); admitting on the previous fail-open path",
                model,
            )
            return available, 0.0
        if cap >= available:
            return available, 0.0
        logger.info(
            "load_guard: %s may add %.1f GiB of %s headroom; %.1f GiB is held so the loaded "
            "oMLX seat%s (%s, %.1f GiB) keep%s a %.0f%% prefill share",
            model,
            cap / _GIB,
            OLLAMA,
            (available - cap) / _GIB,
            "" if len(names) == 1 else "s",
            ", ".join(names),
            kept / _GIB,
            "s" if len(names) == 1 else "",
            100 * (_OMLX_PREFILL_ZONE or 1.0),
        )
        return cap, available - cap

    async def _admit_ollama(
        self, base: str, model: str, deadline: float, held: list[_Release]
    ) -> _Release | None:
        async with self._client() as client:
            try:
                if lookup_model(await self._resident(client, base), model) is not None:
                    return None
            except Exception:
                return None  # cannot see Ollama's state: fail open
            release = await self._acquire(OLLAMA, deadline, model)
            held.append(release)
            try:
                return await self._admit_ollama_locked(client, base, model, deadline, held, release)
            except LoadRefusedError:
                release()
                raise
            except Exception as e:
                logger.warning("load_guard: measurement failed for %s, admitting: %s", model, e)
                return next((r for r in reversed(held) if not r.released), release)

    async def _admit_ollama_locked(
        self,
        client: httpx.AsyncClient,
        base: str,
        model: str,
        deadline: float,
        held: list[_Release],
        release: _Release,
    ) -> _Release | None:
        """Measure capacity and advance one Ollama cold-load admission."""
        activity_seen = False
        pending_omlx: dict[str, _Free] = {}
        pending_ollama: dict[str, _Free] = {}
        carry = _YieldCarry()
        recheck = False
        while True:
            resident = await self._resident(client, base)
            if lookup_model(resident, model) is not None:
                release()
                return None
            need = await self._need(client, base, model)
            capacity = await self._headroom(client)
            if capacity is None:
                logger.info(
                    "load_guard: oMLX status unreadable for %s; admitting on the fail-open path",
                    model,
                )
                break
            if not need:
                break
            headroom, used = capacity
            carry.last_used, recheck = self._track_counter(used, carry.last_used, recheck)
            idle = self._ollama_reclaimable(resident)
            status = _ADMIT_OMLX_STATUS.get() or {}
            seat_copies = self._counterpart_models(OLLAMA, model)
            idle_omlx = self._omlx_idle_bytes(status, exclude=seat_copies, failover=True)
            available = self._ollama_available(headroom, resident, idle) - _MARGIN
            available, reserved = self._hold_seat_prefill_room(status, model, available)
            reclaimable_available = (
                self._ollama_available(headroom, resident, idle, idle_omlx) - _MARGIN - reserved
            )
            _record_headroom(available)
            if await self._free_or_yield_parallel(
                client,
                base,
                resident,
                idle,
                used,
                need,
                available,
                reclaimable_available,
                carry,
                pending_omlx,
                pending_ollama,
                model,
            ):
                continue
            pending_omlx, settled, carry.pending_omlx_used = await self._pending_omlx_unloads(
                client, pending_omlx, carry.pending_omlx_used
            )
            if settled:
                recheck = False
                continue
            pending_ollama = self._settle_ollama_frees(
                model,
                need,
                available,
                resident,
                _host_ceiling(_ADMIT_OMLX_STATUS.get()),
                pending_ollama,
                deadline,
            )
            if need <= available:
                logger.info(
                    "load_guard: cold load admitted engine=ollama model=%s need_gib=%.1f "
                    "headroom_gib=%.1f waited_s=%.1f",
                    model,
                    need / _GIB,
                    available / _GIB,
                    _waited_s(deadline),
                )
                break
            release, loading_seen, deadline = await self._wait_if_omlx_loading(
                client, model, deadline, release, held
            )
            if loading_seen:
                continue
            if not (pending_omlx or pending_ollama) and await self._yield_protected_idle(
                client, base, resident, need, available, pending_ollama, carry, {model}
            ):
                continue
            release, activity_seen, deadline = await self._wait_if_ollama_capacity_may_change(
                client,
                model,
                deadline,
                release,
                held,
                need,
                available,
                headroom,
                idle,
                used,
                activity_seen,
                bool(pending_omlx or pending_ollama or recheck),
                list(pending_omlx) + list(pending_ollama),
                reserved,
            )
            recheck = False
        return release

    async def _wait_for_ollama_release(self, deadline: float, models: list[str]) -> bool:
        """Wait while named Ollama residents are serving work that can free memory."""
        if not models:
            return False
        logger.info("load_guard: waiting for active Ollama model(s) to release: %s", models)
        while any(
            self.busy(OLLAMA, model) or self._active_elsewhere(OLLAMA, model) for model in models
        ):
            wait = load_wait_s()
            if wait > 0:
                deadline = max(deadline, time.monotonic() + wait)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            _admit_waited.set(True)
            started = time.monotonic()
            await self._wait_change(min(remaining, max(_POLL_S, 0.01)))
            _record_wait(OMLX, "in_flight", time.monotonic() - started)
        return True

    def _omlx_ollama_blockers(
        self,
        resident: dict[str, int],
        failed: set[str],
        pending: dict[str, _Free],
    ) -> list[tuple[str, int, str]]:
        """Bytes Ollama still holds against this load: residents and unsettled frees, with why."""
        blockers: list[tuple[str, int, str]] = []
        named: set[str] = set()
        for name, size in resident.items():
            nbytes = self._ollama_size(name, size)
            if nbytes <= 0:
                continue
            reason = self._ollama_hold_reason(name)
            if reason is None and name in failed:
                reason = "unload failed"
            elif reason is None and name in pending:
                reason = "unload unsettled"
            if reason is not None:
                blockers.append((name, nbytes, reason))
                named.add(model_key(name))
        for name, free in pending.items():
            if model_key(name) not in named:
                blockers.append((name, int(free.size), "unload unsettled"))
        return blockers

    def _refuse_blocked_omlx(
        self,
        model: str,
        need: float,
        available: float,
        held: list[tuple[str, int, str]],
        deadline: float,
        omlx_held: list[tuple[str, int, str]] | None = None,
    ) -> NoReturn:
        """Refuse an oMLX cold load, naming every resident that could not be freed."""
        waited = _waited_s(deadline)
        blockers = held + list(omlx_held or [])
        if not blockers:
            raise LoadRefusedError(
                f"Cannot load {model}: projected memory {need / _GIB:.1f} GiB would "
                f"exceed host headroom {available / _GIB:.1f} GiB",
                "projected-exceeds",
            )
        blocked = ", ".join(
            f"{name} ({size / _GIB:.1f} GiB, {reason})" for name, size, reason in blockers
        )
        message = (
            f"Cannot load {model}: projected memory {need / _GIB:.1f} GiB would "
            f"exceed host headroom {available / _GIB:.1f} GiB; blocked by {blocked}; "
            f"need {need / _GIB:.1f} GiB, available {available / _GIB:.1f} GiB, "
            f"waited {waited:.1f}s"
        )
        logger.warning("load_guard: %s", message)
        raise LoadRefusedError(message, "projected-exceeds")

    async def _ollama_frees_pending(
        self,
        pending: dict[str, _Free],
        resident: dict[str, int],
        host_ceiling: float | None,
        deadline: float,
    ) -> bool:
        """True when a pending free needs another pass. False when none are pending or the wait is spent."""
        if not pending:
            return False
        self._account_ollama_frees(pending, resident, host_ceiling)
        if not pending:
            return True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        started = time.monotonic()
        _admit_waited.set(True)
        await asyncio.sleep(min(_POLL_S, remaining))
        _record_wait(OMLX, "free_settle", time.monotonic() - started)
        return True

    async def _omlx_unloads_pending(
        self,
        client: httpx.AsyncClient,
        pending: dict[str, _Free],
        used: float,
        deadline: float,
    ) -> tuple[bool, float]:
        """True when a pending oMLX unload needs another pass; False when none or wait spent."""
        if not pending:
            return False, used
        remaining_frees, _, used = await self._pending_omlx_unloads(client, pending, used)
        if remaining_frees is not pending:  # the retire path returns the input unchanged
            pending.clear()
            pending.update(remaining_frees)
        if not pending:
            return True, used
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False, used
        started = time.monotonic()
        _admit_waited.set(True)
        await asyncio.sleep(min(_POLL_S, remaining))
        _record_wait(OMLX, "free_settle", time.monotonic() - started)
        return True, used

    def _unfreed_idle_ollama(
        self,
        resident: dict[str, int],
        freed: set[str],
        include_protected: bool = False,
        last_models: set[str] | None = None,
        exclude: frozenset[str] | set[str] = frozenset(),
    ) -> list[str]:
        excluded = {model_key(name) for name in exclude}
        idle = [
            name
            for name, size in resident.items()
            if name not in freed
            and size > 0
            and model_key(name) not in excluded
            and self._ollama_hold_reason(name, include_protected) is None
        ]
        last_keys = {model_key(name) for name in (last_models or set())}
        failed = self.failed(OLLAMA)
        idle.sort(
            key=lambda name: (
                model_key(name) not in failed,
                self.eviction_class(OLLAMA, name),
                model_key(name) in last_keys,
                self._last_access.get((OLLAMA, model_key(name)), 0.0),
            )
        )
        return idle

    async def _advance_omlx_ollama_capacity(
        self,
        client: httpx.AsyncClient,
        base: str,
        resident: dict[str, int],
        headroom: float,
        host_ceiling: float | None,
        model: str,
        need: float,
        available: float,
        deadline: float,
        pending: dict[str, _Free],
        freed: set[str],
        failed: set[str],
        omlx_held: list[tuple[str, int, str]] | None = None,
        last_models: set[str] | None = None,
        exclude: frozenset[str] | set[str] = frozenset(),
        omlx_freed: bool = False,
    ) -> None:
        """Free each idle resident once, or wait when busy residents can still cover the gap."""
        if await self._ollama_frees_pending(pending, resident, host_ceiling, deadline):
            return
        idle = self._unfreed_idle_ollama(resident, freed, last_models=last_models, exclude=exclude)
        if idle:
            name = idle[0]
            requested = await self._free_ollama(
                client,
                base,
                {name: resident[name]},
                last_models=last_models,
                want=need - available,
                exclude=exclude,
            )
            pending.update(requested)
            if name not in requested:
                failed.add(name)
            freed.add(name)
            return
        unfreed = {n: s for n, s in resident.items() if n not in freed}
        attempted = await self._yield_protected_idle(
            client, base, unfreed, need, available, pending, last_models=last_models
        )
        if attempted:
            failed.update(name for name in attempted if name not in pending)
            freed.update(attempted)
            return
        held = self._ollama_unfreeable(resident)
        releasable = _releasable_ollama_bytes(held, freed)
        waiting_models = [
            name for name, _, reason in held if reason in ("busy", "active elsewhere")
        ]
        if (
            releasable
            and available + releasable >= need
            and await self._wait_for_ollama_release(deadline, waiting_models)
        ):
            return
        if await self._wait_for_landing_releases(client, deadline):
            return
        if await self._wait_for_foreign_omlx_if_covers(
            client, omlx_held, need, available, deadline
        ):
            return
        if (omlx_freed or freed or pending) and await self._omlx_headroom_settles(
            client, headroom, deadline
        ):
            return
        self._refuse_blocked_omlx(
            model,
            need,
            available,
            self._omlx_ollama_blockers(resident, failed, pending),
            deadline,
            omlx_held,
        )

    async def _advance_omlx_own_residents(
        self,
        client: httpx.AsyncClient,
        status: dict[str, Any],
        target: str,
        shortage: float,
        used: float,
        deadline: float,
        pending: dict[str, _Free],
        attempted: set[str],
        pending_used: float,
    ) -> tuple[bool, list[tuple[str, int, str]], float]:
        """Free this engine's own idle residents before an oMLX cold load is refused.

        LRU first, never the target itself; keeper-protected residents yield last;
        pinned, busy, active-elsewhere, loading and failover-protected residents are never freed.
        Returns (re-measure, residents still holding bytes with why, pending baseline).
        """
        waiting, pending_used = await self._omlx_unloads_pending(
            client, pending, pending_used, deadline
        )
        if waiting:
            return True, [], pending_used
        freed, queued, after, posted, unloads = await self._free_omlx(
            client, shortage, used, exclude={target} | attempted
        )
        attempted.update(str(entry["model"]) for entry in unloads)
        if queued:
            pending.update(queued)
            pending_used = self._pending_baseline(used, after, posted)
        if freed or queued:
            return True, [], pending_used
        spent, pending_used = await self._yield_failover_omlx(
            client, status, target, shortage, used, attempted, pending, pending_used
        )
        if spent:
            return True, [], pending_used
        holding = await self._omlx_resident_blockers(client, status, target, attempted, pending)
        return False, holding, pending_used

    async def _yield_failover_omlx(
        self,
        client: httpx.AsyncClient,
        status: dict[str, Any],
        target: str,
        shortage: float,
        used: float,
        attempted: set[str],
        pending: dict[str, _Free],
        pending_used: float,
    ) -> tuple[bool, float]:
        """Last resort before an oMLX refusal: idle failover-protected residents unload
        when their bytes alone cover the shortage — the shield orders eviction, it
        never refuses a request an idle eviction would let through (2026-11-26).
        Returns (progress, pending baseline)."""
        if shortage <= 0:
            return False, pending_used
        budget = self._omlx_idle_bytes(status, exclude={target} | attempted, failover=True)
        if budget < shortage:
            return False, pending_used
        freed, queued, after, posted, unloads = await self._free_omlx(
            client, shortage, used, exclude={target} | attempted, last_resort=True
        )
        attempted.update(str(entry["model"]) for entry in unloads)
        pending.update(queued)
        if queued:
            pending_used = self._pending_baseline(used, after, posted)
        return bool(freed or queued), pending_used

    async def _omlx_resident_blockers(
        self,
        client: httpx.AsyncClient,
        status: dict[str, Any],
        target: str,
        attempted: set[str],
        pending: dict[str, _Free],
    ) -> list[tuple[str, int, str]]:
        """Loaded oMLX residents this load could not free: (name, bytes, why)."""
        holding: list[tuple[str, int, str]] = []
        unexplained: list[tuple[str, int]] = []
        for entry in (status or {}).get("models") or []:
            name = str(entry.get("id") or "")
            size = int(_omlx_resident_bytes(entry))
            if name == target or not entry.get("loaded") or size <= 0:
                continue
            if name in pending:
                holding.append((name, size, "unload unsettled"))
            elif name in attempted:
                holding.append((name, size, "unload failed"))
            elif name in self.failover_protected(OMLX):
                holding.append((name, size, "failover protected"))
            elif self.busy(OMLX, name):
                holding.append((name, size, "busy"))
            elif self._active_elsewhere(OMLX, name):
                holding.append((name, size, "active elsewhere"))
            elif entry.get("is_loading"):
                holding.append((name, size, "loading"))
            else:
                unexplained.append((name, size))
        if unexplained and await self._omlx_foreign_active(client):
            return holding + [(name, size, "foreign traffic") for name, size in unexplained]
        return holding + [(name, size, "pinned") for name, size in unexplained]

    async def _wait_for_omlx_release(
        self, deadline: float, models: list[str], held_models: set[str] | None = None
    ) -> bool:
        """Wait while named oMLX residents serve work; only held blockers re-arm the budget."""
        if not models:
            return False
        held_models = held_models or set()
        logger.info("load_guard: waiting for active oMLX model(s) to release: %s", models)
        while any(
            self.busy(OMLX, model) or self._active_elsewhere(OMLX, model) for model in models
        ):
            if any(
                model in held_models
                and (self.busy(OMLX, model) or self._active_elsewhere(OMLX, model))
                for model in models
            ):
                wait = load_wait_s()
                if wait > 0:
                    deadline = max(deadline, time.monotonic() + wait)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            _admit_waited.set(True)
            started = time.monotonic()
            await self._wait_change(min(remaining, max(_POLL_S, 0.01)))
            _record_wait(OMLX, "in_flight", time.monotonic() - started)
        return True

    async def _wait_or_yield_omlx_blockers(
        self,
        client: httpx.AsyncClient,
        omlx_holding: list[tuple[str, int, str]],
        need: float,
        available: float,
        deadline: float,
        yield_models: set[str],
    ) -> bool:
        """Yield seats busy chat-blocking work runs on and wait while they cover the shortage."""
        active_reasons = ("busy", "active elsewhere")
        waiting = [name for name, _, reason in omlx_holding if reason in active_reasons]
        releasable = float(
            sum(size for _, size, reason in omlx_holding if reason in active_reasons)
        )
        foreign = float(
            sum(size for _, size, reason in omlx_holding if reason == "foreign traffic")
        )
        if not waiting and foreign <= 0:
            return False
        if available + releasable + foreign < need:
            return False
        if not waiting:
            return await self._wait_for_omlx_foreign(client, deadline)
        if not yield_models and not _ADMIT_JOB_WORKSPACE.get():
            held = await self._arm_parallel_yield(client, need - available)
            if held:
                yield_models.update(held)
                if not _ADMIT_YIELD_PIN.get():
                    from portal.platform.inference.router.parallel_seat import YIELD

                    YIELD.pin()
                    _ADMIT_YIELD_PIN.set(True)
        return await self._wait_for_omlx_release(
            deadline, waiting, held_models=yield_models & set(waiting)
        )

    async def _wait_for_omlx_foreign(self, client: httpx.AsyncClient, deadline: float) -> bool:
        """Wait while unheld foreign oMLX work serves; the caller's budget is final."""
        logger.info("load_guard: waiting for oMLX activity the pipeline did not send")
        while await self._omlx_foreign_active(client):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            _admit_waited.set(True)
            started = time.monotonic()
            await self._wait_change(min(remaining, max(_POLL_S, 0.01)))
            _record_wait(OMLX, "in_flight", time.monotonic() - started)
        return True

    async def _wait_for_foreign_omlx_if_covers(
        self,
        client: httpx.AsyncClient,
        omlx_held: list[tuple[str, int, str]] | None,
        need: float,
        available: float,
        deadline: float,
    ) -> bool:
        """Wait for foreign oMLX work only when those resident bytes cover the shortage."""
        releasable = float(
            sum(size for _, size, reason in (omlx_held or []) if reason == "foreign traffic")
        )
        if not releasable or available + releasable < need:
            return False
        return await self._wait_for_omlx_foreign(client, deadline)

    async def _check_omlx_ollama_capacity(
        self, client: httpx.AsyncClient, model: str, deadline: float
    ) -> None:
        base = (self._ollama_url() or "").rstrip("/")
        if not base:
            return
        pending: dict[str, _Free] = {}
        freed: set[str] = set()
        failed: set[str] = set()
        pending_omlx: dict[str, _Free] = {}
        attempted_omlx: set[str] = set()
        pending_omlx_used = 0.0
        yield_models: set[str] = set()
        offload: dict[str, float] | None = None
        while True:
            status = await self._omlx_status(client)
            entry = _omlx_entry(status, model)
            if status is None or entry is None or entry.get("loaded"):
                return
            if offload is None:
                offload = await self._omlx_offload_sizes(client)
            need = offload.get(model) or _omlx_projected_bytes(entry)
            capacity = await self._headroom(client)
            if not need or capacity is None:
                return
            headroom, used = capacity
            try:
                resident = await self._resident(client, base)
            except Exception as e:
                logger.warning("load_guard: could not inspect Ollama before oMLX load: %s", e)
                return
            available = _omlx_available(self._ollama_available(headroom + used, resident, 0), used)
            _record_headroom(available)
            if need <= available:
                logger.info(
                    "load_guard: cold load admitted engine=omlx model=%s need_gib=%.1f "
                    "headroom_gib=%.1f waited_s=%.1f",
                    model,
                    need / _GIB,
                    available / _GIB,
                    _waited_s(deadline),
                )
                return
            progress, omlx_holding, pending_omlx_used = await self._advance_omlx_own_residents(
                client,
                status,
                model,
                need - available,
                used,
                deadline,
                pending_omlx,
                attempted_omlx,
                pending_omlx_used,
            )
            if progress:
                continue
            if await self._wait_or_yield_omlx_blockers(
                client, omlx_holding, need, available, deadline, yield_models
            ):
                continue
            await self._advance_omlx_ollama_capacity(
                client,
                base,
                resident,
                headroom,
                _host_ceiling(_ADMIT_OMLX_STATUS.get()),
                model,
                need,
                available,
                deadline,
                pending,
                freed,
                failed,
                omlx_holding,
                self._counterpart_models(OMLX, model),
                exclude=self._counterpart_models(OMLX, model),
                omlx_freed=bool(attempted_omlx),
            )

    async def admit_omlx(self, model: str, *, workspace_id: str = "") -> Callable[[], None] | None:
        """Serialise the cold load; free idle oMLX residents, then Ollama's, when short."""
        if not self.enabled() or not model:
            return None
        from portal.platform.inference.router.parallel_seat import YIELD

        deadline = time.monotonic() + load_wait_s()
        _admit_waited.set(False)
        release: _Release | None = None
        defer_yield = False
        job_token = _ADMIT_JOB_WORKSPACE.set(_configured_job_workspace(workspace_id))
        yield_token = _ADMIT_YIELD_PIN.set(False)
        activity = self._shared_process_lock("admissions.lock")
        try:
            try:
                async with self._client() as client:
                    entry = _omlx_entry(await self._omlx_status(client), model)
                    if entry is None:
                        return None
                    if entry.get("loaded"):
                        await self._free_for_resident_omlx(client, model, deadline)
                        return None
                    release = await self._acquire(OMLX, deadline, model)
                    entry = _omlx_entry(await self._omlx_status(client), model)
                    if entry is None or entry.get("loaded"):
                        release()
                        return None
                    await self._check_omlx_ollama_capacity(client, model, deadline)
                _record_admission(OMLX, _admit_waited.get())
                defer_yield = _ADMIT_YIELD_PIN.get()
                done = (
                    self._release_resident_and_yield(OMLX, "", model, release)
                    if defer_yield
                    else self._release_when_resident(OMLX, "", model, release)
                )
                asyncio.get_running_loop().create_task(done)
                return release
            except LoadRefusedError as e:
                if release is not None:
                    release()
                _record_refusal(OMLX, e)
                raise
            except BaseException:
                if release is not None:
                    release()
                raise
        finally:
            pinned = _ADMIT_YIELD_PIN.get()
            _ADMIT_YIELD_PIN.reset(yield_token)
            if pinned and not defer_yield:
                YIELD.release()
            if activity is not None:
                self._release_activity_lock(activity)
            _ADMIT_JOB_WORKSPACE.reset(job_token)

    async def _free_for_resident_omlx(
        self, client: httpx.AsyncClient, model: str, deadline: float
    ) -> None:
        """Free idle memory when a resident seat is past oMLX's prefill-safe share.

        A seat already loaded still prefills inside the engine's own room: once idle
        residents of either engine have eaten that room (2026-11-19 auto-coding), oMLX
        aborts the request mid-prefill. The seat itself and anything a worker is serving
        are never freed, and nothing here refuses: the engine still gets its chance.
        """
        base = (self._ollama_url() or "").rstrip("/")
        if not base:
            return
        settle = min(deadline, time.monotonic() + _FREE_SETTLE_EXPECTED_S)
        attempted_omlx: set[str] = set()
        requested_ollama: dict[str, _Free] = {}
        queued_omlx: dict[str, _Free] = {}
        pending_used = 0.0
        first = True
        try:
            while True:
                status = await self._omlx_status(client)
                used = (status or {}).get("current_model_memory")
                if status is None or used is None:
                    return
                shortage = -_omlx_prefill_reserve(status, float(used))
                if shortage > 0 and first:
                    self._note_prefill_short(model, status, float(used), shortage)
                if shortage <= 0 or (not first and time.monotonic() >= settle):
                    return
                first = False
                waiting, pending_used = await self._omlx_unloads_pending(
                    client, queued_omlx, pending_used, settle
                )
                if waiting:
                    continue
                freed, queued, after, posted, unloads = await self._free_omlx(
                    client, shortage, float(used), exclude={model} | attempted_omlx
                )
                attempted_omlx.update(str(entry["model"]) for entry in unloads)
                queued_omlx.update(queued)
                pending_used = self._pending_baseline(float(used), after, posted)
                covered = (
                    freed
                    + sum(free.size for free in queued.values())
                    + sum(free.size for free in requested_ollama.values())
                )
                progress = bool(freed or queued)
                if covered < shortage:
                    resident = await self._resident(client, base)
                    newly = await self._free_ollama(
                        client,
                        base,
                        {n: s for n, s in resident.items() if n not in requested_ollama},
                        want=shortage - covered,
                        last_models=self._counterpart_models(OMLX, model),
                    )
                    requested_ollama.update(newly)
                    progress = progress or bool(newly)
                if not progress and not requested_ollama and not queued_omlx:
                    return
                await asyncio.sleep(min(_POLL_S, max(0.0, settle - time.monotonic())))
        except Exception as e:  # best effort: the request goes to the engine either way
            logger.warning("load_guard: could not make prefill room for %s: %s", model, e)

    async def plan(self, ollama_base: str, models: list[tuple[str, str]]) -> dict[str, Any]:
        """Whether `models` ((engine, model) pairs) fit together right now.

        Pure measurement, no side effects. Counts what the set would add (models
        not yet resident), against headroom plus idle Ollama residents and idle
        oMLX models outside the set. Each row reports its footprint
        (``projected_gib``) and the delta it adds (``adds_gib``)."""
        names = {m for _, m in models}
        async with self._client() as client:
            resident = await self._resident(client, ollama_base)
            st = await self._omlx_status(client)
            offload = (
                await self._omlx_offload_sizes(client)
                if st is not None and any(engine != OLLAMA for engine, _ in models)
                else {}
            )
            per_model, need, need_omlx = await self._plan_rows(
                client, ollama_base, resident, st, offload, models
            )
            idle_ollama = self._ollama_reclaimable(resident, exclude=names)
            try:
                _, idle = await self._omlx_idle_models(client, exclude=names, last_resort=True)
            except Exception:
                idle = []
            freeable_omlx = float(sum(_omlx_admin_bytes(m) for m in idle))
            headroom, available, omlx_available = self._fit_available(
                st, resident, idle_ollama, freeable_omlx
            )
        # Both engines draw on one memory pool, so the whole set must fit it; oMLX's share
        # must also fit the smaller budget its admission applies.
        fits = None if available is None else need <= available
        if fits and need_omlx > 0 and omlx_available is not None:
            fits = need_omlx <= omlx_available
        busy_requests = sum(self._busy.values())
        # A loaded oMLX model is the engine's working set for the next seat; a warm
        # Ollama resident must not be loaded into it (2026-11-20 preferred resident).
        omlx_live = any(
            isinstance(m, dict) and m.get("loaded") for m in (st or {}).get("models") or []
        )
        return {
            "guard_enabled": self.enabled(),
            "busy": busy_requests > 0,
            "busy_requests": busy_requests,
            "fits": fits,
            "need_gib": need / _GIB,
            "available_gib": None if available is None else available / _GIB,
            "omlx_available_gib": None if omlx_available is None else omlx_available / _GIB,
            "headroom_gib": None if headroom is None else headroom / _GIB,
            "idle_ollama_gib": idle_ollama / _GIB,
            "freeable_omlx_gib": freeable_omlx / _GIB,
            "omlx_live": omlx_live,
            "models": per_model,
        }

    async def _plan_rows(
        self,
        client: httpx.AsyncClient,
        ollama_base: str,
        resident: dict[str, int],
        st: dict[str, Any] | None,
        offload: dict[str, float],
        models: list[tuple[str, str]],
    ) -> tuple[list[dict[str, Any]], float, float]:
        """Per-model rows, the bytes the set adds, and oMLX's share of them."""
        need = need_omlx = 0.0
        per_model = []
        for engine, model in models:
            if engine == OLLAMA:
                loaded = lookup_model(resident, model) is not None
                footprint = await self._need(client, ollama_base, model)
            else:
                entry = _omlx_entry(st, model) or {}
                loaded = bool(entry.get("loaded"))
                footprint = offload.get(model) or _omlx_projected_bytes(entry)
            size = 0.0 if loaded else footprint
            need += size
            if engine != OLLAMA:
                need_omlx += size
            per_model.append(
                {
                    "engine": engine,
                    "model": model,
                    "resident": loaded,
                    "adds_gib": size / _GIB,
                    "projected_gib": footprint / _GIB,
                }
            )
        return per_model, need, need_omlx

    def _fit_available(
        self,
        st: dict[str, Any] | None,
        resident: dict[str, int],
        idle_ollama: float,
        freeable_omlx: float,
    ) -> tuple[float | None, float | None, float | None]:
        """(headroom, Ollama budget, oMLX admission budget) from one measurement pass."""
        if st is None:
            return None, None, None
        used = float(st.get("current_model_memory") or 0)
        headroom = _budget_bytes(st) - used
        available = (
            self._ollama_available(headroom, resident, idle_ollama) + freeable_omlx - _MARGIN
        )
        omlx_available = self._omlx_admission_available(
            headroom, used, resident, idle_ollama, freeable_omlx
        )
        return headroom, available, omlx_available

    async def seat_fit(self, ollama_base: str, seats: list[dict[str, Any]]) -> dict[str, Any]:
        """Every seat's projected footprint beside the standard residents.

        ``over_budget`` is the live snapshot (the budget left when every evictable
        resident is reclaimed). ``never_fit`` is only asserted against a fixed
        ``LOAD_GUARD_CEILING_GB``: the balanced tier's ceiling follows host free
        memory, so against a live ceiling the same seat would change answer with
        the moment (P5-OMLX-CEILING-001) — that is a budget, not a verdict.
        Pure measurement, no side effects; flags seats, never changes them."""
        async with self._client() as client:
            resident = await self._resident(client, ollama_base)
            st = await self._omlx_status(client)
            idle_ollama = self._ollama_reclaimable(resident)
            offload = (
                await self._omlx_offload_sizes(client)
                if st is not None and any(seat.get("omlx_model") for seat in seats)
                else {}
            )
            try:
                _, idle_models = await self._omlx_idle_models(client, last_resort=True)
            except Exception:
                idle_models = []
            freeable_omlx = float(sum(_omlx_admin_bytes(m) for m in idle_models))
            headroom, available, omlx_available = self._fit_available(
                st, resident, idle_ollama, freeable_omlx
            )
            never_budget = _never_fit_budget()
            rows = [
                await self._seat_row(
                    client,
                    ollama_base,
                    st,
                    resident,
                    seat,
                    available,
                    omlx_available,
                    never_budget,
                    offload,
                )
                for seat in seats
            ]
        return {
            "guard_enabled": self.enabled(),
            "budget_source": (
                "fixed LOAD_GUARD_CEILING_GB" if _CEILING > 0 else "oMLX final_ceiling (live)"
            ),
            "ceiling_gib": None if st is None else _budget_bytes(st) / _GIB,
            "headroom_gib": None if headroom is None else headroom / _GIB,
            "idle_ollama_gib": idle_ollama / _GIB,
            "freeable_omlx_gib": freeable_omlx / _GIB,
            "margin_gib": _MARGIN / _GIB,
            "omlx_prefill_zone": _OMLX_PREFILL_ZONE,
            "available_gib": None if available is None else available / _GIB,
            "omlx_available_gib": None if omlx_available is None else omlx_available / _GIB,
            "never_fit_basis": _never_fit_basis(never_budget),
            "never_fit_budget_gib": None if never_budget is None else never_budget / _GIB,
            "ollama_residents": {
                name: {
                    "gib": self._ollama_size(name, size) / _GIB,
                    "hold": self._ollama_hold_reason(name) or "idle (evictable)",
                }
                for name, size in resident.items()
            },
            "omlx_residents": {
                str(m.get("id")): _omlx_resident_bytes(m) / _GIB
                for m in (st or {}).get("models") or []
                if m.get("loaded")
            },
            "seats": rows,
            "never_fit": [r["seat"] for r in rows if r["never_fit"]],
            "over_budget": [r["seat"] for r in rows if r["over_budget"]],
        }

    async def _seat_row(
        self,
        client: httpx.AsyncClient,
        base: str,
        status: dict[str, Any] | None,
        resident: dict[str, int],
        seat: dict[str, Any],
        available: float | None,
        omlx_available: float | None,
        never_budget: float | None,
        offload: dict[str, float],
    ) -> dict[str, Any]:
        """One seat's projected bytes per engine, what fits now, and what never fits."""
        model = str(seat.get("model") or "")
        omlx_model = str(seat.get("omlx_model") or "")
        ollama_gib: float | None = None
        if model:
            footprint = await self._need(client, base, model)
            key = (base, model_key(model))
            if self._sizes.get(key) or self._observed.get((OLLAMA, model_key(model))):
                ollama_gib = footprint / _GIB
        entry = _omlx_entry(status, omlx_model) if omlx_model else None
        omlx_gib = (
            (offload.get(omlx_model) or _omlx_projected_bytes(entry)) / _GIB if entry else None
        )
        resident_now = bool(
            (model and lookup_model(resident, model) is not None) or (entry and entry.get("loaded"))
        )
        served = ollama_gib is not None or omlx_gib is not None
        fits_ollama = (
            ollama_gib is not None and available is not None and ollama_gib * _GIB <= available
        )
        fits_omlx = (
            omlx_gib is not None
            and omlx_available is not None
            and omlx_gib * _GIB <= omlx_available
        )
        fits = resident_now or fits_ollama or fits_omlx
        best = min(gib for gib in (ollama_gib, omlx_gib) if gib is not None) if served else None
        return {
            "seat": str(seat.get("seat", "")),
            "model": model,
            "omlx_model": omlx_model if omlx_model else None,
            "stack_down_only": bool(seat.get("stack_down_only")),
            "resident": resident_now,
            "ollama_projected_gib": ollama_gib,
            "omlx_projected_gib": omlx_gib,
            "served": served,
            "fits": bool(fits) if served else None,
            "over_budget": bool(served and available is not None and not fits),
            "never_fit": bool(
                served
                and never_budget is not None
                and best is not None
                and best * _GIB > never_budget
            ),
        }

    async def reclaim_idle_memory(
        self, ollama_base: str, need: float, *, allow_recent: bool = False
    ) -> dict[str, Any]:
        """Unload idle residents through the same path used for cold-load admission."""
        if need <= 0:
            return {"unloads": [], "residents": []}
        recent_shield_s = 0.0 if allow_recent else _JOB_RECLAIM_RECENT_S
        job_token = _ADMIT_JOB_WORKSPACE.set("media")
        release = None
        try:
            deadline = time.monotonic() + load_wait_s()
            release = await self._acquire(OLLAMA, deadline, "job memory reclaim")
            async with self._client() as client:
                resident = await self._resident(client, ollama_base)
                capacity = await self._headroom(client)
                idle = self._ollama_idle(resident)
                if capacity is None:
                    requested = await self._free_ollama(
                        client,
                        ollama_base,
                        resident,
                        recent_shield_s=recent_shield_s,
                    )
                    unloads = [
                        {"engine": OLLAMA, "model": name, "status": "requested"}
                        for name in requested
                    ]
                else:
                    _, used = capacity
                    _, _, _, _, _, unloads = await self._free_idle_memory(
                        client,
                        ollama_base,
                        resident,
                        idle,
                        used,
                        need,
                        recent_shield_s=recent_shield_s,
                    )
                return {
                    "unloads": unloads,
                    "residents": await self._memory_residents(client, ollama_base),
                }
        finally:
            if release is not None:
                release()
            _ADMIT_JOB_WORKSPACE.reset(job_token)

    async def _memory_residents(
        self, client: httpx.AsyncClient, ollama_base: str
    ) -> list[dict[str, Any]]:
        holders = [
            {"engine": OLLAMA, "model": name, "reported_gib": round(size / _GIB, 1)}
            for name, size in (await self._resident(client, ollama_base)).items()
            if size > 0
        ]
        status = await self._omlx_status(client)
        holders.extend(
            {
                "engine": OMLX,
                "model": str(model.get("id") or ""),
                "reported_gib": round(_omlx_resident_bytes(model) / _GIB, 1),
            }
            for model in (status or {}).get("models") or []
            if model.get("loaded") and model.get("id")
        )
        return holders


class _Release:
    """Idempotent release of the cold-load lock; knows whether it has run."""

    def __init__(self, lock: asyncio.Lock, process_lock: Any = None) -> None:
        self._lock = lock
        self._process_lock = process_lock
        self.released = False

    def __call__(self) -> None:
        if not self.released:
            self.released = True
            try:
                if self._process_lock is not None:
                    fcntl.flock(self._process_lock.fileno(), fcntl.LOCK_UN)
                    self._process_lock.close()
            finally:
                self._lock.release()


def _omlx_entry(status: dict[str, Any] | None, model: str) -> dict[str, Any] | None:
    for m in (status or {}).get("models") or []:
        if m.get("id") == model:
            return m  # type: ignore[no-any-return]
    return None
