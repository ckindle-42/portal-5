#!/usr/bin/env python3
"""The one live acceptance instrument for CIP-007-6. Live only.

TASK_COMPLIANCE_PROVE_CIP_007_V1 §P3. Seven live harnesses, 2,513 lines, each
abandoned the day the next generation began, and the mature one asserts a
retiring engine's vocabulary over 22 synthetic fixtures — documents that do not
exist. This one is deliberately narrow, and every narrowing is a lesson from one
of those seven:

* **Live only.** No unit test is evidence that the product works. Each of the
  four defects the last live readings found passed every unit test.
* **The DEPLOYED service**, at the port `config/portal.yaml` actually declares,
  discovered rather than hardcoded.
* **Artifacts under the git rev**, in the repo. A dated path in ``/tmp`` is how a
  run stops being evidence.
* **APPLIED settings, never requested ones.** Every row records the window the
  runner loaded, the prompt tokens it evaluated and the headroom that left.
* **A truncation guard per call.** Headroom ≤ 0, or a prompt at the ceiling,
  fails the run with that reason. A case must never pass on a truncated prompt.
* **An adapter per answer path.** `reader` and `legacy` run the same cases, so
  re-pointing `compliance_gaps` is measurable rather than destructive, and the
  next redesign costs an adapter rather than the suite.
* **A failing case names the assertion it failed**, so a failure can be
  attributed to a §P5 rung without a human re-reading the transcript.

Usage:
  uv run python scripts/compliance_acceptance.py --runs 3
  uv run python scripts/compliance_acceptance.py --case interval --runs 1
  uv run python scripts/compliance_acceptance.py --adapter legacy --runs 1
  uv run python scripts/compliance_acceptance.py --seat <tag> --seat <tag>
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import yaml

REPO = Path(__file__).resolve().parents[1]
#: The acceptance case set is operator-specific and local under the data
#: policy (READING_TRUTH_V1 P1); a clone without it simply cannot run this
#: harness.
CASES_PATH = (
    REPO
    / "portal"
    / "modules"
    / "compliance"
    / "data"
    / "private"
    / "local"
    / "config"
    / "compliance"
    / "cases"
    / "cip_007_6.yaml"
)
LOCAL_DATA = CASES_PATH.parents[3]
ACCEPTANCE_ROOT = LOCAL_DATA / "reports" / "compliance" / "acceptance"
LOCK = Path("/tmp/portal5-compliance-acceptance.lock")

sys.path.insert(0, str(REPO))


# ── the deployed service, discovered ────────────────────────────────────────


def mcp_base_url() -> str:
    """The compliance MCP's port, from ``config/portal.yaml``'s own fleet roster.

    Hardcoding it is how a health check ends up pointed at a port that serves
    something else entirely, and a stage that tests nothing reports success.
    """
    portal = yaml.safe_load((REPO / "config" / "portal.yaml").read_text()) or {}
    for entry in portal.get("mcp_fleet") or []:
        if str(entry.get("module") or entry.get("id")) == "compliance":
            return f"http://localhost:{int(entry['port'])}"
    raise RuntimeError("config/portal.yaml declares no compliance MCP in mcp_fleet")


def invoke(client: httpx.Client, base_url: str, tool: str, **arguments: Any) -> dict[str, Any]:
    response = client.post(f"{base_url}/tools/{tool}", json={"arguments": arguments})
    response.raise_for_status()
    body = response.json()
    if not isinstance(body, dict):
        raise TypeError(f"{tool} returned {type(body).__name__}, not an object")
    return body


# ── what each citation IS, which is what "both sides" means ─────────────────


def population_sides(ref: str) -> dict[str, str]:
    """``section_id -> side`` for the case's own scope.

    Side cannot be read off the id prefix: an operator NOTE is stored as a
    ``csection-`` id, so a prefix test would report the operator's own recorded
    decision as regulatory material.
    """
    from portal.modules.compliance.core import requirement_scope
    from portal.modules.compliance.core.repository import Repository

    repo = Repository()
    try:
        population = requirement_scope.population(repo, ref)
        return {sid: str(e.get("side", "")) for sid, e in population["sections"].items()}
    finally:
        repo.close()


def resolve_sides(citations: list[dict[str, Any]], sides: dict[str, str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for entry in citations:
        ref = str(entry.get("cited_ref", ""))
        side = sides.get(ref, "")
        if not side and entry.get("resolved"):
            # outside the population: fall back to what it resolved to
            from portal.modules.compliance.core.jurisdiction import is_operator_side

            resolves = str(entry.get("resolves_to", "")).lower()
            jurisdiction = str(entry.get("jurisdiction", ""))
            if "operator" in resolves or is_operator_side(jurisdiction):
                side = "operator"
            elif resolves or jurisdiction:
                side = "regulatory"
            side = f"{side} (outside scope)" if side else "unclassified"
        out.append({**entry, "side": side or "unresolvable"})
    return out


# ── the checks ──────────────────────────────────────────────────────────────
#
# WINDOW_AND_SEAT_V1 P6.5: the string-matching rubric is DELETED. `must_state`,
# `must_not_state` and `forbidden_citations` produced every false failure the
# last campaign recorded — `choice` failed 0/3 because a CORRECT answer ("No.
# The operator's procedure preserves all three permitted actions") matched
# `no` … `procedure`. Judging whether an answer understood the material is the
# agent's job now, done by READING the transcript and writing its verdict
# beside it. What stays is exactly the four facts a machine cannot get wrong:
# cited ids resolve, a tool call was made, the prompt was not truncated (with
# a missing input failing rather than reading as zero), and the campaign
# completed its planned cells.


def check_case(case: dict[str, Any], payload: dict[str, Any]) -> list[dict[str, Any]]:
    """The deterministic checks for one `reader`-adapter cell.

    Three facts, each naming itself when it fails: every cited id resolves, a
    tool call was made, and the reading did not fail its own contract. The
    truncation guard is separate and gates these. Whether the answer UNDERSTOOD
    the material is the agent judge's call, made by reading the transcript.
    """
    closure = payload.get("closure_receipt") or {}
    verification = payload.get("verification") or {}
    rows: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: Any = "") -> None:
        rows.append({"assertion": name, "ok": bool(ok), "detail": detail})

    citations = list(verification.get("citations") or [])
    unresolved = [c.get("cited_ref") for c in citations if not c.get("resolved")]
    add("cited_ids_resolve", len(citations) > 0 and not unresolved, unresolved or "all resolve")

    minimum_calls = int(case.get("tool_calls_min") or 0)
    made = int(closure.get("model_tool_calls") or 0)
    add(f"tool_calls>={minimum_calls}", made >= minimum_calls, made)

    add("reading_did_not_fail", not payload.get("failed"), payload.get("failure", ""))
    return rows


def truncation_guard(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """A case must never pass on a truncated prompt.

    On Ollama 0.34.0 an oversized prompt is refused rather than truncated, so the
    guard has two jobs: catch a prompt sitting AT the ceiling (the last state
    before a refusal, and the state where the next turn dies), and catch a window
    the runner did not actually serve.
    """
    fit = payload.get("context_fit") or {}
    applied = payload.get("applied_settings") or {}
    rows: list[dict[str, Any]] = []
    window = int(fit.get("num_ctx") or 0)
    prompt_tokens = int(fit.get("actual_prompt_tokens") or 0)
    headroom = fit.get("headroom_tokens")
    served = applied.get("num_ctx_applied")

    # An unevaluable guard is a FAILURE, never a skip. Measured on the live
    # `parent` cell: the call died with an Ollama HTTP 500 after 1,522 s, so the
    # payload carried no `context_fit` and no `applied_settings` at all — and
    # every one of the four guards below read its missing input as a zero and
    # reported OK. A truncation guard that passes when nothing was measured is
    # worse than no guard, because it certifies the one run that has no
    # evidence. This is the same rule the module applies elsewhere and the same
    # failure this task exists to stop.
    if payload.get("error") or not fit or not applied:
        return [
            {
                "assertion": "the call produced measurements to guard",
                "ok": False,
                "detail": {
                    "error": payload.get("error", ""),
                    "context_fit": bool(fit),
                    "applied_settings": bool(applied),
                },
            }
        ]

    rows.append(
        {
            "assertion": "applied_num_ctx == requested",
            "ok": not served or int(served) == window,
            "detail": {"requested": window, "applied": served},
        }
    )
    rows.append(
        {
            "assertion": "headroom > 0",
            "ok": headroom is None or int(headroom) > 0,
            "detail": headroom,
        }
    )
    rows.append(
        {
            "assertion": "prompt below the ceiling",
            "ok": not (window and prompt_tokens and prompt_tokens >= window),
            "detail": {"prompt_eval_count": prompt_tokens, "num_ctx": window},
        }
    )
    rows.append(
        {
            "assertion": "runner did not refuse the prompt",
            "ok": "context ceiling" not in str(payload.get("failure", "")),
            "detail": payload.get("failure", ""),
        }
    )
    return rows


# ── the two answer paths ────────────────────────────────────────────────────


def adapter_reader(
    client: httpx.Client, base_url: str, case: dict[str, Any], seat: str
) -> dict[str, Any]:
    """The agentic reader, through `compliance_ask` on the deployed service.

    ``store=False`` is the only place this differs from a production reading,
    and it is the difference between three observations and one observation
    repeated into its own input. `compliance_ask` projects an answer into the
    corpus as a derived source and proposes candidate links from it; the next
    reading of the same question then receives its predecessor's answer through
    `compliance_links`. Measured on Part 2.4: run 2's prompt grew by 105 tokens
    over run 1's and PASSED a case run 1 failed, at temperature 0.0. The receipt
    is still retained — what is suppressed is projection, not the record.
    """
    started = time.monotonic()
    payload = invoke(
        client,
        base_url,
        "compliance_ask",
        question=str(case["question"]).strip(),
        ref=str(case["ref"]),
        model=seat,
        store=False,
    )
    payload["_wall_s"] = round(time.monotonic() - started, 1)
    return payload


def adapter_legacy(
    client: httpx.Client, base_url: str, case: dict[str, Any], seat: str
) -> dict[str, Any]:
    """The retiring coverage path, through `compliance_gaps`, run on the SAME
    cases so F1's re-point is measurable rather than destructive.

    It answers in coverage rows, not prose, so the semantic checks do not apply
    to it. What IS comparable is recorded: which Parts it covered and which
    section ids it put in front of a conclusion.
    """
    ref = str(case["ref"])
    standard = ref.split(" R")[0]
    requirement = ref[len(standard) :].strip()
    started = time.monotonic()
    start = invoke(
        client,
        base_url,
        "compliance_gaps",
        standard=standard,
        requirement=requirement,
        operation="start",
    )
    run_id = str(start.get("run_id", ""))
    result: dict[str, Any] = start
    # The run's own vocabulary, read from `assessment_runs.TERMINAL_STATES`
    # rather than guessed: the key is `status`, not `state`, and INTERRUPTED is
    # terminal too — a poller that waits for "finished" waits for ever.
    terminal = {"COMPLETE", "FAILED", "CANCELLED", "INTERRUPTED"}
    deadline = time.monotonic() + 3600
    last_status: dict[str, Any] = {}
    while run_id and time.monotonic() < deadline:
        time.sleep(15)
        last_status = invoke(client, base_url, "compliance_gaps", operation="status", run_id=run_id)
        if str(last_status.get("status", "")).upper() in terminal:
            result = invoke(client, base_url, "compliance_gaps", operation="result", run_id=run_id)
            break
    return {
        "adapter": "legacy",
        "ref": ref,
        "run_id": run_id,
        "start": start,
        "last_status": last_status,
        "result": result,
        "_wall_s": round(time.monotonic() - started, 1),
    }


def legacy_comparable(result: dict[str, Any]) -> dict[str, Any]:
    """The part of a coverage answer that can be compared with a reading: which
    identities it spoke about, and which section ids it rested on."""
    rows = (result.get("result") or {}).get("rows") or []
    blob = json.dumps(result, default=str)
    return {
        "requirements_covered": sorted(
            {str(r.get("requirement") or r.get("requirement_id") or "") for r in rows} - {""}
        ),
        "section_ids": sorted(set(re.findall(r"\b(?:c|i)section-[0-9a-f]{20}", blob))),
        "row_count": len(rows),
    }


# ── the workspace path (WINDOW_AND_SEAT_V1) ─────────────────────────────────
#
# The deployed compliance-reading workspace on /v1 — the path the operator
# actually uses, with the 20-hop router loop and the schema tax. Every
# measurement the earlier adapters take lands on a path the operator does not
# touch; this one lands on the product.


def router_base_url() -> str:
    """The deployed router, from ``PORTAL_ROUTER_URL`` or the compose default."""
    return os.environ.get("PORTAL_ROUTER_URL", "http://localhost:9099").rstrip("/")


def _api_key() -> str:
    env = REPO / ".env"
    if env.is_file():
        for line in env.read_text().splitlines():
            if line.startswith("PIPELINE_API_KEY="):
                return line.split("=", 1)[1].strip()
    return os.environ.get("PIPELINE_API_KEY", "")


def snapshot_counters(session: httpx.Client, router: str) -> dict[str, Any]:
    """The router's Prometheus counters, flattened.

    Deltas of ``portal_input_tokens_total``/``portal_output_tokens_total``
    (model+workspace labelled) give a turn's total prompt/output tokens across
    ALL hops of the tool loop — the streamed SSE never exposes per-hop usage to
    the client, and the last hop's usage alone would under-count a multi-hop
    turn by every hop but the last. ``portal5_tool_calls_total`` deltas give
    the per-turn tool trace by name.
    """
    try:
        text = session.get(f"{router}/metrics", timeout=10).text
    except Exception as exc:  # noqa: BLE001 - counters are evidence, not the road
        return {"error": str(exc)}
    out: dict[str, float] = {}
    for line in text.splitlines():
        if line.startswith("#") or " " not in line:
            continue
        name, _, value = line.partition(" ")
        if name.startswith(
            (
                "portal_input_tokens_total",
                "portal_output_tokens_total",
                "portal5_tool_calls_total",
                "portal5_tool_call_errors_total",
                "portal_errors_total",
            )
        ):
            try:
                out[name + line[line.index("{") : line.index("}") + 1]] = float(value)
            except ValueError:
                continue
    return out


def counter_delta(before: dict[str, float], after: dict[str, float]) -> dict[str, dict[str, float]]:
    """Per-label deltas between two counter snapshots."""
    out: dict[str, dict[str, float]] = {
        "input": {},
        "output": {},
        "tools": {},
        "tool_errors": {},
        "pipeline_errors": {},
    }
    for key, value in after.items():
        # A failed scrape comes back as {"error": "..."} (str) and individual
        # values can be NaN — neither is a counter delta. Skip non-numerics:
        # counters are a cross-check here, never worth crashing a turn over.
        if not isinstance(value, (int, float)):
            continue
        before_value = before.get(key)
        # a key absent from `before` is a NEW counter — its full value is the
        # delta (a counter that did not exist cannot have been consumed)
        delta = value if not isinstance(before_value, (int, float)) else value - before_value
        if abs(delta) < 1e-9:
            continue
        if key.startswith("portal_input_tokens_total"):
            out["input"][key] = delta
        elif key.startswith("portal_output_tokens_total"):
            out["output"][key] = delta
        elif key.startswith("portal5_tool_calls_total"):
            tool = key.split('tool="')[1].split('"')[0] if 'tool="' in key else key
            out["tools"][tool] = out["tools"].get(tool, 0) + delta
        elif key.startswith("portal5_tool_call_errors_total"):
            tool = key.split('tool="')[1].split('"')[0] if 'tool="' in key else key
            out["tool_errors"][tool] = out["tool_errors"].get(tool, 0) + delta
        elif key.startswith("portal_errors_total"):
            # portal_errors_total{workspace=...,error_type=...} — pipeline-level
            # failures (empty_completion, tool_not_allowed, ...) that a tool
            # error alone never surfaces: a turn can die with zero tool_errors
            # and still record one of these (P4.2 — the harness previously
            # read only tool counts and missed the pipeline's own detection).
            error_type = (
                key.split('error_type="')[1].split('"')[0] if 'error_type="' in key else key
            )
            out["pipeline_errors"][error_type] = out["pipeline_errors"].get(error_type, 0) + delta
    return out


def _consume_workspace_stream(  # noqa: PLR0912 - one linear pass over the SSE lines
    session: httpx.Client,
    router: str,
    workspace: str,
    messages: list[dict[str, str]],
    *,
    started: float,
    turn_budget_s: float,
    timeout: float,
    query: str = "",
) -> dict[str, Any]:
    """Stream one workspace turn and fold it into measurements.

    Returns http_status, route_header, finish_reason, error, first_token_s,
    usage_hops (per hop), and the content/reasoning parts.

    The wall-clock budget guard aborts and RECORords a turn that exceeds the
    product's own bar, never leaves it running: measured live
    (WINDOW_AND_SEAT_V1 §P4), a candidate that launched the batch reader inside
    a conversation turn held the shared runner for 40+ minutes and — killed
    client-side — left the daemon wedged for every lane.
    """
    out: dict[str, Any] = {
        "http_status": 0,
        "route_header": "",
        "correlation_id": "",
        "finish_reason": "",
        "error": "",
        "first_token_s": None,
        "usage_hops": [],
        "tool_outputs": [],
        "tool_audit_seen": False,
        "content_parts": [],
        "reasoning_parts": [],
        "budget_exceeded": False,
    }
    try:
        with session.stream(
            "POST",
            f"{router}/v1/chat/completions{query}",
            headers={"Authorization": f"Bearer {_api_key()}"},
            # No caller sampling: the workspace's declared sampling governs, as
            # it does for every OWUI turn. A harness-only 0.0 measured a greedy
            # seat no user is served (PIPELINE_ALIGNMENT_V1 §13).
            json={
                "model": workspace,
                "messages": messages,
                "stream": True,
                "exec_audit": "compliance" in workspace,
            },
            timeout=timeout,
        ) as response:
            out["http_status"] = response.status_code
            out["route_header"] = response.headers.get("x-portal-route", "")
            out["correlation_id"] = response.headers.get("x-correlation-id", "")
            if response.status_code != 200:
                out["error"] = response.read().decode()[:500]
                return out
            for line in response.iter_lines():
                if not line.startswith("data: "):
                    continue
                payload_text = line[len("data: ") :].strip()
                if payload_text == "[DONE]":
                    break
                if time.monotonic() - started > turn_budget_s:
                    out["error"] = (
                        f"turn exceeded the {turn_budget_s:.0f}s budget — aborted by the "
                        "harness; a candidate that cannot finish one turn inside the "
                        "product's bar fails the loop probe on that fact"
                    )
                    out["budget_exceeded"] = True
                    return out
                try:
                    chunk = json.loads(payload_text)
                except json.JSONDecodeError:
                    continue
                if chunk.get("type") == "exec_audit":
                    out["tool_outputs"].extend(chunk.get("tool_calls") or [])
                    out["tool_audit_seen"] = True
                    continue
                if out["first_token_s"] is None:
                    out["first_token_s"] = time.monotonic() - started
                # Ollama's final per-hop usage chunk (empty choices). On a
                # multi-hop turn one arrives PER HOP — each hop's prompt
                # includes the whole thread plus every tool result before it,
                # so the LAST one's prompt_tokens is that turn's high-water
                # mark, counted by the server's own tokenizer.
                usage = chunk.get("usage")
                if usage:
                    out["usage_hops"].append(
                        {
                            "prompt_tokens": int(usage.get("prompt_tokens") or 0),
                            "completion_tokens": int(usage.get("completion_tokens") or 0),
                        }
                    )
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                if delta.get("content"):
                    out["content_parts"].append(str(delta["content"]))
                # the router re-emits engine reasoning as reasoning_content on
                # streamed deltas (measured live 2026-10-02); `reasoning` alone
                # recorded zeros on think:true turns
                reasoning_delta = (
                    delta.get("reasoning")
                    or delta.get("reasoning_content")
                    or delta.get("thinking")
                )
                if reasoning_delta:
                    out["reasoning_parts"].append(str(reasoning_delta))
                if choices[0].get("finish_reason"):
                    out["finish_reason"] = str(choices[0]["finish_reason"])
    except Exception as exc:  # noqa: BLE001 - a transport failure is a recorded result
        out["error"] = f"{type(exc).__name__}: {exc}"
    return out


class WorkspaceThread:
    """One conversation on the deployed workspace: turns append to one thread.

    The first four §P6 cases run as turns of ONE thread — that is what makes
    them a conversation rather than four audits, and it is what the prefix
    cache (P6.4: later turns faster than the first) is measured against. The
    two remaining cases open their own threads because they test different
    shapes, and a shared thread would let the earlier answers bleed into them.

    ``model_override`` pins the seat's model per request through the router's
    ``?model=<tag>`` override (bounded to backends-registered ids) — the §P4.2
    loop probe drives the SAME workspace — prompt, tool list, sampling — on
    each candidate without touching the serving config.
    """

    def __init__(
        self, session: httpx.Client, workspace: str, router: str, model_override: str = ""
    ) -> None:
        self.session = session
        self.workspace = workspace
        self.router = router
        self.model_override = model_override or os.environ.get("COMPLIANCE_MEASUREMENT_MODEL", "")
        from portal.platform.inference.config import load_portal_config
        from portal.platform.inference.sync_config import _exposed_variant_spec, _owui_preset

        config = load_portal_config()
        resolved_ws = config.aliases[workspace].to if workspace in config.aliases else workspace
        base_id, _, variant_id = resolved_ws.partition("::")
        base_spec = config.workspaces.get(base_id)
        if base_spec is not None and variant_id:
            vcfg = (base_spec.variants or {}).get(variant_id)
            spec = (
                _exposed_variant_spec(base_id, variant_id, base_spec, vcfg)
                if vcfg is not None
                else None
            )
        else:
            spec = base_spec
        self.preset = _owui_preset(resolved_ws, spec) if spec is not None else {"params": {}}
        system = self.preset["params"].get("system", "")
        self.messages: list[dict[str, str]] = (
            [{"role": "system", "content": system}] if system else []
        )
        # Compute the same append as the pipeline without sending it twice.
        import hashlib

        from portal.platform.inference.router.preinject import append_text_to_content

        persona = (spec.system_prompt_append or "") if spec is not None else ""
        served_system = (
            append_text_to_content(system, persona) if system and persona else system or persona
        )
        self.system_text_sha256 = hashlib.sha256(str(served_system).encode()).hexdigest()
        self.rng = __import__("random").Random()

    def turn(self, question: str, *, timeout: float = 1800.0) -> dict[str, Any]:
        self.messages.append({"role": "user", "content": question})
        before = snapshot_counters(self.session, self.router)
        started = time.monotonic()
        # §P4 loop-probe wall-clock budget, env-overridable; see the stream
        # consumer's guard for why it aborts rather than waits.
        turn_budget_s = min(timeout, float(os.environ.get("TURN_BUDGET_S", "900")))
        import urllib.parse

        query = (
            f"?model={urllib.parse.quote(self.model_override, '')}" if self.model_override else ""
        )
        stream = _consume_workspace_stream(
            self.session,
            self.router,
            self.workspace,
            self.messages,
            started=started,
            turn_budget_s=turn_budget_s,
            timeout=timeout,
            query=query,
        )
        wall = round(time.monotonic() - started, 2)
        after = snapshot_counters(self.session, self.router)
        deltas = counter_delta(before, after)
        content = "".join(stream["content_parts"])
        record: dict[str, Any] = {
            "question": question,
            "answer": content,
            "system_text_sha256": self.system_text_sha256,
            "preset_params": self.preset["params"],
            "preset_tool_ids": self.preset.get("meta", {}).get("toolIds", []),
            "reasoning_chars": len("".join(stream["reasoning_parts"])),
            "wall_s": wall,
            "turn_budget_s": turn_budget_s,
            "turn_budget_exceeded": stream["budget_exceeded"],
            "first_token_s": (
                round(stream["first_token_s"], 2) if stream["first_token_s"] is not None else None
            ),
            "finish_reason": stream["finish_reason"],
            "http_status": stream["http_status"],
            "route_header": stream["route_header"],
            "served_model": (
                stream["route_header"].split(";")[2]
                if stream["route_header"].count(";") >= 2
                else ""
            ),
            "tool_calls": deltas["tools"],
            "tool_errors": deltas["tool_errors"],
            "pipeline_errors": deltas["pipeline_errors"],
            "usage_hops": stream["usage_hops"],
            "prompt_tokens_high_water": (
                max((h["prompt_tokens"] for h in stream["usage_hops"]), default=0)
            ),
            "prompt_tokens_final_hop": (
                stream["usage_hops"][-1]["prompt_tokens"] if stream["usage_hops"] else 0
            ),
            "input_tokens_all_hops": sum(deltas["input"].values()),
            "output_tokens_all_hops": sum(deltas["output"].values()),
            "error": stream["error"],
        }
        if "compliance" in self.workspace:
            from scripts.compliance.truth.served_turn import capture

            record["serving"] = capture(
                self.session,
                self.router,
                stream.get("correlation_id", ""),
                stream["route_header"],
                record["prompt_tokens_high_water"] if stream["usage_hops"] else None,
                headers={"Authorization": f"Bearer {_api_key()}"},
            )
            if record["serving"].get("served_model"):
                record["served_model"] = record["serving"]["served_model"]
            record["declared_build"] = self.model_override or None
            record["build_matches_declaration"] = (
                record["served_model"] == self.model_override if self.model_override else None
            )
            record["tool_outputs"] = stream.get("tool_outputs", [])
            from collections import Counter

            record["tool_calls_from_counters"] = record["tool_calls"]
            if stream.get("tool_audit_seen"):
                record["tool_calls"] = dict(Counter(t["tool"] for t in record["tool_outputs"]))
            elif record["serving"].get("trace"):
                record["tool_calls"] = dict(
                    Counter(
                        event["tool"]
                        for event in record["serving"]["trace"].get("spans", [])
                        if event.get("name") == "tool.completed"
                    )
                )
            record["tool_outputs_status"] = (
                "captured"
                if stream.get("tool_audit_seen")
                else "unavailable"
                if record["tool_calls"]
                else "no tools called"
            )
        if content:
            self.messages.append({"role": "assistant", "content": content})
        return record


def check_workspace_cell(case: dict[str, Any], record: dict[str, Any]) -> list[dict[str, Any]]:
    """The deterministic checks for one workspace turn.

    Missing input FAILS rather than reading as zero — exactly how a guard
    passed on an HTTP 500 last campaign. An answer text with no length and no
    error is a zero-length measurement, not a short answer.
    """
    rows: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: Any = "") -> None:
        rows.append({"assertion": name, "ok": bool(ok), "detail": detail})

    served = record.get("served_model", "")
    answer = str(record.get("answer", "") or "")
    # Exact per-turn measurement: the last hop's usage chunk counts the whole
    # thread plus every tool result of this turn, with the server's own
    # tokenizer. The counter deltas are the cross-check (per-worker registries
    # make them a lower bound, never the number of record).
    input_tokens = float(
        record.get("prompt_tokens_high_water") or record.get("input_tokens_all_hops") or 0
    )
    tool_calls = record.get("tool_calls") or {}

    # Missing measurement = failure, never zero.
    if record.get("http_status") != 200:
        add("http_200", False, record.get("error") or f"status {record.get('http_status')}")
    else:
        add("http_200", True, "")

    # One turn inside the product's own time bar — a candidate that cannot
    # finish a turn fails here rather than wedging the shared runner.
    add(
        "turn_within_budget",
        not record.get("turn_budget_exceeded"),
        {
            "wall_s": record.get("wall_s"),
            "budget_s": record.get("turn_budget_s"),
            "error": record.get("error", ""),
        },
    )

    add("answer_nonempty", bool(answer.strip()), len(answer))

    add(
        "prompt_tokens_measured",
        input_tokens > 0,
        {
            "high_water": record.get("prompt_tokens_high_water"),
            "final_hop": record.get("prompt_tokens_final_hop"),
            "hops_seen": len(record.get("usage_hops") or []),
        },
    )

    # Use the measured serving window; model names do not establish the
    # context actually applied by the backend. Missing measurements fail.
    applied_ctx = (record.get("serving") or {}).get("serving_window")
    add(
        "applied_window_known_and_not_exceeded",
        applied_ctx is not None and input_tokens < applied_ctx,
        {"served_model": served, "applied_ctx": applied_ctx, "input_tokens": input_tokens},
    )

    minimum_calls = int(case.get("tool_calls_min") or 0)
    made = sum(tool_calls.values())
    add(f"tool_calls>={minimum_calls}", made >= minimum_calls, tool_calls)

    # Every cited id resolves — post-hoc on the transcript, the one
    # deterministic check the task keeps from P6.4.
    from portal.modules.compliance.core.repository import Repository
    from scripts.compliance.truth.citation_integrity import integrity

    repo = Repository()
    try:
        result = integrity(
            repo,
            answer,
            question=str(record.get("question") or ""),
            tool_outputs=record.get("tool_outputs"),
        )
    finally:
        repo.close()
    # P5: a missing section id is no longer a failure — quote-grounded answers
    # with zero ids are legitimate; fabrication and ungrounded lines are the
    # failure surface now.
    if result["lines"]:
        detail: Any = (
            result["fabricated_tokens"]
            or (result["ungrounded_lines"] if not result["grounded"] else None)
            or f"all {result['n_claims']} claim(s) ground"
        )
        add(
            "cited_ids_resolve",
            not result["fabricated_tokens"] and result["grounded"],
            detail,
        )
    else:
        add("cited_ids_resolve", False, "no citation in the answer")
    return rows


# ── the runner ──────────────────────────────────────────────────────────────


def environment(base_url: str) -> dict[str, Any]:
    from live.wfe.compliance_preflight import free_memory_mb

    def get(path: str) -> Any:
        try:
            with httpx.Client(timeout=10) as client:
                return client.get(f"http://localhost:11434{path}").json()
        except Exception as exc:  # noqa: BLE001 - recorded, never fatal
            return {"error": str(exc)}

    return {
        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "ollama_version": (get("/api/version") or {}).get("version"),
        "ollama_ps": (get("/api/ps") or {}).get("models"),
        "free_memory_mb": free_memory_mb(),
        "mcp_base_url": base_url,
    }


#: The deployed reading workspace's own request name. The incumbent's live
#: reference request was captured with it, so a seat that resolves to that
#: workspace keeps it — the row's Pipeline-side request must diff clean against
#: the reference (MODEL_SEAT_PROCESS §4).
_READING_ALIAS = "compliance-reading"
_READING_WORKSPACE = "auto-compliance::reading"
#: The reading conversation lane and its machine-seat twin. The twin
#: (`compliance-mapping`) is a top-level workspace carrying the same model_hint,
#: and a top-level hint keeps first-match priority over a variant's, so resolving
#: the incumbent's tag lands there — a seat with no persona and no tools. The
#: harness must drive the conversation lane, never the twin.
_READING_WORKSPACES = {_READING_WORKSPACE, "compliance-mapping"}


def workspace_for_seat(seat: str) -> str:
    """The Pipeline workspace a seat addresses, as the request's ``model`` string.

    A seat that names a variant (``auto-compliance::reading-qwen38``) is driven
    on that variant, so a candidate arm is measured on its own model, window and
    sampling; the incumbent's tag resolves to the reading workspace and keeps the
    deployed alias, so its request is byte-identical to the captured reference.
    """
    from portal.platform.inference.model_addressing import workspace_id_for_model

    if "::" in seat:
        return seat
    resolved = workspace_id_for_model(seat)
    return _READING_ALIAS if resolved in _READING_WORKSPACES else resolved


def config_workspace_for_seat(seat: str) -> str:
    """The ``config/portal.yaml`` key of the workspace a seat is served by.

    The request name above is an alias, and the tag's first-match resolution is
    the machine twin; neither is a key in the config's ``workspaces`` map, so the
    prompt a cell was served has to be read from the conversation lane itself.
    """
    workspace = workspace_for_seat(seat)
    return _READING_WORKSPACE if workspace == _READING_ALIAS else workspace


def _run_workspace_cell(
    client: httpx.Client,
    case: dict[str, Any],
    record: dict[str, Any],
    threads: dict[str, WorkspaceThread],
) -> None:
    """One turn of the deployed conversation, checked, into ``record``.

    One thread per case-group, carried across cells in manifest order: the
    first four §P6 cases are TURNS of one conversation, and the transcript is
    the whole point of measuring here.
    """
    thread_key = f"{record['seat']}::{record['thread']}::{record['run_index']}"
    record["workspace"] = workspace_for_seat(str(record["seat"]))
    thread = threads.get(thread_key)
    if thread is None:
        thread = WorkspaceThread(client, record["workspace"], router_base_url())
        threads[thread_key] = thread
    question = f"For {case['ref']}: {str(case['question']).strip()}"
    turn = thread.turn(question)
    record["turn"] = turn
    record["thread_length_messages"] = len(thread.messages)
    record["served_model"] = turn.get("served_model", "")
    checks = check_workspace_cell(case, turn)
    record["guard"] = []
    record["checks"] = checks
    record["passed"] = all(c["ok"] for c in checks)


def _campaign_inputs(seat: str) -> dict[str, str]:
    """The identity a cell's result is valid FOR: the seat and the LIVE sha of
    the workspace prompt it will be served.

    WINDOW_AND_SEAT_V1 near miss (documented in the report): a rerun of the
    campaign silently RESUMED every cell from disk — the resume key carried no
    notion of what the cell was run WITH, so a new prompt version produced
    byte-identical 'results' from the old run and nearly entered the report as
    evidence for the revision. A cell may only resume when its recorded
    campaign inputs match the live ones; anything else re-runs.
    """
    import hashlib

    try:
        import yaml as _yaml

        from portal.platform.inference.config import effective_workspace

        portal = _yaml.safe_load((REPO / "config/portal.yaml").read_text())
        ws_prompt = str(
            effective_workspace(
                portal.get("workspaces") or {}, config_workspace_for_seat(seat)
            ).get("system_prompt_append", "")
        )
        prompt_sha = hashlib.sha256(ws_prompt.encode()).hexdigest()[:12] if ws_prompt else ""
    except Exception:  # noqa: BLE001 - an unreadable prompt sha must never pass a resume check
        prompt_sha = "unreadable"
    return {"seat": seat, "workspace_prompt_sha": prompt_sha}


def run_cell(
    client: httpx.Client,
    base_url: str,
    case: dict[str, Any],
    seat: str,
    adapter: str,
    run_index: int,
    out_dir: Path,
    threads: dict[str, WorkspaceThread] | None = None,
) -> dict[str, Any]:
    name = f"{adapter}__{_slug(seat)}__{case['id']}__run{run_index}"
    path = out_dir / f"{name}.json"
    exit_path = out_dir / f"{name}.exit"
    if exit_path.is_file() and path.is_file():
        cached: dict[str, Any] = json.loads(path.read_text())
        if cached.get("campaign_inputs") == _campaign_inputs(seat):
            cached["resumed"] = True
            return cached
        # Stale cell: it was run against a different seat or prompt. Fall
        # through and re-run it — a resume across a config change is how a
        # revision 'passes' without ever executing (the near miss).

    before = environment(base_url)
    record: dict[str, Any] = {
        "cell": name,
        "adapter": adapter,
        "seat": seat,
        "case": case["id"],
        "ref": case["ref"],
        "thread": str(case.get("thread", case["id"])),
        "campaign_inputs": _campaign_inputs(seat),
        "question": str(case["question"]).strip(),
        "run_index": run_index,
        "environment_before": before,
    }
    try:
        if adapter == "workspace":
            _run_workspace_cell(client, case, record, threads if threads is not None else {})
        elif adapter == "legacy":
            payload = adapter_legacy(client, base_url, case, seat)
            record["payload"] = payload
            record["comparable"] = legacy_comparable(payload)
            record["checks"] = []
            record["guard"] = []
            # `honest-BLOCKED` is an answer, not a crash: the legacy path
            # refuses when the asset scope is undeclared, and that refusal is
            # exactly the kind of thing the comparison exists to surface.
            outcome = payload.get("result") or {}
            record["passed"] = not outcome.get("error")
            record["legacy_status"] = outcome.get("status") or payload.get("last_status", {}).get(
                "status"
            )
        else:
            payload = adapter_reader(client, base_url, case, seat)
            record["payload"] = payload
            record["prompt_version"] = payload.get("prompt_version")
            record["prompt_sha"] = payload.get("prompt_sha")
            record["applied_settings"] = payload.get("applied_settings")
            record["context_fit"] = payload.get("context_fit")
            record["thinking_chars"] = payload.get("thinking_chars")
            record["latency"] = payload.get("latency")
            record["closure_receipt"] = payload.get("closure_receipt")
            record["citations"] = resolve_sides(
                list((payload.get("verification") or {}).get("citations") or []),
                population_sides(str(case["ref"])),
            )
            record["comparable"] = {
                "requirements_covered": [str(case["ref"])],
                "section_ids": sorted(
                    {str(c["cited_ref"]) for c in record["citations"] if c.get("resolved")}
                ),
                "row_count": 0,
            }
            guard = truncation_guard(payload)
            record["guard"] = guard
            record["checks"] = check_case(case, payload) if all(g["ok"] for g in guard) else []
            record["passed"] = all(g["ok"] for g in guard) and all(
                c["ok"] for c in record["checks"]
            )
    except Exception as exc:  # noqa: BLE001 - a transport failure is a recorded result
        record["error"] = f"{type(exc).__name__}: {exc}"
        record["passed"] = False

    record["environment_after"] = environment(base_url)
    record["failed_assertions"] = [
        row["assertion"]
        for row in [*record.get("guard", []), *record.get("checks", [])]
        if not row["ok"]
    ]
    path.write_text(json.dumps(record, indent=1, default=str))
    exit_path.write_text("0\n" if record["passed"] else "1\n")
    return record


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-")


def write_status(out_dir: Path, rev: str, rows: list[dict[str, Any]]) -> None:
    (out_dir / "status.json").write_text(
        json.dumps(
            {
                "git_head": rev,
                "dirty_paths": len(
                    subprocess.check_output(
                        ["git", "-C", str(REPO), "status", "--porcelain"], text=True
                    ).splitlines()
                ),
                "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "cells": [
                    {
                        "cell": r["cell"],
                        "passed": r.get("passed"),
                        "failed_assertions": r.get("failed_assertions", []),
                        "error": r.get("error", ""),
                    }
                    for r in rows
                ],
            },
            indent=1,
        )
    )


#: §P6.1: RISK ORDER, not alphabetical and not manifest order. `parent` first —
#: it exposes window limits and ran twelfth last campaign. Thread members stay
#: adjacent so a thread is a thread. `either_or` and `no_operator_side` have
#: never run in any campaign, and they run BEFORE anything already proven.
RISK_ORDER = ["parent", "choice", "interval", "read_check", "either_or", "no_operator_side"]


def _write_manifest(
    out_dir: Path,
    rev: str,
    cases: list[dict[str, Any]],
    seats: list[str],
    adapters: list[str],
    runs: int,
    base_url: str,
    meta: dict[str, Any],
) -> None:
    # The workspace prompt's LIVE sha, from the serving config itself — the
    # declared version string is what a person writes in a report; the sha is
    # what makes it checkable. Recorded on the manifest so every acceptance
    # row of this campaign has a before and an after.
    prompt_sha = ""
    try:
        import hashlib

        import yaml as _yaml

        from portal.platform.inference.config import effective_workspace

        portal = _yaml.safe_load((REPO / "config/portal.yaml").read_text())
        ws_prompt = str(
            effective_workspace(
                portal.get("workspaces") or {},
                config_workspace_for_seat(seats[0] if seats else _READING_ALIAS),
            ).get("system_prompt_append", "")
        )
        prompt_sha = hashlib.sha256(ws_prompt.encode()).hexdigest()[:12] if ws_prompt else ""
    except Exception:  # noqa: BLE001 - a missing sha is recorded as empty, never fatal
        prompt_sha = ""
    (out_dir / "manifest.json").write_text(
        json.dumps(
            {
                "git_head": rev,
                "risk_order": RISK_ORDER,
                "cases": [c["id"] for c in cases],
                "threads": {str(c["id"]): str(c.get("thread", c["id"])) for c in cases},
                "seats": seats,
                "adapters": adapters,
                "runs": runs,
                "mcp_base_url": base_url,
                "router_base_url": router_base_url(),
                "prompt_version": meta.get("workspace_prompt_version", ""),
                "workspace_prompt_sha_live": prompt_sha,
                "case_meta": meta,
            },
            indent=1,
        )
    )


def _acquire_campaign_lock() -> bool:
    """One worker at a time: a second live suite invalidates both, and the
    machine cannot hold two 27B seats without evicting one mid-run."""
    if LOCK.exists():
        owner = LOCK.read_text().strip()
        try:
            os.kill(int(owner), 0)
        except (ValueError, ProcessLookupError):
            LOCK.unlink(missing_ok=True)
        else:
            print(f"ABORT: acceptance worker already running (pid {owner})")
            return False
    LOCK.write_text(str(os.getpid()))
    return True


def _preflight(seats: list[str], adapters: list[str], out_dir: Path) -> int:
    if adapters == ["workspace"]:
        from live.wfe.compliance_preflight import pin_v2

        pin = pin_v2(seats)
        for seat in pin["seats"]:
            reasons = []
            if not seat.get("workspace"):
                reasons.append("the seat resolves to no Pipeline workspace")
            if not seat.get("declared_context_limit"):
                reasons.append("the Pipeline workspace has no declared context limit")
            route = (seat.get("serving_route") or {}).get("route") or []
            if not route:
                reasons.append("the seat has no serving route")
            reasons.extend(
                f"the {hop.get('engine')} template for {hop.get('served_model')} is unreadable"
                for hop in route
                if not hop.get("template")
            )
            seat["go"] = not reasons
            seat["no_go_reasons"] = reasons
    else:
        from live.wfe.compliance_preflight import run

        pin = run(seats)
    (out_dir / "preflight.json").write_text(json.dumps(pin, indent=1, default=str))
    blocked = [seat for seat in pin["seats"] if not seat["go"]]
    for seat in blocked:
        print(f"NO-GO  {seat['seat']}: {'; '.join(seat['no_go_reasons'])}")
    if blocked:
        print("honest-BLOCKED: §P0.6 go/no-go failed; no case was run")
        return 3
    return 0


def main() -> int:
    from portal.modules.compliance.core.runtime_config import reading_seat

    parser = argparse.ArgumentParser()
    parser.add_argument("--seat", action="append", default=[])
    parser.add_argument("--case", action="append", default=[])
    parser.add_argument(
        "--adapter", action="append", default=[], choices=["workspace", "reader", "legacy"]
    )
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--http-timeout", type=float, default=5400.0)
    parser.add_argument("--out", default="")
    parser.add_argument(
        "--no-preflight",
        action="store_true",
        help="skip the §P0 seat pin (for a smoke run against an already-pinned seat)",
    )
    args = parser.parse_args()

    # One worker at a time: a second live suite invalidates both, and the
    # machine cannot hold two 27B seats without evicting one mid-run.
    if not _acquire_campaign_lock():
        return 2

    try:
        manifest = yaml.safe_load(CASES_PATH.read_text())
        cases = [c for c in manifest["cases"] if not args.case or c["id"] in args.case]
        # Risk order, restricted to what survived the --case filter.
        rank = {cid: i for i, cid in enumerate(RISK_ORDER)}
        cases.sort(key=lambda c: rank.get(str(c["id"]), len(rank)))
        seats = args.seat or [reading_seat()]
        adapters = args.adapter or ["workspace"]
        rev = subprocess.check_output(
            ["git", "-C", str(REPO), "rev-parse", "HEAD"], text=True
        ).strip()
        out_dir = Path(args.out) if args.out else ACCEPTANCE_ROOT / rev
        out_dir.mkdir(parents=True, exist_ok=True)
        base_url = mcp_base_url()

        _write_manifest(out_dir, rev, cases, seats, adapters, args.runs, base_url, manifest["meta"])

        # Pin the actual answer path before the first case; a NO-GO runs no case.
        if not args.no_preflight and (code := _preflight(seats, adapters, out_dir)):
            return code

        rows: list[dict[str, Any]] = []
        with httpx.Client(timeout=args.http_timeout) as client:
            for adapter in adapters:
                for seat in seats:
                    threads: dict[str, WorkspaceThread] = {}
                    for case in cases:
                        for index in range(1, args.runs + 1):
                            record = run_cell(
                                client, base_url, case, seat, adapter, index, out_dir, threads
                            )
                            rows.append(record)
                            mark = "PASS" if record.get("passed") else "FAIL"
                            print(
                                f"{mark}  {record['cell']}  "
                                f"{record.get('failed_assertions') or record.get('error', '')}",
                                flush=True,
                            )
                            write_status(out_dir, rev, rows)
        print(f"\nartifacts: {out_dir}")
        return 0 if all(r.get("passed") for r in rows) else 1
    finally:
        LOCK.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
