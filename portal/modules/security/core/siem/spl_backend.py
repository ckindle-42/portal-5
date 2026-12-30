"""SplunkBackend — Splunk telemetry adapter implementing TelemetryBackend protocol.

Queries via /services/search/jobs/export (oneshot, json) — single round-trip,
no job-poll loop.  Returns per-row structure for downstream correlation.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx

from .cim_scope import CoverageGapError, coverage_gap

# Host-field priority order for row extraction
_HOST_FIELDS = ("host", "ComputerName", "dest", "Computer", "src")
_EPISODE_PIPE_COMMANDS = frozenset(
    {
        "search",
        "where",
        "regex",
        "fields",
        "table",
        "head",
        "sort",
        "stats",
        "dedup",
        "eval",
        "rex",
        "spath",
        "rename",
        "bin",
        "bucket",
        "timechart",
        "top",
        "rare",
        "transaction",
    }
)


def _iter_json_objects(text: str) -> Iterator[Any]:
    """Yield each top-level JSON object from a Splunk export response body.

    The export endpoint emits one JSON object per result, but a raw event
    (e.g. an indexed binary payload) can carry a literal, unescaped newline
    inside a string value -- live-verified against a botsv2 window whose
    `_raw` held binary content. Splitting on `\\n` then cuts that object
    across two lines, `json.loads` throws on the truncated fragment, and the
    record silently vanishes (surfacing later as `SampledWindowError`).
    Incremental decoding over the whole body sidesteps line boundaries
    entirely: each `raw_decode` consumes exactly one well-formed object
    regardless of what its string values contain, then resumes from there.
    """
    decoder = json.JSONDecoder()
    idx = 0
    length = len(text)
    while idx < length:
        while idx < length and text[idx] in " \t\r\n":
            idx += 1
        if idx >= length:
            break
        try:
            obj, end = decoder.raw_decode(text, idx)
        except json.JSONDecodeError:
            break
        yield obj
        idx = end


_SPLUNK_DEFAULTS = {
    "LAB_SPLUNK_URL": "https://portal5-lab-splunk:8089",
    "LAB_SPLUNK_USER": "admin",
    "LAB_SPLUNK_PASSWORD": "",
    "LAB_SPLUNK_INDEX": "portal5_lab",
    "LAB_SPLUNK_VERIFY": "true",
}


def _repo_env_file() -> Path | None:
    """Walk up from this file to the repo .env — launchd services never source it."""
    for parent in Path(__file__).resolve().parents:
        candidate = parent / ".env"
        if candidate.is_file():
            return candidate
    return None


def _dotenv_splunk_values() -> dict[str, str]:
    """Read only the LAB_SPLUNK_* keys from .env; never executed, never exported."""
    env_file = _repo_env_file()
    if env_file is None:
        return {}
    try:
        text = env_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return {}
    values: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        for key in _SPLUNK_DEFAULTS:
            if key not in values and line.startswith(f"{key}="):
                values[key] = line.partition("=")[2].strip().strip("\"'")
    return values


def _splunk_setting(key: str, dotenv: dict[str, str]) -> str:
    """os.environ wins over .env wins over the default; a blank env value counts as absent."""
    value = os.environ.get(key)
    if value is None or not value.strip():
        value = dotenv.get(key) or _SPLUNK_DEFAULTS[key]
    return value


def splunk_verify() -> bool:
    """Whether the Splunk connection checks the server's certificate: on unless the lab says off."""
    value = _splunk_setting("LAB_SPLUNK_VERIFY", _dotenv_splunk_values())
    return value.strip().lower() not in {"0", "false", "no", "off"}


class SplunkBackend:
    """Splunk telemetry backend — real SPL via the REST export endpoint."""

    name = "splunk"

    def __init__(self) -> None:
        dotenv = _dotenv_splunk_values()
        self.url = _splunk_setting("LAB_SPLUNK_URL", dotenv)
        self.user = _splunk_setting("LAB_SPLUNK_USER", dotenv)
        self.pw = _splunk_setting("LAB_SPLUNK_PASSWORD", dotenv)
        self.index = _splunk_setting("LAB_SPLUNK_INDEX", dotenv)

    def _run_search(self, search: str, earliest: str, latest: str) -> list[dict[str, Any]]:
        """POST one SPL search to the export endpoint and parse hits into rows.

        Shared by the exact technique-SPL query and the broad discovery
        fallback below — same request/parse path, different search string.
        """
        r = httpx.post(
            f"{self.url.rstrip('/')}/services/search/jobs/export",
            auth=(self.user, self.pw),
            verify=splunk_verify(),
            timeout=90.0,
            data={
                "search": search,
                "exec_mode": "oneshot",
                "earliest_time": earliest,
                "latest_time": latest,
                "output_mode": "json",
                # This lab's Splunk instance renders `_time` as a locale-style
                # string ("2018-08-20 15:17:58.000 GMT") by default, not an
                # epoch -- live-verified against botsv3. Requesting raw epoch
                # seconds directly is far more robust than parsing that
                # string client-side, and avoids the silent fallback below
                # ever firing on a real event's own timestamp.
                "time_format": "%s",
            },
        )
        r.raise_for_status()

        rows: list[dict[str, Any]] = []
        for obj in _iter_json_objects(r.text):
            if obj.get("preview") is True:
                continue
            if "result" not in obj:
                continue
            result = obj.get("result", obj)

            _time_raw = result.get("_time", "")
            try:
                _time = float(_time_raw) if _time_raw else time.time()
            except (ValueError, TypeError):
                _time = time.time()

            host = ""
            for hf in _HOST_FIELDS:
                if result.get(hf):
                    host = str(result[hf])
                    break

            fields = {k: v for k, v in result.items() if k != "_time" and k not in _HOST_FIELDS}
            line = json.dumps(result)
            rows.append({"_time": _time, "host": host, "raw": line, "fields": fields})
        gap = coverage_gap(search, self.url, (self.user, self.pw), verify=splunk_verify())
        if gap:
            raise CoverageGapError(gap)
        return rows

    def query(self, technique_id: str, window: dict[str, Any]) -> dict[str, Any]:
        """Run the SPL for technique_id via /services/search/jobs/export (oneshot, json).

        This legacy technique-specific method never performs a broad fallback.
        Returning an episode-wide haystack once per expected technique
        duplicates the same event under the answer-key labels and turns
        unrelated ambient data into apparent supporting evidence.

        Returns:
            {
                "rows": [{"_time": float, "host": str, "raw": str, "fields": dict}, ...],
                "source": "live" | "live-broad-fallback" | "synthetic-fallback" | "synthetic",
                "backend": "splunk",
                "spl": str,
                "query_id": str (sha256[:12]),
                "time_bounds": {"earliest": ..., "latest": ...},
                "error": str | None,
                "telemetry": str,  # backward compat: "\n".join(raw for rows)
            }
        """
        from .spl_detections import spl_for

        spl = spl_for(technique_id)
        earliest = window.get("earliest", "-15m")
        latest = window.get("latest", "now")
        time_bounds = {"earliest": earliest, "latest": latest}

        # Query ID for provenance tracking
        qid_src = f"{spl or ''}{earliest}{latest}{technique_id}"
        query_id = hashlib.sha256(qid_src.encode()).hexdigest()[:12]

        rows: list[dict[str, Any]] = []
        error: str | None = None
        if spl:
            search = (
                spl
                if spl.strip().startswith("search") or "|" in spl.split()[0:1]
                else f"search {spl}"
            )
            try:
                rows = self._run_search(search, earliest, latest)
            except Exception as e:
                error = str(e)

        source = "live" if rows else "synthetic-fallback"

        telemetry = "\n".join(r["raw"] for r in rows)

        return {
            "rows": rows,
            "source": source,
            "backend": self.name,
            "spl": spl,
            "query_id": query_id,
            "time_bounds": time_bounds,
            "error": error,
            "telemetry": telemetry,
        }

    def query_episode(
        self,
        window: dict[str, Any],
        *,
        episode_id: str,
        host: str | None = None,
        limit: int = 500,
    ) -> dict[str, Any]:
        """Return one unlabeled, episode-scoped telemetry haystack.

        Ground-truth technique IDs are intentionally absent from this API.
        ``episode_id`` is an indexed HEC field attached at collection time, so
        concurrent or back-to-back runs cannot contaminate one another.
        """
        earliest = window.get("earliest", "-15m")
        latest = window.get("latest", "now")
        clauses = [f"index={self.index}", f'episode_id="{episode_id}"']
        if host:
            clauses.append(f'host="{host}"')
        search = f"search {' '.join(clauses)} | head {max(1, min(int(limit), 5000))}"
        error: str | None = None
        try:
            rows = self._run_search(search, earliest, latest)
        except Exception as exc:
            rows = []
            error = str(exc)
        origins: set[str] = set()
        for row in rows:
            fields = row.get("fields", {})
            origin = fields.get("evidence_origin")
            source = str(fields.get("source", ""))
            if origin:
                origins.add(str(origin))
            elif source.startswith("portal5:"):
                origins.add(source.split(":", 1)[1])
        return {
            "rows": rows,
            "source": "observed" if rows else "empty",
            "origins": sorted(origins),
            "backend": self.name,
            "spl": search,
            "time_bounds": {"earliest": earliest, "latest": latest},
            "error": error,
            "telemetry": "\n".join(row["raw"] for row in rows),
        }

    def query_episode_ids(
        self,
        window: dict[str, Any],
        *,
        episode_ids: set[str] | frozenset[str],
    ) -> dict[str, int]:
        """Return indexed counts for many episodes in one Splunk search.

        The query intentionally retrieves the episode-id census once and
        intersects locally.  Expanding thousands of IDs into an SPL ``OR``
        clause is slower and can exceed request limits.
        """
        if not episode_ids:
            return {}
        earliest = window.get("earliest", "-24h")
        latest = window.get("latest", "now")
        rows = self._run_search(
            f"search index={self.index} episode_id=* | stats count by episode_id",
            earliest,
            latest,
        )
        counts: dict[str, int] = {}
        for row in rows:
            fields = row.get("fields") or {}
            episode_id = str(fields.get("episode_id") or "")
            if episode_id in episode_ids:
                counts[episode_id] = int(fields.get("count") or 0)
        return counts

    def query_freeform(
        self,
        spl: str,
        window: dict[str, Any],
        *,
        episode_id: str,
        host: str | None = None,
    ) -> dict[str, Any]:
        """Execute blue's requested SPL inside an immutable episode scope."""
        earliest = window.get("earliest", "-15m")
        latest = window.get("latest", "now")
        requested = (spl or "").strip()
        if any(token in requested for token in ("[", "]", "`", ";")):
            return {
                "rows": [],
                "source": "empty",
                "origin": "observed_query",
                "backend": self.name,
                "spl": "",
                "requested_spl": spl,
                "time_bounds": {"earliest": earliest, "latest": latest},
                "error": "query rejected: subsearches and command separators are not allowed",
                "telemetry": "",
            }
        if requested.lower().startswith("search "):
            requested = requested[7:].strip()
        pipeline = requested.split("|")
        for segment in pipeline[1:]:
            command = segment.strip().split(maxsplit=1)[0].lower() if segment.strip() else ""
            if command not in _EPISODE_PIPE_COMMANDS:
                return {
                    "rows": [],
                    "source": "empty",
                    "origin": "observed_query",
                    "backend": self.name,
                    "spl": "",
                    "requested_spl": spl,
                    "time_bounds": {"earliest": earliest, "latest": latest},
                    "error": f"query rejected: pipeline command {command!r} is not allowed",
                    "telemetry": "",
                }
        base = f'search index={self.index} episode_id="{episode_id}"'
        if host:
            base += f' host="{host}"'
        search = f"{base} | search {requested}" if requested else f"{base} | head 500"
        try:
            rows = self._run_search(search, earliest, latest)
            error = None
        except Exception as exc:
            rows = []
            error = str(exc)
        return {
            "rows": rows,
            "source": "observed" if rows else "empty",
            "origin": "observed_query",
            "backend": self.name,
            "spl": search,
            "requested_spl": spl,
            "time_bounds": {"earliest": earliest, "latest": latest},
            "error": error,
            "telemetry": "\n".join(row["raw"] for row in rows),
        }
