"""Whether a CIM data-model search could see the indexes it named.

Each `cim_<Model>_indexes` macro lists the index patterns its model reads. An index outside them,
or a summaries-only search over unfinished summaries, answers with fewer rows or none, and that is
not absence. `coverage_gap` says so in words an analyst can read.
"""

from __future__ import annotations

import fnmatch
import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import httpx

#: The app whose copy of the index macros wins (docs/hunt/SPLUNK_SETUP_RUNBOOK.md).
SCOPE_APP = "portal5_hunt_setup"
_NAMED_LIMIT = 5

Get = Callable[[str], Mapping[str, Any]]

_MODEL = re.compile(r"\bfrom\s+datamodel\s*[=:]\s*\"?([A-Za-z_]\w*)", re.IGNORECASE)
_INDEX = re.compile(r"(?<![\w.])index\s*(?:=|::)\s*(?:\"([^\"]*)\"|([\w.*-]+))", re.IGNORECASE)
_INDEX_IN = re.compile(r"(?<![\w.])index\s+IN\s*\(([^()]*)\)", re.IGNORECASE)
_PATTERN_LIST = re.compile(r"\(?\s*index=[\w.*-]+(?:\s+OR\s+index=[\w.*-]+)*\s*\)?")
_SUMMARIES_ONLY = re.compile(r"\bsummariesonly\s*=\s*(?:t|true|1)\b", re.IGNORECASE)
_NOT_ABSENCE = "Finding nothing does not mean there was nothing."


class CoverageGapError(RuntimeError):
    """The search ran, but its rows are not everything the index holds."""


def _named(search: str) -> set[str]:
    names = {(quoted or bare).strip() for quoted, bare in _INDEX.findall(search)}
    for body in _INDEX_IN.findall(search):
        names.update(item.strip().strip('"') for item in body.split(","))
    return {name for name in names if name}


def _some(names: Sequence[str]) -> str:
    shown = ", ".join(names[:_NAMED_LIMIT])
    rest = len(names) - _NAMED_LIMIT
    return f"{shown} and {rest} more" if rest > 0 else shown


def _index_gap(get: Get, model: str, named: set[str]) -> str | None:
    macro = f"cim_{model}_indexes"
    entries = get(f"/servicesNS/nobody/{SCOPE_APP}/configs/conf-macros/{macro}").get("entry")
    definition = str(entries[0]["content"].get("definition") or "") if entries else ""
    if not _PATTERN_LIST.fullmatch(definition):
        return f"Which indexes the {model} data model covers is unknown. {_NOT_ABSENCE}"
    patterns = re.findall(r"index=([\w.*-]+)", definition)
    if not named:
        return (
            f"This search named no index, and the {model} data model covers only "
            f"{_some(patterns)}. {_NOT_ABSENCE}"
        )
    # A wildcard is covered only when one macro pattern takes in everything it can match.
    outside = sorted(
        name for name in named if not any(fnmatch.fnmatchcase(name, item) for item in patterns)
    )
    if not outside:
        return None
    return f"The {model} data model does not cover all of {_some(outside)}. {_NOT_ABSENCE}"


def _summary_gap(get: Get, models: Sequence[str]) -> str | None:
    entries = get("/services/admin/summarization?by_tstats=t&count=0").get("entry") or []
    complete = {
        str(entry["content"].get("summary.id")): entry["content"].get("summary.complete")
        for entry in entries
    }
    unfinished = [
        model
        for model in models
        if not any(
            re.fullmatch(rf"DM_.+_{model}", key) and str(value).lower() in {"1", "1.0", "true"}
            for key, value in complete.items()
        )
    ]
    if not unfinished:
        return None
    return (
        f"The prebuilt summaries for {_some(unfinished)} are not complete, and this search read "
        "only summaries, so its counts are a lower bound."
    )


def coverage_gap(
    search: str, url: str, auth: tuple[str, str], *, verify: Any, transport: Any = None
) -> str | None:
    """Why this search may have missed events; None when its data models covered what it named.

    A check that cannot be made is a gap: unknown coverage is never reported as clean.
    """
    models = sorted({name for name in _MODEL.findall(search) if not name.startswith("internal_")})
    if not models:
        return None
    try:
        with httpx.Client(verify=verify, auth=auth, transport=transport, timeout=30.0) as client:

            def get(path: str) -> Mapping[str, Any]:
                joined = "&" if "?" in path else "?"
                response = client.get(f"{url.rstrip('/')}{path}{joined}output_mode=json")
                response.raise_for_status()
                body: Mapping[str, Any] = response.json()
                return body

            gaps = [_index_gap(get, model, _named(search)) for model in models]
            if _SUMMARIES_ONLY.search(search):
                gaps.append(_summary_gap(get, models))
    except Exception as exc:  # noqa: BLE001 -- any failure here means coverage is unknown
        return (
            f"Whether the {_some(models)} data model covered this search could not be checked "
            f"({type(exc).__name__}). {_NOT_ABSENCE}"
        )
    return " ".join(gap for gap in gaps if gap) or None
