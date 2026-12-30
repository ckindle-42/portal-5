"""Indicator-based estate sweeps with bounded, cited evidence."""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any
from urllib.parse import urlsplit

from .evidence import (
    BudgetReachedError,
    EvidenceCollector,
    EvidencePack,
    QueryBudget,
    Window,
    _cell_items,
    _host_key,
    _investigation_prior_window,
    _quote,
    _resolve_requested_window,
    _time,
    casefile_config,
)
from .reader import ground_claims, read_scope, reader_diagnostics, verify_indicators

_KINDS = frozenset(
    {
        "ip",
        "domain",
        "host",
        "path",
        "filename",
        "registry",
        "task",
        "account",
        "command",
        "hash",
        "url",
    }
)
_IP = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])")
_DOMAIN = re.compile(
    r"(?i)(?<![\w.-])(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?\.?"
)
_URL = re.compile(r"(?i)\bhttps?://[^\s\"'<>]+")
_REGISTRY = re.compile(r"(?i)\bHK(?:LM|CU|CR|U|CC):?\\[^\)\"'<>|,;\r\n]+")
_QUOTED_PATH = re.compile(r"(?i)[\"']((?:[a-z]:\\|\\\\)[^\"']+|/(?:[^/\s\"'<>|,;]+/)+[^\"']+)[\"']")
_PATH = re.compile(
    r"(?i)(?<![\w:])(?:[a-z]:\\|\\\\)[^\s\"'<>|,;]+|"
    r"(?<![\w.-])/(?:[^/\s\"'<>|,;]+/)+[^/\s\"'<>|,;]+"
)
_HASH = re.compile(r"(?i)\b(?:[0-9a-f]{32}|[0-9a-f]{40}|[0-9a-f]{64}|[0-9a-f]{128})\b")
_TASK = re.compile(r"(?i)(?:^|\s)/TN\s+(?:\"([^\"]+)\"|([^\s]+))")
_ACCOUNT_FIELD = re.compile(
    r"(?i)\b(?:TargetUserName|Target_Account_Name|NewAccountName|New_Account(?:_Name)?|"
    r"SamAccountName|AccountName|Account_Name)\s*[:=]\s*([^,\r\n]+)"
)
_URL_FIELDS = ("Web.url", "Web.uri_path", "uri_path", "uri", "url", "cs_uri_stem")
_URL_GENERIC_PATHS = frozenset({"/", "/index.html", "/favicon.ico", "/robots.txt", "/health"})
_USER_KEYS = frozenset(
    {
        "targetusername",
        "targetaccountname",
        "newaccountname",
        "newaccount",
        "samaccountname",
        "accountname",
    }
)
_ROW_FIELDS = (
    "_time",
    "host",
    "sourcetype",
    "source",
    "All_Traffic.src",
    "All_Traffic.dest",
    "Authentication.src",
    "Authentication.dest",
    "Authentication.user",
    "Authentication.src_user",
    "Processes.dest",
    "Processes.user",
    "Processes.process_name",
    "Processes.process",
    "Processes.process_hash",
    "DNS.query",
    "DNS.answer",
    "Web.dest",
    "Web.url",
    "EventCode",
    "EventID",
    "TargetUserName",
    "Target_Account_Name",
    "NewAccountName",
    "New_Account_Name",
    "SamAccountName",
    "_raw",
)


ASSOCIATION_STATUS = "indicator_associated"
ASSOCIATION_NOTE = (
    "Scope matches record indicator association only; establish compromise by investigating "
    "each entity (casefile_investigate) before calling any of them compromised."
)
_NONCIM_ACCOUNT_SOURCETYPES = (
    "aws:cloudtrail",
    "auth.log",
    "audit.log",
    "XmlWinEventLog*",
    "WinEventLog*",
    "_json",
    "json",
    "o365:*",
    "kube:*",
    "linux_audit",
    "linux_secure",
)
_ACCOUNT_HOST_FIELDS = ("Authentication.dest", "Processes.dest", "host")


def _key(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.casefold())


#: Operators say "user" and "uri"; the sweep store calls them "account" and "url".
_KIND_ALIASES = {"user": "account", "uri": "url"}


def _kind(value: str) -> str:
    cleaned = str(value).strip().casefold()
    return _KIND_ALIASES.get(cleaned, cleaned)


def infer_indicator_kind(value: str) -> str | None:
    """Infer a scope kind from a bare indicator value; returns None for genuinely ambiguous tokens."""
    if _IP.fullmatch(value):
        return "ip"
    if _HASH.fullmatch(value):
        return "hash"
    if _URL.fullmatch(value):
        return "url"
    if _REGISTRY.fullmatch(value):
        return "registry"
    if _PATH.fullmatch(value):
        return "path"
    if _DOMAIN.fullmatch(value):
        return "domain"
    return None


def _root_host(value: str, root: str) -> bool:
    return (
        value.casefold().rstrip(".").split(".", 1)[0]
        == root.casefold().rstrip(".").split(".", 1)[0]
    )


def _clean_ip(value: str, prefix: int) -> str | None:
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return None
    if (
        address.is_multicast
        or address.is_unspecified
        or address.is_loopback
        or address.is_link_local
        or address.is_reserved
    ):
        return None
    if isinstance(address, ipaddress.IPv4Address):
        network = ipaddress.ip_network(f"{address}/{prefix}", strict=False)
        if address in {network.network_address, network.broadcast_address}:
            return None
    return str(address)


def _clean_host(
    kind: str, value: str, auth_domains: set[str], root: str, allow_local: bool = False
) -> str | None:
    candidate = value.casefold().rstrip(".")
    if (candidate.endswith(".local") and not allow_local) or any(
        candidate == domain or candidate.endswith(f".{domain}") for domain in auth_domains
    ):
        return None
    if kind == "domain" and not _DOMAIN.fullmatch(value):
        return None
    if kind == "host" and not re.fullmatch(r"(?i)[a-z0-9][a-z0-9_.-]{0,252}", value):
        return None
    if _root_host(candidate, root):
        return None
    return candidate


def _clean_url(value: str) -> str | None:
    bare = value.startswith("/")
    if not bare and "://" not in value:
        return None
    try:
        parts = urlsplit(value)
    except ValueError:
        return None
    if bare and (parts.scheme or parts.netloc):
        return None
    if not bare and (not parts.scheme or not parts.netloc):
        return None
    path = parts.path.rstrip(".,;:")
    if len(path) < 3 or path.casefold() in _URL_GENERIC_PATHS:
        return None
    cleaned = ("" if bare else f"{parts.scheme}://{parts.netloc}") + path
    if parts.query:
        cleaned += f"?{parts.query}"
    return cleaned[:256]


def _clean(
    kind: str,
    value: str,
    prefix: int,
    auth_domains: set[str],
    root: str,
    allow_local: bool = False,
) -> str | None:
    cleaned = value.strip().strip("\"'[]{}()<> ").rstrip(".,;:")
    if (
        not cleaned
        or len(cleaned) > 256
        or cleaned.casefold() in {"unknown", "null", "none", "n/a"}
    ):
        return None
    if kind == "ip":
        return _clean_ip(cleaned, prefix)
    if kind in {"domain", "host"}:
        return _clean_host(kind, cleaned, auth_domains, root, allow_local)
    if kind == "registry" and not re.match(r"(?i)^HK(?:LM|CU|CR|U|CC):?\\", cleaned):
        return None
    if kind == "path" and not (
        PureWindowsPath(cleaned).is_absolute() or PurePosixPath(cleaned).is_absolute()
    ):
        return None
    if kind == "url":
        return _clean_url(cleaned)
    if kind == "filename":
        cleaned = PureWindowsPath(cleaned).name or PurePosixPath(cleaned).name
    if kind == "hash" and not _HASH.fullmatch(cleaned):
        return None
    if kind == "command" and len(cleaned) < 24:
        return None
    if kind == "filename" and not re.search(r"\.[a-z0-9]{1,12}$", cleaned, re.IGNORECASE):
        return None
    return cleaned


def _add(
    found: dict[tuple[str, str], dict[str, Any]],
    kind: str,
    value: str,
    prefix: int,
    auth_domains: set[str],
    root: str,
    source: str,
    claim_number: int | None = None,
    row_id: str | None = None,
    allow_local: bool = False,
) -> None:
    if kind not in _KINDS:
        return
    cleaned = _clean(kind, value, prefix, auth_domains, root, allow_local)
    if not cleaned:
        return
    key = (kind, cleaned.casefold())
    item = found.setdefault(
        key,
        {
            "kind": kind,
            "value": cleaned,
            "sources": set(),
            "claim_numbers": set(),
            "row_ids": set(),
        },
    )
    item["sources"].add(source)
    if claim_number is not None:
        item["claim_numbers"].add(claim_number)
    if row_id:
        item["row_ids"].add(row_id)


def _add_endpoint(
    value: str,
    found: dict[tuple[str, str], dict[str, Any]],
    prefix: int,
    auth_domains: set[str],
    root: str,
    source: str,
    claim_number: int,
    row_id: str,
) -> None:
    candidate = value.strip().strip("[](){}\"'")
    if not candidate:
        return
    try:
        ipaddress.ip_address(candidate)
    except ValueError:
        _add(found, "host", candidate, prefix, auth_domains, root, source, claim_number, row_id)
        if _DOMAIN.fullmatch(candidate):
            _add(
                found, "domain", candidate, prefix, auth_domains, root, source, claim_number, row_id
            )
    else:
        _add(found, "ip", candidate, prefix, auth_domains, root, source, claim_number, row_id)


def _paths(text: str) -> set[str]:
    values = set(_QUOTED_PATH.findall(text))
    values.update(_PATH.findall(text))
    cleaned = {value.strip("\"'") for value in values}
    return {
        value
        for value in cleaned
        if not any(other.startswith(value + " ") for other in cleaned if other != value)
    }


def _row_text(row: dict[str, Any]) -> list[tuple[str, str]]:
    return [
        (str(key), str(value))
        for key, value in row.items()
        if isinstance(value, str)
        and value.strip()
        and (
            str(key)
            in {"_raw", "Processes.process", "process", "command_line", "CommandLine", "Web.url"}
            or "registry" in str(key).casefold()
        )
    ]


@dataclass
class _Extraction:
    found: dict[tuple[str, str], dict[str, Any]]
    prefix: int
    auth_domains: set[str]
    root: str
    claim_number: int
    row_id: str

    def add(self, kind: str, value: str, source: str) -> None:
        _add(
            self.found,
            kind,
            value,
            self.prefix,
            self.auth_domains,
            self.root,
            source,
            self.claim_number,
            self.row_id,
        )

    def endpoint(self, value: str, source: str) -> None:
        _add_endpoint(
            value,
            self.found,
            self.prefix,
            self.auth_domains,
            self.root,
            source,
            self.claim_number,
            self.row_id,
        )


def _extract_endpoint_fields(row: dict[str, Any], context: _Extraction) -> None:
    endpoint_keys = (
        "All_Traffic.src",
        "All_Traffic.dest",
        "DNS.query",
        "DNS.answer",
        "Web.dest",
        "Web.url",
        "destination",
    )
    for key in endpoint_keys:
        if (value := row.get(key)) is not None:
            context.endpoint(str(value), key)


def _extract_network_text(text: str, source: str, context: _Extraction) -> None:
    for match in _IP.finditer(text):
        context.add("ip", match.group(0), source)
    for match in _URL.finditer(text):
        parsed = urlsplit(match.group(0))
        if parsed.hostname:
            context.endpoint(parsed.hostname, source)
        if parsed.path and re.search(r"\.[a-z0-9]{1,12}$", parsed.path, re.IGNORECASE):
            context.add("path", parsed.path, source)


def _extract_file_text(text: str, source: str, context: _Extraction) -> None:
    for match in _REGISTRY.finditer(text):
        context.add("registry", match.group(0), source)
    for path in _paths(text):
        context.add("path", path, source)
        context.add("filename", path, source)


def _extract_command_text(text: str, source: str, context: _Extraction) -> None:
    if "schtasks" in text.casefold():
        task = _TASK.search(text)
        if task:
            context.add("task", task.group(1) or task.group(2), source)
    if source != "_raw":
        fragments = [text[:160], text[-160:]] if len(text) > 160 else [text]
        for fragment in fragments:
            context.add("command", fragment, source)


def _extract_row_text(row: dict[str, Any], context: _Extraction) -> list[tuple[str, str]]:
    text_fields = _row_text(row)
    for field_name, text in text_fields:
        _extract_network_text(text, field_name, context)
        _extract_file_text(text, field_name, context)
        _extract_command_text(text, field_name, context)
    return text_fields


def _extract_hashes(row: dict[str, Any], context: _Extraction) -> None:
    for key, value in row.items():
        if "hash" not in str(key).casefold():
            continue
        for match in _HASH.finditer(str(value)):
            context.add("hash", match.group(0), str(key))


def _extract_created_accounts(
    row: dict[str, Any], text_fields: list[tuple[str, str]], context: _Extraction
) -> None:
    event_codes = {
        str(value).strip()
        for key, value in row.items()
        if _key(str(key)) in {"eventcode", "eventid", "systemeventid"}
    }
    if "4720" not in event_codes:
        return
    for key, value in row.items():
        if _key(str(key)) in _USER_KEYS:
            context.add("account", str(value), str(key))
    for _, raw in text_fields:
        for match in _ACCOUNT_FIELD.finditer(raw):
            context.add("account", match.group(1), "account-creation-event")


def _extract_row(
    row: dict[str, Any],
    found: dict[tuple[str, str], dict[str, Any]],
    prefix: int,
    auth_domains: set[str],
    root: str,
    claim_number: int,
    row_id: str,
) -> None:
    context = _Extraction(found, prefix, auth_domains, root, claim_number, row_id)
    _extract_endpoint_fields(row, context)
    text_fields = _extract_row_text(row, context)
    _extract_hashes(row, context)
    _extract_created_accounts(row, text_fields, context)


def _case_references(
    report: dict[str, Any],
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    references: dict[str, dict[str, Any]] = {}
    for pack in report.get("evidence_packs", []):
        if not isinstance(pack, dict):
            continue
        for section in pack.get("sections", []):
            if not isinstance(section, dict):
                continue
            for row_id, row in zip(
                section.get("row_ids", []), section.get("rows", []), strict=False
            ):
                if not isinstance(row, dict):
                    raise ValueError("the investigation evidence pack contains a malformed row")
                references[str(row_id)] = {"section": section.get("name", ""), "row": row}
    indicators = report.get("indicators_and_techniques", [])
    if not isinstance(indicators, list) or not all(isinstance(item, dict) for item in indicators):
        raise ValueError("the investigation receipt has malformed indicators")
    return references, indicators


def _auth_domains(references: dict[str, dict[str, Any]], row_ids: set[str]) -> set[str]:
    domains: set[str] = set()
    for row_id in row_ids:
        reference = references[row_id]
        if reference["section"] != "Authentication evidence":
            continue
        row = reference["row"]
        for key, value in row.items():
            if _key(str(key)) in {"destntdomain", "srcntdomain"}:
                domains.update(
                    part.strip().casefold().rstrip(".")
                    for part in re.split(r"[,;]", str(value))
                    if part.strip()
                )
    return domains


def _indicators_from_case(
    report: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if report.get("activity_assessment") not in {"malicious_activity", "suspicious_activity"}:
        raise ValueError("scope --case requires malicious or suspicious activity")
    citation_gate = report.get("citation_gate")
    if not isinstance(citation_gate, dict) or not citation_gate.get("passed"):
        raise ValueError("scope --case requires a passed investigation citation gate")
    references, raw_indicators = _case_references(report)
    valid, failures = verify_indicators({"indicators_and_techniques": raw_indicators}, references)
    if failures:
        raise ValueError(
            "investigation receipt has invalid indicator citations: " + "; ".join(failures)
        )
    prefix = int(casefile_config()["investigation"].get("scope_ipv4_default_prefix", 24))
    output: list[dict[str, Any]] = []
    for item in valid:
        kind, value = _kind(item["kind"]), item["value"]
        if kind not in _KINDS:
            raise ValueError(f"unsupported cited indicator type: {kind}")
        try:
            direct = _direct_indicators([(kind, value)], prefix)[0]
        except ValueError:
            continue  # value is unsweepable (e.g. a short command); skip, keep the rest
        row_id = item["source_row_id"]
        source_row = references[row_id]["row"]
        if source_row.get("derived"):
            source_row = references[str(source_row.get("parent_row_id", ""))]["row"]
        estate_hosts = source_row.get("estate_hosts")
        try:
            estate_hosts = int(estate_hosts) if estate_hosts is not None else None
        except (TypeError, ValueError):
            estate_hosts = None
        destination = str(source_row.get("All_Traffic.dest", source_row.get("destination", "")))
        common = (
            kind in {"ip", "domain", "host"}
            and value.casefold() == destination.casefold()
            and (
                bool(source_row.get("estate_common"))
                or (estate_hosts is not None and estate_hosts > 2)
            )
        )
        cardinality_missing = (
            kind in {"ip", "domain", "host"}
            and value.casefold() == destination.casefold()
            and estate_hosts is None
        )
        output.append(
            {
                **direct,
                "sources": ["casefile_indicator"],
                "source_row_ids": [row_id],
                "estate_hosts": estate_hosts,
                "estate_common": common,
                "scope_gap": (
                    "estate_common"
                    if common
                    else "estate_host_cardinality_unavailable"
                    if cardinality_missing
                    else None
                ),
            }
        )
    return output, valid


def _ordered(found: dict[tuple[str, str], dict[str, Any]]) -> list[dict[str, Any]]:
    order = {
        kind: rank
        for rank, kind in enumerate(
            (
                "ip",
                "domain",
                "host",
                "registry",
                "task",
                "account",
                "hash",
                "command",
                "path",
                "filename",
                "url",
            )
        )
    }
    rows = sorted(found.values(), key=lambda item: (order[item["kind"]], item["value"].casefold()))
    return [
        {
            "id": f"I{number}",
            "kind": item["kind"],
            "value": item["value"],
            "sources": sorted(item["sources"]),
            "claim_numbers": sorted(item["claim_numbers"]),
            "source_row_ids": sorted(item["row_ids"]),
        }
        for number, item in enumerate(rows, 1)
    ]


def _direct_indicators(values: list[tuple[str, str]], prefix: int) -> list[dict[str, Any]]:
    found: dict[tuple[str, str], dict[str, Any]] = {}
    root = ""
    for kind, value in values:
        kind = _kind(kind)
        if kind not in _KINDS:
            raise ValueError(f"unsupported scope indicator type: {kind}")
        _add(found, kind, value, prefix, set(), root, "operator", allow_local=True)
    if not found:
        raise ValueError("at least one valid --indicator type:value is required")
    return _ordered(found)


def _append_result(
    collector: EvidenceCollector,
    pack: EvidencePack,
    name: str,
    query: str,
    window: Window,
    row_cap: int,
    next_reference: int,
) -> tuple[Any, int]:
    result = collector.query(query, window, row_limit=row_cap)
    section = pack.add(name, result, next_reference, retain_query_rows=True)
    section.query_limits = collector._limits(window, row_cap, result.seconds, row_cap)
    next_reference += len(section.rows)
    if len(result.rows) >= row_cap:
        section.query_truncated = True
        section.truncated = True
        section.status = "partial"
        section.error = section.error or f"fixed template reached its {row_cap}-row cap"
    return section, next_reference


def _url_term(value: str) -> str:
    parts = urlsplit(value)
    path = parts.path
    specific = len(path) >= 3 and path.casefold() not in _URL_GENERIC_PATHS
    terms = [f"{field}={_quote(path)}" for field in _URL_FIELDS] if specific else []
    if parts.netloc and specific:
        terms.append(_quote(path))
    terms.append(_quote(value))
    return "(" + " OR ".join(terms) + ")"


def _indicator_queries(
    index: str,
    indicator: dict[str, Any],
    earliest: float,
    split: float,
    end: float,
    cap: int,
) -> tuple[str, str]:
    term = (
        _url_term(indicator["value"]) if indicator["kind"] == "url" else _quote(indicator["value"])
    )
    base = f"index={_quote(index)} {_time(earliest, end)} {term}"
    aggregate = (
        base
        + f' | eval period=if(_time < {split:.6f}, "prior", "window")'
        + " | stats count as events min(_time) as first_seen max(_time) as last_seen "
        + "values(sourcetype) as sourcetypes values(source) as sources by host period"
        + f" | sort 0 first_seen | head {cap}"
    )
    raw = (
        f"index={_quote(index)} {_time(earliest, end)} {term}"
        + " | sort 0 _time | table "
        + " ".join(_ROW_FIELDS)
        + f" | head {cap}"
    )
    return aggregate, raw


def _sourcetype_term(name: str) -> str:
    return f"sourcetype={name}" if name.endswith("*") else f"sourcetype={_quote(name)}"


def _account_noncim_term(value: str) -> str:
    quoted = _quote(value)
    if "\\" not in value:
        return quoted
    escaped = _quote(value.replace("\\", "\\\\"))
    fields = " OR ".join(
        f"{f}={quoted}"
        for f in ("User", "SourceUser", "TargetUser", "TargetUserName", "SubjectUserName")
    )
    return f"({quoted} OR {escaped} OR {fields})"


def _account_queries(
    index: str, value: str, start: float, end: float, cap: int
) -> tuple[tuple[str, str], ...]:
    quoted, window, scope = _quote(value), _time(start, end), _quote(index)
    authentication = (
        f"| tstats summariesonly=false count as events values(Authentication.src) as srcs "
        f"values(sourcetype) as sourcetypes from datamodel=Authentication "
        f"where index={scope} {window} "
        f"(Authentication.user={quoted} OR Authentication.src_user={quoted}) "
        f"by Authentication.dest | sort 0 events | head {cap}"
    )
    processes = (
        f"| tstats summariesonly=false count as events values(Processes.process_name) as processes "
        f"values(sourcetype) as sourcetypes from datamodel=Endpoint.Processes "
        f"where index={scope} {window} Processes.user={quoted} "
        f"by Processes.dest | sort 0 events | head {cap}"
    )
    terms = " OR ".join(map(_sourcetype_term, _NONCIM_ACCOUNT_SOURCETYPES))
    non_cim = (
        f"index={scope} {window} {_account_noncim_term(value)} ({terms})"
        " | stats count as events values(sourcetype) as sourcetypes"
        " min(_time) as first_seen max(_time) as last_seen by host"
        f" | sort 0 events | head {cap}"
    )
    return (
        ("Account authentication hosts", authentication),
        ("Account process hosts", processes),
        ("Account non-CIM sources", non_cim),
    )


def _account_hosts(row: dict[str, Any], row_id: str, hosts: dict[str, dict[str, Any]]) -> None:
    names = [item for field in _ACCOUNT_HOST_FIELDS for item in _cell_items(row.get(field))]
    names.extend(_cell_items(row.get("srcs")))
    events = int(float(row.get("events", 0) or 0))
    for name in names:
        cleaned = name.strip()
        if not cleaned or cleaned.casefold() in {"unknown", "null", "none", "n/a", "-"}:
            continue
        item = hosts.setdefault(
            cleaned.casefold(),
            {"entity": cleaned, "events": 0, "sourcetypes": set(), "row_ids": set()},
        )
        item["events"] += events
        item["row_ids"].add(row_id)
        item["sourcetypes"].update(_cell_items(row.get("sourcetypes")))


def _account_sweep(
    indicator: dict[str, Any],
    collector: EvidenceCollector,
    pack: EvidencePack,
    index: str,
    start: float,
    end: float,
    cap: int,
    next_reference: int,
    affected: dict[tuple[str, str], dict[str, Any]],
) -> tuple[dict[str, Any], int, list[str]]:
    hosts: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    for name, query in _account_queries(index, indicator["value"], start, end, cap):
        try:
            section, next_reference = _append_result(
                collector,
                pack,
                f"{name} {indicator['id']}",
                query,
                Window(start, end),
                cap,
                next_reference,
            )
        except Exception as exc:
            errors.append(f"{indicator['id']} {name}: {type(exc).__name__}: {exc}")
            continue
        if section.query_error or section.query_truncated:
            errors.append(f"{indicator['id']} {name} sweep was incomplete")
        for row_id, row in _row_maps(section):
            _account_hosts(row, row_id, hosts)
    for item in hosts.values():
        kind, entity = _host_key(item["entity"])
        for row_id in item["row_ids"]:
            _match(affected, kind, entity, indicator["id"], row_id)
    ranked = sorted(hosts.values(), key=lambda item: (-item["events"], item["entity"].casefold()))
    summary = {
        "association_status": ASSOCIATION_STATUS,
        "hosts": [
            {
                "entity": item["entity"],
                "events": item["events"],
                "sourcetypes": sorted(item["sourcetypes"]),
                "row_ids": sorted(item["row_ids"]),
            }
            for item in ranked
        ],
        "sourcetypes": sorted({name for item in hosts.values() for name in item["sourcetypes"]}),
    }
    return summary, next_reference, errors


def _row_maps(section: Any) -> list[tuple[str, dict[str, Any]]]:
    return list(zip(section.row_ids, section.rows, strict=True)) if section else []


def _affected_from_summary(
    indicator: dict[str, Any],
    rows: list[tuple[str, dict[str, Any]]],
    affected: dict[tuple[str, str], dict[str, Any]],
) -> dict[str, Any]:
    current_rows = [(row_id, row) for row_id, row in rows if row.get("period") == "window"]
    prior_hosts = {
        str(row.get("host", "")).casefold() for _, row in rows if row.get("period") == "prior"
    }
    matched_hosts = set()
    for row_id, row in current_rows:
        host = str(row.get("host", "")).strip()
        if host and host.casefold() not in {"unknown", "-", "none"}:
            matched_hosts.add(host)
            _match(affected, "host", host, indicator["id"], row_id)
    if indicator["kind"] == "account" and current_rows:
        for row_id, _ in current_rows:
            _match(affected, "user", indicator["value"], indicator["id"], row_id)
    return {
        "id": indicator["id"],
        "kind": indicator["kind"],
        "value": indicator["value"],
        "association_status": ASSOCIATION_STATUS,
        "current_hosts": sorted(matched_hosts, key=str.casefold),
        "first_seen_hosts": sorted(
            host for host in matched_hosts if host.casefold() not in prior_hosts
        ),
        "prior_hosts": sorted(
            (str(row.get("host", "")) for _, row in rows if row.get("period") == "prior"),
            key=str.casefold,
        ),
        "in_window_events": sum(int(float(row.get("events", 0) or 0)) for _, row in current_rows),
        "prior_events": sum(
            int(float(row.get("events", 0) or 0)) for _, row in rows if row.get("period") == "prior"
        ),
        "history_complete": True,
    }


def _match(
    affected: dict[tuple[str, str], dict[str, Any]],
    kind: str,
    entity: str,
    indicator_id: str,
    row_id: str,
) -> None:
    key = (kind, entity.casefold())
    item = affected.setdefault(
        key,
        {"entity_type": kind, "entity": entity, "indicator_ids": set(), "row_ids": set()},
    )
    item["indicator_ids"].add(indicator_id)
    item["row_ids"].add(row_id)


def _relation_query(
    index: str, model: str, conditions: list[str], start: float, end: float, cap: int
) -> str:
    where = f"index={_quote(index)} AND (" + " OR ".join(conditions) + ")"
    if model == "Network_Traffic":
        aggs = "count as events min(_time) as first_time max(_time) as last_time values(All_Traffic.app) as apps"
        by = "host All_Traffic.src All_Traffic.dest"
    else:
        aggs = "count as events min(_time) as first_time max(_time) as last_time values(Authentication.action) as actions"
        by = "Authentication.src Authentication.dest Authentication.user Authentication.src_user"
    return (
        f"| tstats summariesonly=false {aggs} from datamodel={model} where {where} "
        f"{_time(start, end)} by {by} | sort 0 first_time | head {cap}"
    )


def _relationships(
    collector: EvidenceCollector,
    pack: EvidencePack,
    index: str,
    start: float,
    end: float,
    indicators: list[dict[str, Any]],
    hosts: set[str],
    cap: int,
    next_reference: int,
) -> tuple[dict[str, list[dict[str, Any]]], int, list[str]]:
    addresses = [item["value"] for item in indicators if item["kind"] in {"ip", "domain", "host"}]
    accounts = [item["value"] for item in indicators if item["kind"] == "account"]
    network_conditions = [f"host={_quote(host)}" for host in sorted(hosts, key=str.casefold)]
    network_conditions.extend(
        f"{field}={_quote(value)}"
        for value in addresses
        for field in ("All_Traffic.src", "All_Traffic.dest")
    )
    auth_conditions = [
        f"{field}={_quote(host)}"
        for host in sorted(hosts, key=str.casefold)
        for field in ("Authentication.src", "Authentication.dest")
    ]
    auth_conditions.extend(
        f"{field}={_quote(account)}"
        for account in accounts
        for field in ("Authentication.user", "Authentication.src_user")
    )
    output: dict[str, list[dict[str, Any]]] = {"network": [], "authentication": []}
    errors: list[str] = []
    for key, model, conditions in (
        ("network", "Network_Traffic", network_conditions),
        ("authentication", "Authentication", auth_conditions),
    ):
        if not conditions:
            continue
        window = Window(start, end)
        query = _relation_query(index, model, conditions[:80], start, end, cap)
        try:
            section, next_reference = _append_result(
                collector, pack, f"Relationships: {model}", query, window, cap, next_reference
            )
        except Exception as exc:
            errors.append(f"{model}: {type(exc).__name__}: {exc}")
            continue
        for row_id, row in _row_maps(section):
            output[key].append({**row, "row_id": row_id})
        if section.query_error or section.query_truncated:
            errors.append(f"{model} relationship query was incomplete")
    for values in output.values():
        values.sort(key=lambda row: float(row.get("first_time", 0) or 0))
    return output, next_reference, errors


def _affected_entities(affected: dict[tuple[str, str], dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "entity_type": item["entity_type"],
            "entity": item["entity"],
            "association_status": ASSOCIATION_STATUS,
            "indicator_ids": sorted(item["indicator_ids"]),
            "row_ids": sorted(item["row_ids"]),
        }
        for item in sorted(
            affected.values(), key=lambda item: (item["entity_type"], item["entity"].casefold())
        )
    ]


def _valid_scope_claims(
    answer: dict[str, Any], pack: EvidencePack
) -> tuple[list[dict[str, Any]], list[Any]]:
    raw = answer.get("claims", [])
    if not isinstance(raw, list):
        return [], []
    valid = []
    invalid: list[Any] = []
    for claim in raw:
        if (
            not isinstance(claim, dict)
            or not isinstance(claim.get("text"), str)
            or not claim["text"].strip()
            or not isinstance(claim.get("row_ids"), list)
            or not claim["row_ids"]
            or any(str(row_id) not in pack.references for row_id in claim["row_ids"])
        ):
            invalid.append(claim)
            continue
        valid.append(claim)
    return valid, invalid


def _scope_narrative(claims: list[dict[str, Any]]) -> str:
    return "\n".join(
        f"- {claim['text']} " + " ".join(f"[{row_id}]" for row_id in claim["row_ids"])
        for claim in claims
    )


def _scope_inputs(
    case_report: dict[str, Any] | None,
    index: str | None,
    start: float | None,
    end: float | None,
    on_demand: list[tuple[str, str]] | None,
    prefix: int,
) -> tuple[str, float, float, str, list[dict[str, Any]], list[dict[str, Any]], str]:
    phase1_claims: list[dict[str, Any]] = []
    root = ""
    if case_report is not None:
        indicators, phase1_claims = _indicators_from_case(case_report)
        index = str(case_report.get("index", ""))
        window = case_report.get("window")
        if not isinstance(window, dict):
            raise ValueError("scope --case requires an investigation time window")
        try:
            start, end = float(window["start"]), float(window["end"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("scope --case requires numeric investigation time bounds") from exc
        entity = case_report.get("entity")
        root = str(entity.get("value", "")) if isinstance(entity, dict) else ""
        source = "casefile_indicators"
    else:
        if not index or start is None or end is None:
            raise ValueError("scope without --case requires --index, --start and --end")
        indicators = []
        source = "operator"
    if on_demand:
        indicators.extend(_direct_indicators(on_demand, prefix))
    if not indicators:
        raise ValueError("no grounded indicators were found; supply --indicator type:value")
    for number, indicator in enumerate(indicators, 1):
        indicator["id"] = f"I{number}"
    if not index or not re.fullmatch(r"[A-Za-z0-9_.-]+", index):
        raise ValueError("scope requires one valid Splunk index name")
    if start is None or end is None or end <= start:
        raise ValueError("scope requires an increasing time window")
    return index, start, end, root, indicators, phase1_claims, source


def _sweep_one(
    indicator: dict[str, Any],
    collector: EvidenceCollector,
    pack: EvidencePack,
    index: str,
    start: float,
    end: float,
    prior_start: float,
    prior_end: float,
    host_cap: int,
    raw_cap: int,
    next_reference: int,
    affected: dict[tuple[str, str], dict[str, Any]],
) -> tuple[dict[str, Any], int, list[str], bool]:
    aggregate_query, raw_query = _indicator_queries(
        index, indicator, prior_start, prior_end, end, host_cap
    )
    try:
        summary_section, next_reference = _append_result(
            collector,
            pack,
            f"Indicator matches {indicator['id']}",
            aggregate_query,
            Window(prior_start, end),
            host_cap,
            next_reference,
        )
    except BudgetReachedError as exc:
        error = f"{indicator['id']} aggregate: {type(exc).__name__}: {exc}"
        return (
            {
                **indicator,
                "association_status": ASSOCIATION_STATUS,
                "status": "budget_stopped",
                "history_complete": False,
            },
            next_reference,
            [error],
            True,
        )
    except Exception as exc:
        error = f"{indicator['id']} aggregate: {type(exc).__name__}: {exc}"
        return (
            {
                **indicator,
                "association_status": ASSOCIATION_STATUS,
                "status": "error",
                "history_complete": False,
            },
            next_reference,
            [error],
            True,
        )
    summary_rows = _row_maps(summary_section)
    sweep = _affected_from_summary(indicator, summary_rows, affected)
    sweep["status"] = summary_section.status
    sweep["history_complete"] = (
        not summary_section.query_error and not summary_section.query_truncated
    )
    sweep["row_ids"] = [row_id for row_id, _ in summary_rows]
    errors = []
    if summary_section.query_error or summary_section.query_truncated:
        errors.append(f"{indicator['id']} history/search result was incomplete")
    try:
        raw_section, next_reference = _append_result(
            collector,
            pack,
            f"Indicator event samples {indicator['id']}",
            raw_query,
            Window(start, end),
            raw_cap,
            next_reference,
        )
    except BudgetReachedError as exc:
        errors.append(f"{indicator['id']} event samples: {type(exc).__name__}: {exc}")
        sweep["status"] = "budget_stopped"
        return sweep, next_reference, errors, True
    except Exception as exc:
        errors.append(f"{indicator['id']} event samples: {type(exc).__name__}: {exc}")
        return sweep, next_reference, errors, False
    sweep["sample_row_ids"] = list(raw_section.row_ids)
    if raw_section.query_error or raw_section.query_truncated:
        errors.append(f"{indicator['id']} event samples were incomplete")
    if indicator["kind"] == "account":
        sweep["account_scope"], next_reference, account_errors = _account_sweep(
            indicator, collector, pack, index, start, end, host_cap, next_reference, affected
        )
        errors.extend(account_errors)
    return sweep, next_reference, errors, False


def _sweep_all(
    indicators: list[dict[str, Any]],
    collector: EvidenceCollector,
    pack: EvidencePack,
    index: str,
    start: float,
    end: float,
    prior_start: float,
    prior_end: float,
    host_cap: int,
    raw_cap: int,
) -> tuple[
    list[dict[str, Any]],
    dict[tuple[str, str], dict[str, Any]],
    list[str],
    int,
    list[dict[str, Any]],
]:
    affected: dict[tuple[str, str], dict[str, Any]] = {}
    sweeps = []
    errors = []
    next_reference = 1
    unswept: list[dict[str, Any]] = []
    for position, indicator in enumerate(indicators):
        sweep, next_reference, found_errors, stop = _sweep_one(
            indicator,
            collector,
            pack,
            index,
            start,
            end,
            prior_start,
            prior_end,
            host_cap,
            raw_cap,
            next_reference,
            affected,
        )
        sweeps.append(sweep)
        errors.extend(found_errors)
        if stop:
            reason = (
                "budget_stopped"
                if sweep.get("status") == "budget_stopped"
                else "prior_indicator_error"
            )
            for remaining in indicators[position + 1 :]:
                item = dict(remaining)
                item["status"] = "unread"
                item["gap"] = reason
                unswept.append(item)
            break
    return sweeps, affected, errors, next_reference, unswept


def _match_account_relationships(
    relationships: dict[str, list[dict[str, Any]]],
    indicators: list[dict[str, Any]],
    affected: dict[tuple[str, str], dict[str, Any]],
) -> None:
    accounts = {
        item["value"].casefold(): item["id"] for item in indicators if item["kind"] == "account"
    }
    for row in relationships["authentication"]:
        for field in ("Authentication.user", "Authentication.src_user"):
            user = str(row.get(field, "")).strip()
            if user.casefold() in accounts:
                _match(affected, "user", user, accounts[user.casefold()], str(row["row_id"]))


def _read_scope_claims(
    indicators: list[dict[str, Any]],
    phase1_claims: list[dict[str, Any]],
    pack: EvidencePack,
    budget: QueryBudget,
) -> tuple[list[dict[str, Any]], dict[str, Any], str | None]:
    claims: list[dict[str, Any]] = []
    grounding: dict[str, Any] = {"mode": "not_run", "passed": False, "grounded_claims": 0}
    try:
        answer = read_scope(indicators, phase1_claims, pack.prompt_text(), budget)
        valid_claims, invalid = _valid_scope_claims(answer, pack)
        claims, grounding = ground_claims({"claims": valid_claims}, pack.references, budget)
        grounding["dropped_claims"] = len(invalid)
        if grounding.get("mode") != "literal_cell_citation":
            return [], grounding, "deterministic citation verification did not run"
        if invalid and (not claims or len(claims) < len(invalid)):
            return claims, grounding, "scope reader returned claims with invalid citations"
    except Exception as exc:
        return [], grounding, f"{type(exc).__name__}: {exc}"
    return claims, grounding, None


def _open_scoped_collector(
    index: str, start: float, end: float, budget: QueryBudget
) -> tuple[EvidenceCollector, float, float, dict[str, str]]:
    """Collector whose window is the request clipped to the index's indexed span."""
    collector = EvidenceCollector(index, start, end, budget)
    start, end, window_selection = _resolve_requested_window(collector, start, end)
    collector.start, collector.end = start, end
    return collector, start, end, window_selection


def scope_case(
    case_report: dict[str, Any] | None = None,
    index: str | None = None,
    start: float | None = None,
    end: float | None = None,
    on_demand: list[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    """Sweep grounded indicators through a bounded estate window and summarize once."""
    settings = casefile_config()["investigation"]
    prefix = int(settings.get("scope_ipv4_default_prefix", 24))
    index, start, end, root, indicators, phase1_claims, source = _scope_inputs(
        case_report, index, start, end, on_demand, prefix
    )
    max_indicators = int(settings.get("scope_max_indicators", 20))
    suppressed = [item for item in indicators if item.get("scope_gap")]
    eligible = [item for item in indicators if not item.get("scope_gap")]
    for item in suppressed:
        item["status"] = "unread"
        item["gap"] = item["scope_gap"]
    omitted, indicators = [*suppressed, *eligible[max_indicators:]], eligible[:max_indicators]
    prior_days = int(settings.get("scope_prior_days", 7))
    budget = QueryBudget(query_limit=int(settings.get("scope_max_queries", 60)))
    collector, start, end, window_selection = _open_scoped_collector(index, start, end, budget)
    prior_window, prior_window_note = _investigation_prior_window(collector, start, end, prior_days)
    prior_start = prior_window.start
    pack = EvidencePack(index, "case", root or "indicator sweep", start, end)
    host_cap = int(settings.get("scope_max_host_rows", 20))
    raw_cap = int(settings.get("scope_raw_rows_per_indicator", 6))
    relation_cap = int(settings.get("scope_relation_rows", 20))
    sweeps: list[dict[str, Any]] = []
    affected: dict[tuple[str, str], dict[str, Any]] = {}
    errors: list[str] = []
    unswept: list[dict[str, Any]] = []
    relationships: dict[str, list[dict[str, Any]]] = {"authentication": [], "process_execution": []}
    claims: list[dict[str, Any]] = []
    grounding: dict[str, Any] = {"mode": "not_run", "passed": False, "grounded_claims": 0}
    fatal_error: str | None = None
    try:
        sweeps, affected, errors, next_reference, unswept = _sweep_all(
            indicators,
            collector,
            pack,
            index,
            start,
            end,
            prior_start,
            prior_window.end,
            host_cap,
            raw_cap,
        )
        hosts = {item["entity"] for key, item in affected.items() if key[0] == "host"}
        relationships, _, relation_errors = _relationships(
            collector, pack, index, start, end, indicators, hosts, relation_cap, next_reference
        )
        errors.extend(relation_errors)
        _match_account_relationships(relationships, indicators, affected)
        claims, grounding, narrative_error = _read_scope_claims(
            indicators, phase1_claims, pack, budget
        )
        if narrative_error:
            errors.append(narrative_error)
    except Exception as exc:
        fatal_error = f"{type(exc).__name__}: {exc}"
        errors.append(fatal_error)
    omitted.extend(unswept)
    errors.extend(
        f"{indicator['id']} was not swept because {indicator.get('gap', 'scope_max_indicators')}"
        for indicator in omitted
    )
    result = {
        "status": "partial" if errors or omitted or fatal_error else "complete",
        "index": index,
        "window": {"start": start, "end": end},
        "window_selection": window_selection,
        "prior_days": prior_days,
        "indicator_source": source,
        "association_status": ASSOCIATION_STATUS,
        "association_note": ASSOCIATION_NOTE,
        "indicators": sweeps,
        "indicators_not_swept": omitted,
        "affected_entities": _affected_entities(affected),
        "relationships": relationships,
        "narrative": _scope_narrative(claims),
        "claims": claims,
        "grounding": grounding,
        "evidence_pack": pack.public(),
        "errors": errors,
        **collector.not_covered(),
        "phase_costs": {"scope": budget.cost()},
        **reader_diagnostics(budget),
        "within_soft_targets": budget.elapsed <= 600,
    }
    if prior_window_note:
        result["prior_window_note"] = prior_window_note
    if fatal_error:
        result["error"] = fatal_error
    return result
