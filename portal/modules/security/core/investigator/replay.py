"""Reproduce a completed record from what it recorded, without its estate or model.

A match means the record re-derives consistently from its own history: the same requests,
the same answers, the same report and the same checks. It is consistency, not authenticity —
the digest is unkeyed and sits beside the code that computes it, so it shows the record was
not edited by accident or in one place, never that it happened as written.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Sequence

import httpx

from . import challenge
from .evidence import QueryResult, Window
from .loop import Record, record_digest, request_digest
from .team import investigate


class _Recording:
    """The recorded answers and replies, served to a replay in the order each session produced them."""

    def __init__(self, record: Record):
        self.record = record
        self.language = record["language"]
        self.guide = str(record.get("guide", ""))
        self.turns = [iter(session["turns"]) for session in record.get("sessions", [])]
        self.queues = {
            session["slot"]: [
                entry for entry in record["results"] if entry["session"] == session["slot"]
            ]
            for session in record.get("sessions", [])
        }
        self._local = threading.local()

    def serving(self, slot: int) -> None:
        self._local.slot = slot

    def serving_result(self, number: int) -> None:
        """Which numbered result the loop is noting, so the record's own confirmation is used."""
        self._local.number = number

    @property
    def result_number(self) -> int | None:
        number = getattr(self._local, "number", None)
        return number if isinstance(number, int) else None

    def resumed(self, slot: int, count: int) -> bool:
        return bool(self.record["sessions"][slot]["turns"][count - 1].get("resumed"))

    def census(self, window: Window) -> str:
        return str(self.record["census"])

    def parts(self, window: Window, most: int) -> tuple[str, ...]:
        return tuple(str(part["text"]) for part in self.record["parts"])

    def part_hosts(self, window: Window, most: int) -> tuple[tuple[str, ...], ...]:
        return tuple(tuple(str(host) for host in part["hosts"]) for part in self.record["parts"])

    def estate_hosts(self, window: Window) -> int | None:
        size = self.record.get("estate_hosts")
        return int(size) if isinstance(size, int) else None

    def _next(self, kind: str) -> Record:
        slot = getattr(self._local, "slot", None)
        queue = self.queues.get(slot) or []
        if not queue:
            raise RuntimeError(f"replay asked session {slot} for more {kind} answers than it held")
        item: Record = queue.pop(0)
        if item.get("kind", "query") != kind:
            raise RuntimeError(f"replay asked for a {kind} where the record has {item['kind']}")
        self._local.number = item["number"]
        return item

    def query(self, text: str, window: Window) -> QueryResult:
        item = self._next("query")
        if item["question"] != text or window != Window(**self.record["window"]):
            raise RuntimeError(f"query differs at R{item['number']}")
        return QueryResult(**item["answer"])

    def trace(self, value: str, window: Window) -> QueryResult:
        item = self._next("trace")
        if item["question"] != value or window != Window(**self.record["window"]):
            raise RuntimeError(f"trace differs at R{item['number']}")
        return QueryResult(**item["answer"])

    def count_without_limit(self, text: str, window: Window) -> int | None:
        number = self.result_number
        for entry in self.record["results"]:
            if entry["number"] == number:
                total = entry.get("total")
                return int(total) if isinstance(total, int) else None
        return None

    def confirm_hosts(self, hosts: Sequence[str], window: Window) -> set[str] | None:
        """The hosts the original estate confirmed for this answer, so coverage re-derives."""
        entry = next(
            (item for item in self.record["results"] if item["number"] == self.result_number), None
        )
        if entry is None or not entry.get("confirmed"):
            return None
        return set(hosts).intersection(entry.get("opened") or ())

    def complete(self, messages: list[Record], tools: list[Record], slot: int = 0) -> Record:
        if slot >= len(self.turns):
            raise RuntimeError(f"replay asked for session {slot} the record does not hold")
        try:
            turn = next(self.turns[slot])
        except StopIteration:
            raise RuntimeError(f"replay asked session {slot} for more replies") from None
        if request_digest(messages, tools) != turn["request_sha256"]:
            raise RuntimeError("recorded request differs from reconstructed history")
        if "transport_error" in turn:
            if "status" in turn:
                raise httpx.HTTPStatusError(
                    str(turn["transport_error"]),
                    request=httpx.Request("POST", "http://replay.invalid/v1/chat/completions"),
                    response=httpx.Response(
                        int(turn["status"]), json={"detail": turn.get("detail", "")}
                    ),
                )
            raise httpx.TransportError(turn["transport_error"])
        reply: Record = turn["response"]
        return reply


def _ordered(value: object) -> object:
    """Compared by their own order, since sessions running side by side record as they finish."""
    if isinstance(value, dict):  # the value checks: each report value and the results that show it
        return {key: _ordered(item) for key, item in value.items()}
    if not isinstance(value, list):
        return value
    if value and isinstance(value[0], dict) and "case" in value[0]:
        return sorted(value, key=lambda item: (item.get("case", 0), item.get("session", 0)))
    if value and isinstance(value[0], dict) and "k" in value[0]:
        return sorted(value, key=lambda item: (item.get("session", 0), item.get("k", 0)))
    return sorted(value, key=lambda entry: entry.get("number", 0))


def _settled(record: Record) -> Record:
    """The whole record, with only what parallel sessions append put in its own order."""
    return {
        key: _ordered(value) if key in ("results", "rulings", "checks", "findings") else value
        for key, value in record.items()
    }


def replay(record: Record) -> Record:
    """Re-run the recorded run; a match means it re-derives consistently, not that it is authentic."""
    if record["status"] != "complete":
        raise ValueError("replay requires a completed report")
    if "digest" not in record:
        raise ValueError("record has no completion digest; its history is not verifiable")
    if record["digest"] != record_digest(record):
        raise RuntimeError("record differs from its completion digest")
    source = _Recording(record)
    restored = {
        **record,
        "status": "queued",
        "stage": "hunt",
        "turns": [],
        "results": [],
        "cases": [],
        "findings": [],
        "repairs": 0,
        "queries": 0,
    }
    for key in ("model", "report", "checks", "unknown_references", "digest", "sessions"):
        restored.pop(key, None)
    for key in ("capacity_hits", "model_changes", "rulings", "verdicts", "followed_rounds"):
        restored.pop(key, None)
    restored.pop("lead_told", None)
    investigate(restored, source, source.complete, lambda: None, lambda: False, lambda _: None)
    if restored["status"] == "complete" and "verdicts" in record:
        restored["_duty"] = challenge.duty_recorded(record)
        challenge.run(
            restored, source, source.complete, lambda: None, lambda: False, lambda _: None
        )
    for key in (
        "status",
        "results",
        "cases",
        "findings",
        "rulings",
        "verdicts",
        "report",
        "checks",
        "unknown_references",
        "sessions",
    ):
        if json.dumps(_ordered(record.get(key)), sort_keys=True) != json.dumps(
            _ordered(restored.get(key)), sort_keys=True
        ):
            raise RuntimeError(f"replay differs in {key}")
    if record_digest(_settled(restored)) != record_digest(_settled(record)):
        raise RuntimeError("replay differs from the completion digest")
    return {
        "id": record["id"],
        "code": record.get("code"),
        "engine": record.get("engine"),
        "seat_settings": record.get("seat_settings"),
        "replay": "re-derived consistently",
        "queries": len([r for r in restored["results"] if r.get("kind", "query") == "query"]),
        "sessions": len(restored["sessions"]),
        "turns": sum(len(session["turns"]) for session in restored["sessions"]),
    }
