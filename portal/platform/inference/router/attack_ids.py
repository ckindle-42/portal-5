"""Append a closing note for retired or unknown ATT&CK IDs in ATT&CK replies."""

from __future__ import annotations

import json
import re
from pathlib import Path

NOTE_HEADER = "ATT&CK ID note:"
_ID = re.compile(r"(?<![A-Za-z0-9_])T\d{4}(?:\.\d{3})?(?![A-Za-z0-9_])")
# "T1562/T1077" is a pair of IDs; "techniques/T1562" is a path.
_ID_THEN_SLASH = re.compile(r"(?<![A-Za-z0-9_])T\d{4}(?:\.\d{3})?[*`_ ]*[/\\]$")
_PURE_IDS = re.compile(r"^T\d{4}(?:\.\d{3})?(?:[ \t,;]+T\d{4}(?:\.\d{3})?)*$")
_FRAMEWORK = re.compile(r"\b(?:MITRE|ATT&CK)\b", re.IGNORECASE)
_RETIRED_WORD = re.compile(r"\b(?:retired|revoked|deprecated)\b", re.IGNORECASE)
_FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})")
_URL = re.compile(r"https?://\S+|ftp://\S+", re.IGNORECASE)
_MD_LINK = re.compile(r"\[([^\]]*)\]\([^)]+\)")
_SEGMENT = re.compile(r"\n+|(?<=[.!?])\s+")
_SIEM = Path(__file__).resolve().parents[3] / "modules" / "security" / "core" / "siem"
_CURRENT: set[str] | None = None
_RETIRED: dict[str, list[str]] | None = None
_SPAN: tuple[int, int] | None = None


def _tid_num(tid: str) -> int | None:
    if len(tid) >= 5 and tid[0] == "T" and tid[1:5].isdigit():
        return int(tid[1:5])
    return None


def _load_catalog() -> tuple[set[str], dict[str, list[str]]]:
    global _CURRENT, _RETIRED, _SPAN
    if _CURRENT is not None and _RETIRED is not None:
        return _CURRENT, _RETIRED
    current: set[str] = set()
    retired: dict[str, list[str]] = {}
    nums: list[int] = []
    for name in ("mitre_attack_techniques.json", "mitre_ics_techniques.json"):
        try:
            raw = json.loads((_SIEM / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(raw, dict):
            continue
        current.update(k for k in raw if isinstance(k, str) and not k.startswith("_"))
        block = raw.get("_retired")
        if isinstance(block, dict):
            for tid, val in block.items():
                if isinstance(tid, str) and isinstance(val, list) and len(val) >= 2:
                    succs = val[1] if isinstance(val[1], list) else []
                    retired[tid] = [str(item) for item in succs]
    for tid in list(current) + list(retired):
        num = _tid_num(tid)
        if num is not None:
            nums.append(num)
    _CURRENT, _RETIRED = current, retired
    _SPAN = (min(nums), max(nums)) if nums else None
    return current, retired


def label_for(tid: str) -> str | None:
    current, retired = _load_catalog()
    if tid in current:
        return None
    if tid in retired:
        succs = retired[tid]
        return f"{tid} (retired; now {', '.join(succs)})" if succs else f"{tid} (retired)"
    num = _tid_num(tid)
    in_span = _SPAN is not None and num is not None and _SPAN[0] <= num <= _SPAN[1]
    if in_span or "." in tid:
        return f"{tid} (unknown)"
    return None


def _note_status(tid: str, current: set[str], retired: dict[str, list[str]]) -> str | None:
    if tid in current:
        return None
    if tid in retired:
        succs = retired[tid]
        return f"retired; now {', '.join(succs)}" if succs else "retired"
    num = _tid_num(tid)
    in_span = _SPAN is not None and num is not None and _SPAN[0] <= num <= _SPAN[1]
    if in_span or "." in tid:
        return "unknown"
    return None


def _scannable_text(text: str) -> str:
    """Keep prose and ID-only inline code; drop fences, code commands, and URLs."""
    marker = f"\n\n{NOTE_HEADER}\n"
    if marker in text:
        text = text.split(marker, 1)[0]
    out: list[str] = []
    fence = ""
    inline = 0
    i = 0
    n = len(text)
    while i < n:
        if not inline and (i == 0 or text[i - 1] == "\n"):
            fence_match = _FENCE.match(text[i:])
            if fence_match:
                tok = fence_match.group(1)
                line_end = text.find("\n", i)
                i = n if line_end < 0 else line_end + 1
                if fence:
                    if tok[0] == fence[0] and len(tok) >= len(fence):
                        fence = ""
                else:
                    fence = tok
                out.append("\n")
                continue
        if fence:
            line_end = text.find("\n", i)
            i = n if line_end < 0 else line_end + 1
            out.append("\n")
            continue
        if text[i] == "`":
            ticks = 1
            while i + ticks < n and text[i + ticks] == "`":
                ticks += 1
            close = text.find("`" * ticks, i + ticks)
            if close < 0:
                out.append(" ")
                i += ticks
                continue
            span = text[i + ticks : close].strip()
            out.append(f" {span} " if ticks == 1 and _PURE_IDS.match(span) else " ")
            i = close + ticks
            continue
        out.append(text[i])
        i += 1
    prose = "".join(out)
    prose = _MD_LINK.sub(r"\1", prose)
    return _URL.sub(" ", prose)


def _iter_standalone_ids(prose: str) -> list[str]:
    found: list[str] = []
    for match in _ID.finditer(prose):
        start = match.start()
        before = prose[start - 1] if start else ""
        if before in ("/", "\\") and not _ID_THEN_SLASH.search(prose, max(0, start - 24), start):
            continue
        if before == "-" and start >= 2 and prose[start - 2].isalnum():
            continue
        found.append(match.group(0))
    return found


def _is_attack_context(
    prose: str, ids: list[str], current: set[str], retired: dict[str, list[str]]
) -> bool:
    if _FRAMEWORK.search(prose):
        return True
    known = current | retired.keys()
    catalog_hits: set[str] = set()
    for tid in ids:
        if "." in tid and tid.split(".", 1)[0] in known:
            return True
        if tid in known:
            catalog_hits.add(tid)
    return len(catalog_hits) >= 2


def _already_disclosed(segments: list[str], tid: str, successors: list[str]) -> bool:
    for seg in segments:
        if not _RETIRED_WORD.search(seg):
            continue
        seg_ids = set(_iter_standalone_ids(seg))
        if tid in seg_ids and all(succ in seg_ids for succ in successors):
            return True
    return False


def attack_id_note(text: str) -> str:
    """Return a closing note for undisclosed retired/unknown IDs in ATT&CK replies."""
    if not text or "T" not in text:
        return ""
    if f"\n\n{NOTE_HEADER}\n" in text:
        return ""
    prose = _scannable_text(text)
    ids = _iter_standalone_ids(prose)
    if not ids:
        return ""
    current, retired = _load_catalog()
    if not _is_attack_context(prose, ids, current, retired):
        return ""
    segments = [seg for seg in _SEGMENT.split(prose) if seg.strip()]
    lines: list[str] = []
    seen: set[str] = set()
    for tid in ids:
        if tid in seen:
            continue
        seen.add(tid)
        status = _note_status(tid, current, retired)
        if status is None:
            continue
        if tid in retired and _already_disclosed(segments, tid, retired[tid]):
            continue
        lines.append(f"- {tid}: {status}")
    if not lines:
        return ""
    return f"\n\n{NOTE_HEADER}\n" + "\n".join(lines)


def rewrite_attack_ids(text: str) -> str:
    """Keep the reply byte-for-byte; append a closing ATT&CK ID note when needed."""
    note = attack_id_note(text)
    return text + note if note else text


class AttackIdFilter:
    """Stream tokens immediately without holdback; emit the closing note at EOF."""

    def __init__(self) -> None:
        self._buf: list[str] = []

    def feed(self, text: str, final: bool = False) -> str:
        chunk = text or ""
        if chunk:
            self._buf.append(chunk)
        if not final:
            return chunk
        return chunk + attack_id_note("".join(self._buf))
