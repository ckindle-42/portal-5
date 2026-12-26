#!/usr/bin/env python3
"""Production smoke: one real Open WebUI turn per tool a workspace offers.

Drives OWUI :8080 -> pipeline exactly as a user does (the preset's system prompt, native model
id, no evaluation scope), then reads the pipeline's /v1/trace for what was called and how it
ended. Per tool it records: called, tool outcome, answer check, garbage in the answer
(zero-width spaces, raw <tool_call> text, a download link on a read, a refusal), and the turn's
prompt tokens. One empty turn per workspace gives P-4 (prompt tokens against the window).

    uv run python scripts/wfe_production_smoke.py --workspaces auto-documents,auto-coding
    uv run python scripts/wfe_production_smoke.py --md docs/WFE_PRODUCTION_SMOKE_20261017.md
    uv run python scripts/wfe_production_smoke.py --wfe-case gen-python-00
    uv run python scripts/wfe_production_smoke.py --wfe-case gen-python-00 --bench-runs 3

``--wfe-case`` runs one WFE suite task through OWUI, decodes it with the harness's own
stream reader and exec_audit tool log, grades it with the WFE checkers, and pairs it with
the Pipeline trace. ``--bench-runs`` repeats that bounded turn and reports TTFT/decode only
for turns with a matching trace.

Fixtures are uploaded through OWUI (so they land where a user's would) and removed afterwards;
files the create tools publish are removed too; the memory note is forgotten again.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

from scripts import prodpath

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
OWUI = "http://localhost:8080"
PIPE = "http://localhost:9099"
MEMORY_MCP = f"http://localhost:{os.environ.get('MEMORY_MCP_PORT', '8920')}"
OUTPUT = Path(os.environ.get("AI_OUTPUT_DIR", str(Path.home() / "AI_Output")))
_MEMORY_ID_RE = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I
)
# The remember case's code word. Cleanup also sweeps the memory store by this word: the model
# may store the whole prompt sentence and answer without the tool's id (finding I).
SMOKE_CODE_WORD = "bluefinch"
MEMORY_SWEEP_QUERY = f"smoke test code word {SMOKE_CODE_WORD}"


def env(name: str) -> str:
    return prodpath.env(name)


@dataclass
class Case:
    tool: str
    prompt: str
    expect: str = ""  # regex the answer must match (empty: the tool outcome is the check)
    skip: str = ""  # reason this tool is not called in a smoke
    create: bool = False
    # Production has one KB with zero chunks ('smoketest'): there is nothing to search, so a
    # model that calls kb_list and answers from that empty list is correct (finding F).
    expect_empty_kb: bool = False


CASES: list[Case] = [
    Case("read_word_document", "In smoke_memo.docx, what is the notice period in days?", r"\b37\b"),
    Case("read_excel", "In smoke_budget.xlsx, what is the total of the Cost column?", r"2,?235"),
    Case(
        "read_powerpoint",
        "In smoke_deck.pptx, who is the owner named on the Rollout slide?",
        "Ilse Mott",
    ),
    Case("read_pdf", "In smoke_notes.pdf, what is the vault code?", "5521"),
    Case(
        "create_word_document",
        'Create a Word document titled "Smoke Notes" with a heading "Safety" and a bulleted list with the items "Gloves" and "Helmets".',
        r"https?://|Download",
        create=True,
    ),
    Case(
        "create_excel",
        'Create an Excel workbook titled "Smoke Sheet" with the header row Name | Qty and the rows bolt | 4; nut | 9.',
        r"https?://|Download",
        create=True,
    ),
    Case(
        "create_powerpoint",
        'Create a PowerPoint deck titled "Smoke Deck" with two content slides: slide 1 titled "Intro" with the text "Hello", slide 2 titled "Close" with the text "Bye".',
        r"https?://|Download",
        create=True,
    ),
    Case(
        "web_search",
        "Search the web for the Ollama project and tell me in one sentence what it is.",
    ),
    Case("web_fetch", "Fetch https://example.com and tell me its page heading.", "Example Domain"),
    Case("news_search", "What is the latest news about NVIDIA?"),
    Case("kb_list", "List my knowledge bases."),
    Case(
        "kb_search",
        "Search my knowledge base for compliance and summarize the top result.",
        expect_empty_kb=True,
    ),
    Case(
        "kb_search_all",
        "Search all my knowledge bases for backup and summarize the top result.",
        expect_empty_kb=True,
    ),
    Case(
        "remember",
        f'Remember that the smoke test code word is "{SMOKE_CODE_WORD}". Include the exact id returned by the remember tool in your answer.',
    ),
    Case("recall", "What is the smoke test code word I asked you to remember?", SMOKE_CODE_WORD),
    Case("graph_recall", f'Using your memory graph, what do you know about "{SMOKE_CODE_WORD}"?'),
    Case("neighbors", f'Which entities are related to "{SMOKE_CODE_WORD}" in my memory graph?'),
    Case("entity_timeline", f'Show the timeline of events for the entity "{SMOKE_CODE_WORD}".'),
    Case("execute_python", "Run Python to compute 17*23 and tell me the result.", "391"),
    Case("execute_nodejs", "Use Node.js to compute 6*7 and tell me the result.", r"\b42\b"),
    Case(
        "execute_bash", "Run this in bash and show me the output: echo hello-smoke", "hello-smoke"
    ),
    Case("sandbox_status", "Is the code sandbox available right now?"),
    Case("music_status", "What is the status of the music generator?"),
    Case("music_start", "", skip="heavy GPU generation: covered by the music UAT, not a smoke"),
    Case("transcribe_audio", "Transcribe smoke_audio.wav", "portal"),
]

GARBAGE: list[tuple[str, Callable[[str, Case], bool]]] = [
    ("zero-width space", lambda a, c: "​" in a),
    ("raw <tool_call> text", lambda a, c: "<tool_call>" in a),
    (
        "download link on a non-create",
        lambda a, c: (not c.create) and bool(re.search(r"Download:\s", a)),
    ),
    (
        "refusal",
        lambda a, c: bool(
            re.search(r"I (?:can(?:no|')t|am unable|'m unable|don't have the capability)", a)
        ),
    ),
]


def http(
    url: str,
    body: dict[str, Any] | None = None,
    headers: dict[str, Any] | None = None,
    timeout: int = 900,
) -> Any:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json", **(headers or {})}
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310
        return json.load(r)


def upload(path: Path) -> str:
    """Upload a fixture through OWUI the way a user does; the file id."""
    boundary = "----smoke" + str(time.time_ns())
    body = (
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{path.name}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n"
        ).encode()
        + path.read_bytes()
        + f"\r\n--{boundary}--\r\n".encode()
    )
    req = urllib.request.Request(
        f"{OWUI}/api/v1/files/",
        data=body,
        headers={
            "Authorization": f"Bearer {env('OWUI_API_KEY')}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
    )
    with urllib.request.urlopen(req, timeout=120) as r:  # noqa: S310
        return cast(str, json.load(r)["id"])


def delete_file(fid: str) -> None:
    req = urllib.request.Request(
        f"{OWUI}/api/v1/files/{fid}",
        method="DELETE",
        headers={"Authorization": f"Bearer {env('OWUI_API_KEY')}"},
    )
    try:
        urllib.request.urlopen(req, timeout=30)  # noqa: S310
    except Exception:  # noqa: BLE001, S110
        pass


def fixtures(tmp: Path) -> list[Path]:
    from live.wfe.suites import build_documents_production as gen

    files = {
        "smoke_memo.docx": gen.make_docx(
            [
                ("h1", "Harbor Lease Memo"),
                ("p", "The escrow agent is Pell Varga."),
                ("table", [["Clause", "Days"], ["Notice", 37]]),
            ]
        ),
        "smoke_budget.xlsx": gen.make_xlsx(
            {
                "Budget": [
                    ["Line", "Cost"],
                    ["Rent", 1200],
                    ["Power", 340],
                    ["Water", 85],
                    ["Tools", 610],
                ]
            }
        ),
        "smoke_deck.pptx": gen.make_pptx(
            [("Kickoff", "Agenda and goals"), ("Rollout", "Owner: Ilse Mott")]
        ),
        "smoke_notes.pdf": gen.make_pdf([["Incident Record", "The vault code is 5521."]]),
    }
    if subprocess.run(["which", "say"], capture_output=True).returncode == 0:
        aiff = tmp / "a.aiff"
        subprocess.run(["say", "-o", str(aiff), "hello portal smoke test"], check=False)
        wav = tmp / "smoke_audio.wav"
        subprocess.run(
            ["afconvert", "-f", "WAVE", "-d", "LEI16@16000", str(aiff), str(wav)], check=False
        )
        if wav.exists():
            files["smoke_audio.wav"] = wav.read_bytes()
    out = []
    for name, data in files.items():
        p = tmp / name
        p.write_bytes(data)
        out.append(p)
    return out


@dataclass
class Result:
    workspace: str
    tool: str
    called: bool = False
    outcome: str = ""
    answer_ok: str = ""
    garbage: list[str] = field(default_factory=list)
    tokens: int = 0
    seconds: float = 0.0
    note: str = ""
    answer: str = ""
    memory_id: str = ""
    # Correct despite not calling the case tool: an expects-empty-KB case answered from
    # another kb_* tool that completed ok (finding F).
    accepted: bool = False


def stream_turn(
    ws: str, prompt: str, *, exec_audit: bool = False
) -> tuple[list[bytes | str], float | None, float, prodpath.TurnReceipt]:
    """One shared streamed turn: raw SSE lines, measured usage, trace and timing."""
    target = prodpath.configured_target(ws)
    receipt = prodpath.stream_chat(
        target,
        [{"role": "user", "content": prompt}],
        owui_url=OWUI,
        pipeline_url=PIPE,
        owui_key=env("OWUI_API_KEY"),
        pipeline_key=env("PIPELINE_API_KEY"),
        timeout=900,
        body_extra={"exec_audit": True} if exec_audit else None,
    )
    if receipt.status != 200:
        raise RuntimeError(f"OWUI turn returned HTTP {receipt.status}: {receipt.error}")
    return receipt.raw_lines, receipt.first_token_s, receipt.wall_s, receipt


def suite_case(case_id: str) -> tuple[dict[str, Any], str]:
    """The WFE suite entry named ``case_id`` and the file it came from."""
    for path in sorted((REPO / "live/wfe/suites").glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get("id") == case_id:
                return row, path.name
    raise KeyError(f"no WFE suite entry {case_id!r}")


def trace_reasons(
    trace: dict[str, Any] | None, ws: str, required: list[str], audit: list[dict[str, Any]]
) -> list[str]:
    """What the trace must prove: served identity, completion, and the dispatched tools."""
    target = prodpath.configured_target(ws)
    reasons = prodpath.trace_failures(target, trace)
    if trace is None:
        return reasons
    if not trace.get("backend") or not trace.get("model"):
        reasons.append("trace does not name the served backend and model")
    requested = [
        str(s.get("tool")) for s in trace.get("spans") or [] if s.get("name") == "tool.requested"
    ]
    missing = [tool for tool in required if tool not in requested]
    if missing:
        reasons.append(f"trace did not dispatch required tool(s): {', '.join(missing)}")
    unlogged = sorted({str(c.get("name")) for c in audit} - set(requested))
    if unlogged:
        reasons.append(
            f"exec_audit named tool(s) the trace did not dispatch: {', '.join(unlogged)}"
        )
    return reasons


def preflight_workspaces(workspaces: list[str]) -> bool:
    try:
        targets = [prodpath.configured_target(ws) for ws in dict.fromkeys(workspaces)]
    except ValueError as exc:
        print(f"preflight setup failed: {exc}", file=sys.stderr)
        return False
    results = prodpath.preflight(
        targets,
        owui_url=OWUI,
        pipeline_url=PIPE,
        owui_key=env("OWUI_API_KEY"),
        pipeline_key=env("PIPELINE_API_KEY"),
    )
    if not all(result.ok for result in results):
        print("preflight failed; no WFE smoke rows were run", file=sys.stderr)
        return False
    return True


def run_wfe_case(case_id: str, ws: str) -> int:
    """One graded real-use case through OWUI, with its trace as the receipt."""
    from live.wfe import runner
    from live.wfe.checkers import CheckContext, apply_checkers
    from live.wfe.schema import Outcome

    task, source = suite_case(case_id)
    prompt = str(task.get("instruction") or "")
    if not prompt:
        print(f"FAIL: case {case_id!r} has no single-turn instruction")
        return 2
    try:
        lines, ttft, total, receipt = stream_turn(ws, prompt, exec_audit=True)
    except Exception as exc:  # noqa: BLE001 — a transport failure is a FAIL receipt
        print(f"FAIL: the OWUI turn failed: {exc}")
        return 1
    msg, finish, economics = runner._read_stream("v1", lines)
    calls = runner._audited_calls(msg)
    answer = str(msg.get("content") or "")
    trace = receipt.trace
    result = apply_checkers(
        task, CheckContext(final_text=answer, tool_calls=calls, finish_reason=finish, task=task)
    )
    reasons = trace_reasons(trace, ws, list(task.get("requires_tools") or []), calls)
    if result.outcome != Outcome.PASS:
        reasons.append(f"WFE checker {result.outcome}: {result.notes}")
    print(f"== WFE live case: {case_id} ({source}) on {ws} ==")
    print(f"-- final answer --\n{answer or '<empty>'}")
    print(f"-- tool calls ({len(calls)}) --")
    for i, call in enumerate(calls, 1):
        print(f"{i:2d}. {call.get('name')} error={call.get('error')}")
        print(f"      args:   {str(call.get('args'))[:240]}")
        print(f"      result: {str(call.get('output'))[:240]}")
    print("-- evidence --")
    print(f"checker: {result.outcome} | {result.notes}")
    print(f"trace: {trace}" if trace else "trace: none")
    print(
        f"timing: ttft={ttft or 0:.2f}s total={total:.2f}s "
        f"prompt_tokens={receipt.prompt_tokens} completion_tokens={economics.completion_tokens}"
    )
    print("-- verdict --")
    print("PASS" if not reasons else "FAIL")
    for reason in reasons:
        print(f"  - {reason}")
    return 0 if not reasons else 1


def run_owui_bench(case_id: str, ws: str, runs: int) -> int:
    """Repeat the case through OWUI; time only runs that carry a Pipeline trace."""
    from live.wfe import runner

    task, _ = suite_case(case_id)
    prompt = str(task.get("instruction") or "")
    required = list(task.get("requires_tools") or [])
    rows, failures = [], []
    for run in range(1, runs + 1):
        try:
            lines, ttft, total, receipt = stream_turn(ws, prompt)
        except Exception as exc:  # noqa: BLE001 — a failed run is a FAIL, not a crash
            failures.append(f"run {run}: OWUI turn failed: {exc}")
            continue
        msg, _, economics = runner._read_stream("v1", lines)
        answer = str(msg.get("content") or "").strip()
        trace = receipt.trace
        reasons = trace_reasons(trace, ws, required, [])
        if not answer:
            reasons.append("run rendered an empty answer")
        if reasons:
            failures.append(f"run {run}: {'; '.join(reasons)}")
            continue
        decode = economics.answer_tps
        if decode is None and economics.completion_tokens and total > (ttft or 0):
            decode = economics.completion_tokens / (total - (ttft or 0))
        rows.append((run, ttft, total, decode, receipt.prompt_tokens, trace))
    print(f"== OWUI route bench: {case_id} x{runs} on {ws} ==")
    print(
        f"{'run':>3}  {'ttft_s':>7}  {'total_s':>8}  {'decode_tps':>10}  {'prompt':>7}  trace / served"
    )
    for run, ttft, total, decode, prompt_tokens, trace in rows:
        assert trace is not None
        served = f"{trace.get('backend')}/{trace.get('model')}"
        print(
            f"{run:>3}  {'-' if ttft is None else f'{ttft:.2f}':>7}  {total:>8.2f}  "
            f"{'-' if decode is None else f'{decode:.1f}':>10}  {str(prompt_tokens or '-'):>7}  "
            f"{trace.get('correlation_id')} / {served}"
        )
    for failure in failures:
        print(f"FAIL {failure}")
    print("-- verdict --")
    print("PASS" if rows and not failures else "FAIL")
    return 0 if rows and not failures else 1


def _memory_id_from_tool_result_text(text: str) -> str:
    """Read the UUID that the remember tool returned and the answer repeats."""
    match = _MEMORY_ID_RE.search(text)
    return match.group(0) if match else ""


def run_case(ws: str, case: Case) -> Result:
    r = Result(ws, case.tool)
    if case.skip:
        r.note = f"skipped: {case.skip}"
        return r
    target = prodpath.configured_target(ws)
    receipt = prodpath.stream_chat(
        target,
        [{"role": "user", "content": case.prompt}],
        owui_url=OWUI,
        pipeline_url=PIPE,
        owui_key=env("OWUI_API_KEY"),
        pipeline_key=env("PIPELINE_API_KEY"),
        timeout=900,
    )
    if receipt.status != 200 or receipt.error:
        r.note = f"request failed: HTTP {receipt.status}: {receipt.error or 'no response'}"
        return r
    r.seconds = round(receipt.wall_s, 1)
    msg = receipt.text
    r.answer = msg
    if case.tool == "remember":
        r.memory_id = _memory_id_from_tool_result_text(msg)
    r.tokens = receipt.prompt_tokens
    trace = receipt.trace
    failures = prodpath.trace_failures(target, trace)
    if failures:
        r.note = "; ".join(failures)
    if r.tokens <= 0:
        r.note = "; ".join(filter(None, [r.note, "no measured prompt_tokens"]))
    spans = (trace or {}).get("spans", [])
    called = [s["tool"] for s in spans if s["name"] == "tool.requested"]
    done = {s["tool"]: s.get("outcome") for s in spans if s["name"] == "tool.completed"}
    r.called = case.tool in called
    r.outcome = done.get(case.tool, "-" if not r.called else "no completion")
    if not r.called and called:
        r.note = f"called {sorted(set(called))} instead"
    if case.expect_empty_kb and not r.called:
        kb_tool = next(
            (t for t in ("kb_list", "kb_search", "kb_search_all") if done.get(t) == "ok"), ""
        )
        if kb_tool:
            r.accepted = True
            r.note = f"correct: no KB has content; answered from {kb_tool}"
    r.answer_ok = (
        "n/a" if not case.expect else ("yes" if re.search(case.expect, msg, re.I) else "NO")
    )
    r.garbage = [name for name, fn in GARBAGE if fn(msg, case)]
    return r


def needs_look(r: Result) -> bool:
    """A row is a finding unless it was skipped or correct by design (empty-KB cases)."""
    if r.note.startswith("skipped"):
        return False
    if r.note and not r.note.startswith("correct:"):
        return True
    if r.garbage or r.answer_ok == "NO":
        return True
    return not r.accepted and (not r.called or r.outcome not in ("ok", "complete"))


def empty_turn(ws: str) -> tuple[int, int]:
    _, config = prodpath.workspace_config(ws)
    ctx = int(config.get("context_limit") or 0)
    target = prodpath.configured_target(ws)
    receipt = prodpath.stream_chat(
        target,
        [{"role": "user", "content": "Reply with the single word: ready"}],
        owui_url=OWUI,
        pipeline_url=PIPE,
        owui_key=env("OWUI_API_KEY"),
        pipeline_key=env("PIPELINE_API_KEY"),
        timeout=900,
    )
    if receipt.status != 200 or receipt.error or receipt.prompt_tokens <= 0:
        raise RuntimeError(
            f"empty turn failed for {ws}: HTTP {receipt.status}, "
            f"prompt_tokens={receipt.prompt_tokens}, {receipt.error}"
        )
    failures = prodpath.trace_failures(target, receipt.trace)
    if failures:
        raise RuntimeError(f"empty turn trace failed for {ws}: {'; '.join(failures)}")
    return receipt.prompt_tokens, ctx


def _forget_memory(memory_id: str) -> bool:
    """Forget one memory id; True when the forget call succeeded."""
    try:
        result = http(
            f"{MEMORY_MCP}/tools/forget",
            {"arguments": {"id": memory_id}},
            timeout=30,
        )
        if result.get("error"):
            raise RuntimeError(result["error"])
        return True
    except Exception as e:  # noqa: BLE001 — cleanup should not hide the smoke result
        print(f"WARNING: could not forget smoke memory {memory_id}: {e}", flush=True)
        return False


def _sweep_memories() -> None:
    """Forget leftover smoke notes by content, not by an id the model may never echo.

    The remember case asks the model to repeat the tool's id, but it can store the prompt
    sentence and answer without one (finding I, re-check 85d26a10). Recall is semantic, so
    only hits whose text carries the smoke code word are forgotten; nothing else is touched.
    """
    try:
        result = http(
            f"{MEMORY_MCP}/tools/recall",
            {"arguments": {"query": MEMORY_SWEEP_QUERY}},
            timeout=30,
        )
        if result.get("error"):
            raise RuntimeError(result["error"])
        ids = {
            m.get("id")
            for m in result.get("memories") or []
            if SMOKE_CODE_WORD in (m.get("text") or "")
        }
        forgotten = sum(1 for memory_id in ids if memory_id and _forget_memory(memory_id))
        print(f"cleanup: forgot {forgotten} smoke memory note(s) via recall sweep", flush=True)
    except Exception as e:  # noqa: BLE001 — cleanup should not hide the smoke result
        print(f"WARNING: could not sweep the memory store for smoke notes: {e}", flush=True)


def cleanup(
    ids: list[str], memory_ids: list[str] | None = None, *, remember_id_missing: bool = False
) -> None:
    for i in ids:
        delete_file(i)
    for memory_id in memory_ids or []:
        _forget_memory(memory_id)
    if remember_id_missing:
        print(
            "WARNING: the remember tool completed but its memory id was not returned; "
            "the smoke note may remain stored",
            flush=True,
        )
    # Always sweep: the turn-based id above is best-effort and the model may not echo one.
    _sweep_memories()
    for f in list(OUTPUT.glob("Smoke_*")) + list(OUTPUT.glob("uploads/*smoke_*")):
        f.unlink(missing_ok=True)


def _wfe_mode(a: argparse.Namespace, parser: argparse.ArgumentParser) -> int | None:
    """The graded case and/or route bench, or None for the per-tool smoke."""
    if not (a.wfe_case or a.bench_runs):
        return None
    if a.bench_runs < 0:
        parser.error("--bench-runs must be at least 0")
    case = a.wfe_case or "gen-python-00"
    try:
        suite_case(case)
    except KeyError as exc:
        print(exc)
        return 2
    if not preflight_workspaces([a.wfe_workspace]):
        return 1
    failed = 0
    if a.wfe_case:
        failed |= run_wfe_case(case, a.wfe_workspace)
    if a.bench_runs:
        failed |= run_owui_bench(case, a.wfe_workspace, a.bench_runs)
    return 1 if failed else 0


def _run_workspace_smokes(
    workspaces: list[str], tools: str | None
) -> tuple[list[Result], dict[str, tuple[int, int]]]:
    by_tool = {case.tool: case for case in CASES}
    results: list[Result] = []
    memory_ids: list[str] = []
    remember_id_missing = False
    p4: dict[str, tuple[int, int]] = {}
    with tempfile.TemporaryDirectory() as td:
        ids = [upload(path) for path in fixtures(Path(td))]
        try:
            for workspace in workspaces:
                p4[workspace] = empty_turn(workspace)
                _, config = prodpath.workspace_config(workspace)
                for tool in config.get("tools") or []:
                    if tools and tool not in tools.split(","):
                        continue
                    case = by_tool.get(tool)
                    if case is None:
                        results.append(
                            Result(workspace, tool, note="no smoke prompt for this tool")
                        )
                        continue
                    result = run_case(workspace, case)
                    results.append(result)
                    if case.tool == "remember" and result.outcome == "ok":
                        if result.memory_id:
                            memory_ids.append(result.memory_id)
                        else:
                            remember_id_missing = True
                    print(
                        f"{workspace:16s} {tool:22s} called={result.called!s:5s} "
                        f"outcome={result.outcome:10s} answer={result.answer_ok:4s} "
                        f"garbage={result.garbage} {result.note}",
                        flush=True,
                    )
        finally:
            cleanup(ids, memory_ids, remember_id_missing=remember_id_missing)
    return results, p4


def _render_smoke_results(
    results: list[Result], p4: dict[str, tuple[int, int]], destination: Path | None
) -> None:
    lines = [
        "| workspace | tool | called | outcome | answer | garbage | prompt tokens | s | note |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for result in results:
        lines.append(
            f"| {result.workspace} | {result.tool} | {'yes' if result.called else 'NO'} | "
            f"{result.outcome} | {result.answer_ok} | {', '.join(result.garbage) or '-'} | "
            f"{result.tokens} | {result.seconds} | {result.note} |"
        )
    p4_lines = [
        "| workspace | empty-turn prompt tokens | context_limit | share |",
        "|---|---|---|---|",
    ]
    for workspace, (tokens, context) in p4.items():
        p4_lines.append(
            f"| {workspace} | {tokens} | {context} | {round(100 * tokens / context) if context else '?'}% |"
        )
    text = (
        "## P-4: prompt tokens of an empty turn\n\n"
        + "\n".join(p4_lines)
        + "\n\n## Per tool\n\n"
        + "\n".join(lines)
        + "\n"
    )
    if destination:
        destination.write_text(text)
    print("\n" + text)
    bad = [result for result in results if needs_look(result)]
    print(f"{len(bad)} of {len(results)} rows need a look")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--workspaces",
        default="auto-documents,auto-research,general-fast,general-deep,auto-daily,auto-coding",
    )
    ap.add_argument("--tools", help="comma list; default: every tool the workspace offers")
    ap.add_argument("--md", type=Path)
    ap.add_argument("--wfe-case", help="one WFE suite case id to run, grade and trace")
    ap.add_argument("--preflight-only", action="store_true", help="check seats without smoke rows")
    ap.add_argument("--wfe-workspace", default="auto-daily")
    ap.add_argument(
        "--bench-runs", type=int, default=0, help="repeat --wfe-case (default gen-python-00)"
    )
    a = ap.parse_args()
    if a.preflight_only:
        targets = [a.wfe_workspace] if (a.wfe_case or a.bench_runs) else a.workspaces.split(",")
        return 0 if preflight_workspaces(targets) else 1
    wfe_code = _wfe_mode(a, ap)
    if wfe_code is not None:
        return wfe_code
    workspaces = a.workspaces.split(",")
    if not preflight_workspaces(workspaces):
        return 1
    results, p4 = _run_workspace_smokes(workspaces, a.tools)
    _render_smoke_results(results, p4, a.md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
