"""portal_channels/dispatcher.py

Shared pipeline call logic for all channel adapters (Telegram, Slack, future).
Provides both sync and async variants for use in different event loop contexts.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any

import httpx

logger = logging.getLogger(__name__)

PIPELINE_URL = os.environ.get("PIPELINE_URL", "http://localhost:9099")
PIPELINE_API_KEY = os.environ.get("PIPELINE_API_KEY") or "portal-pipeline"
if PIPELINE_API_KEY == "portal-pipeline" and not os.environ.get("PIPELINE_API_KEY"):
    import logging as _log

    _log.getLogger(__name__).warning(
        "PIPELINE_API_KEY not set — using insecure default. Set in .env."
    )
PIPELINE_TIMEOUT = float(os.environ.get("PIPELINE_TIMEOUT", "120"))
PIPELINE_RETRIES = int(os.environ.get("PIPELINE_RETRIES", "3"))
PIPELINE_RETRY_BASE = float(os.environ.get("PIPELINE_RETRY_BASE", "1.0"))

VALID_WORKSPACES = frozenset(
    {
        "auto",
        "ai-council",
        "auto-coding",
        "auto-daily",
        "general-fast",
        "general-deep",
        "auto-nemotron",
        "auto-spl",
        "auto-security",
        "security-reviewer",
        "security-investigator",
        # Hunt reasoning seat: called by the hunt, never by a channel user, but
        # the set must match the pipeline's workspace set exactly.
        "hunt-reasoning",
        # OWUI task seat, listed so the channel roster matches the pipeline catalog.
        "task-router",
        "auto-general-uncensored::creative",
        "auto-general-uncensored::throwaway",
        "auto-general-uncensored::throwaway-gemma4-heretic",
        "auto-general-uncensored::throwaway-ornith15",
        "auto-reasoning",
        "auto-council",
        "auto-documents",
        "auto-video",
        "auto-image",
        "auto-music",
        "auto-research",
        "auto-vision",
        "auto-research::data",
        "auto-compliance",
        "compliance-reading",
        # PIPELINE_ALIGNMENT_V1 §P1/§P2: compliance-owned engine seats (not
        # conversation lanes, not exposed to OWUI) — listed so the dispatcher
        # matches the pipeline's workspace set exactly.
        "compliance-council-qwen38",
        "compliance-council-granite41",
        "compliance-council-deepseek-r1",
        "compliance-reading-overflow",
        "compliance-mapping",
        "auto-math",
        "auto-audio",
        # Coding capability benchmark workspaces (user-selected only)
        "bench-qwen3-coder-30b",
        "bench-glm",
        "bench-granite41-8b",
        "bench-granite41-30b",
        "bench-qwen35-abliterated",
        # V6 candidate benches (TASK_MODEL_REFRESH_V6)
        "bench-omnicoder2",
        # May 2026 additions (TASK_BENCH_COVERAGE_V1)
        # V7 adds (PHASE_PLAN_MODEL_REFRESH_V7_V2)
        # V7 catalog refresh (TASK_MODEL_REFRESH_V7)
        # V8 quant-trueup (TASK_QUANT_TRUEUP_V1)
        "bench-gemma4-26b-optiq",
        "bench-huihui-qwen36-27b",
        "bench-huihui-qwen36-35b-a3b",
        # TASK_MODEL_FLEET_REFRESH_V2 Phase 4 adds
        # V8 model refresh (TASK_MODEL_REFRESH_V8)
        "bench-gemma4-e4b-qat",
        "bench-nex-n2-mini",
        # V8 uncensored candidates (TASK_MODEL_REFRESH_V8_UNCENSORED)
        # V9 candidate benches (TASK_MODEL_EVAL_V9_CANDIDATES)
        "bench-e2b-pentest",
        # June 2026 new production workspaces
        "auto-bigfix",
        "auto-cad",
        # June 2026 bench candidates
        # June 2026 uncensored coding + stranded-model lanes (TASK_CODING_UNCENSORED_LANES_V1)
        "auto-documents::extract-uncensored",
        "auto-general-uncensored",
        # June 2026 AppSec bench candidate
        # June 2026 diffusion research bench
        # May 2026 specialist MLX production workspaces
        "tools-specialist",
        # June 2026 security bench exec-chain workspaces (pipeline-routed)
        "bench-exec-reasoning",
        # TASK_LFM_AGENTWORLD_ROUTER_V1
        # TASK_MODEL_EVAL_V10_CANDIDATES — bench-ornith-9b, bench-qwythos-9b,
        # bench-glm47f-claude-distill dropped 2026-06-30 (operator verdict: Drop)
        # Bench candidates 2026-06-30 (intake V11) — bench-only, PROMOTE_POLICY=confirm
        # V13-B candidate intake 2026-07-08 — bench-only, PROMOTE_POLICY=confirm
    }
)


def _build_payload(messages: list[dict[str, Any]], workspace: str) -> dict[str, Any]:
    """Build the OpenAI-compatible chat completion payload."""
    return {
        "model": workspace,
        "messages": messages,
        "stream": False,
    }


def _auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {PIPELINE_API_KEY}"}


async def call_pipeline_async(
    text: str,
    workspace: str,
    history: list[dict[str, Any]] | None = None,
    variant: str | None = None,
) -> str:
    """Call the Portal Pipeline asynchronously with retry on transient errors.

    Retries up to PIPELINE_RETRIES times with exponential backoff.
    Retries on: connection errors, timeouts, 5xx responses.
    Does NOT retry on: 4xx client errors, authentication failures.
    """
    messages = list(history or [])
    messages.append({"role": "user", "content": text})
    payload = _build_payload(messages, workspace)
    params = {"variant": variant} if variant else None

    last_exc: Exception | None = None
    for attempt in range(PIPELINE_RETRIES):
        try:
            async with httpx.AsyncClient(timeout=PIPELINE_TIMEOUT) as client:
                resp = await client.post(
                    f"{PIPELINE_URL}/v1/chat/completions",
                    json=payload,
                    params=params,
                    headers=_auth_headers(),
                )
                if resp.status_code >= 500 and attempt < PIPELINE_RETRIES - 1:
                    wait = PIPELINE_RETRY_BASE * (2**attempt)
                    logger.warning(
                        "Pipeline returned %s on attempt %d/%d — retrying in %.1fs",
                        resp.status_code,
                        attempt + 1,
                        PIPELINE_RETRIES,
                        wait,
                    )
                    await asyncio.sleep(wait)
                    continue
                resp.raise_for_status()
                return str(resp.json()["choices"][0]["message"]["content"])

        except (httpx.ConnectError, httpx.TimeoutException, httpx.RemoteProtocolError) as e:
            last_exc = e
            if attempt < PIPELINE_RETRIES - 1:
                wait = PIPELINE_RETRY_BASE * (2**attempt)
                logger.warning(
                    "Pipeline connection error on attempt %d/%d — retrying in %.1fs: %s",
                    attempt + 1,
                    PIPELINE_RETRIES,
                    wait,
                    e,
                )
                await asyncio.sleep(wait)
            else:
                raise

    raise last_exc or RuntimeError("Pipeline call failed after all retries")


def call_pipeline_sync(text: str, workspace: str, variant: str | None = None) -> str:
    """Call the Portal Pipeline synchronously with retry on transient errors.

    Used by Slack bolt handlers which run in a thread pool.
    """
    messages = [{"role": "user", "content": text}]
    payload = _build_payload(messages, workspace)
    params = {"variant": variant} if variant else None

    last_exc: Exception | None = None
    for attempt in range(PIPELINE_RETRIES):
        try:
            with httpx.Client(timeout=PIPELINE_TIMEOUT) as client:
                resp = client.post(
                    f"{PIPELINE_URL}/v1/chat/completions",
                    json=payload,
                    params=params,
                    headers=_auth_headers(),
                )
                if resp.status_code >= 500 and attempt < PIPELINE_RETRIES - 1:
                    wait = PIPELINE_RETRY_BASE * (2**attempt)
                    logger.warning(
                        "Pipeline returned %s on attempt %d/%d — retrying in %.1fs",
                        resp.status_code,
                        attempt + 1,
                        PIPELINE_RETRIES,
                        wait,
                    )
                    time.sleep(wait)
                    continue
                resp.raise_for_status()
                return str(resp.json()["choices"][0]["message"]["content"])

        except (httpx.ConnectError, httpx.TimeoutException, httpx.RemoteProtocolError) as e:
            last_exc = e
            if attempt < PIPELINE_RETRIES - 1:
                wait = PIPELINE_RETRY_BASE * (2**attempt)
                logger.warning(
                    "Pipeline connection error on attempt %d/%d — retrying in %.1fs: %s",
                    attempt + 1,
                    PIPELINE_RETRIES,
                    wait,
                    e,
                )
                time.sleep(wait)
            else:
                raise

    raise last_exc or RuntimeError("Pipeline call failed after all retries")


def is_valid_workspace(workspace: str) -> bool:
    """Return True if workspace is a recognised Portal workspace ID."""
    return workspace in VALID_WORKSPACES
