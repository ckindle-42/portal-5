"""Decide whether one Splunk search is read-only, by what its commands can do. Never rewrites the search."""

from __future__ import annotations

import re
from dataclasses import dataclass

#: Commands that only read events or transform results (Splunk 10 "Command quick reference").
_READ_ONLY_WORDS = (
    "search where filter eval rename replace fieldformat fieldsummary addinfo addfields "
    "setfields fields table dedup uniq sort head tail reverse sample mvexpand mvcombine rex "
    "erex extract kv kvform spath xpath xmlkv xmlunescape fromjson tojson multikv convert "
    "filldown fillnull makemv nomv reltime strcat rangemap iplocation bin bucket bucketdir "
    "folderize accum autoregress delta stats eventstats streamstats chart timechart top rare "
    "contingency counttable ctable correlate associate arules cofilter anomalies "
    "anomalousvalue anomalydetection analyzefields kmeans cluster outlier predict x11 "
    "trendline timewrap transpose untable xyseries addtotals addcoltotals makecontinuous gauge "
    "tstats mstats metadata metasearch eventcount dbinspect walklex datamodel makeresults "
    "gentimes append appendcols appendpipe join selfjoin set union multisearch foreach format "
    "return diff abstract highlight iconify localize localop require tags typer findtypes "
    "typeahead "
)
READ_ONLY = frozenset(_READ_ONLY_WORDS.split())

#: Why a known command is refused (Splunk "Commands by category", "SPL safeguards for risky commands").
_CAPABILITIES = {
    "writes results to an index, a file or a lookup table": (
        "collect stash summaryindex sumindex mcollect meventcollect tscollect outputlookup outputcsv "
        "outputtext dump"
    ),
    "sends results off the search server": "sendemail sendalert",
    "runs a program on the search server": "script run runshellscript",
    "runs or reads another search, dataset or endpoint whose content is not checked here": (
        "map savedsearch pivot from loadjob rest history audit msearch"
    ),
    "reads files or lookup tables on the search server, and a lookup can run a script": (
        "inputlookup inputcsv lookup geom inputintelligence"
    ),
    "deletes events": "delete",
}
_WHY = {name: why for why, names in _CAPABILITIES.items() for name in names.split()}

#: Commands Splunk can open a search with, before any pipe; every other first word is a term.
_GENERATING = frozenset(
    {
        "search",
        "metasearch",
        "tstats",
        "mstats",
        "metadata",
        "eventcount",
        "dbinspect",
        "walklex",
        "datamodel",
        "typeahead",
        "makeresults",
        "gentimes",
    }
)
_UNPIPED = _GENERATING | frozenset(_WHY)

#: The commands a search may open with, so `_search_text` does not put `search` in front of one.
GENERATING = _GENERATING

#: Commands whose pipeline reads events or index summaries, so it needs an index of its own.
READS_EVENTS = frozenset(
    {
        "search",
        "metasearch",
        "tstats",
        "mstats",
        "metadata",
        "eventcount",
        "dbinspect",
        "walklex",
        "typeahead",
    }
)

_WORD = re.compile(r"[A-Za-z0-9_]*")
_OR = re.compile(r"(?<![\w.])OR(?![\w.])", re.IGNORECASE)
_NOT = re.compile(r"(?<![\w.])(?:NOT|!)\s*$", re.IGNORECASE)
#: An eval function that reads a lookup table, which the same source refuses as a command.
_LOOKUP_CALL = re.compile(r"(?<![\w.])lookup\s*\(", re.IGNORECASE)
#: A bracket glued to a term is a regex character class, which this source will not parse.
_GLUED = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_/\\])")
_CHAR_CLASS = re.compile(r"\[\^?[\w\\\]:.\-]*\]")


class _UnbalancedError(Exception):
    pass


@dataclass(frozen=True)
class Command:
    """One command of one pipeline: its name, its arguments' span, and whether a pipe opened it."""

    name: str
    body: int
    end: int
    piped: bool
    pipe_at: int
    delimited: bool
    implicit: bool


@dataclass(frozen=True)
class Pipeline:
    """One search string: the top level, the inside of one bracket, or one ``foreach`` template."""

    depth: int
    start: int
    end: int
    open_at: int | None
    commands: tuple[Command, ...]
    subsearch: bool = True
    literal: bool = False


@dataclass
class _Frame:
    depth: int
    start: int
    open_at: int | None
    segment: int
    pipe_at: int
    piped: bool
    commands: list[Command]
    subsearch: bool


def _escaped(text: str, at: int) -> bool:
    """Splunk counts a quote as escaped when an odd number of backslashes precedes it."""
    before = text[:at]
    return (len(before) - len(before.rstrip("\\"))) % 2 == 1


def visible(text: str, single_quotes: bool = False) -> str:
    """Blank what is certainly quoted in this reading of the search language.

    After a quote this reading cannot place (an escaped one, or a double quote inside a
    single-quoted name) nothing more is hidden: Splunk may have closed the string there.
    """
    out: list[str] = []
    quote = ""
    for at, char in enumerate(text):
        double, single = char == '"', char == "'"
        if not quote:
            if double or (single and single_quotes):
                if _escaped(text, at):
                    return "".join(out) + " " + text[at + 1 :]
                quote = char
                out.append(" ")
            else:
                out.append(char)
        elif char == quote:
            if _escaped(text, at):
                return "".join(out) + " " + text[at + 1 :]
            quote = ""
            out.append(" ")
        else:
            if single_quotes and quote == "'" and double:
                return "".join(out) + " " + text[at + 1 :]
            out.append(" ")
    if quote:
        raise _UnbalancedError
    return "".join(out)


def _command(visible: str, lo: int, hi: int, piped: bool, pipe_at: int) -> Command:
    """One command: its word, the span of its own arguments, and whether it was piped."""
    lo = min(lo, hi)
    at = lo
    while at < hi and visible[at].isspace():
        at += 1
    match = _WORD.match(visible, at, hi)
    word = str(match.group(0)).lower() if match else ""
    body = at + len(word)
    delimited = body >= hi or visible[body].isspace()
    if piped or word in _UNPIPED:
        return Command(word, body, hi, piped, pipe_at, delimited, False)
    return Command("search", lo, hi, piped, pipe_at, True, True)


def _pipeline(visible: str, frame: _Frame, close_at: int) -> Pipeline:
    """The pipeline a frame holds, with its last command closed at ``close_at``."""
    segment = min(frame.segment, close_at)
    commands = (
        *frame.commands,
        _command(visible, segment, close_at, frame.piped, frame.pipe_at),
    )
    return Pipeline(frame.depth, frame.start, close_at, frame.open_at, commands, frame.subsearch)


def _first_word(visible: str, lo: int, hi: int) -> str:
    """The command word that a segment at ``lo`` opens with, lowercased."""
    at = lo
    while at < hi and visible[at].isspace():
        at += 1
    match = _WORD.match(visible, at, hi)
    return str(match.group(0)).lower() if match else ""


def depth_at(text: str, at: int) -> int:
    """How many parentheses enclose ``at``."""
    return max(0, text[:at].count("(") - text[:at].count(")"))


def negated(text: str, at: int) -> bool:
    """Whether a `NOT` or `!` directly precedes the term at ``at``, brackets of `(` aside."""
    return bool(_NOT.search(text[:at].rstrip(" \t\r\n(")))


def unbound(text: str, at: int) -> bool:
    """Whether a term at ``at`` is OR'd with something, or negated, so it cannot confine a search."""
    enclosing = depth_at(text, at)
    if any(depth_at(text, match.start()) <= enclosing for match in _OR.finditer(text)):
        return True
    return negated(text, at)


def structure(visible: str) -> tuple[Pipeline, ...]:
    """Read quoted-blanked SPL as its pipelines, one per bracket depth, in text order."""
    stack = [_Frame(0, 0, None, 0, -1, False, [], True)]
    done: list[Pipeline] = []
    at = 0
    while at < len(visible):
        char = visible[at]
        if char == "[" and at and visible[at - 1] in _GLUED:
            match = _CHAR_CLASS.match(visible, at)
            if match:
                done.append(Pipeline(len(stack), at + 1, match.end() - 1, at, (), literal=True))
                at = match.end()
                continue
        if char == "[":
            # A `foreach` bracket is a template over the same stream, not a subsearch of its own.
            parent = stack[-1]
            template = _first_word(visible, parent.segment, at) == "foreach"
            stack.append(_Frame(len(stack), at + 1, at, at + 1, -1, False, [], not template))
        elif char == "]" and len(stack) > 1:
            done.append(_pipeline(visible, stack.pop(), at))
        elif char == "|":
            frame = stack[-1]
            blank = not visible[frame.segment : at].strip()
            if not (blank and frame.pipe_at < 0 and not frame.commands):
                frame.commands.append(
                    _command(visible, frame.segment, at, frame.piped, frame.pipe_at)
                )
            frame.segment, frame.piped, frame.pipe_at = at + 1, True, at
        at += 1
    while stack:
        done.append(_pipeline(visible, stack.pop(), len(visible)))
    return tuple(sorted(done, key=lambda item: (item.start, item.depth)))


def _hint(visible: str, command: Command) -> str:
    if not command.piped:
        return ""
    after = visible[command.pipe_at + 1 : command.pipe_at + 2]
    return "" if after.isspace() else " (if that '|' is a literal, quote it)"


def _problem(visible: str, command: Command) -> str | None:
    """Why one command is not read-only, or None when it is (or is a plain search term)."""
    hint = _hint(visible, command)
    if command.piped and (not command.name or not command.delimited):
        return f"expected a command name after '|'{hint}"
    if command.implicit:
        return None
    if command.name not in READ_ONLY:
        why = _WHY.get(command.name, "is not a read-only command this source knows")
        return f"'{command.name}' {why}, and this source is read-only{hint}"
    return None


_CHAR_CLASS_REFUSAL = (
    "a bracket right after a term is read as a regular-expression character class "
    'and this source does not parse those; quote the regex ("..."), or put a space '
    "before '[' if a subsearch was meant"
)


def _in_filter(literal: Pipeline, pipelines: tuple[Pipeline, ...]) -> bool:
    """Whether a glued bracket sits in an event-reading command's filter, where a subsearch could be."""
    parent = max(
        (item for item in pipelines if not item.literal and item.depth < literal.depth),
        key=lambda item: item.depth,
        default=None,
    )
    if parent is None:
        return True
    at = literal.open_at if literal.open_at is not None else literal.start
    for command in parent.commands:
        if command.body <= at <= command.end:
            return command.implicit or command.name in READS_EVENTS
    return True


def _refusal(visible: str) -> str | None:
    """The first thing in the visible structure that is not read-only."""
    if "`" in visible:
        return "backticks are not allowed: a macro or comment there can expand to anything"
    pipelines = structure(visible)
    for pipeline in pipelines:
        if pipeline.literal:
            # A value (`spath path=files[]`, `stats by qc[3]`) is a term, not a search of its own.
            if _in_filter(pipeline, pipelines):
                return _CHAR_CLASS_REFUSAL
            continue
        for command in pipeline.commands:
            problem = _problem(visible, command)
            if problem:
                return problem
    if _LOOKUP_CALL.search(visible):
        return (
            "the `lookup()` function reads a lookup table from the search server, and a lookup "
            "can run a script; this source is read-only. Read the field from the event instead"
        )
    return None


def check(text: str) -> str | None:
    """Why the search is refused, or None when it is read-only under both readings of quotes."""
    if not text.strip():
        return "the search is empty"
    for single_quotes in (False, True):
        try:
            problem = _refusal(visible(text, single_quotes))
        except _UnbalancedError:
            problem = "quotation marks are unbalanced"
        if problem:
            return problem
    return None
