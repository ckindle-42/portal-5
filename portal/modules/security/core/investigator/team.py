"""One investigation as sessions of the same loop: each part runs on its own, then one connects them."""

from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from threading import BoundedSemaphore, Event, Lock, RLock, Thread
from typing import Any

from . import loop, render
from .evidence import EvidenceSource, SourceDownError, Window
from .loop import Complete, Record
from .render import _plain_cell, _shown_in

_HANDOFF = (
    "End with handoff, at most "
    f"{loop._HANDOFF_CHARS} characters: what happened with exact times, hosts, accounts, addresses "
    "and file names; both readings for anything that matters; what you could not settle; what you "
    "looked at and found ordinary; and what in your part you did not open. Before it, hand each "
    "thing that matters in with the finding tool, one call each."
)
_CONNECT = (
    "Colleagues investigated other parts of this estate and handed over their notes. Read them. "
    "Look for the same account, machine, address, file or moment in more than one part, because "
    "that is what no single part shows. Go back to the events and re-check what matters. End "
    "with report: findings ordered strongest first; for each, what happened step by step with "
    "time and host; what ruled out the innocent explanation, or that it was not ruled out; "
    "what could not be seen; and what the analyst should do next. Then what was examined and "
    "dismissed. One attack is one case, however many machines and steps it has: hand it in once "
    "with the case tool, giving its story as ordered steps (time, machine, what, rows), what is "
    "not settled as a line inside it, and the numbers of the findings it covers. A late "
    "discovery or a correction goes into the same case: call it again with its number, and you "
    "can take back a finding, row or step it no longer rests on. Before "
    "the report, hand in each case and each thing you judged ordinary that a careful colleague "
    "might question. Every finding the hunt handed in must be named by a case, or named by a "
    "case that says why it is ordinary."
)
_TAKE_FURTHER = (
    "A colleague looked at this estate and left the note below; it is their summary, not evidence. "
    "Take it further: establish what led to it, what followed from it, and which other machines, "
    "accounts and addresses were part of it, opening sources they did not open. It may prove "
    "ordinary. "
)
#: How a run follows up the hunt's findings when the record does not say.
FOLLOW_DEFAULTS = {"rounds": 2, "sessions": 0, "budget": 20, "parallel": 3}
_MAX_FOLLOW_SESSIONS = 24
_MAX_FOLLOW_ROUNDS = 4
_MAX_FOLLOW_BUDGET = 60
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
    return render.quote(text)


def _notes(label: str, part_text: str, handoff: str | None, limit: int) -> str:
    """One part's description and a colleague's notes, fenced so the notes cannot forge a boundary."""
    notes = handoff or "(nothing was handed over)"
    cut = ""
    if len(notes) > limit:
        cut = f"\n[{label} notes were cut at {limit} of {len(notes)} characters]"
    return (
        f"[{label} notes: written by that part's model; its summary, not evidence — begin]\n"
        f"=== {label.title()} ===\n{quote(part_text[:_PART_TEXT_SHOWN])}\n"
        f"{quote(notes[:limit])}{cut}\n[{label} notes end]"
    )


def _finding_line(finding: Record) -> str:
    """One finding on one line: what it says, where it came from, what rows it rests on."""
    rows = ", ".join(f"R{number}" for number in finding.get("results") or []) or "no rows"
    facts = " ".join(
        f"{key} {finding[key]}" for key in ("where", "who", "when") if finding.get(key)
    )
    where = f"part {finding['part']}" if finding.get("part") else "the lead"
    line = (
        f"finding {finding['number']} ({finding['says']}, from {where}): {finding['claim']} "
        f"[{rows}]"
    )
    if facts:
        line += f" ({facts})"
    if finding.get("followed_by") is not None:
        line += f"; followed in session {finding['followed_by']}"
    elif finding.get("not_followed"):
        line += f"; {finding['not_followed']}"
    return line


def _findings_block(record: Record) -> str:
    """Every finding the hunt handed in, fenced: the lead must account for each one."""
    findings = record.get("findings") or []
    if not findings:
        return ""
    lines = ["[findings: each one a hunter or follow-up handed in; a case must cover each — begin]"]
    lines += [_finding_line(finding) for finding in findings]
    lines.append("[findings end]")
    return quote("\n".join(lines))


def _finding_note(findings: list[Record]) -> str:
    """The one finding (or the same activity's findings) a follow-up session is given, fenced."""
    return quote("\n".join(_finding_line(finding) for finding in findings))


def _narrators(record: Record) -> list[tuple[Record, str, str]]:
    """Each session with notes for the lead, in slot order, with the label it is shown under."""
    parts = record.get("parts") or []
    narrators: list[tuple[Record, str, str]] = []
    for session in record["sessions"]:
        role = session.get("role")
        if role == "investigate":
            index = int(session.get("part") or 0)
            text = parts[index - 1]["text"] if 0 < index <= len(parts) else ""
            narrators.append((session, f"part {index}", text))
        elif role == "follow":
            if session.get("notes_from") is not None:
                label = f"follow-up {session['slot']} of part {session.get('part')} notes"
                narrators.append((session, label, ""))
            elif session.get("link"):
                pair = session["link"]["parts"]
                label = (
                    f"follow-up {session['slot']} of the link between part {pair[0]} "
                    f"and part {pair[1]}"
                )
                narrators.append((session, label, ""))
            else:
                made = ", ".join(str(number) for number in session.get("findings") or [])
                narrators.append((session, f"follow-up {session['slot']} of finding {made}", ""))
    return narrators


def _notes_followed(record: Record) -> str:
    """The parts followed from their unproven notes, named for the lead; empty when there are none."""
    lines = [
        f"part {session.get('part')} (follow-up session {session['slot']})"
        for session in record.get("sessions") or []
        if session.get("role") == "follow" and session.get("notes_from") is not None
    ]
    if not lines:
        return ""
    return quote(
        "[parts followed from their notes: "
        + ", ".join(lines)
        + " — their unproven words were followed; begin]\n[end]"
    )


def _link_note(record: Record) -> str:
    """The cross-part pair one follow-up session was told both halves of, named for the lead."""
    lines = [
        f"part {session['link']['parts'][0]} and part {session['link']['parts'][1]} on "
        f"`{session['link']['value']}` (session {session['slot']}, finding "
        f"{session['link']['finding']})"
        for session in record.get("sessions") or []
        if session.get("link")
    ]
    if not lines:
        return ""
    return quote(
        "[the link between parts, followed in a session of its own — begin]\n"
        + "\n".join(lines)
        + "\n[end]"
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
    record.setdefault("findings", [])
    record.setdefault("follow", dict(FOLLOW_DEFAULTS))
    base = loop.instructions(
        source,
        window,
        record["budget"],
        cases=len(record["parts"]) == 1,
        can_ask=bool(record.get("chat_id")),
    )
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
        loop.instructions(
            source,
            window,
            int(record["lead_budget"]),
            cases=True,
            can_ask=bool(record.get("chat_id")),
        )
        + "\n"
        + _CONNECT
    )
    head = "Begin. Estate census:\n" + quote(str(record["census"])) + "\n\n"
    budget = loop.prompt_budget(record["workspace"], int(record.get("parallel", 3)), lead=True)
    first = _notes_followed(record) + _link_note(record) + _findings_block(record)
    narrators = _narrators(record)
    share = max(
        200,
        (budget - len(first) - len(head)) // max(1, len(narrators)) - _NOTES_OVERHEAD,
    )
    blocks = [
        _notes(label, part_text, loop.notes_words(session), share)
        for session, label, part_text in narrators
    ]
    return new_session(
        len(record["sessions"]),
        "connect",
        None,
        text,
        _opening(first, head, blocks, budget),
        "report",
        int(record["lead_budget"]),
        budget,
    )


def _opening(first: str, head: str, blocks: list[str], budget: int) -> str:
    """The lead's first message: the notes are cut first, then the census; never the findings."""
    body = "\n\n".join(blocks)
    opening = "\n\n".join(part for part in (first, head, body) if part)
    if len(opening.encode()) <= budget:
        return opening
    marker = "\n[the census above was cut to fit the lead's context]\n\n"
    room = budget - len(first.encode()) - len(body.encode()) - len(marker) - 4
    if room >= 400:
        census = head.encode()[:room].decode(errors="ignore")
        return "\n\n".join(part for part in (first, census) if part) + marker + body
    cut = f"\n[{len(blocks)} colleague notes were cut to fit the lead's context]"
    room = max(200, budget - len(first.encode()) - len(cut) - 4)
    census = head.encode()[:room].decode(errors="ignore")
    return "\n\n".join(part for part in (first, census) if part) + cut


def _lead_pending(record: Record) -> bool:
    if len(record.get("parts") or []) == 1:
        return False  # one part is its own reporter: it hands in the cases itself
    sessions = record["sessions"]
    if all(session["terminal"] == "report" for session in sessions):
        return False
    if any(session["role"] == "connect" for session in sessions):
        return False
    return all(session["status"] == "done" for session in sessions)


def _unfinished_notes(record: Record, session: Record) -> str:
    """A dead session's last attempt and its trail, so repairs do not take its work."""
    trail = loop.trail(record, session)
    words = loop.last_words(session)
    note = "What it last tried to hand in, refused and never recorded (unproven):\n"
    room = max(0, loop._HANDOFF_CHARS - len(trail) - len(note) - 2)
    if not words or room <= 0:
        return trail
    return note + words[:room] + "\n\n" + trail


def _tired(record: Record, session: Record, save: Callable[[], None]) -> bool:
    """A session that has read or answered without progress for too long is finished here."""
    if session["status"] != "running":
        return False
    if not loop.tired(session):
        return False
    session["status"] = "done"
    if session["terminal"] == "handoff":
        session["handoff"] = session.get("handoff") or _unfinished_notes(record, session)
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


def _lost(record: Record, stage: str, misses: int, detail: str, lock: Any, save: Any) -> bool:
    """Pause the run when the search server has not answered for the same span as a lost model."""
    if misses <= _MAX_UNREACHABLE:
        return False
    with lock:
        if record["status"] == stage:
            record.update(
                status="paused",
                error=f"the search server did not answer {misses} times in a row: {detail}",
            )
            save()
    return True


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


def _session_work(
    record: Record,
    session: Record,
    source: EvidenceSource,
    complete: Complete,
    save: Callable[[], None],
    stopped: Callable[[], bool],
    lock: RLock,
    backoff: Callable[[float], None],
    gate: Gate,
    stage: str,
    searches: Any,
) -> None:
    """One session's whole life, retried across a search outage as a lost model is waited out."""
    for attempt in range(_MAX_UNREACHABLE + 1):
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
            return
        except SourceDownError as exc:
            if _lost(record, stage, attempt + 1, str(exc), lock, save):
                return
            backoff(min(60.0, 2.0 * 2**attempt))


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
            _session_work(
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
    loop.number_findings(record)
    if record.get("stage") != "challenge":
        record["stage"] = "hunt"  # a run resumed mid-lead must seal at the same stage as its replay
    if record["status"] == "complete":
        for finding in record.get("findings") or []:
            if (
                finding.get("says") != "ordinary"
                and finding.get("followed_by") is None
                and not finding.get("not_followed")
            ):
                finding["not_followed"] = "not followed: this run's follow-up rounds were used"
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


def _settings(record: Record) -> Record:
    return {**FOLLOW_DEFAULTS, **(record.get("follow") or {})}


def _fair(items: list[Record]) -> list[Record]:
    """Round-robin by part, so no one part takes every follow-up before the others get one."""
    queues: dict[int, list[Record]] = {}
    for item in items:
        queues.setdefault(int(item.get("part") or 0), []).append(item)
    pool = [
        sorted(queue, key=lambda item: int(item.get("number") or 0))
        for _, queue in sorted(queues.items())
    ]
    order: list[Record] = []
    while any(pool):
        for queue in pool:
            if queue:
                order.append(queue.pop(0))
    return order


def _follow_session(
    record: Record,
    source: EvidenceSource,
    number: int,
    findings: list[Record],
    settings: Record,
    notes: Record | None = None,
    extra: str = "",
) -> Record:
    """One fresh session for the same activity: the census, that finding or those notes, and the ask."""
    window = Window(**record["window"])
    budget = max(1, min(int(settings.get("budget") or 1), _MAX_FOLLOW_BUDGET))
    parallel = max(1, min(int(settings.get("parallel") or 1), 8))
    text = (
        loop.instructions(source, window, budget, can_ask=bool(record.get("chat_id")))
        + "\n"
        + _TAKE_FURTHER
        + _HANDOFF
    )
    if notes is None:
        part = findings[0].get("part")
        given = "The note:\n" + _finding_note(findings) + (f"\n\n{extra}" if extra else "")
    else:
        part = notes.get("part")
        given = "The note:\n" + _notes(
            f"part {part}", notes.get("text", ""), notes.get("words", ""), loop._HANDOFF_CHARS
        )
    opening = "Begin. Estate census:\n" + quote(str(record["census"])) + "\n\n" + given
    session = new_session(
        len(record["sessions"]),
        "follow",
        part,
        text,
        opening,
        "handoff",
        budget,
        loop.prompt_budget(record["workspace"], parallel),
    )
    session.update(round=number, findings=[finding["number"] for finding in findings])
    if notes is not None:
        session["notes_from"] = notes["session"]
    return session


def _note_units(record: Record, number: int) -> list[Record]:
    """Every part with words and no notes follow-up yet, whether or not it filed a finding."""
    followed = {
        int(session.get("part") or 0)
        for session in record["sessions"]
        if session.get("role") == "follow" and session.get("notes_from") is not None
    }
    units: list[Record] = []
    for session in record["sessions"]:
        if session.get("role") != "investigate":
            continue
        part = int(session.get("part") or 0)
        if part in followed:
            continue
        words = loop.notes_words(session)
        if not words:
            continue
        units.append(
            {
                "part": part,
                "session": session["slot"],
                "text": _part_text(record, part),
                "words": words,
            }
        )
    return units


def _part_text(record: Record, part: int) -> str:
    """One part's description, as its hunter was shown it."""
    parts = record.get("parts") or []
    return str(parts[part - 1]["text"]) if 0 < part <= len(parts) else ""


def _part_material(record: Record) -> tuple[dict[int, str], dict[int, str]]:
    """Each part's notes, findings and shown rows, made plain for matching, and its words to tell."""
    part_of = {
        session["slot"]: int(session["part"])
        for session in record["sessions"]
        if session.get("part") is not None
    }
    cells: dict[int, list[str]] = {}
    said: dict[int, list[str]] = {}
    findings: dict[int, list[str]] = {}
    for session in record["sessions"]:
        part = part_of.get(session["slot"])
        if part is None or session.get("role") not in ("investigate", "follow"):
            continue
        notes = loop.notes_words(session)
        if notes:
            cells.setdefault(part, []).append(notes)
            if session.get("role") == "investigate":
                said.setdefault(part, []).append(notes)
    for finding in record.get("findings") or []:
        part = finding.get("part")
        if part is None:
            continue
        line = " ".join(
            f"{finding.get(key)}" for key in ("claim", "where", "who", "when") if finding.get(key)
        )
        cells.setdefault(int(part), []).append(line)
        findings.setdefault(int(part), []).append(line)
    for entry in record.get("results") or []:
        part = part_of.get(entry.get("session"))
        if part is None:
            continue
        rows = entry["answer"].get("rows") or []
        cells.setdefault(part, []).extend(
            " | ".join(str(cell) for cell in row) for row in rows[: entry.get("shown", len(rows))]
        )
    plain = {part: _plain_cell("\n".join(found)) for part, found in cells.items()}
    told = {part: "\n".join(found) for part, found in said.items()}
    for part, found in findings.items():
        told.setdefault(part, "\n".join(found))
    return plain, told


def _link(record: Record, values: dict[int, set[str]]) -> Record | None:
    """The evidenced value the fewest parts show, in another part too, with that part's words."""
    plain, told = _part_material(record)
    best: tuple[int, int, str, int] | None = None
    for finding in record.get("findings") or []:
        part = finding.get("part")
        if part is None or finding.get("says") == "ordinary":
            continue
        for name in sorted(values.get(finding["number"]) or ()):
            whole = _plain_cell(name)
            others = [
                other
                for other in sorted(plain)
                if other != int(part) and _shown_in(whole, [plain[other]])
            ]
            if not others:
                continue
            key = (1 + len(others), int(finding["number"]), name, others[0])
            if best is None or key < best:
                best = key
    if best is None:
        return None
    finding = next(f for f in record["findings"] if f["number"] == best[1])
    return {"finding": finding, "value": best[2], "part": best[3], "words": told.get(best[3], "")}


def _link_session(
    record: Record, source: EvidenceSource, number: int, link: Record, settings: Record
) -> None:
    """One session told both halves of a cross-part pair: the finding, and the other part's words."""
    finding = link["finding"]
    other = _notes(
        f"part {link['part']}",
        _part_text(record, link["part"]),
        link["words"],
        loop._HANDOFF_CHARS,
    )
    session = _follow_session(record, source, number, [finding], settings, extra=other)
    session["link"] = {
        "value": link["value"],
        "finding": finding["number"],
        "parts": [int(finding["part"]), link["part"]],
    }
    record["sessions"].append(session)
    if finding.get("followed_by") is None:
        finding["followed_by"] = session["slot"]


def _follow_total(record: Record, settings: Record) -> int:
    """The run's follow-up sessions: two per part unless the operator fixed a number, inside the cap."""
    wanted = int(settings.get("sessions") or 0)
    if wanted <= 0:
        wanted = 2 * max(1, len(record.get("parts") or []))
    return min(wanted, _MAX_FOLLOW_SESSIONS)


def _plan(
    record: Record, source: EvidenceSource, number: int, rounds: int, settings: Record
) -> None:
    """Create this round's sessions, leaving one of the run's sessions for each later round."""
    loop.number_findings(record)  # a plan quotes the finding numbers, so they are settled first
    eligible = [
        finding
        for finding in record.get("findings") or []
        if int(finding.get("round") or 0) < number
        and finding.get("says") != "ordinary"
        and finding.get("followed_by") is None
    ]
    made = sum(1 for session in record["sessions"] if session["role"] == "follow")
    left = max(0, _follow_total(record, settings) - made)
    allowance = max(0, left - max(0, rounds - number))  # never spend what a later round may need
    last = number == rounds and allowance > 0  # the last round may re-follow a finding, to join it
    if last:
        wanted = [
            finding for finding in record.get("findings") or [] if finding.get("says") != "ordinary"
        ]
    else:
        wanted = eligible
    values = {finding["number"]: loop.evidenced(record, finding) for finding in wanted}
    link = _link(record, values) if last else None
    if link is not None:
        allowance -= 1  # the last round's session goes to the link, not to a part's leftovers
    groups: list[list[Record]] = []
    unions: list[set[str]] = []
    for item in _fair([*eligible, *_note_units(record, number)]):
        if "words" in item:
            if allowance <= 0:
                continue
            session = _follow_session(record, source, number, [], settings, notes=item)
            record["sessions"].append(session)
            allowance -= 1
            continue
        here = values[item["number"]]
        same = next((index for index, union in enumerate(unions) if here & union), None)
        if same is not None:  # the same activity is followed once, whatever the part
            groups[same].append(item)
            unions[same] |= here
            continue
        if allowance <= 0:
            continue  # a later round may still have a session for it
        groups.append([item])
        unions.append(set(here))
        allowance -= 1
    for group in groups:
        session = _follow_session(record, source, number, group, settings)
        record["sessions"].append(session)
        for finding in group:
            finding["followed_by"] = session["slot"]
    if link is not None:
        _link_session(record, source, number, link, settings)


def _follow(
    record: Record,
    source: EvidenceSource,
    complete: Complete,
    save: Callable[[], None],
    cancelled: Callable[[], bool],
    wait: Callable[[float], None],
    searches: Any,
) -> None:
    """Give every finding not called ordinary a fresh session, in bounded rounds, before the lead."""
    settings = _settings(record)
    rounds = max(0, min(int(settings.get("rounds") or 0), _MAX_FOLLOW_ROUNDS))
    record["stage"] = "follow"
    for number in range(1, rounds + 1):
        if int(record.get("followed_rounds") or 0) < number:  # planned once, even across a crash
            _plan(record, source, number, rounds, settings)
            record["followed_rounds"] = number
            save()
        mine = [
            session
            for session in record["sessions"]
            if session["role"] == "follow"
            and session.get("round") == number
            and session["status"] == "running"
        ]
        if mine:
            drive(
                record,
                source,
                complete,
                save,
                cancelled,
                wait,
                sessions=mine,
                searches=searches,
                parallel=int(settings.get("parallel") or 3),
            )
        if record["status"] != "running":
            return
    for finding in record.get("findings") or []:
        if (
            finding.get("says") != "ordinary"
            and finding.get("followed_by") is None
            and not finding.get("not_followed")
        ):
            finding["not_followed"] = "not followed: this run's follow-up rounds were used"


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
    except (TimeoutError, SourceDownError) as exc:
        record.update(status="paused", error=str(exc))
        save()
        return
    record["status"] = "running"
    record["stage"] = "hunt"
    save()
    hunters = [
        session for session in record["sessions"] if session["role"] != "challenge"
    ]  # a run resumed mid-lead or mid-round carries those sessions here
    drive(record, source, complete, save, cancelled, wait, sessions=hunters, searches=searches)
    loop.number_findings(record)
    save()
    if record["status"] == "running":
        _follow(record, source, complete, save, cancelled, wait, searches)
    if record["status"] == "running" and _lead_pending(record):
        lead = _lead_session(record, source)
        record["sessions"].append(lead)
        record["stage"] = "lead"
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
