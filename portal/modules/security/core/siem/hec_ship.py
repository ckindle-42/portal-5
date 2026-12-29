"""Ship lab telemetry to Splunk HEC.

POST /services/collector/event, auth 'Splunk <token>'.
"""

from __future__ import annotations

import json
import os
import socket
import time
from typing import Any
from urllib.parse import urlparse

import httpx

HEC_URL = os.environ.get("LAB_SPLUNK_HEC_URL", "https://portal5-lab-splunk:8088")
HEC_TOKEN = os.environ.get("LAB_SPLUNK_HEC_TOKEN", "")
INDEX = os.environ.get("LAB_SPLUNK_INDEX", "portal5_lab")


def _hec_token_missing() -> str | None:
    """Say so clearly when the lab Splunk HEC token was never configured."""
    if not HEC_TOKEN:
        return (
            "LAB_SPLUNK_HEC_TOKEN is not set — set it in .env (never commit .env) "
            "before shipping to the lab Splunk HEC"
        )
    return None


def _dns_hint(exc: Exception) -> str | None:
    """Name the fix when the HEC host itself fails DNS resolution."""
    cur: BaseException | None = exc
    for _ in range(5):
        if cur is None:
            return None
        if isinstance(cur, socket.gaierror):
            host = urlparse(HEC_URL).hostname
            return (
                f"HEC host '{host}' does not resolve (HEC_URL={HEC_URL}); export "
                "LAB_SPLUNK_HEC_URL with a host reachable from this runner"
            )
        cur = cur.__cause__ or cur.__context__
    return None


def ship(
    event: dict[str, Any] | str,
    *,
    sourcetype: str,
    host: str,
    source: str = "portal5-bench",
    index: str = INDEX,
    dry_run: bool = False,
    event_time: float | None = None,
    evidence_origin: str | None = None,
    evidence_provenance: str | None = None,
    episode_id: str | None = None,
) -> dict[str, Any]:
    """Post one event to HEC. Returns {'ok': bool, 'code': int|None, 'dry_run'?: True}.

    event_time overrides the HEC 'time' field (epoch seconds) — pass the real
    attack time so the event lands on the SIEM timeline as if it happened then,
    instead of at whatever moment it happened to get shipped.
    """
    envelope = {
        "time": event_time if event_time is not None else time.time(),
        "host": host,
        "source": source,
        "sourcetype": sourcetype,
        "index": index,
        "event": event,
    }
    fields = {
        key: value
        for key, value in {
            "evidence_origin": evidence_origin,
            "evidence_provenance": evidence_provenance,
            "episode_id": episode_id,
        }.items()
        if value
    }
    if fields:
        envelope["fields"] = fields
    if dry_run:
        return {"ok": True, "dry_run": True, "envelope": envelope}
    missing = _hec_token_missing()
    if missing:
        return {"ok": False, "code": None, "error": missing}
    try:
        r = httpx.post(
            f"{HEC_URL.rstrip('/')}/services/collector/event",
            headers={"Authorization": f"Splunk {HEC_TOKEN}"},
            json=envelope,
            verify=False,
            timeout=15.0,
        )
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        return {"ok": r.status_code == 200 and body.get("code") == 0, "code": r.status_code}
    except Exception as e:
        return {"ok": False, "code": None, "error": _dns_hint(e) or str(e)}


def ship_batch(
    events: list[dict[str, Any] | str],
    *,
    sourcetype: str,
    host: str,
    index: str = INDEX,
    dry_run: bool = False,
    event_time: float | None = None,
    event_times: list[float] | None = None,
    evidence_origin: str | None = None,
    evidence_provenance: str | None = None,
    episode_id: str | None = None,
    source: str | None = None,
    fields: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Batch to /services/collector/event (newline-concatenated event objects).

    ``event_time`` overrides the HEC 'time' field (epoch seconds) for every
    event in the batch -- pass the real attack time so the batch lands on the
    SIEM timeline as if it happened then, instead of at ship time.  When
    ``event_times`` is given (one epoch per event, parallel to ``events``),
    each event carries its own original time in a single POST -- required for
    bulk corpus ingest where events span years and per-second batching would
    otherwise spawn one HTTP call per second (SA5.4).
    """
    if dry_run:
        return {"ok": True, "dry_run": True, "count": len(events)}
    missing = _hec_token_missing()
    if missing:
        return {"ok": False, "code": None, "error": missing}
    if event_times is not None:
        if len(event_times) != len(events):
            raise ValueError("event_times must be parallel to events")
        stamps = event_times
    else:
        stamps = [event_time if event_time is not None else time.time()] * len(events)

    def _envelope(e: dict[str, Any] | str, stamp: float) -> dict[str, Any]:
        envelope = {
            "time": stamp,
            "host": host,
            "source": source
            if source is not None
            else f"portal5:{evidence_origin or 'unclassified'}",
            "sourcetype": sourcetype,
            "index": index,
            "event": e,
        }
        indexed_fields = fields
        if indexed_fields is None:
            indexed_fields = {
                key: value
                for key, value in {
                    "evidence_origin": evidence_origin,
                    "evidence_provenance": evidence_provenance,
                    "episode_id": episode_id,
                }.items()
                if value
            }
        if indexed_fields:
            envelope["fields"] = indexed_fields
        return envelope

    payload = "\n".join(
        json.dumps(_envelope(e, stamp)) for e, stamp in zip(events, stamps, strict=True)
    )
    try:
        r = httpx.post(
            f"{HEC_URL.rstrip('/')}/services/collector/event",
            headers={"Authorization": f"Splunk {HEC_TOKEN}"},
            content=payload,
            verify=False,
            timeout=30.0,
        )
        return {"ok": r.status_code == 200, "code": r.status_code, "count": len(events)}
    except Exception as e:
        return {"ok": False, "code": None, "error": _dns_hint(e) or str(e)}
