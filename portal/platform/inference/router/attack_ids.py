"""Label retired or unknown ATT&CK IDs in assistant answer text."""

from __future__ import annotations

import json
import re
from pathlib import Path

_ID = re.compile(r"T\d{4}(?:\.\d{3})?\b")
_INCOMPLETE = re.compile(r"(?<![A-Za-z0-9])T(?:\d{0,3}|\d{4}\.?|\d{4}\.\d{1,2})?$")
_FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})")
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


def _rewrite_plain(text: str, prev: str = "") -> str:
    def repl(match: re.Match[str]) -> str:
        tid = match.group(0)
        start = match.start()
        before = text[start - 1] if start else prev
        if before in ("/", "\\"):
            return tid
        after = text[match.end() : match.end() + 12]
        if after.startswith(" (retired") or after.startswith(" (unknown)"):
            return tid
        return label_for(tid) or tid

    return _ID.sub(repl, text)


def _split_code(text: str) -> list[tuple[bool, str]]:
    """Split text into (is_code, chunk) runs for fences and inline backticks."""
    parts: list[tuple[bool, str]] = []
    fence = ""
    buf: list[str] = []
    code = False
    inline = 0
    i = 0
    n = len(text)

    def flush(is_code: bool) -> None:
        if buf:
            parts.append((is_code, "".join(buf)))
            buf.clear()

    while i < n:
        if not inline and (i == 0 or text[i - 1] == "\n"):
            fence_match = _FENCE.match(text[i:])
            if fence_match:
                marker = fence_match.group(1)
                flush(code)
                line_end = text.find("\n", i)
                line = text[i:] if line_end < 0 else text[i : line_end + 1]
                parts.append((True, line))
                if fence:
                    if marker[0] == fence[0] and len(marker) >= len(fence):
                        fence = ""
                        code = False
                else:
                    fence = marker
                    code = True
                i += len(line)
                continue
        ch = text[i]
        if not code and ch == "`":
            ticks = 1
            while i + ticks < n and text[i + ticks] == "`":
                ticks += 1
            flush(bool(inline))
            if inline:
                if ticks == inline:
                    parts.append((True, "`" * ticks))
                    inline = 0
                else:
                    buf.append("`" * ticks)
            else:
                inline = ticks
                parts.append((True, "`" * ticks))
            i += ticks
            continue
        buf.append(ch)
        i += 1
    flush(bool(code or inline))
    return parts


def rewrite_attack_ids(text: str) -> str:
    """Rewrite complete answer text. Code spans and URL path IDs stay unchanged."""
    if not text or "T" not in text:
        return text
    out: list[str] = []
    prev = ""
    for is_code, chunk in _split_code(text):
        piece = chunk if is_code else _rewrite_plain(chunk, prev)
        out.append(piece)
        if piece:
            prev = piece[-1]
    return "".join(out)


class AttackIdFilter:
    """Hold an incomplete ID suffix so streamed chunks rewrite like a full reply."""

    def __init__(self) -> None:
        self._pending = ""
        self._fence = ""
        self._inline = 0
        self._prev = ""
        self._line_start = True

    def feed(self, text: str, final: bool = False) -> str:
        data = self._pending + (text or "")
        self._pending = ""
        if not data:
            return ""
        if not final:
            hold = ""
            match = _INCOMPLETE.search(data)
            if match:
                hold = data[match.start() :]
                data = data[: match.start()]
            else:
                tail_id = None
                for found in _ID.finditer(data):
                    tail_id = found
                if tail_id is not None:
                    after = data[tail_id.end() :]
                    if (
                        len(after) < 12
                        or after.startswith(" (retired")
                        or after.startswith(" (unknown)")
                    ):
                        hold = data[tail_id.start() :]
                        data = data[: tail_id.start()]
            nl = data.rfind("\n")
            tail = data[nl + 1 :]
            if tail and _FENCE.match(tail + "```"):
                hold = tail + hold
                data = data[: nl + 1]
            self._pending = hold
        rewritten = self._rewrite_stream(data) if data else ""
        if rewritten:
            self._prev = rewritten[-1]
            self._line_start = rewritten.endswith("\n")
        return rewritten

    def _toggle_fence(self, marker: str) -> None:
        if self._fence:
            if marker[0] == self._fence[0] and len(marker) >= len(self._fence):
                self._fence = ""
            return
        self._fence = marker

    def _rewrite_stream(self, text: str) -> str:
        out: list[str] = []
        i = 0
        n = len(text)
        plain: list[str] = []

        def flush_plain() -> None:
            if plain:
                chunk = _rewrite_plain("".join(plain), self._prev)
                out.append(chunk)
                if chunk:
                    self._prev = chunk[-1]
                plain.clear()

        while i < n:
            at_line = (i == 0 and self._line_start) or (i > 0 and text[i - 1] == "\n")
            fence_match = _FENCE.match(text[i:]) if (not self._inline and at_line) else None
            if fence_match:
                flush_plain()
                line_end = text.find("\n", i)
                line = text[i:] if line_end < 0 else text[i : line_end + 1]
                out.append(line)
                self._toggle_fence(fence_match.group(1))
                i += len(line)
                continue
            ch = text[i]
            if not self._fence and ch == "`":
                ticks = 1
                while i + ticks < n and text[i + ticks] == "`":
                    ticks += 1
                flush_plain()
                out.append("`" * ticks)
                self._inline = 0 if self._inline == ticks else (self._inline or ticks)
                i += ticks
                continue
            if self._fence or self._inline:
                flush_plain()
                out.append(ch)
                self._prev = ch
            else:
                plain.append(ch)
            i += 1
        flush_plain()
        return "".join(out)
