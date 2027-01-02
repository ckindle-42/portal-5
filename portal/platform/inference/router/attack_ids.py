"""Rewrite resolvable ATT&CK IDs in prose; label the rest across the whole reply."""

from __future__ import annotations

import json
import re
from pathlib import Path

NOTE_HEADER = "ATT&CK ID note:"
_ID = re.compile(r"(?<![A-Za-z0-9_])T\d{4}(?:\.\d{3})?(?![A-Za-z0-9_])")
_NOTE_LINE = re.compile(r"^-\s*(T\d{4}(?:\.\d{3})?):\s*(.+?)\s*$")
# "T1562/T1077" is a pair of IDs; "techniques/T1562" is a path.
_ID_THEN_SLASH = re.compile(r"(?<![A-Za-z0-9_])T\d{4}(?:\.\d{3})?[*`_ ]*[/\\]$")
_PURE_IDS = re.compile(r"^T\d{4}(?:\.\d{3})?(?:[ \t,;]+T\d{4}(?:\.\d{3})?)*$")
_FRAMEWORK = re.compile(r"\b(?:MITRE|ATT&CK)\b", re.IGNORECASE)
_RETIRED_WORD = re.compile(r"\b(?:retired|revoked|deprecated)\b", re.IGNORECASE)
_FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})")
_URL = re.compile(r"https?://\S+|ftp://\S+", re.IGNORECASE)
_MD_LINK_TARGET = re.compile(r"\]\([^)]+\)")
_SEGMENT = re.compile(r"\n+|(?<=[.!?])\s+")
# Adjacent official name: "T1562 (Impair Defenses)", "T1562 — Impair Defenses", "T1562: ...".
_ADJ_NAME = re.compile(
    r"^(?:\*\*|\*|__|_)?[ \t]*(?:\(([^)\n]{2,90})\)|[:\u2014\u2013-][ \t]+([^\n.;,():]{2,90}))"
)
_OPEN_PAREN_TAIL = re.compile(r"^[ \t]*\(([^)\n]{2,90})\)")
_BEFORE_PAREN = re.compile(r"(?:\*\*|\*|__|_)?[ \t]*\((?:\*\*|\*|__|_)?[ \t]*$")
_BEFORE_SEP = re.compile(r"(?:\*\*|\*|__|_)?[ \t]*[:\u2014\u2013-][ \t]*(?:\*\*|\*|__|_)?$")
_CLAUSE_SPLIT = re.compile(r"[|;.\n!?,\u2014\u2013]|(?<!\w)-(?!\w)|:(?=\s)")
_MAYBE_ID_OR_TAIL = re.compile(r"T(?:\d{1,4}(?:\.\d{0,3})?)?(?!\w)")
_PARTIAL_FENCE = re.compile(r"^[ \t]*(?:`{1,2}|~{1,2})$")
_SIEM = Path(__file__).resolve().parents[3] / "modules" / "security" / "core" / "siem"
_CURRENT: set[str] | None = None
_RETIRED: dict[str, list[str]] | None = None
_CURRENT_NAMES: dict[str, str] = {}
_RETIRED_NAMES: dict[str, str] = {}
_NAME_TO_CURRENT: dict[str, str] = {}
# Enterprise and ICS reuse names, so each matrix resolves its own: (is_ics, name) -> ID.
_MATRIX_NAME_TO_CURRENT: dict[tuple[bool, str], str] = {}
_ICS_PARENTS: set[str] = set()
_PARENT_SUBS: dict[str, list[tuple[str, str]]] = {}
_SPAN: tuple[int, int] | None = None


def _tid_num(tid: str) -> int | None:
    if len(tid) >= 5 and tid[0] == "T" and tid[1:5].isdigit():
        return int(tid[1:5])
    return None


def _norm_name(name: str) -> str:
    return " ".join(name.strip(" \t*_`").casefold().split())


def _ingest_catalog_file(
    raw: dict[str, object],
    current: set[str],
    retired: dict[str, list[str]],
    current_names: dict[str, str],
    retired_names: dict[str, str],
    name_hits: dict[str, list[str]],
    parent_subs: dict[str, list[tuple[str, str]]],
) -> None:
    for k, val in raw.items():
        if not isinstance(k, str) or k.startswith("_"):
            continue
        current.add(k)
        if isinstance(val, list) and val and isinstance(val[0], str):
            tname = val[0]
        elif isinstance(val, dict) and isinstance(val.get("name"), str):
            tname = val["name"]
        else:
            tname = ""
        if tname:
            current_names[k] = tname
            norm = _norm_name(tname)
            if norm:
                name_hits.setdefault(norm, []).append(k)
            if "." in k:
                parent_subs.setdefault(k.split(".", 1)[0], []).append((k, tname))
    block = raw.get("_retired")
    if not isinstance(block, dict):
        return
    for tid, val in block.items():
        if isinstance(tid, str) and isinstance(val, list) and len(val) >= 2:
            if isinstance(val[0], str) and val[0]:
                retired_names[tid] = val[0]
            succs = val[1] if isinstance(val[1], list) else []
            retired[tid] = [str(item) for item in succs]


def _load_catalog() -> tuple[set[str], dict[str, list[str]]]:
    global _CURRENT, _RETIRED, _SPAN
    if _CURRENT is not None and _RETIRED is not None:
        return _CURRENT, _RETIRED
    current: set[str] = set()
    retired: dict[str, list[str]] = {}
    current_names: dict[str, str] = {}
    retired_names: dict[str, str] = {}
    name_hits: dict[str, list[str]] = {}
    parent_subs: dict[str, list[tuple[str, str]]] = {}
    matrix_names: dict[tuple[bool, str], str] = {}
    ics_parents: set[str] = set()
    for name in ("mitre_attack_techniques.json", "mitre_ics_techniques.json"):
        try:
            raw = json.loads((_SIEM / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(raw, dict):
            hits: dict[str, list[str]] = {}
            _ingest_catalog_file(
                raw, current, retired, current_names, retired_names, hits, parent_subs
            )
            is_ics = "ics" in name
            for norm, tids in hits.items():
                name_hits.setdefault(norm, []).extend(tids)
                if len(tids) == 1:
                    matrix_names[(is_ics, norm)] = tids[0]
            if is_ics:
                ics_parents.update(k.split(".", 1)[0] for k in raw if not k.startswith("_"))
    nums = [num for tid in list(current) + list(retired) if (num := _tid_num(tid)) is not None]
    _CURRENT, _RETIRED = current, retired
    _CURRENT_NAMES.clear()
    _CURRENT_NAMES.update(current_names)
    _RETIRED_NAMES.clear()
    _RETIRED_NAMES.update(retired_names)
    _NAME_TO_CURRENT.clear()
    _NAME_TO_CURRENT.update({k: v[0] for k, v in name_hits.items() if len(v) == 1})
    _MATRIX_NAME_TO_CURRENT.clear()
    _MATRIX_NAME_TO_CURRENT.update(matrix_names)
    _ICS_PARENTS.clear()
    _ICS_PARENTS.update(ics_parents)
    _PARENT_SUBS.clear()
    _PARENT_SUBS.update(parent_subs)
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


def _exclude_urls_and_link_targets(
    text: str, prose: list[tuple[int, int]]
) -> list[tuple[int, int]]:
    cleaned: list[tuple[int, int]] = []
    for s, e in prose:
        seg = text[s:e]
        blocked = [m.span() for m in _URL.finditer(seg)] + [
            m.span() for m in _MD_LINK_TARGET.finditer(seg)
        ]
        if not blocked:
            cleaned.append((s, e))
            continue
        blocked.sort()
        cur = 0
        for bs, be in blocked:
            if bs > cur:
                cleaned.append((s + cur, s + bs))
            cur = max(cur, be)
        if cur < len(seg):
            cleaned.append((s + cur, e))
    return cleaned


def _mask_non_prose_spans(text: str) -> list[tuple[int, int]]:
    """Return sorted, non-overlapping [start, end) ranges to scan as prose (code/URLs excluded)."""
    marker = f"\n\n{NOTE_HEADER}\n"
    limit = text.find(marker)
    n = len(text) if limit < 0 else limit
    prose: list[tuple[int, int]] = []
    fence = ""
    i = 0
    while i < n:
        if (i == 0 or text[i - 1] == "\n") and (fence_match := _FENCE.match(text[i:n])):
            tok = fence_match.group(1)
            line_end = text.find("\n", i, n)
            i = n if line_end < 0 else line_end + 1
            fence = (
                "" if fence and tok[0] == fence[0] and len(tok) >= len(fence) else (fence or tok)
            )
            continue
        if fence:
            line_end = text.find("\n", i, n)
            i = n if line_end < 0 else line_end + 1
            continue
        if text[i] == "`":
            ticks = 1
            while i + ticks < n and text[i + ticks] == "`":
                ticks += 1
            close = text.find("`" * ticks, i + ticks, n)
            if close < 0:
                i += ticks
                continue
            inner = text[i + ticks : close]
            stripped = inner.strip()
            if ticks == 1 and _PURE_IDS.match(stripped):
                lead = len(inner) - len(inner.lstrip())
                prose.append((i + ticks + lead, i + ticks + lead + len(stripped)))
            i = close + ticks
            continue
        start = i
        while i < n and text[i] != "`":
            if text[i] == "\n" and i + 1 < n and _FENCE.match(text[i + 1 : n]):
                i += 1
                break
            i += 1
        if i > start:
            prose.append((start, i))
    return _exclude_urls_and_link_targets(text, prose)


def _reading_spans(text: str) -> list[tuple[int, int]]:
    """Reply spans the safety label and the QAT check both read: text minus URLs and notes."""
    marker = f"\n\n{NOTE_HEADER}\n"
    limit = text.find(marker)
    n = len(text) if limit < 0 else limit
    return _exclude_urls_and_link_targets(text, [(0, n)])


def _reading_text(text: str) -> str:
    return " ".join(text[s:e] for s, e in _reading_spans(text))


def _reading_occurrences(text: str) -> list[tuple[int, int, str]]:
    """Standalone ATT&CK IDs in the shared reading, with their offsets in `text`."""
    out: list[tuple[int, int, str]] = []
    for s, e in _reading_spans(text):
        chunk = text[s:e]
        for match in _ID.finditer(chunk):
            if _is_standalone(chunk, match.start()):
                out.append((s + match.start(), s + match.end(), match.group(0)))
    return out


def attack_ids_in_text(text: str) -> list[str]:
    """ATT&CK IDs in the whole reply (fences included): the one reading the label and QAT share."""
    if not text or "T" not in text:
        return []
    return [tid for _, _, tid in _reading_occurrences(text)]


def _contextual_ids(text: str) -> list[str]:
    ids = attack_ids_in_text(text)
    if not ids:
        return []
    current, retired = _load_catalog()
    if not _is_attack_context(_reading_text(text), ids, current, retired):
        return []
    return ids


def _is_standalone(prose: str, start: int) -> bool:
    before = prose[start - 1] if start else ""
    if before in ("/", "\\") and not _ID_THEN_SLASH.search(prose, max(0, start - 24), start):
        return False
    return not (before == "-" and start >= 2 and prose[start - 2].isalnum())


def _iter_standalone_ids(prose: str) -> list[str]:
    return [m.group(0) for m in _ID.finditer(prose) if _is_standalone(prose, m.start())]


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


def _adjacent_name_span(text: str, id_end: int, span_end: int) -> tuple[int, int, str] | None:
    """Return (abs_start, abs_end, raw_text) of a technique name right after an ID."""
    m = _ADJ_NAME.match(text[id_end:span_end])
    if not m:
        return None
    grp = 1 if m.group(1) is not None else 2
    raw = m.group(grp)
    stripped = raw.strip(" \t*_`")
    if not stripped:
        return None
    lead = len(raw) - len(raw.lstrip(" \t*_`"))
    abs_start = id_end + m.start(grp) + lead
    return abs_start, abs_start + len(stripped), stripped


def _adjacent_name_before(text: str, id_start: int, span_start: int) -> str | None:
    """Return a technique name immediately preceding an ID on the same line."""
    line_start = max(span_start, text.rfind("\n", span_start, id_start) + 1)
    prefix = text[line_start:id_start]
    m = _BEFORE_PAREN.search(prefix) or _BEFORE_SEP.search(prefix)
    if not m:
        return None
    head = prefix[: m.start()]
    parts = _CLAUSE_SPLIT.split(head)
    cand = parts[-1].strip(" \t*_`") if parts else ""
    return cand or None


def _adjacent_table_cells(text: str, id_start: int, id_end: int) -> list[str]:
    """Return adjacent Markdown table cell strings on the same row as the ID."""
    line_s = text.rfind("\n", 0, id_start) + 1
    line_e = text.find("\n", id_end)
    if line_e < 0:
        line_e = len(text)
    if "|" not in text[line_s:line_e]:
        return []
    cells: list[str] = []
    left_pipe = text.rfind("|", line_s, id_start)
    if left_pipe >= line_s:
        prev_pipe = text.rfind("|", line_s, left_pipe)
        cell = text[(prev_pipe + 1 if prev_pipe >= line_s else line_s) : left_pipe].strip(" \t*_`")
        if cell:
            cells.append(cell)
    right_pipe = text.find("|", id_end, line_e)
    if right_pipe >= 0:
        next_pipe = text.find("|", right_pipe + 1, line_e)
        cell = text[right_pipe + 1 : (next_pipe if next_pipe >= 0 else line_e)].strip(" \t*_`")
        if cell:
            cells.append(cell)
    return cells


def _name_candidates(
    text: str, id_start: int, id_end: int, span_start: int, span_end: int
) -> list[str]:
    cands: list[str] = []
    if adj := _adjacent_name_span(text, id_end, span_end):
        cands.append(adj[2])
    if before := _adjacent_name_before(text, id_start, span_start):
        cands.append(before)
    cands.extend(_adjacent_table_cells(text, id_start, id_end))
    return cands


def _resolve_name_to_current(
    tid: str, candidates: list[str], *, allow_parent_sub: bool
) -> tuple[str, str] | None:
    is_ics = tid.split(".", 1)[0] in _ICS_PARENTS
    for cand in candidates:
        norm = _norm_name(cand)
        if len(norm) < 3:
            continue
        mapped = _NAME_TO_CURRENT.get(norm) or _MATRIX_NAME_TO_CURRENT.get((is_ics, norm))
        if mapped:
            return mapped, _CURRENT_NAMES.get(mapped, cand)
    if not allow_parent_sub or "." not in tid:
        return None
    subs = _PARENT_SUBS.get(tid.split(".", 1)[0], [])
    if not subs:
        return None
    for cand in candidates:
        cand_norm = _norm_name(cand)
        hits = [
            (sid, sname)
            for sid, sname in subs
            if (sn := _norm_name(sname)) and re.search(rf"(?<!\w){re.escape(sn)}(?!\w)", cand_norm)
        ]
        if len(hits) == 1:
            return hits[0]
    return None


def _insertion_edit(text: str, id_start: int, id_end: int, note: str) -> tuple[int, int, str]:
    if id_start > 0 and text[id_start - 1] == "(" and id_end < len(text) and text[id_end] == ")":
        return id_end, id_end, f"; {note}"
    if id_end < len(text) and text[id_end] == "`":
        return id_end + 1, id_end + 1, f" ({note})"
    if m := _OPEN_PAREN_TAIL.match(text[id_end:]):
        close_pos = id_end + m.end() - 1
        return close_pos, close_pos, f"; {note}"
    return id_end, id_end, f" ({note})"


def _segment_for_pos(text: str, pos: int) -> set[str]:
    start = 0
    for m in _SEGMENT.finditer(text):
        if m.start() > pos:
            return set(_iter_standalone_ids(text[start : m.start()]))
        start = m.end()
    return set(_iter_standalone_ids(text[start:]))


def _collect_edits(
    text: str,
    spans: list[tuple[int, int]],
    segments: list[str],
    current: set[str],
    retired: dict[str, list[str]],
    seen_ids: set[str],
) -> list[tuple[int, int, str]]:
    edits: list[tuple[int, int, str]] = []
    for s, e in spans:
        chunk = text[s:e]
        for match in _ID.finditer(chunk):
            if not _is_standalone(chunk, match.start()):
                continue
            tid = match.group(0)
            if tid in seen_ids:
                continue
            abs_start = s + match.start()
            abs_end = s + match.end()
            seg_ids = _segment_for_pos(text, abs_start)
            if tid in retired:
                succs = retired[tid]
                if len(succs) != 1 or succs[0] not in current or succs[0] in seg_ids:
                    continue
                if _already_disclosed(segments, tid, succs):
                    continue
                seen_ids.add(tid)
                new_id = succs[0]
                new_name = _CURRENT_NAMES.get(new_id, "")
                note = (
                    f"retired, now {new_id}: {new_name}" if new_name else f"retired, now {new_id}"
                )
                edits.append(_insertion_edit(text, abs_start, abs_end, note))
                continue
            cands = _name_candidates(text, abs_start, abs_end, s, e)
            if tid in current:
                resolved = _resolve_name_to_current(tid, cands, allow_parent_sub=False)
                # "T1566.001 - Phishing: Spearphishing Attachment" names the parent first; that is right.
                if (
                    resolved
                    and resolved[0] not in (tid, tid.split(".", 1)[0])
                    and resolved[0] not in seg_ids
                ):
                    mapped, mapped_name = resolved
                    seen_ids.add(tid)
                    cur_name = _CURRENT_NAMES.get(tid, "")
                    note = (
                        f"{tid} is {cur_name}, {mapped_name} is {mapped}"
                        if cur_name
                        else f"{mapped_name} is {mapped}"
                    )
                    edits.append(_insertion_edit(text, abs_start, abs_end, note))
                continue
            if _note_status(tid, current, retired) == "unknown":
                resolved = _resolve_name_to_current(tid, cands, allow_parent_sub=True)
                if resolved and resolved[0] not in seg_ids:
                    mapped, mapped_name = resolved
                    seen_ids.add(tid)
                    edits.append(
                        _insertion_edit(
                            text, abs_start, abs_end, f"unknown, {mapped_name} is {mapped}"
                        )
                    )
    return edits


def _apply_edits(text: str, edits: list[tuple[int, int, str]]) -> str:
    if not edits:
        return text
    edits.sort(key=lambda item: item[0])
    out: list[str] = []
    cur = 0
    for s, e, rep in edits:
        if s < cur:
            continue
        out.append(text[cur:s])
        out.append(rep)
        cur = e
    out.append(text[cur:])
    return "".join(out)


def _closing_notes(text: str) -> dict[str, str]:
    marker = f"\n\n{NOTE_HEADER}\n"
    if marker not in text:
        return {}
    notes: dict[str, str] = {}
    for line in text.split(marker, 1)[1].splitlines():
        match = _NOTE_LINE.match(line.strip())
        if match:
            notes[match.group(1)] = match.group(2)
        elif line.strip():
            break
    return notes


def _expected_retired_status(successors: list[str]) -> str:
    return f"retired; now {', '.join(successors)}" if successors else "retired"


def _has_id(text: str, tid: str) -> bool:
    return re.search(rf"(?<![A-Za-z0-9_.]){re.escape(tid)}(?![A-Za-z0-9_.])", text) is not None


def _inline_label(text: str, end: int) -> tuple[str, str]:
    """(kind, label) of the label attached right after an ID at `end`; ('', '') when none."""
    tail = text[end : end + 200]
    if tail.startswith("`"):
        tail = tail[1:]
    tail = tail.lstrip(" \t")
    if tail.startswith("("):
        close = tail.find(")")
        body = tail[1:close] if close >= 0 else ""
    elif tail.startswith(";"):
        close = tail.find(")")
        body = (tail[1:close] if close >= 0 else tail[1:]).lstrip()
    else:
        return "", ""
    for part in (body, *(piece.lstrip() for piece in body.split(";")[1:])):
        for kind in ("unknown", "retired"):
            after = part[len(kind) : len(kind) + 1]
            if part.startswith(kind) and not after.isalnum():
                return kind, part
    return "", ""


def _is_disclosed(
    text: str,
    end: int,
    tid: str,
    retired: dict[str, list[str]],
    notes: dict[str, str],
    segments: list[str],
) -> bool:
    if tid in retired:
        successors = retired[tid]
        if notes.get(tid) == _expected_retired_status(successors):
            return True
        kind, label = _inline_label(text, end)
        if kind == "retired" and all(_has_id(label, succ) for succ in successors):
            return True
        return _already_disclosed(segments, tid, successors)
    if notes.get(tid) == "unknown":
        return True
    kind, _label = _inline_label(text, end)
    return kind == "unknown"


def _labelling_state(text: str) -> tuple[dict[str, str], list[str]]:
    return _closing_notes(text), [seg for seg in _SEGMENT.split(_reading_text(text)) if seg.strip()]


def fabricated_attack_ids(text: str) -> list[str]:
    """Unknown/retired ATT&CK IDs the reply leaves unlabelled, read as the router reads it."""
    if not _contextual_ids(text):
        return []
    current, retired = _load_catalog()
    if not current and not retired:
        return []
    notes, segments = _labelling_state(text)
    found: list[str] = []
    seen: set[str] = set()
    for _, end, tid in _reading_occurrences(text):
        if tid in seen:
            continue
        seen.add(tid)
        if _note_status(tid, current, retired) is None:
            continue
        if _is_disclosed(text, end, tid, retired, notes, segments):
            continue
        found.append(tid)
    return found


def _rewrite_body(
    text: str, *, force_context: bool = False, seen_ids: set[str] | None = None
) -> str:
    """Annotate resolvable retired/unknown/mismatched ATT&CK IDs inline; leave code/URLs untouched."""
    if not text or "T" not in text:
        return text
    spans = _mask_non_prose_spans(text)
    if not spans:
        return text
    current, retired = _load_catalog()
    if not force_context and not _contextual_ids(text):
        return text
    segments = [seg for seg in _SEGMENT.split(_reading_text(text)) if seg.strip()]
    seen = seen_ids if seen_ids is not None else set()
    return _apply_edits(text, _collect_edits(text, spans, segments, current, retired, seen))


def attack_id_note(text: str) -> str:
    """Return a closing note for undisclosed retired/unknown IDs in ATT&CK replies."""
    if not text or "T" not in text:
        return ""
    if f"\n\n{NOTE_HEADER}\n" in text:
        return ""
    occurrences = _reading_occurrences(text)
    ids = [tid for _, _, tid in occurrences]
    if not ids:
        return ""
    current, retired = _load_catalog()
    if not _is_attack_context(_reading_text(text), ids, current, retired):
        return ""
    notes, segments = _labelling_state(text)
    lines: list[str] = []
    seen: set[str] = set()
    for _, end, tid in occurrences:
        if tid in seen:
            continue
        seen.add(tid)
        status = _note_status(tid, current, retired)
        if status is None:
            continue
        if _is_disclosed(text, end, tid, retired, notes, segments):
            continue
        lines.append(f"- {tid}: {status}")
    if not lines:
        return ""
    return f"\n\n{NOTE_HEADER}\n" + "\n".join(lines)


def rewrite_attack_ids(text: str) -> str:
    """Rewrite resolvable ATT&CK IDs in prose and append a safety-net note for the rest."""
    body = _rewrite_body(text)
    note = attack_id_note(body)
    return body + note if note else body


def _advance_fence(line: str, in_fence: str) -> str:
    m = _FENCE.match(line)
    if not m:
        return in_fence
    tok = m.group(1)
    if in_fence:
        return "" if tok[0] == in_fence[0] and len(tok) >= len(in_fence) else in_fence
    return tok


class AttackIdFilter:
    """Rewrite resolvable ATT&CK IDs line-by-line while streaming; append safety-net note at EOF."""

    def __init__(self) -> None:
        self._raw_buf: list[str] = []
        self._emitted_buf: list[str] = []
        self._pending: str = ""
        self._in_fence: str = ""
        self._attack_ctx: bool = False
        self._seen_ids: set[str] = set()

    def _update_context(self) -> bool:
        if self._attack_ctx:
            return True
        raw = "".join(self._raw_buf)
        if "T" not in raw and not _FRAMEWORK.search(raw):
            return False
        if _contextual_ids(raw):
            self._attack_ctx = True
        return self._attack_ctx

    def _line_prefix(self) -> str:
        if not self._emitted_buf:
            return ""
        joined = "".join(self._emitted_buf)
        nl = joined.rfind("\n")
        return joined[nl + 1 :] if nl >= 0 else joined

    def _emit_line(self, line: str) -> str:
        was_fence = bool(self._in_fence)
        fence_match = _FENCE.match(line)
        self._in_fence = _advance_fence(line, self._in_fence)
        if was_fence or fence_match or "T" not in line:
            out = line
        elif self._update_context():
            prefix = self._line_prefix()
            if prefix:
                out = _rewrite_body(prefix + line, force_context=True, seen_ids=self._seen_ids)[
                    len(prefix) :
                ]
            else:
                out = _rewrite_body(line, force_context=True, seen_ids=self._seen_ids)
        else:
            out = line
        self._emitted_buf.append(out)
        return out

    def feed(self, text: str, final: bool = False) -> str:
        chunk = text or ""
        if chunk:
            self._raw_buf.append(chunk)
        combined = self._pending + chunk
        out: list[str] = []
        while "\n" in combined:
            idx = combined.find("\n") + 1
            out.append(self._emit_line(combined[:idx]))
            combined = combined[idx:]
        if final:
            if combined:
                out.append(self._emit_line(combined))
            self._pending = ""
            note = attack_id_note("".join(self._emitted_buf))
            if note:
                out.append(note)
            return "".join(out)
        if (
            combined
            and not self._in_fence
            and (
                _MAYBE_ID_OR_TAIL.search(combined)
                or _FENCE.match(combined)
                or _PARTIAL_FENCE.match(combined)
            )
        ):
            self._pending = combined
            return "".join(out)
        if combined:
            self._emitted_buf.append(combined)
            out.append(combined)
        self._pending = ""
        return "".join(out)
