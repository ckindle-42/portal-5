"""One investigation as sessions of the same loop: each part runs on its own, then one connects them."""

from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from threading import BoundedSemaphore, Event, Lock, RLock, Thread
from typing import Any

from . import loop
from .evidence import EvidenceSource, Window
from .loop import Complete, Record

_HANDOFF = (
    "End with handoff, at most "
    f"{loop._HANDOFF_CHARS} characters: what happened with exact times, hosts, accounts, addresses "
    "and file names; both readings for anything that matters; what you could not settle; what you "
    "looked at and found ordinary; and what in your part you did not open."
)
_CONNECT = (
    "Colleagues investigated other parts of this estate and handed over their notes. Read them. "
    "Look for the same account, machine, address, file or moment in more than one part, because "
    "that is what no single part shows. Go back to the events and re-check what matters. End "
    "with report: findings ordered strongest first; for each, what happened step by step with "
    "time and host; what ruled out the innocent explanation, or that it was not ruled out; "
    "what could not be seen; and what the analyst should do next. Then what was examined and "
    "dismissed. Before the report, hand each case in with the case tool, one call each: the "
    "facts in one or two sentences with its result numbers; and hand in the same way each thing "
    "you judged ordinary that a careful colleague might question."
)
_PART_TEXT_SHOWN = 1500
_NOTES_OVERHEAD = 320
_CAPACITY_BACKOFF = 20.0
_CAPACITY_CAP = 240.0
#: Requests in a row without any answer, with growing waits (about ten minutes), before a run pauses.
_MAX_UNREACHABLE = 12
#: Answers in a row, across all sessions, that earn back one slot.
_CAPACITY_RECOVERY = 8
_SEARCH_SECONDS = 180.0
_CENSUS_SECONDS = 7 * _SEARCH_SECONDS
_REQUEST_SECONDS = 1830.0


class _StoppedError(Exception):
    pass


def _bounded[T](
    call: Callable[[], T], seconds: float, stopped: Callable[[], bool], label: str
) -> T:
    """Wait for external I/O up to its deadline; a late reply can only complete its private future."""
    if stopped():
        raise _StoppedError
    result: Future[T] = Future()

    def invoke() -> None:
        try:
            result.set_result(call())
        except BaseException as exc:
            result.set_exception(exc)

    deadline = time.monotonic() + seconds
    Thread(target=invoke, name=f"investigator-{label}", daemon=True).start()
    while not result.done():
        if stopped():
            raise _StoppedError
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError(f"{label} exceeded {seconds:g}s")
        try:
            return result.result(timeout=min(0.1, left))
        except TimeoutError:
            pass
    return result.result()


def quote(text: str) -> str:
    """Prefix every line, so no model prose or event value can start a line of its own."""
    return "\n".join("| " + line for line in str(text).splitlines()) or "| "


def _notes(part: int, part_text: str, handoff: str | None, limit: int) -> str:
    """One part's description and a colleague's notes, fenced so the notes cannot forge a boundary."""
    notes = handoff or "(nothing was handed over)"
    cut = ""
    if len(notes) > limit:
        cut = f"\n[part {part} notes were cut at {limit} of {len(notes)} characters]"
    return (
        f"[part {part} notes: written by that part's model; its summary, not evidence — begin]\n"
        f"=== Part {part} ===\n{quote(part_text[:_PART_TEXT_SHOWN])}\n"
        f"{quote(notes[:limit])}{cut}\n[part {part} notes end]"
    )


def _parts(record: Record, source: EvidenceSource, window: Window) -> list[Record]:
    most = max(1, min(int(record.get("max_parts", 6)), 20))
    method = getattr(source, "parts", None)
    groups = getattr(source, "part_hosts", None)
    texts = [str(text) for text in method(window, most)] if callable(method) else []
    hosts = [list(group) for group in groups(window, most)] if callable(groups) else []
    if not texts:
        texts = ["The estate as counted in the census."]
    hosts += [[] for _ in range(len(texts) - len(hosts))]
    return [{"text": text, "hosts": host} for text, host in zip(texts, hosts, strict=True)]


def new_session(
    slot: int,
    role: str,
    part: int | None,
    text: str,
    opening: str,
    terminal: str,
    budget: int,
    context_bytes: int,
) -> Record:
    return {
        "slot": slot,
        "role": role,
        "part": part,
        "instructions": text,
        "opening": opening,
        "terminal": terminal,
        "budget": budget,
        "context_bytes": context_bytes,
        "turns": [],
        "queries": 0,
        "repairs": 0,
        "status": "running",
        "handoff": None,
        "coverage": {},
        "coverage_confirmed": True,
    }


def bootstrap(
    record: Record, source: EvidenceSource, cancelled: Callable[[], bool] = lambda: False
) -> None:
    """The census, the parts and the first session(s); a resume finds them already recorded."""
    if "sessions" in record:
        return
    window = Window(**record["window"])
    record["census"] = _bounded(lambda: source.census(window), _CENSUS_SECONDS, cancelled, "census")
    record["language"] = source.language
    record["guide"] = source.guide
    record["query_tool"] = "sql" if source.language == "DuckDB SQL" else "query"
    record.setdefault("queries", 0)
    record.setdefault("max_parts", 6)
    record.setdefault("parallel", 3)
    record.setdefault("lead_budget", record["budget"])
    record["parts"] = _bounded(
        lambda: _parts(record, source, window), _SEARCH_SECONDS, cancelled, "parts"
    )
    size = getattr(source, "estate_hosts", None)
    record["estate_hosts"] = (
        _bounded(lambda: size(window), _SEARCH_SECONDS, cancelled, "host-count")
        if callable(size)
        else None
    )
    record["sessions"] = []
    base = loop.instructions(source, window, record["budget"], cases=len(record["parts"]) == 1)
    parallel = int(record.get("parallel", 3))
    hunter = loop.prompt_budget(record["workspace"], parallel)
    if len(record["parts"]) == 1:
        record["sessions"].append(
            new_session(
                0,
                "investigate",
                1,
                base,
                "Begin the investigation. Estate census:\n" + quote(str(record["census"])),
                "report",
                record["budget"],
                hunter,
            )
        )
        return
    for index, part in enumerate(record["parts"], 1):
        record["sessions"].append(
            new_session(
                index - 1,
                "investigate",
                index,
                base + "\nYou look after one part of this estate; other investigators look after "
                "the other parts, so that every part is looked at by someone. You may follow a "
                "trail outside your part. " + _HANDOFF,
                f"Begin. Estate census:\n{quote(str(record['census']))}\n\nYour part ({index} of "
                f"{len(record['parts'])}):\n{quote(part['text'])}",
                "handoff",
                record["budget"],
                hunter,
            )
        )


def _lead_session(record: Record, source: EvidenceSource) -> Record:
    window = Window(**record["window"])
    text = (
        loop.instructions(source, window, int(record["lead_budget"]), cases=True) + "\n" + _CONNECT
    )
    head = "Begin. Estate census:\n" + quote(str(record["census"])) + "\n\n"
    budget = loop.prompt_budget(record["workspace"], int(record.get("parallel", 3)), lead=True)
    share = max(200, (budget - len(head)) // max(1, len(record["sessions"])) - _NOTES_OVERHEAD)
    blocks = [
        _notes(int(session["part"]), part["text"], session.get("handoff"), share)
        for part, session in zip(record["parts"], record["sessions"], strict=True)
    ]
    return new_session(
        len(record["sessions"]),
        "connect",
        None,
        text,
        _opening(head, blocks, budget),
        "report",
        int(record["lead_budget"]),
        budget,
    )


def _opening(head: str, blocks: list[str], budget: int) -> str:
    """The lead's first message, with the census itself cut rather than a colleague's notes."""
    body = "\n\n".join(blocks)
    opening = head + body
    if len(opening.encode()) <= budget:
        return opening
    marker = "\n[the census above was cut to fit the lead's context]\n\n"
    room = max(200, budget - len(body.encode()) - len(marker))
    return head.encode()[:room].decode(errors="ignore") + marker + body


def _lead_pending(record: Record) -> bool:
    sessions = record["sessions"]
    if all(session["terminal"] == "report" for session in sessions):
        return False
    if any(session["role"] == "connect" for session in sessions):
        return False
    return all(session["status"] == "done" for session in sessions)


def _tired(record: Record, session: Record, save: Callable[[], None]) -> bool:
    """A session that has read or answered without progress for too long is finished here."""
    if session["status"] != "running":
        return False
    if not loop.tired(session):
        return False
    session["status"] = "done"
    if session["terminal"] == "handoff":
        session["handoff"] = session.get("handoff") or loop.trail(record, session)
        session["no_notes"] = True
    elif session["role"] == "challenge":
        session["ruling"] = None  # a challenger that never ruled abstains; the run goes on
    else:
        record.update(status="exhausted", error="reading or reply budget exhausted")
    save()
    return True


class Gate:
    """How many sessions may ask the seat at once, and how long to pause after a refusal."""

    def __init__(
        self,
        slots: int,
        *,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.slots = self._most = max(1, int(slots))
        self.hits = 0
        self._served = 0
        self._in_use = 0
        self._until = 0.0
        self._lock = Lock()
        self._sleep = sleep
        self._clock = clock

    def enter(self, stopped: Callable[[], bool]) -> None:
        """Wait out any pause, then take one of the current slots."""
        deadline = time.monotonic() + _REQUEST_SECONDS
        while not stopped():
            if time.monotonic() >= deadline:
                raise TimeoutError("timed out waiting for a model slot")
            with self._lock:
                now = self._clock()
                if now >= self._until and self._in_use < self.slots:
                    self._in_use += 1
                    return
                pause = self._until - now
            self._sleep(min(max(pause, 0.05), 0.25) if pause > 0 else 0.05)

        raise _StoppedError

    def leave(self) -> None:
        with self._lock:
            self._in_use = max(0, self._in_use - 1)

    def refused(self) -> None:
        """Give up one slot and pause every session; requests refused together are one event."""
        with self._lock:
            self._served = 0
            if self._clock() < self._until:
                return
            self.hits += 1
            self.slots = max(1, self.slots - 1)
            pause = min(_CAPACITY_CAP, _CAPACITY_BACKOFF * 2 ** (self.hits - 1))
            self._until = max(self._until, self._clock() + pause)

    def served(self) -> None:
        """An answer arrived; enough of them in a row give one slot back."""
        with self._lock:
            self._served += 1
            if self._served >= _CAPACITY_RECOVERY:
                self._served = 0
                self.hits = max(0, self.hits - 1)
                self.slots = min(self._most, self.slots + 1)

    def pause(self, wait: Callable[[float], None]) -> None:
        """Wait out the pause this refusal set, then let every session in."""
        with self._lock:
            pause = max(0.0, self._until - self._clock())
        if pause > 0:
            wait(pause)
            with self._lock:
                self._until = 0.0


def _refused(
    record: Record,
    session: Record,
    gate: Gate,
    wait: Callable[[float], None],
    detail: str,
) -> bool:
    """Wait out a memory refusal and retry; a lasting one pauses the run where it can resume."""
    hits = int(session.get("capacity_hits", 0)) + 1
    session["capacity_hits"] = hits
    record["capacity_hits"] = int(record.get("capacity_hits", 0)) + 1
    gate.refused()
    if hits > loop._MAX_CAPACITY:
        record.update(
            status="paused",
            error=(
                f"the seat's engine was out of memory for {hits} requests in a row on session "
                f"{session['slot']} and waiting did not clear it: {detail}"
            ),
        )
        return True
    return False


def _changed(record: Record, session: Record, served: str, wait: Callable[[float], None]) -> bool:
    """Discard an answer from another model and retry; a lasting change pauses the run."""
    changes = int(session.get("model_changes", 0)) + 1
    session["model_changes"] = changes
    record["model_changes"] = int(record.get("model_changes", 0)) + 1
    if changes > loop._MAX_MODEL_CHANGES:
        record.update(
            status="paused",
            error=(
                f"the seat answered as {served} instead of {record.get('model')} on {changes} "
                "requests in a row; its own engine must be back before this can continue"
            ),
        )
        return True
    wait(min(60.0, 15.0 * 2 ** (changes - 1)))
    return False


def _unreachable(
    record: Record, session: Record, detail: str, wait: Callable[[float], None]
) -> bool:
    """Nobody answered: that says nothing about the investigator, so wait, then pause to go on later."""
    misses = int(session.get("unreachable", 0)) + 1
    session["unreachable"] = misses
    if misses > _MAX_UNREACHABLE:
        record.update(
            status="paused", error=f"the Pipeline did not answer {misses} times in a row: {detail}"
        )
        return True
    wait(min(60.0, 2.0 * 2 ** (misses - 1)))
    return False


def _settled(
    record: Record,
    session: Record,
    turn: Record,
    gate: Gate,
    wait: Callable[[float], None],
) -> str:
    """Deal with one reply that was not a working turn; "retry" asks the same question again."""
    if "capacity" in turn:
        return "stop" if _refused(record, session, gate, wait, str(turn["capacity"])) else "retry"
    if "different_model" in turn:
        return "stop" if _changed(record, session, str(turn["different_model"]), wait) else "retry"
    if "transport_error" in turn and "refused" not in turn:
        return (
            "stop" if _unreachable(record, session, str(turn["transport_error"]), wait) else "retry"
        )
    session["unreachable"] = 0
    session["capacity_hits"] = 0
    gate.served()
    session["model_changes"] = 0
    if "refused" in turn:
        record.update(
            status="paused", error=f"{turn['refused']}; follow the investigation to go on"
        )
    elif "actions" not in turn:
        session["repairs"] += 1
    return "go"


class Searches:
    """How many estate searches may run at once; a search server takes several, a snapshot one."""

    def __init__(self, slots: int) -> None:
        self.slots = max(1, int(slots))
        self._free = BoundedSemaphore(self.slots)

    def read[T](self, call: Callable[[], T], stopped: Callable[[], bool]) -> T:
        deadline = time.monotonic() + _SEARCH_SECONDS
        while not stopped():
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError("timed out waiting for a search slot")
            if self._free.acquire(timeout=min(0.1, left)):
                break
        else:
            raise _StoppedError

        def read() -> T:
            try:
                return call()
            finally:
                self._free.release()

        return _bounded(read, _SEARCH_SECONDS, stopped, "search")


def _apply_pending(
    record: Record,
    session: Record,
    source: EvidenceSource,
    save: Callable[[], None],
    cancelled: Callable[[], bool],
    lock: RLock,
    searches: Any,
) -> None:
    """Finish calls a crash left half-applied; their searches run outside the record's lock."""
    with lock:
        turns = session["turns"]
        pending = bool(turns and "actions" in turns[-1] and not turns[-1].get("finished"))
    if pending:
        loop.apply(record, session, turns[-1], source, save, cancelled, limit=searches, lock=lock)


def _ask(
    record: Record, session: Record, complete: Complete, gate: Gate, stopped: Callable[[], bool]
) -> Record:
    """One model request, taken inside one of the seat's slots."""
    gate.enter(stopped)
    try:
        messages, tools, slot = (
            loop.messages(record, session),
            loop.tools_for(record, session),
            session["slot"],
        )
        return _bounded(
            lambda: loop.call(messages, tools, complete, slot), _REQUEST_SECONDS, stopped, "model"
        )
    finally:
        gate.leave()


def _settle_turn(
    record: Record,
    session: Record,
    turn: Record,
    source: EvidenceSource,
    gate: Gate,
    delay: Callable[[float], None],
) -> str:
    outcome = _settled(record, session, turn, gate, delay)
    if record["status"] == "paused":
        position = [session["slot"], len(session["turns"])]
        record["paused_at"] = position
        resumed = getattr(source, "resumed", None)
        if callable(resumed) and resumed(*position):
            resume_paused(record)
            return "retry"
    return outcome


def _drive(
    record: Record,
    session: Record,
    source: EvidenceSource,
    complete: Complete,
    save: Callable[[], None],
    cancelled: Callable[[], bool],
    lock: RLock,
    wait: Callable[[float], None],
    gate: Gate,
    stage: str = "running",
    searches: Any = None,
) -> None:
    """One session at its own pace: ask, carry out the calls, ask again; it never waits for a peer."""
    while record["status"] == stage and session["status"] == "running":
        if cancelled():
            raise _StoppedError
        _apply_pending(record, session, source, save, cancelled, lock, searches)
        with lock:
            if record["status"] != stage or session["status"] != "running":
                return
            if _tired(record, session, save):
                return
        message = _ask(record, session, complete, gate, cancelled)
        with lock:
            if record["status"] != stage:
                return
            turn = loop.observe(record, message, session)
            session["turns"].append(turn)
            save()
            if record["status"] != stage:
                return
            delays: list[float] = []
            verdict = _settle_turn(record, session, turn, source, gate, delays.append)
            save()
        if verdict != "go":
            if verdict == "stop":
                return
            if "capacity" in turn:
                gate.pause(wait)
            for delay in delays:
                wait(delay)
            continue
        if "actions" in turn:
            loop.apply(record, session, turn, source, save, cancelled, limit=searches, lock=lock)


def search_limit(record: Record, source: EvidenceSource) -> Searches:
    """A snapshot is searched one at a time; a search server takes the configured number at once."""
    if source.language == "DuckDB SQL":
        return Searches(1)
    return Searches(int(record.get("search_parallel") or 1))


def drive(
    record: Record,
    source: EvidenceSource,
    complete: Complete,
    save: Callable[[], None],
    cancelled: Callable[[], bool],
    wait: Callable[[float], None] = time.sleep,
    *,
    stage: str = "running",
    sessions: list[Record] | None = None,
    searches: Any = None,
    parallel: int | None = None,
) -> None:
    """Run each session still going at its own pace, ``parallel`` of them at once."""
    lock = RLock()
    parallel = max(1, min(int(parallel if parallel is not None else record.get("parallel", 3)), 16))
    searches = searches or search_limit(record, source)
    gate = Gate(parallel, sleep=wait)
    running = [
        session
        for session in (record["sessions"] if sessions is None else sessions)
        if session["status"] == "running"
    ]
    ended = Event()

    def stopped() -> bool:
        if ended.is_set() or record["status"] != stage:
            raise _StoppedError
        return cancelled()

    def backoff(seconds: float) -> None:
        if wait is not time.sleep:
            wait(seconds)
            return
        deadline = time.monotonic() + seconds
        while not stopped():
            left = deadline - time.monotonic()
            if left <= 0:
                return
            ended.wait(min(left, 0.2))
        raise _StoppedError

    def work(session: Record) -> None:
        try:
            _drive(
                record,
                session,
                source,
                complete,
                save,
                stopped,
                lock,
                backoff,
                gate,
                stage,
                searches,
            )
        except (_StoppedError, TimeoutError) as exc:
            with lock:
                if record["status"] == stage and not ended.is_set():
                    if cancelled():
                        record["status"] = "cancelled"
                    else:
                        record.update(status="paused", error=str(exc))
                    save()
                ended.set()
        except BaseException:
            ended.set()
            raise

    with ThreadPoolExecutor(max_workers=parallel, thread_name_prefix="investigator-team") as pool:
        for future in as_completed([pool.submit(work, session) for session in running]):
            future.result()


def resume_paused(record: Record) -> None:
    """Record a follow after a refusal and restore only sessions paused at that checkpoint."""
    if position := record.pop("paused_at", None):
        slot, count = position
        record["sessions"][slot]["turns"][count - 1]["resumed"] = True
    record["status"] = "challenging" if record.get("stage") == "challenge" else "running"
    record.pop("error", None)
    for session in record.get("sessions", []):
        if session["status"] == "paused":
            session["status"] = "running"


def _finish(record: Record, save: Callable[[], None]) -> None:
    """Mark whatever is still going with the run's own state, and seal a completed record."""
    if record["status"] in {"cancelled", "paused"}:
        for session in record["sessions"]:
            if session["status"] == "running":
                session["status"] = record["status"]
    if record["status"] == "complete":
        record["results"].sort(key=lambda entry: entry["number"])
        if "rulings" in record:  # sessions finish in any order; the record's is the deciding one
            record["rulings"].sort(
                key=lambda ruling: (ruling.get("case", 0), ruling.get("session", 0))
            )
        record["digest"] = loop.record_digest(record)
    else:
        record.pop("digest", None)  # an unfinished record carries no seal
    save()


def investigate(
    record: Record,
    source: EvidenceSource,
    complete: Complete,
    save: Callable[[], None],
    cancelled: Callable[[], bool],
    wait: Callable[[float], None] = time.sleep,
    searches: Any = None,
) -> None:
    if record["status"] not in {"queued", "running"}:
        return
    try:
        bootstrap(record, source, cancelled)
    except _StoppedError:
        record["status"] = "cancelled"
        save()
        return
    except TimeoutError as exc:
        record.update(status="paused", error=str(exc))
        save()
        return
    record["status"] = "running"
    record["stage"] = "hunt"
    save()
    hunters = [session for session in record["sessions"] if session["role"] != "challenge"]
    drive(record, source, complete, save, cancelled, wait, sessions=hunters, searches=searches)
    if record["status"] == "running" and _lead_pending(record):
        lead = _lead_session(record, source)
        record["sessions"].append(lead)
        save()
        drive(record, source, complete, save, cancelled, wait, sessions=[lead], searches=searches)
    _finish(record, save)


def coverage(record: Record) -> Record:
    """What each session displayed of the estate, and how much of it the view can name."""
    parts = record.get("parts") or []
    view: list[Record] = []
    in_parts = 0
    for session in record.get("sessions", []):
        index: Any = session.get("part")
        part = parts[index - 1] if isinstance(index, int) and 0 < index <= len(parts) else {}
        hosts = [str(host) for host in part.get("hosts", [])]
        in_parts += len(hosts)
        opened: dict[str, dict[str, int]] = session.get("coverage") or {}
        missing = [host for host in hosts if host not in opened]
        view.append(
            {
                "part": index,
                "role": session["role"],
                "case": session.get("case"),
                "hosts": len(hosts),
                "opened": [
                    {"host": host, "sources": sorted(sources), "events": sum(sources.values())}
                    for host, sources in list(opened.items())[:200]
                ],
                "opened_hosts": len(opened),
                "not_opened": missing[:200],
                "not_opened_hosts": len(missing),
                "confirmed": bool(session.get("coverage_confirmed", True)),
                "no_notes": bool(session.get("no_notes")),
            }
        )
    return {
        "sessions": view,
        "hosts_in_parts": in_parts,
        "hosts_in_estate": record.get("estate_hosts"),
        "note": (
            "opened = hosts in rows this session was shown, confirmed against the estate when "
            "confirmed is true; opened/not_opened list at most 200, the counts are the totals."
        ),
    }
