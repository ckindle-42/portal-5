#!/usr/bin/env python3
"""Canonical-TA-sourcetype hunt-bed ingestion: label-free, per docs/hunt/SPLUNK_REALISM_AND_SETUP.md 5.1.

Prior native ingest assigned per-day filenames as sourcetypes and shipped stats.log noise plus
Filebeat duplicate re-ships, so no vendor TA or CIM model could bind. This mapper gives every
kept file its canonical TA sourcetype (auth.log -> linux_secure, eve.json -> suricata, ...),
drops metrics noise, Filebeat re-ships and every label sidecar (zero labels may enter Splunk),
flattens CloudTrail {"Records": [...]} into one event per record (eventTime as _time,
recipientAccountId/awsRegion as host), maps Zeek and Sysmon/Security exports to their
canonical TA sourcetypes, maps Mordor/OTRF Windows JSON by Channel (producer host,
event time) and renders the body into the native form the installed TA parses
(<Event> XML with single-quoted attributes for XmlWinEventLog, classic UF
key=value for WinEventLog),
strips embedded ground-truth columns from every shipped record,
and ships to HEC with a receipt + digest manifest.

    census: python3 scripts/hunt_bed/ingest_canonical.py --root <dir|.tar|.zip> --index <idx> --dry-run
    ship:   python3 scripts/hunt_bed/ingest_canonical.py --root <dir|.tar|.zip> --index <idx> \
                --ship --manifest-out <dir> --default-year <y>

Digest rows reuse ingest_native's shape [host, source, line_no, sha256, path] so scorer keys
join identically; `path` is `<file>` (dir mode) or `<archive>::<member>` (tar/zip mode).
"""

from __future__ import annotations

import argparse
import csv
import fnmatch
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tarfile
import time
import zipfile
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import IO, TYPE_CHECKING, Any, TextIO, cast

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if TYPE_CHECKING:
    from scripts.hunt_bed.ingest_native import _post, parse_time
else:
    from ingest_native import _post, parse_time  # noqa: E402

#: Opens one corpus member as a binary stream (dir file, zip member or tar member).
Opener = Callable[[], IO[bytes]]

ST_CLOUDTRAIL = "aws:cloudtrail"
ST_SYSMON = "XmlWinEventLog:Microsoft-Windows-Sysmon/Operational"
ST_SECURITY = "WinEventLog:Security"
# Columns named by the next-wave corpora. Exact match, case-insensitive. Telemetry keys stay.
GROUND_TRUTH_FIELDS = frozenset(
    {
        "label",
        "label_tactic",
        "label_technique",
        "mitre_attack",
        "attack_cat",
        "is_attack",
        "benign",
        "attack",
        "ground_truth",
        "technique",
    }
)
# tls shares bro:ssl:json — TA-bro binds Zeek's TLS log on the ssl sourcetype.
_ZEEK_ST = {
    "s7comm": "bro:s7comm:json",
    "bacnet": "bro:bacnet:json",
    "modbus": "bro:modbus:json",
    "notice": "bro:notice:json",
    "weird": "bro:weird:json",
    "conn": "bro:conn:json",
    "dnp3": "bro:dnp3:json",
    "http": "bro:http:json",
    "dns": "bro:dns:json",
    "ssl": "bro:ssl:json",
    "tls": "bro:ssl:json",
}
_WIN_EXT = (".jsonl", ".json", ".xml", ".csv", ".tsv", ".evtx")
_WIN_HEADER = frozenset({"image", "commandline", "sourceimage", "parentimage", "targetfilename"})
_MAP = (  # (basename glob, canonical TA sourcetype), first match wins; trailing * eats rotation suffixes
    ("auth.log*", "linux_secure"),
    ("audit.log*", "linux_audit"),
    ("messages*", "syslog"),
    ("syslog*", "syslog"),
    ("kern.log*", "syslog"),
    ("user.log*", "syslog"),
    ("user-*.journal.txt", "syslog"),
    ("*access.log*", "access_combined"),
    ("other_vhosts_access.log*", "access_combined"),
    ("horde-access.log*", "access_combined"),
    ("*error.log*", "apache:error"),
    ("eve.json*", "suricata"),
    ("fast.log*", "suricata:fast"),
    ("dnsmasq.log*", "dnsmasq"),
    ("mail.log*", "postfix_syslog"),
    ("mail.info*", "postfix_syslog"),
    ("mainlog*", "postfix_syslog"),
    ("openvpn.log*", "openvpn"),
)
# *label* matches column-bearing "*labeled*" extracts; those are kept and stripped below.
_LABEL = ("*label*", "*ground_truth*", "*answer*", "*attack_meta*", "*mission_log*")
_NOISE = ("stats.log*", "*.cpu.log*", "*.mem.log*")
_DUP = (
    "*-system.service.log*",
    "*-system.syslog.log*",
    "*-system.auth.log*",
    "system.journal.txt",
)
_CONFIG = re.compile(r"(?:^|/)configs/", re.IGNORECASE)


def _is_label(rel_path: str) -> bool:
    """True for answer sidecars. A *labeled* telemetry extract is kept and stripped instead."""
    low = rel_path.lower()
    if not any(fnmatch.fnmatchcase(low, g) for g in _LABEL):
        return False
    name = low.rsplit("/", 1)[-1]
    under_labels = "/labels/" in f"/{low}" or low.startswith("labels/")
    if under_labels:
        return True
    return not ("labeled" in name or "labelled" in name)


def should_drop_path(rel_path: str) -> str | None:
    """Exclusion reason: label | config | metrics_noise | filebeat_dup, else None."""
    if _is_label(rel_path):
        return "label"
    if _CONFIG.search(rel_path):
        return "config"
    name = rel_path.rsplit("/", 1)[-1]
    if any(fnmatch.fnmatchcase(name, g) for g in _NOISE):
        return "metrics_noise"
    if any(fnmatch.fnmatchcase(name, g) for g in _DUP):
        return "filebeat_dup"
    return None


def _strip_gz(name: str) -> str:
    low = name.lower()
    return low[:-3] if low.endswith(".gz") else low


def _zeek_sourcetype(name: str) -> str | None:
    stem = _strip_gz(name)
    for kind, st in _ZEEK_ST.items():
        if re.search(rf"(?:^|[._-]){re.escape(kind)}(?:\.|$)", stem):
            return st
    return None


def _windows_sourcetype(name: str) -> str | None:
    low = _strip_gz(name)
    if not any(low.endswith(ext) for ext in _WIN_EXT):
        return None
    if "sysmon" in low:
        return ST_SYSMON
    stem = low
    for ext in _WIN_EXT:
        if stem.endswith(ext):
            stem = stem[: -len(ext)]
            break
    security = stem in {"security", "winsecurity", "wineventlog-security"}
    if security or stem.endswith(("-security", "_security")):
        return ST_SECURITY
    return None


_GENERIC_JSON = frozenset({"_json", "json"})
_WIN_TIME_FIELDS = ("UtcTime", "TimeCreated", "SystemTime", "@timestamp", "EventTime")
_PRODUCER_KEYS = ("Computer", "Hostname", "ComputerName")
EXT_ROOT = Path("/Volumes/data01/portal5_hunt")
# Live hb_ext indexes whose source is this archive, not a directory named hb_ext_*.
_KNOWN_EXT = (
    (
        "hb_ext_otrf_apt29_d1",
        "sources/mordor/datasets/compound/apt29/day1/apt29_evals_day1_manual.zip",
    ),
    (
        "hb_ext_otrf_apt29_d2",
        "sources/mordor/datasets/compound/apt29/day2/apt29_evals_day2_manual.zip",
    ),
)


def _json_dict_line(line: str) -> dict[str, Any] | None:
    text = line.strip()
    if len(text) < 2 or text[0] != "{" or text[-1] != "}":
        return None
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        return None
    return obj if isinstance(obj, dict) else None


def _open_text(opener: Opener, name: str) -> tuple[IO[bytes], IO[bytes] | gzip.GzipFile]:
    fh = opener()
    if name.endswith(".gz"):
        return fh, gzip.GzipFile(fileobj=fh)
    return fh, fh


def _close_text(fh: IO[bytes], carrier: IO[bytes] | gzip.GzipFile) -> None:
    if carrier is not fh:
        carrier.close()
    fh.close()


def _decode_line(raw: bytes | str) -> str:
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    return raw.rstrip("\r\n")


def _peek_ndjson(opener: Opener, name: str, limit: int = 1) -> list[str] | None:
    """First NDJSON object lines, or None when the file is one document or plain text."""
    fh, carrier = _open_text(opener, name)
    lines: list[str] = []
    try:
        for raw in carrier:
            text = _decode_line(raw)
            if not text.strip():
                continue
            obj = _json_dict_line(text)
            if obj is None or isinstance(obj.get("Records"), list):
                return None
            lines.append(text)
            if len(lines) >= limit:
                return lines
        return lines
    finally:
        _close_text(fh, carrier)


def _iter_lines(opener: Opener, name: str) -> Iterator[str]:
    fh, carrier = _open_text(opener, name)
    try:
        for raw in carrier:
            yield _decode_line(raw)
    finally:
        _close_text(fh, carrier)


def _windows_channel(obj: dict[str, Any]) -> str | None:
    values: list[object] = [obj.get("Channel"), obj.get("channel")]
    winlog = obj.get("winlog")
    if isinstance(winlog, dict):
        values.append(winlog.get("channel"))
    for parent in (obj.get("System"),):
        if isinstance(parent, dict):
            values.append(parent.get("Channel"))
    event = obj.get("Event")
    if isinstance(event, dict):
        system = event.get("System")
        if isinstance(system, dict):
            values.append(system.get("Channel"))
    for value in values:
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _windows_object(raw: str) -> dict[str, Any] | None:
    """One Mordor/OTRF-style Windows event. CloudTrail records are not windows events."""
    obj = _json_dict_line(raw)
    if obj is None or isinstance(obj.get("Records"), list):
        return None
    if obj.get("eventSource") or obj.get("eventName"):
        return None
    if _windows_channel(obj):
        return obj
    keys = {str(key).casefold() for key in obj}
    if "eventid" in keys and (keys & _WIN_HEADER or "computer" in keys or "hostname" in keys):
        return obj
    return None


def _windows_ta_sourcetype(obj: dict[str, Any]) -> str | None:
    """Splunk TA name for one Windows JSON event. Security is case-insensitive."""
    channel = _windows_channel(obj)
    source = str(obj.get("SourceName") or "")
    if channel is None and "sysmon" in source.casefold():
        return ST_SYSMON
    if channel is None and "security-auditing" in source.casefold():
        return ST_SECURITY
    if not channel:
        return None
    folded = channel.casefold()
    if "sysmon" in folded:
        return ST_SYSMON
    if folded == "security":
        return ST_SECURITY
    return f"WinEventLog:{channel}"


def _windows_producer(obj: dict[str, Any]) -> str | None:
    """Producing computer. The export's `host` is often the collector, so it is not used."""
    for key in _PRODUCER_KEYS:
        value = obj.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    folded = {str(key).casefold(): value for key, value in obj.items()}
    for key in ("computer", "hostname", "computername"):
        value = folded.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    event = obj.get("Event")
    system = event.get("System") if isinstance(event, dict) else obj.get("System")
    if isinstance(system, dict):
        value = system.get("Computer")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _windows_time_value(value: object, default_year: int) -> float | None:
    if isinstance(value, dict):
        for key in ("SystemTime", "@SystemTime", "systemTime"):
            if key in value:
                return _windows_time_value(value[key], default_year)
        return None
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return parse_time(str(value), default_year)


def _windows_event_time(obj: dict[str, Any], default_year: int) -> float | None:
    """UtcTime, then TimeCreated/SystemTime, then @timestamp. EventTime is local and last."""
    folded = {str(key).casefold(): value for key, value in obj.items()}
    for key in _WIN_TIME_FIELDS:
        value = obj[key] if key in obj else folded.get(key.casefold())
        parsed = _windows_time_value(value, default_year)
        if parsed is not None:
            return parsed
    return None


# Export bookkeeping: a label, the collector's ship, and the instant the form renders.
_WIN_BOOKKEEPING = frozenset(
    {
        "tags",
        "@version",
        "@timestamp",
        "EventReceivedTime",
        "EventTime",
        "host",
        "port",
        "SourceModuleName",
        "SourceModuleType",
    }
)
_XML_NS = "http://schemas.microsoft.com/win/2004/08/events/event"
# Text nodes keep " and ' literal: the TA captures the node raw, and UF XML does too.
_XML_TEXT_ESCAPES = {"&": "&amp;", "<": "&lt;", ">": "&gt;"}
# Attribute values are single-quoted, so only the apostrophe is the extra escape.
_XML_ATTR_ESCAPES = {"&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&apos;"}
_U64 = 0xFFFFFFFFFFFFFFFF


def _win_scalar(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, dict)):
        return json.dumps(value, separators=(",", ":"))
    return str(value)


def _xml_escape(value: object, table: dict[str, str]) -> str:
    return "".join(table.get(ch, ch) for ch in _win_scalar(value))


def _xml_text(value: object) -> str:
    return _xml_escape(value, _XML_TEXT_ESCAPES)


def _xml_attr(value: object) -> str:
    return _xml_escape(value, _XML_ATTR_ESCAPES)


def _win_keywords(value: object) -> str:
    if isinstance(value, int) and not isinstance(value, bool):
        return f"0x{value & _U64:x}"
    return _win_scalar(value)


def _iso_z(t: float) -> str:
    return f"{time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(t))}{f'{t:.6f}'[-7:]}Z"


def _uf_stamp(t: float) -> str:
    return time.strftime("%m/%d/%Y %I:%M:%S %p", time.gmtime(t))


def _folded_keys(obj: dict[str, Any]) -> dict[str, str]:
    return {str(key).casefold(): str(key) for key in obj}


def _win_take(obj: dict[str, Any], folded: dict[str, str], used: set[str], *names: str) -> Any:
    """First named field, case-insensitive, marking it consumed so Data/extra lines skip it."""
    for name in names:
        key = folded.get(name.casefold())
        if key is not None and obj.get(key) is not None:
            used.add(key)
            return obj[key]
    return None


def _mark_used(folded: dict[str, str], used: set[str], *names: str) -> None:
    for name in names:
        key = folded.get(name.casefold())
        if key is not None:
            used.add(key)


def _render_windows_xml(obj: dict[str, Any], channel: str, producer: str, t: float | None) -> str:
    """Native <Event> XML: single-quoted attributes, System header, EventData for the rest."""
    folded = _folded_keys(obj)
    used: set[str] = set()
    source = _win_take(obj, folded, used, "SourceName")
    guid = _win_take(obj, folded, used, "ProviderGuid")
    event_id = _win_take(obj, folded, used, "EventID")
    version = _win_take(obj, folded, used, "Version")
    level = _win_take(obj, folded, used, "SeverityValue")
    task = _win_take(obj, folded, used, "Task")
    opcode = _win_take(obj, folded, used, "OpcodeValue")
    if opcode is None:
        opcode = _win_take(obj, folded, used, "Opcode")
    keywords = _win_take(obj, folded, used, "Keywords")
    record = _win_take(obj, folded, used, "RecordNumber")
    exec_pid = _win_take(obj, folded, used, "ExecutionProcessID")
    thread = _win_take(obj, folded, used, "ThreadID")
    sid = _win_take(obj, folded, used, "UserID")
    _mark_used(folded, used, "Hostname", "Computer", "ComputerName", "Channel")
    system = [
        f"<Provider Name='{_xml_attr(source)}' Guid='{_xml_attr(guid)}'/>",
        f"<EventID>{_xml_text(event_id)}</EventID>",
    ]
    for tag, value in (("Version", version), ("Level", level), ("Task", task), ("Opcode", opcode)):
        if value is not None:
            system.append(f"<{tag}>{_xml_text(value)}</{tag}>")
    if keywords is not None:
        system.append(f"<Keywords>{_win_keywords(keywords)}</Keywords>")
    if t is not None:
        system.append(f"<TimeCreated SystemTime='{_iso_z(t)}'/>")
    if record is not None:
        system.append(f"<EventRecordID>{_xml_text(record)}</EventRecordID>")
    system.append("<Correlation/>")
    if exec_pid is not None or thread is not None:
        system.append(
            f"<Execution ProcessID='{_xml_attr(exec_pid)}' ThreadID='{_xml_attr(thread)}'/>"
        )
    system.append(f"<Channel>{_xml_text(channel)}</Channel>")
    if producer:
        system.append(f"<Computer>{_xml_text(producer)}</Computer>")
    if sid is not None:
        system.append(f"<Security UserID='{_xml_attr(sid)}'/>")
    data = "".join(
        f"<Data Name='{_xml_attr(key)}'>{_xml_text(value)}</Data>"
        for key, value in obj.items()
        if key not in used and key not in _WIN_BOOKKEEPING
    )
    return (
        f"<Event xmlns='{_XML_NS}'><System>{''.join(system)}</System>"
        f"<EventData>{data}</EventData></Event>"
    )


def _render_windows_kv(obj: dict[str, Any], channel: str, producer: str, t: float | None) -> str:
    """Classic UF key=value form: header fields, spare JSON keys as lines, quoted Message."""
    folded = _folded_keys(obj)
    used: set[str] = set()
    message = _win_take(obj, folded, used, "Message")
    event_id = _win_take(obj, folded, used, "EventID")
    source = _win_take(obj, folded, used, "SourceName")
    status = _win_take(obj, folded, used, "EventType")
    if status is None:
        status = _win_take(obj, folded, used, "Severity")
    severity_value = _win_take(obj, folded, used, "SeverityValue")
    category = _win_take(obj, folded, used, "Category")
    opcode = _win_take(obj, folded, used, "Opcode")
    if opcode is None:
        opcode = _win_take(obj, folded, used, "OpcodeValue")
    record = _win_take(obj, folded, used, "RecordNumber")
    keywords = _win_take(obj, folded, used, "Keywords")
    _mark_used(folded, used, "Hostname", "Computer", "ComputerName", "Channel")
    lines = [
        _uf_stamp(t) if t is not None else "",
        f"LogName={channel}",
        f"SourceName={_win_scalar(source)}",
        f"EventCode={_win_scalar(event_id)}",
        f"EventType={_win_scalar(severity_value)}",
        f"Type={_win_scalar(status)}",
        f"ComputerName={producer}",
        f"TaskCategory={_win_scalar(category)}",
        f"Opcode={_win_scalar(opcode)}",
        f"RecordNumber={_win_scalar(record)}",
        f"Keywords={_win_keywords(keywords)}",
    ]
    for key, value in obj.items():
        if key not in used and key not in _WIN_BOOKKEEPING:
            lines.append(f"{key}={_win_scalar(value)}")
    lines.append(f'Message="{_win_scalar(message)}"')
    return "\n".join(lines)


def _render_windows(ev_st: str, obj: dict[str, Any], t: float | None) -> str:
    """Native form the installed TA parses: <Event> XML for XmlWinEventLog, key=value else."""
    channel = ev_st.partition(":")[2] or _win_scalar(obj.get("Channel"))
    producer = _windows_producer(obj) or ""
    if ev_st.startswith("XmlWinEventLog"):
        return _render_windows_xml(obj, channel, producer, t)
    return _render_windows_kv(obj, channel, producer, t)


def sourcetype_for(rel_path: str) -> str | None:
    """Canonical TA sourcetype by file name, or None when the name maps to nothing."""
    name = rel_path.rsplit("/", 1)[-1]
    if "cloudtrail" in name.lower() and _strip_gz(name).endswith(".json"):
        return ST_CLOUDTRAIL
    mapped = next((st for pat, st in _MAP if fnmatch.fnmatchcase(name, pat)), None)
    if mapped is not None:
        return mapped
    return _zeek_sourcetype(name) or _windows_sourcetype(name)


def _walk(root: Path) -> Iterator[tuple[str, str, Opener]]:
    """Yield (rel_path, host, opener) for every non-empty file under a corpus dir / .tar / .zip."""
    if root.is_file() and root.name.endswith((".tar", ".tar.gz", ".tgz", ".zip")):
        yield from _walk_archive(root)
        return
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.stat().st_size == 0:
            continue
        rel = path.relative_to(root).as_posix()
        yield rel, rel.split("/", 1)[0], cast(Opener, lambda p=path: open(p, "rb"))  # noqa: SIM115


def _walk_archive(root: Path) -> Iterator[tuple[str, str, Opener]]:
    if root.name.endswith(".zip"):
        with zipfile.ZipFile(root) as zf:
            for info in zf.infolist():
                if not info.is_dir() and info.file_size:
                    yield (
                        info.filename,
                        _member_host(info.filename),
                        cast(Opener, lambda n=info.filename: zf.open(n)),
                    )
    else:
        with tarfile.open(root, "r:*") as tf:
            for m in tf:
                if m.isfile() and m.size:
                    # extractfile cannot return None here: m.isfile() was just checked.
                    yield (
                        m.name,
                        _member_host(m.name),
                        cast(Opener, lambda mm=m: cast(IO[bytes], tf.extractfile(mm))),
                    )


def _member_host(member: str) -> str:
    return member.split("/", 1)[0]


# Refuse when free space is under uncompressed size + this margin (2026-12-17 incident).
_SPACE_MARGIN = 0.2


def _uncompressed_size(root: Path) -> int:
    """Total uncompressed payload: the archive's own listing, or the tree size."""
    if root.is_file():
        if root.name.endswith(".zip"):
            with zipfile.ZipFile(root) as zf:
                return sum(info.file_size for info in zf.infolist() if not info.is_dir())
        with tarfile.open(root, "r:*") as tf:
            return sum(m.size for m in tf if m.isfile())
    return sum(p.stat().st_size for p in root.rglob("*") if p.is_file())


def _preflight_space(root: Path, target: Path | None) -> None:
    """Refuse to ship when free space < uncompressed corpus + margin (target = manifest dir)."""
    size = _uncompressed_size(root)
    vol = target or root
    while not vol.exists():
        vol = vol.parent
    free = shutil.disk_usage(vol).free
    if size * (1 + _SPACE_MARGIN) > free:
        sys.exit(
            f"refusing to ship: {root} holds {size / 1e9:.2f} GB uncompressed "
            f"but only {free / 1e9:.2f} GB free on {vol} (needs size + {_SPACE_MARGIN:.0%} margin)"
        )


def _verify_zip(root: Path) -> str | None:
    """Each non-dir member read fully against its listing; a failure reason or None."""
    with zipfile.ZipFile(root) as zf:
        for info in zf.infolist():
            if info.is_dir() or not info.file_size:
                continue
            read = 0
            try:
                with zf.open(info) as fh:
                    while chunk := fh.read(1 << 20):
                        read += len(chunk)
            except (zipfile.BadZipFile, OSError) as e:
                return f"{info.filename}: unreadable ({e})"
            if read != info.file_size:
                return f"{info.filename}: read {read} of {info.file_size} bytes"
    return None


def _verify_tar(root: Path) -> str | None:
    """Each non-dir member read fully against its listing; a failure reason or None."""
    with tarfile.open(root, "r:*") as tf:
        for member in tf:
            if not member.isfile() or not member.size:
                continue
            fh = tf.extractfile(member)
            if fh is None:
                continue
            read = 0
            try:
                while chunk := fh.read(1 << 20):
                    read += len(chunk)
            except (OSError, EOFError, tarfile.ReadError) as e:
                return f"{member.name}: unreadable ({e})"
            if read != member.size:
                return f"{member.name}: read {read} of {member.size} bytes"
    return None


def _verify_archive(root: Path) -> None:
    """Read every non-dir member fully against its listing; refuse a partial archive."""
    try:
        fail = _verify_zip(root) if root.name.endswith(".zip") else _verify_tar(root)
    except (zipfile.BadZipFile, tarfile.TarError, OSError, EOFError) as e:
        fail = f"archive is truncated or corrupt ({e})"
    if fail:
        sys.exit(f"refusing to ship a partial archive: {root}: {fail}")
    print(f"archive verified complete against its listing: {root.name}", flush=True)


def _source_of(rel: str) -> str:
    if "/logs/" in rel:
        rel = rel.split("/logs/", 1)[1]
    elif "/" in rel:
        rel = rel.split("/", 1)[1]
    return "/" + rel


def _doc_records(text: str) -> tuple[list[str], bool] | None:
    """(records, had_records) for one whole JSON document; None when the text is not one."""
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        return None
    recs = obj.get("Records") if isinstance(obj, dict) else obj
    had = isinstance(obj, dict) and isinstance(recs, list)
    if not isinstance(recs, list):
        recs = [obj]
    return [r if isinstance(r, str) else json.dumps(r, separators=(",", ":")) for r in recs], had


def _read_records(opener: Opener, name: str) -> tuple[list[str], bool]:
    """(records, had_records): compact record per JSON doc/CloudTrail record, else raw lines."""
    try:
        with opener() as fh:
            carrier = gzip.GzipFile(fileobj=fh) if name.endswith(".gz") else fh
            text = carrier.read().decode("utf-8", errors="replace")
    except OSError:  # broken .gz member: ship the raw bytes as lines, never crash a run
        with opener() as fh:
            text = fh.read().decode("utf-8", errors="replace")
    doc = _doc_records(text) if text.lstrip()[:1] in ("[", "{") else None
    if doc is not None:
        return doc
    return text.splitlines(), False


def _gt_key(name: str) -> bool:
    """Ground truth is the named set plus any label_* or mitre_* column."""
    key = name.strip().casefold()
    return key in GROUND_TRUTH_FIELDS or key.startswith(("label_", "mitre_"))


def strip_ground_truth_json(raw: str) -> tuple[str, int]:
    """Drop ground-truth keys from one JSON object. Non-objects are returned unchanged."""
    text = raw.strip()
    if not text or text[0] not in "{[":
        return raw, 0
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        return raw, 0
    if not isinstance(obj, dict):
        return raw, 0
    kept = {k: v for k, v in obj.items() if not _gt_key(str(k))}
    removed = len(obj) - len(kept)
    if removed == 0:
        return raw, 0
    return json.dumps(kept, separators=(",", ":")), removed


def _table_delim(name: str, records: list[str]) -> str:
    low = _strip_gz(name)
    if low.endswith(".tsv") or any(
        r.startswith("#separator") or r.startswith("#fields") for r in records[:12]
    ):
        return "\t"
    head = next((r for r in records if r.strip()), "")
    return "\t" if "\t" in head else ","


def _split_cols(line: str, delim: str) -> list[str]:
    if delim == "\t":
        return line.split("\t")
    return next(csv.reader([line]))


def _join_cols(cols: list[str], delim: str) -> str:
    if delim == "\t":
        return "\t".join(cols)
    buf = io.StringIO()
    csv.writer(buf, lineterminator="").writerow(cols)
    return buf.getvalue()


def _split_meta(line: str, delim: str) -> tuple[str, list[str]]:
    if line.startswith("#fields") or line.startswith("#types"):
        prefix, _, body = line.partition(delim if delim in line else " ")
        joiner = delim if delim in line else " "
        return prefix + joiner, _split_cols(body, delim) if body else []
    return "", _split_cols(line, delim)


def _header_index(records: list[str]) -> int | None:
    fallback = None
    for i, line in enumerate(records):
        if line.startswith("#fields"):
            return i
        if fallback is None and line.strip() and not line.startswith("#"):
            fallback = i
    return fallback


def _is_delimited_table(name: str, records: list[str]) -> bool:
    low = _strip_gz(name)
    head = next((r for r in records if r.strip()), "")
    if head.lstrip()[:1] in "{[<":
        return False
    if low.endswith((".csv", ".tsv")):
        return True
    if head.startswith("#fields") or head.startswith("#separator"):
        return True
    if not head or head.lstrip()[:1] in "{[<":
        return False
    return any(_gt_key(c) for c in _split_cols(head, _table_delim(name, records)))


def _strip_tabular(records: list[str], name: str) -> tuple[list[str], int]:
    delim = _table_delim(name, records)
    header_at = _header_index(records)
    if header_at is None:
        return records, 0
    _prefix, cols = _split_meta(records[header_at], delim)
    drop = {i for i, col in enumerate(cols) if _gt_key(col)}
    if not drop:
        return records, 0
    out: list[str] = []
    removed = 0
    for i, line in enumerate(records):
        meta = line.startswith("#") and not line.startswith(("#fields", "#types"))
        if not line.strip() or meta:
            out.append(line)
            continue
        prefix, row = _split_meta(line, delim)
        removed += sum(1 for j in drop if j < len(row))
        kept = [c for j, c in enumerate(row) if j not in drop]
        out.append(prefix + _join_cols(kept, delim))
    return out, removed


_HEADER_CELL = re.compile(r"[A-Za-z][A-Za-z0-9_.\- ]{0,40}")
_HEADER_BODY_SAMPLE = 200  # effort budget: data rows checked for a header cell recurring as data


def _real_header(records: list[str], name: str) -> tuple[int, list[str]] | None:
    """(index, columns) when the first data row names columns: name-shaped cells that never recur."""
    header_at = _header_index(records)
    if header_at is None or records[header_at].startswith("#"):
        return None
    delim = _table_delim(name, records)
    cols = [cell.strip() for cell in _split_cols(records[header_at], delim)]
    if len(cols) < 2 or not all(_HEADER_CELL.fullmatch(cell) for cell in cols):
        return None
    seen: set[str] = set()
    for line in records[header_at + 1 : header_at + 1 + _HEADER_BODY_SAMPLE]:
        if line.strip() and not line.startswith("#"):
            seen.update(cell.strip() for cell in _split_cols(line, delim))
    if any(cell in seen for cell in cols):
        return None
    return header_at, cols


def _table_records(records: list[str], name: str) -> tuple[list[str], int]:
    """A real header ships one JSON object per row; a headerless table keeps positional stripping."""
    header = _real_header(records, name)
    if header is None:
        return _strip_tabular(records, name)
    header_at, cols = header
    delim = _table_delim(name, records)
    rows = [
        _split_cols(line, delim)
        for line in records[header_at + 1 :]
        if line.strip() and not line.startswith("#")
    ]
    return _emit_json_rows(cols, rows)


def _xml_events(records: list[str], name: str) -> list[str] | None:
    low = _strip_gz(name)
    text = "\n".join(records)
    if not (low.endswith(".xml") or text.lstrip().startswith("<")):
        return None
    found = re.findall(r"<Event\b.*?</Event>", text, flags=re.I | re.S)
    return found or None


def _strip_xml_text(text: str) -> tuple[str, int]:
    removed = 0
    for name in GROUND_TRUTH_FIELDS:
        elem = rf"<{name}\b[^>]*/>|<{name}\b[^>]*>.*?</{name}>"
        attr = rf"\s{name}\s*=\s*(?:\"[^\"]*\"|'[^']*')"
        text, elem_n = re.subn(elem, "", text, flags=re.I | re.S)
        text, attr_n = re.subn(attr, "", text, flags=re.I)
        removed += elem_n + attr_n
    return text, removed


def _strip_json_records(records: list[str]) -> tuple[list[str], int]:
    out: list[str] = []
    removed = 0
    for raw in records:
        cleaned, n = strip_ground_truth_json(raw)
        out.append(cleaned)
        removed += n
    return out, removed


_ZEEK_RENAME = {
    "src_ip_zeek": "id.orig_h",
    "src_port_zeek": "id.orig_p",
    "dest_ip_zeek": "id.resp_h",
    "dest_port_zeek": "id.resp_p",
}
_ZEEK_UNSET = frozenset({"-", "(empty)"})
_UWF_HOST = "uwf-zeek24"
_UWF_SOURCE = "/zeek/conn.log"


def _is_zeek_tsv(records: list[str]) -> bool:
    return any(line.startswith("#separator") or line.startswith("#fields") for line in records[:12])


def _is_uwf_zeek_csv(name: str, records: list[str]) -> bool:
    """UWF-ZeekData24 spark extracts are part-*.csv with src_ip_zeek / dest_ip_zeek."""
    if _is_zeek_tsv(records) or not _strip_gz(name).endswith(".csv"):
        return False
    header_at = _header_index(records)
    if header_at is None:
        return False
    cols = {col.strip().casefold() for col in _split_cols(records[header_at], ",")}
    return "src_ip_zeek" in cols and "dest_ip_zeek" in cols


def _canonical_name(col: str) -> str:
    text = col.strip()
    return _ZEEK_RENAME.get(text.casefold(), text)


def _canonical_value(name: str, raw: str) -> object:
    if name == "ts":
        try:
            return float(raw)
        except ValueError:
            return raw
    if name in {"id.orig_p", "id.resp_p"}:
        try:
            return int(raw)
        except ValueError:
            return raw
    if raw.casefold() in {"true", "false"}:
        return raw.casefold() == "true"
    return raw


def _json_object(cols: list[str], values: list[str]) -> tuple[dict[str, object], int]:
    obj: dict[str, object] = {}
    removed = 0
    for index, col in enumerate(cols):
        if index >= len(values):
            break
        if _gt_key(col):
            removed += 1
            continue
        raw = values[index]
        if raw in _ZEEK_UNSET or raw == "":
            continue
        name = _canonical_name(col)
        obj[name] = _canonical_value(name, raw)
    return obj, removed


def _emit_json_rows(cols: list[str], rows: list[list[str]]) -> tuple[list[str], int]:
    out: list[str] = []
    removed = 0
    for values in rows:
        obj, count = _json_object(cols, values)
        removed += count
        if obj:
            out.append(json.dumps(obj, separators=(",", ":")))
    return out, removed


def _zeek_tsv_records(records: list[str]) -> tuple[list[str], int]:
    """Zeek #fields TSV → one JSON object per data row. Header and unset cells stay out."""
    header_at = next((i for i, line in enumerate(records) if line.startswith("#fields")), None)
    if header_at is None:
        return records, 0
    _prefix, cols = _split_meta(records[header_at], "\t")
    rows = [
        line.split("\t")
        for line in records[header_at + 1 :]
        if line.strip() and not line.startswith("#")
    ]
    return _emit_json_rows(cols, rows)


def _uwf_zeek_records(records: list[str]) -> tuple[list[str], int]:
    """UWF Zeek CSV → bro conn JSON. Label columns and the tactic directory never ship."""
    header_at = _header_index(records)
    if header_at is None:
        return [], 0
    cols = _split_cols(records[header_at], ",")
    rows = [
        _split_cols(line, ",")
        for line in records[header_at + 1 :]
        if line.strip() and not line.startswith("#")
    ]
    return _emit_json_rows(cols, rows)


def prepare_payloads(records: list[str], name: str) -> tuple[list[str], int]:
    """Return shipped records plus how many ground-truth fields were removed."""
    xml = _xml_events(records, name)
    if xml is not None:
        out: list[str] = []
        removed = 0
        for event in xml:
            cleaned, n = _strip_xml_text(event)
            out.append(cleaned)
            removed += n
        return out, removed
    if _is_zeek_tsv(records):
        return _zeek_tsv_records(records)
    if _is_uwf_zeek_csv(name, records):
        return _uwf_zeek_records(records)
    if _is_delimited_table(name, records):
        return _table_records(records, name)
    return _strip_json_records(records)


def _header_keys(records: list[str], name: str) -> set[str]:
    head = next((r for r in records if r.strip() and not r.startswith("#")), "")
    if not head:
        return set()
    if head.lstrip()[:1] == "{":
        try:
            obj = json.loads(head)
        except json.JSONDecodeError:
            return set()
        return {str(k).casefold() for k in obj} if isinstance(obj, dict) else set()
    return {c.strip().casefold() for c in _split_cols(head, _table_delim(name, records))}


def _sniff_windows(records: list[str], name: str) -> str | None:
    """LMD-2023 CSV/JSON often has no 'sysmon' in the filename; the header names the sensor."""
    keys = _header_keys(records, name)
    if "eventid" in keys and keys & _WIN_HEADER:
        return ST_SYSMON
    for raw in records[:40]:
        obj = _windows_object(raw)
        if obj is None:
            continue
        st = _windows_ta_sourcetype(obj)
        if st is not None:
            return st
    return None


def classify(rel: str, opener: Opener) -> str | None:
    """Canonical sourcetype for a kept path; content rescues unmapped CloudTrail and Sysmon."""
    st = sourcetype_for(rel)
    if st is not None:
        return st
    name = rel.rsplit("/", 1)[-1]
    sample = _peek_ndjson(opener, name, 40)
    if sample is not None:
        return _sniff_windows(sample, name)
    records, had = _read_records(opener, name)
    if had:
        return ST_CLOUDTRAIL
    sniffed = _sniff_windows(records, name)
    if sniffed is not None:
        return sniffed
    if _is_uwf_zeek_csv(name, records):
        return "bro:conn:json"
    return None


def _stripped_count(opener: Opener, rel: str) -> int:
    name = rel.rsplit("/", 1)[-1]
    records, _had = _read_records(opener, name)
    _payloads, removed = prepare_payloads(records, name)
    return removed


def _json_name(name: str) -> bool:
    return _strip_gz(name).endswith((".json", ".jsonl", ".ndjson"))


def _windows_counts(opener: Opener, name: str, file_st: str | None) -> dict[str, Any] | None:
    """Per-event TA sourcetypes for Windows NDJSON. None when the file is not that shape."""
    if _peek_ndjson(opener, name, 1) is None:
        return None
    by: Counter[str] = Counter()
    generic = 0
    stripped = 0
    saw = False
    first: str | None = None
    for raw in _iter_lines(opener, name):
        if not raw.strip():
            continue
        cleaned, removed = strip_ground_truth_json(raw)
        stripped += removed
        win = _windows_object(cleaned)
        if win is None:
            st = file_st
        else:
            saw = True
            st = _windows_ta_sourcetype(win) or file_st
        if st is None or st.casefold() in _GENERIC_JSON:
            generic += 1
            st = "_json"
        if first is None:
            first = st
        by[st] += 1
    if not saw:
        return None
    return {
        "file_st": file_st or first,
        "by_sourcetype": by,
        "generic": generic,
        "stripped": stripped,
    }


def census(root: Path) -> dict[str, Any]:
    """File-level census of one corpus: kept by sourcetype, dropped by reason, label check."""
    kept: Counter[str] = Counter()
    dropped: Counter[str] = Counter()
    events: Counter[str] = Counter()
    unmapped: list[str] = []
    generic_files: list[str] = []
    kept_rels: list[str] = []
    total = 0
    stripped = 0
    generic_events = 0
    for rel, _host, opener in _walk(root):
        total += 1
        reason = should_drop_path(rel)
        if reason:
            dropped[reason] += 1
            continue
        name = rel.rsplit("/", 1)[-1]
        st = sourcetype_for(rel)
        win_counts = (
            _windows_counts(opener, name, st)
            if st is None or st in (ST_SYSMON, ST_SECURITY)
            else None
        )
        if st is None:
            st = str(win_counts["file_st"]) if win_counts is not None else classify(rel, opener)
        if st is None:
            unmapped.append(rel)
            if _json_name(name):
                generic_files.append(rel)
            continue
        kept[st] += 1
        kept_rels.append(rel)
        if win_counts is not None:
            events.update(win_counts["by_sourcetype"])
            generic_events += int(win_counts["generic"])
            stripped += int(win_counts["stripped"])
        else:
            stripped += _stripped_count(opener, rel)
    leaked = [rel for rel in kept_rels if _is_label(rel)]
    return {
        "root": str(root),
        "total_files": total,
        "kept": {"total": sum(kept.values()), "by_sourcetype": dict(sorted(kept.items()))},
        "events_by_sourcetype": dict(sorted(events.items())),
        "generic_json_events": generic_events,
        "generic_json_files": generic_files[:20],
        "dropped": {"total": sum(dropped.values()), "by_reason": dict(sorted(dropped.items()))},
        "unmapped": {"total": len(unmapped), "files": unmapped[:20]},
        "labels_dropped": dropped.get("label", 0),
        "labels_included": len(leaked),
        "label_fields_stripped": stripped,
        "zero_labels": not leaked,
    }


def discover_ext_trees(root: Path) -> list[dict[str, str]]:
    """hb_ext_* directories under root, plus the known OTRF archives when no directory exists."""
    found: dict[str, dict[str, str]] = {}
    if root.is_dir():
        base_depth = len(root.parts)
        for dirpath, dirnames, _files in os.walk(root):
            dirnames[:] = [name for name in dirnames if name not in {".git", "__pycache__"}]
            path = Path(dirpath)
            if len(path.parts) - base_depth > 6:
                dirnames.clear()
                continue
            if path.name.startswith("hb_ext_"):
                found[path.name] = {"index": path.name, "root": str(path), "kind": "directory"}
    for index, rel in _KNOWN_EXT:
        path = EXT_ROOT / rel
        if index not in found and path.is_file():
            found[index] = {"index": index, "root": str(path), "kind": "archive"}
    return [found[key] for key in sorted(found)]


def census_ext(root: Path) -> dict[str, Any]:
    """Per hb_ext source: sourcetypes that would be assigned, and any generic JSON."""
    trees = []
    for item in discover_ext_trees(root):
        report = census(Path(item["root"]))
        generic_files = report["generic_json_files"]
        generic_events = report["generic_json_events"]
        assigned = report["events_by_sourcetype"] or report["kept"]["by_sourcetype"]
        trees.append(
            {
                "index": item["index"],
                "root": item["root"],
                "kind": item["kind"],
                "sourcetypes": assigned,
                "events_by_sourcetype": report["events_by_sourcetype"],
                "file_sourcetypes": report["kept"]["by_sourcetype"],
                "generic_json_events": generic_events,
                "generic_json_files": generic_files,
                "generic_json": generic_events > 0 or bool(generic_files),
                "unmapped_files": report["unmapped"]["total"],
            }
        )
    return {
        "ext_root": str(root),
        "trees": trees,
        "generic_json": any(tree["generic_json"] for tree in trees),
    }


_JSON_TIME = ("ts", "timestamp", "utctime", "timecreated", "systemtime")


def _json_field_time(raw: str, default_year: int) -> float | None:
    """Zeek `ts` and Sysmon time fields sit inside the JSON object, not at column 0."""
    if not raw.lstrip().startswith("{"):
        return None
    try:
        obj = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(obj, dict):
        return None
    folded = {str(key).casefold(): value for key, value in obj.items()}
    for key in _JSON_TIME:
        value = folded.get(key)
        if value is None or isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            return float(value)
        parsed = parse_time(str(value), default_year)
        if parsed is not None:
            return parsed
    return None


def _event(
    args: argparse.Namespace,
    st: str,
    host: str,
    source: str,
    raw: str,
    last_t: float | None,
) -> tuple[dict[str, Any], float | None, float | None, str]:
    ev_host, ev_st, parsed = host, st, None
    if st == ST_CLOUDTRAIL:
        rec = json.loads(raw)
        ev_host = str(rec.get("recipientAccountId") or rec.get("awsRegion") or host)
        parsed = parse_time(str(rec.get("eventTime") or ""), args.default_year or 1970)
    else:
        win = _windows_object(raw)
        if win is not None:
            ev_host = _windows_producer(win) or host
            ev_st = _windows_ta_sourcetype(win) or st
            parsed = _windows_event_time(win, args.default_year or 1970)
            if ev_st and ev_st.startswith(("WinEventLog:", "XmlWinEventLog:")):
                raw = _render_windows(ev_st, win, parsed if parsed is not None else last_t)
        if parsed is None:
            parsed = parse_time(raw, args.default_year or 1970)
        if parsed is None:
            parsed = _json_field_time(raw, args.default_year or 1970)
    t = parsed if parsed is not None else last_t
    event = {
        "host": ev_host,
        "source": source,
        "sourcetype": ev_st,
        "index": args.index,
        "event": raw,
    }
    if t is not None:
        event["time"] = f"{t:.6f}"
    return event, parsed, t, ev_host


def _manifest_path(args: argparse.Namespace, rel: str) -> str:
    return f"{args.root}::{rel}" if args.archive else str(args.root / rel)


def _flush(args: argparse.Namespace, batch: list[bytes], hec: str, token: str) -> None:
    if batch and not args.dry_run:
        _post(hec, token, b"\n".join(batch))


def _ship_prepared(
    args: argparse.Namespace,
    hec: str,
    token: str,
    manifest: TextIO,
    rel: str,
    st: str,
    host: str,
    source: str,
    records: Iterable[str],
    stripped: int | None,
    lines: int | None,
) -> dict[str, Any]:
    stats: dict[str, Any] = {
        "host": host,
        "source": source,
        "sourcetype": st,
        "lines": lines or 0,
        "sent": 0,
        "blank": 0,
        "time_carried": 0,
        "time_none": 0,
        "label_fields_stripped": 0 if stripped is None else stripped,
    }
    sourcetypes: Counter[str] = Counter()
    running_strip = 0
    batch: list[bytes] = []
    bbytes = 0
    last_t: float | None = None
    for lineno, raw in enumerate(records, 1):
        raw = raw.rstrip("\r\n")
        if not raw.strip():
            stats["blank"] += 1
            continue
        if stripped is None and raw.lstrip()[:1] in "{[":
            raw, removed = strip_ground_truth_json(raw)
            running_strip += removed
        event, parsed, eff_t, ev_host = _event(args, st, host, source, raw, last_t)
        if parsed is None:
            stats["time_none" if eff_t is None else "time_carried"] += 1
        last_t = eff_t
        digest = hashlib.sha256(f"{ev_host}|{source}|{raw}".encode()).hexdigest()[:24]
        manifest.write(
            json.dumps([ev_host, source, lineno, digest, _manifest_path(args, rel)]) + "\n"
        )
        batch.append(json.dumps(event).encode())
        bbytes += len(batch[-1])
        stats["sent"] += 1
        sourcetypes[str(event["sourcetype"])] += 1
        if len(batch) >= args.batch or bbytes > 512_000:
            _flush(args, batch, hec, token)
            batch, bbytes = [], 0
    _flush(args, batch, hec, token)
    if stripped is None:
        stats["label_fields_stripped"] = running_strip
        stats["lines"] = stats["sent"] + stats["blank"]
    if len(sourcetypes) > 1:
        stats["event_sourcetypes"] = dict(sorted(sourcetypes.items()))
    return stats


def _ship_file(
    args: argparse.Namespace,
    hec: str,
    token: str,
    manifest: TextIO,
    rel: str,
    host: str,
    opener: Opener,
    st: str,
) -> dict[str, Any]:
    name = rel.rsplit("/", 1)[-1]
    source = _source_of(rel)
    if _peek_ndjson(opener, name, 1) is not None:
        return _ship_prepared(
            args, hec, token, manifest, rel, st, host, source, _iter_lines(opener, name), None, None
        )
    records, _had = _read_records(opener, name)
    uwf = _is_uwf_zeek_csv(name, records)
    records, stripped = prepare_payloads(records, name)
    if uwf:
        host = _UWF_HOST
        source = _UWF_SOURCE
    return _ship_prepared(
        args, hec, token, manifest, rel, st, host, source, records, stripped, len(records)
    )


def _ship(args: argparse.Namespace) -> int:
    # Archive integrity first: a truncated archive refuses before any sizing or shipping.
    if args.archive:
        _verify_archive(args.root)
    _preflight_space(args.root, args.manifest_out)
    hec = os.environ["LAB_SPLUNK_HEC_URL"].rstrip("/") + "/services/collector/event"
    token = os.environ["LAB_SPLUNK_HEC_TOKEN"]
    args.manifest_out.mkdir(parents=True, exist_ok=True)
    receipt: dict[str, Any] = {
        "index": args.index,
        "root": str(args.root),
        "started": time.time(),
        "census": census(args.root),
        "dropped": 0,
        "unmapped": [],
        "files": [],
    }
    with open(args.manifest_out / "digests.jsonl", "w") as manifest:
        for rel, host, opener in _walk(args.root):
            if should_drop_path(rel):
                receipt["dropped"] += 1
            elif (st := classify(rel, opener)) is not None:
                receipt["files"].append(
                    _ship_file(args, hec, token, manifest, rel, host, opener, st)
                )
                print(json.dumps(receipt["files"][-1]), flush=True)
            else:
                receipt["unmapped"].append(rel)
    receipt["finished"] = time.time()
    receipt["sent_total"] = sum(f["sent"] for f in receipt["files"])
    receipt["label_fields_stripped"] = sum(f["label_fields_stripped"] for f in receipt["files"])
    (args.manifest_out / "receipt.json").write_text(json.dumps(receipt, indent=1))
    print(f"sent {receipt['sent_total']} events from {len(receipt['files'])} files", flush=True)
    return 0


def _parse(argv: list[str] | None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, help="corpus directory, or a .tar/.zip archive")
    ap.add_argument("--index")
    ap.add_argument(
        "--ext-root",
        type=Path,
        default=EXT_ROOT,
        help="parent to scan for hb_ext_* source trees (census-ext)",
    )
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--dry-run", action="store_true", help="census: counts, distribution, label check"
    )
    mode.add_argument(
        "--ship", action="store_true", help="stream canonical events to HEC + manifest"
    )
    mode.add_argument(
        "--census-ext",
        action="store_true",
        help="per hb_ext_* tree: sourcetypes that would be assigned, flag generic JSON",
    )
    ap.add_argument(
        "--manifest-out", type=Path, help="receipt + digests.jsonl directory (ship mode)"
    )
    ap.add_argument(
        "--default-year", type=int, help="year for yearless syslog timestamps (ship mode)"
    )
    ap.add_argument("--batch", type=int, default=5000)
    args = ap.parse_args(argv)
    if args.census_ext:
        args.archive = False
        return args
    if args.root is None or not args.index:
        ap.error("--root and --index are required")
    if not args.root.exists():
        ap.error(f"--root does not exist: {args.root}")
    args.archive = args.root.is_file() and args.root.name.endswith(
        (".tar", ".tar.gz", ".tgz", ".zip")
    )
    if args.ship and (not args.manifest_out or not args.default_year):
        ap.error("--ship needs --manifest-out DIR and --default-year YEAR")
    return args


def main(argv: list[str] | None = None) -> int:
    args = _parse(argv)
    if args.census_ext:
        report = census_ext(args.ext_root)
        print(json.dumps(report, indent=1))
        return 0
    if args.dry_run:
        report = census(args.root)
        print(json.dumps(report, indent=1))
        return 0 if report["zero_labels"] else 1
    return _ship(args)


if __name__ == "__main__":
    sys.exit(main())
