"""Shared engine-refusal classification for streaming and non-streaming dispatch."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

_UNIT_BYTES = {
    "gb": 1_000_000_000.0,
    "gib": float(1024**3),
    "mb": 1_000_000.0,
    "mib": float(1024**2),
}
_REQUIRED_RE = re.compile(r"prefill would require\s+~?\s*([\d.]+)\s*(gib|gb|mib|mb)", re.IGNORECASE)
_CURRENT_RE = re.compile(r"current\s+([\d.]+)\s*(gib|gb|mib|mb)", re.IGNORECASE)
_LIMIT_RE = re.compile(r"prefill limit is\s+([\d.]+)\s*(gib|gb|mib|mb)", re.IGNORECASE)


@dataclass(frozen=True)
class RefusalFigures:
    """Memory figures parsed from an engine's prefill refusal."""

    required_bytes: float | None = None
    current_bytes: float | None = None
    limit_bytes: float | None = None


@dataclass(frozen=True)
class RefusalDecision:
    """What an engine refusal is, with the evidence used to decide it."""

    kind: str
    evidence: str


def _figure(pattern: re.Pattern[str], detail: str) -> float | None:
    match = pattern.search(detail or "")
    if match is None:
        return None
    try:
        return float(match.group(1)) * _UNIT_BYTES[match.group(2).lower()]
    except (KeyError, ValueError):
        return None


def parse_prefill_figures(detail: str) -> RefusalFigures:
    """Parse oMLX's prefill refusal memory figures (GB/MB as printed, decimal)."""
    return RefusalFigures(
        required_bytes=_figure(_REQUIRED_RE, detail),
        current_bytes=_figure(_CURRENT_RE, detail),
        limit_bytes=_figure(_LIMIT_RE, detail),
    )


def estimate_fits_after_drain(figures: RefusalFigures, state: dict[str, Any]) -> bool | None:
    """Whether the refused prompt fits the prefill limit once in-flight work drains."""
    limit = figures.limit_bytes or state.get("prefill_limit")
    required = figures.required_bytes
    if limit is None or required is None:
        return None
    current = figures.current_bytes
    if current is None:
        current = state.get("current_model_memory")
    resident_total = state.get("resident_total_bytes")
    in_flight_extra = 0.0
    if current is not None and resident_total is not None:
        in_flight_extra = max(0.0, float(current) - float(resident_total))
    return max(0.0, required - in_flight_extra) <= float(limit)


def _gib(value: Any) -> str:
    if value is None:
        return "?"
    try:
        return f"{float(value) / 1_000_000_000:.2f}GB"
    except (TypeError, ValueError):
        return "?"


def _engine_name(engine: str | None, backend: Any) -> str:
    if engine:
        return engine
    return str(getattr(backend, "type", "") or "")


def log_decision(
    kind: str,
    evidence: str,
    *,
    workspace_id: str = "",
    engine: str = "",
    model: str = "",
    status: int | None = None,
) -> None:
    """One line naming each refusal decision and the evidence it used."""
    logger.info(
        "refusal decision: kind=%s workspace=%s engine=%s model=%s status=%s evidence=%s",
        kind,
        workspace_id or "-",
        engine or "-",
        model or "-",
        status,
        evidence,
    )


async def classify_refusal(
    backend: Any,
    model: str,
    status: int | None,
    detail: str,
    *,
    workspace_id: str = "",
    engine: str | None = None,
) -> RefusalDecision:
    """Classify one engine refusal from its wording plus live guard/engine state."""
    from portal.platform.inference.router.non_streaming import _is_capacity_error

    engine_name = _engine_name(engine, backend)
    # oMLX 409 unload-pending: the seat's own unload raced the next hop; retry after it lands.
    if engine_name == "omlx" and status == 409 and "unload is pending" in (detail or "").lower():
        return RefusalDecision("unload_pending", f"status=409 detail={(detail or '')[:160]!r}")
    capacity = _is_capacity_error(detail or "")
    if not capacity or status not in (None, 0, 200, 400, 507):
        kind = "request_error" if status in (400, 413, 422) else "engine_failure"
        return RefusalDecision(kind, f"status={status} detail={(detail or '')[:160]!r}")
    if engine_name != "omlx":
        return RefusalDecision(
            "capacity_exhausted",
            f"status={status} engine={engine_name} capacity refusal outside oMLX",
        )

    from portal.platform.inference import load_guard

    guard = load_guard.GUARD
    try:
        state = (
            await guard.refusal_state(engine_name, model)
            if guard is not None and guard.enabled()
            else {}
        )
    except Exception as exc:  # noqa: BLE001 — an unreadable state keeps existing free-and-retry
        logger.warning("refusal_state failed for %s:%s: %s", engine_name, model, exc)
        state = {}
    figures = parse_prefill_figures(detail or "")
    fits = estimate_fits_after_drain(figures, state)
    queue = int(state.get("active_requests") or 0) + int(state.get("waiting_requests") or 0)
    busy = bool(
        state.get("model_busy")
        or state.get("model_active")
        or queue > 0
        or int(state.get("engine_in_flight") or 0) > 0
    )
    evidence = (
        f"status={status} resident={state.get('resident')} busy={busy} queue={queue} "
        f"in_flight={state.get('engine_in_flight')} "
        f"required={_gib(figures.required_bytes)} "
        f"current={_gib(figures.current_bytes if figures.current_bytes is not None else state.get('current_model_memory'))} "
        f"limit={_gib(figures.limit_bytes if figures.limit_bytes is not None else state.get('prefill_limit'))} "
        f"fits_after_drain={fits} "
        f"freeable_ollama={len(state.get('freeable_ollama') or [])} "
        f"headroom={_gib(state.get('headroom'))}"
    )
    if state.get("resident") and busy and fits is True:
        return RefusalDecision("transient_contention", evidence)
    freeable = state.get("freeable_ollama")
    if freeable is None or freeable:
        if not state:
            evidence += " state=unavailable"
        return RefusalDecision("capacity_freeable", evidence)
    return RefusalDecision("capacity_exhausted", evidence)


async def wait_engine_idle(engine: Any, model: str, *, workspace_id: str = "") -> bool:
    """Wait on the guard's activity event for in-flight work on engine/model to drain."""
    from portal.platform.inference import load_guard

    engine_name = engine if isinstance(engine, str) else str(getattr(engine, "type", "") or "")
    guard = load_guard.GUARD
    if guard is None or not guard.enabled():
        return False
    waited = await guard.wait_model_idle(engine_name, model)
    logger.info(
        "refusal decision: kind=wait_idle workspace=%s engine=%s model=%s waited=%s",
        workspace_id or "-",
        engine_name or "-",
        model or "-",
        waited,
    )
    return waited


async def free_idle_residents() -> list[str]:
    """Existing free-and-retry action: free idle Ollama residents for oMLX memory."""
    from portal.platform.inference.router.backend_introspect import free_ollama_for_omlx

    return await free_ollama_for_omlx()


def candidate_model(backend: Any, workspace_id: str) -> str:
    """The model ``backend`` would serve for ``workspace_id`` (non-stream resolution order)."""
    from portal.platform.inference.router.workspaces import WORKSPACES

    hint = str(WORKSPACES.get(workspace_id, {}).get("model_hint") or "")
    if hint:
        resolved = backend.resolve_model(hint)
        if resolved is not None:
            return str(resolved)
    resolved = backend.resolve_model(workspace_id)
    if resolved is not None:
        return str(resolved)
    models = getattr(backend, "models", None) or []
    return str(models[0]) if models else ""


async def fallback_blocked_by_primary(
    primary_backend: Any,
    primary_model: str,
    fallback_backend: Any,
    fallback_model: str,
    *,
    workspace_id: str = "",
) -> tuple[bool, str]:
    """Whether a fallback cannot fit while the primary seat stays resident."""
    from portal.platform.inference import load_guard

    guard = load_guard.GUARD
    primary_engine = str(getattr(primary_backend, "type", "") or "")
    fallback_engine = str(getattr(fallback_backend, "type", "") or "")
    if guard is None or not guard.enabled():
        return False, "guard disabled"
    if not primary_model or not fallback_model:
        return False, "model unresolved"
    try:
        primary_state = await guard.refusal_state(primary_engine, primary_model)
    except Exception as exc:  # noqa: BLE001 — unmeasurable never blocks service
        return False, f"primary state unavailable: {type(exc).__name__}"
    if not primary_state.get("resident"):
        return False, f"primary={primary_model} not resident"
    try:
        fallback_state = await guard.refusal_state(fallback_engine, fallback_model)
    except Exception as exc:  # noqa: BLE001
        return False, f"fallback state unavailable: {type(exc).__name__}"
    if fallback_state.get("resident"):
        return False, f"fallback={fallback_model} already resident"
    base = guard.ollama_base()
    if not base:
        return False, "no ollama base to measure"
    try:
        plan = await guard.plan(
            base,
            [(primary_engine, primary_model), (fallback_engine, fallback_model)],
        )
    except Exception as exc:  # noqa: BLE001 — unmeasurable leaves fallback available
        return False, f"plan unavailable: {type(exc).__name__}"
    fits = plan.get("fits")
    evidence = (
        f"primary={primary_engine}:{primary_model} "
        f"resident_gib={float(primary_state.get('resident_bytes') or 0) / 1024**3:.1f} "
        f"fallback={fallback_engine}:{fallback_model} "
        f"need_gib={plan.get('need_gib')} available_gib={plan.get('available_gib')} "
        f"headroom_gib={plan.get('headroom_gib')} fits={fits}"
    )
    return fits is False, evidence
