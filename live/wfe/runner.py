#!/usr/bin/env python3
"""WFE fitness runner — real-use evaluation of a model IN its workspace/persona
context with tools exposed: multi-turn, tool-executing, objectively checked.

Repairs in this revision (each was a false-result generator):
  - /v1 returns tool-call arguments as a JSON STRING; the previous runner
    splatted it as **kwargs, so EVERY tool call on the default endpoint failed
    with "ERROR: bad args". Arguments are now normalised at the boundary,
    matching portal/platform/inference/router/tools.py.
  - tool result messages carry tool_call_id + name, as production does.
  - sandboxes are per (task, repeat); the previous runner shared one directory
    across every task and every arm, so later runs inherited earlier work.
  - persona resolution is deterministic and recorded (auto-coding has 40
    personas bound to it; first-glob-wins made the measured prompt arbitrary).
  - token/latency economics and finish_reason are captured, not discarded.
  - `think` is resolved and SENT the way production sends it (the workspace's
    explicit bool, else nothing; a raw --model arm uses the card). On /v1 the
    suppressing direction goes as `reasoning_effort: "none"`: a top-level
    `think` is silently DROPPED there (measured 2026-09-12, Ollama 0.33.2), and
    believing otherwise is what invalidated wfe_full_20260911's creative lane.
  - the preflight verdict gates only on the arms the campaign uses (v1 reach,
    v1 tool contract, stream parity). A format:json incompatibility (gpt-oss)
    is a note, not a block — the campaign runs zero strict-JSON tasks.
  - every request is STREAMED on the wire and a stall (no bytes for STALL_S),
    not a total-time cap, aborts the turn — a slow-but-progressing model keeps
    its work; a wedged backend is caught in minutes, not hours.

Usage:
  uv run python -m live.wfe.runner --workspace tools-specialist \\
      --suite live/wfe/suites/coding.jsonl --sandbox /tmp/wfe/coding
  uv run python -m live.wfe.runner --model <tag> --preflight
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import datetime as dt
import hashlib
import importlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import yaml

from live.wfe.checkers import CheckContext, CheckResult, apply_checkers, expect_tools_verdict
from live.wfe.prompt_surface import harness_note, production_tool_names
from live.wfe.realuse_paths import stage_upload_tree
from live.wfe.schema import Economics, Outcome, ResultRow, env_fingerprint, sha12
from live.wfe.upload_fidelity import (
    apply_turn_prefix,
    attach_request_attachments,
    row_instrument,
    stamp_upload_delivery,
    turn_injection,
    user_text,
)
from portal.platform.inference import model_cards as _model_cards
from portal.platform.inference.config import effective_workspace
from portal.platform.inference.ollama_native import to_native_request
from portal.platform.inference.omlx_auth import omlx_headers
from portal.platform.inference.router.text_tool_calls import salvage_text_tool_calls
from portal.platform.inference.router.thinking import NO_ANSWER_MESSAGE
from portal.platform.inference.router.trace import StreamMeasurement, normalize_engine_timings
from portal.platform.mcp_host.eval_scope import unmount_workspace_path

logger = logging.getLogger(__name__)
REPO = Path(__file__).resolve().parents[2]
_card_registry = _model_cards.card_registry
_key_in_tag = _model_cards._key_in_tag
_norm_key = _model_cards._norm_key
card_entry = _model_cards.card_entry
card_sampling = _model_cards.card_sampling
OLLAMA = os.environ.get("WFE_OLLAMA_URL", "http://localhost:11434").rstrip("/")
#: The chat engine under test. Default is production (Ollama). Set
#: WFE_ENGINE=<name> and WFE_CHAT_BASE_URL=<base> to point the campaign at any
#: OpenAI-compatible engine (oMLX, mlx-serve, Rapid-MLX, vllm-mlx, mlx_lm.server)
#: for an engine head-to-head. Model management (/api/ps, eviction, tags) stays on
#: Ollama either way: in engine mode draining Ollama frees the memory the other
#: engine needs, and the other engine's own load/unload is the operator's job.
#:
#: WFE_ENGINE=pipeline is the production path and the one seat A/Bs use: every
#: request goes to the Portal pipeline (:9099) under the WORKSPACE id, exactly as
#: Open WebUI sends it, and the pipeline applies seat sampling, think, the prompt
#: append, routing and tool-call recovery itself. Only an arm's explicit override
#: is sent. Direct engine modes stay for raw model/engine probes.
ENGINE = os.environ.get("WFE_ENGINE", "ollama")
PIPELINE = "http://localhost:9099"
CHAT_BASE = os.environ.get(
    "WFE_CHAT_BASE_URL", PIPELINE if ENGINE == "pipeline" else OLLAMA
).rstrip("/")
#: /api/chat exists only on Ollama; elsewhere the native-endpoint probes run on /v1.
NATIVE_ENDPOINT = "api" if ENGINE == "ollama" else "v1"
RESULTS = REPO / "tests" / "wfe" / "results"

HARNESS_DEFAULTS = {"endpoint": "v1", "stream": False, "think": "default", "format": "none"}

#: A timeout is the enemy of a slow-but-progressing model: a large model under
#: memory pressure can legitimately take many minutes per turn, and a blind
#: wall-clock deadline throws that work away. The runner therefore streams every
#: request on the wire and watches for a STALL — no bytes for STALL_S — rather
#: than a total-time cap. Real progress (tokens arriving) resets the clock and is
#: logged so a human tailing a multi-day sweep can see the model is alive.
#:
#: 600s is sized for the worst case in the fleet: a 70+GB model doing prompt-eval
#: over a 256k-token context before its first output token, on a machine that is
#: swapping. The single-call hard ceiling is still the task's remaining --budget-s
#: (default 1800s), so a genuinely wedged backend cannot run forever.
STALL_S = int(os.environ.get("WFE_STALL_S", "600"))
_PROGRESS_EVERY_S = 30


class StreamStalledError(RuntimeError):
    """The backend accepted the request but produced no output for STALL_S, or
    blew a generous hard ceiling. Attributed to the model (too slow for real
    work in its lane), never to the harness."""


_NETWORK_OK: bool | None = None


def network_ok(probe: str = "https://raw.githubusercontent.com") -> bool:
    """One cached reachability probe for the public internet. A `requires_network`
    task on a machine with no outbound route is a BLOCKED instrument outcome, not
    a model FAIL — without this check http_get errors on every call and a
    fetch-grounded checker scores the model 0 for the harness's problem."""
    global _NETWORK_OK
    if _NETWORK_OK is None:
        try:
            urllib.request.urlopen(probe, timeout=5)
            _NETWORK_OK = True
        except Exception:
            _NETWORK_OK = False
    return _NETWORK_OK


def _fn(name: str, desc: str, props: dict, required: list[str] | None = None) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": desc,
            "parameters": {"type": "object", "properties": props, "required": required or []},
        },
    }


#: One entry per tool. The previous list declared file_write TWICE (7 entries,
#: 6 unique names) alongside a stale TOOLS_AVAILABLE constant that omitted it.
TOOL_SCHEMAS = [
    _fn(
        "file_read",
        "Read a text file. Args: path (str, relative).",
        {"path": {"type": "string"}},
        ["path"],
    ),
    _fn(
        "file_list",
        "List files under a directory. Args: path (str, default '.').",
        {"path": {"type": "string"}},
    ),
    _fn(
        "repo_search",
        "Regex search across the sandbox and the repository. Args: pattern (str), path (str, optional).",
        {"pattern": {"type": "string"}, "path": {"type": "string"}},
        ["pattern"],
    ),
    _fn(
        "pytest_run",
        "Run pytest in the task sandbox. Args: args (str, default '').",
        {"args": {"type": "string"}},
    ),
    _fn(
        "file_write",
        "Write a text file inside the task sandbox. Args: path (str), content (str).",
        {"path": {"type": "string"}, "content": {"type": "string"}},
        ["path", "content"],
    ),
    _fn(
        "http_get",
        "GET a URL, return the first 4000 chars of text. Args: url (str).",
        {"url": {"type": "string"}},
        ["url"],
    ),
]
TOOL_NAMES = [t["function"]["name"] for t in TOOL_SCHEMAS]
#: The descriptions a repo_read: false task sees — the tool must not promise a
#: repository it will not search.
SANDBOX_ONLY_SCHEMAS = {
    "repo_search": _fn(
        "repo_search",
        "Regex search across the files in your working directory. Args: pattern (str), path (str, optional).",
        {"pattern": {"type": "string"}, "path": {"type": "string"}},
        ["pattern"],
    ),
}


REPO_DENY_PREFIXES = ("live/wfe/", "tests/compliance_probe/", "live/benchmarks/results/")


#: Production mounts the user's files at /workspace (uploads under
#: /workspace/uploads) and personas say so (general-deep). The harness seeds those
#: files at the sandbox root, so an absolute /workspace path must land there —
#: otherwise the model is told where its files are and every read ERRORs
#: (general-deep res-ollama-ctx, laguna code-kv in wfe_prompt_surface_seat_20261012).
def _unmount(path: str) -> str:
    return unmount_workspace_path(path)


def _repo_denied(rel: str) -> bool:
    rel = rel.replace("\\", "/").lstrip("./")
    return any(rel.startswith(prefix) for prefix in REPO_DENY_PREFIXES)


class Sandbox:
    """Root for all file tools. Writes are confined to the sandbox; reads may
    fall back to the repository (read-only) so in-repo tasks are possible.
    Checkers never use this resolver — they resolve sandbox-only, because a repo
    fallback let a checker be satisfied by a file the model never wrote."""

    def __init__(self, root: Path, allow_repo_read: bool = True, proxy: dict | None = None):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.allow_repo_read = allow_repo_read
        #: Production-surface tools the eval scope does not serve, answered by the harness
        #: (eval_mode.proxy_tools) instead of "unknown tool" — empty in sandbox mode.
        self.proxy = proxy or {}

    @staticmethod
    def _under(child: Path, parent: Path) -> bool:
        return child == parent or parent in child.parents

    def _resolve(self, path: str, write: bool = False) -> Path | None:
        """Resolve a tool path. Writes are sandbox-only. Reads prefer a sandbox
        file when one exists, then fall back to the repository — the previous
        version only fell back when the path ESCAPED the sandbox, so
        file_read('README.md') on an in-repo research task never reached the
        repo and repo_search('.', ...) searched an empty directory."""
        path = _unmount(path)
        sp = (self.root / path).resolve()
        in_sandbox = self._under(sp, self.root)
        if write:
            return sp if in_sandbox else None
        if in_sandbox and sp.exists():
            return sp
        if self.allow_repo_read:
            rp = (REPO / path).resolve()
            if (
                self._under(rp, REPO)
                and rp.exists()
                and not _repo_denied(str(rp.relative_to(REPO)))
            ):
                return rp
        return sp if in_sandbox else None

    def file_read(self, path: str = ".") -> str:
        f = self._resolve(path)
        if f is None or not f.is_file():
            return f"ERROR: cannot read {path}"
        return f.read_text(errors="ignore")[:20000]

    def file_list(self, path: str = ".") -> str:
        # No empty-sandbox -> repo-root fallback: a code task's sandbox is
        # legitimately empty, and dumping the whole repo tree into the context
        # (hundreds of entries) is noise the model then has to reason past. A
        # research task lists a real repo subpath (`file_list('docs')`), which
        # _resolve reaches, or uses repo_search.
        d = self._resolve(path)
        if d is None or not d.is_dir():
            return f"ERROR: cannot list {path}"
        if d == REPO or REPO in d.parents:  # never rglob deep into the repo
            return "\n".join(sorted(p.name for p in d.iterdir() if not p.name.startswith(".")))
        return "\n".join(str(x.relative_to(d)) for x in sorted(d.rglob("*"))[:200])

    def _grep_sandbox(self, pattern: str, root: Path) -> str:
        """grep a sandbox directory or one file (-H keeps the file name on a
        single-file search). Paths are shown relative to the sandbox root, so
        they can be passed straight back to file_read."""
        try:
            return subprocess.run(
                ["grep", "-rEnIH", "--exclude-dir=__pycache__", "--", pattern, str(root)],
                capture_output=True,
                text=True,
                timeout=15,
            ).stdout.replace(str(self.root) + "/", "")
        except Exception as e:  # pragma: no cover - defensive
            return f"ERROR: {e}\n"

    def _grep_repo(self, pattern: str, pathspec: str = ".") -> str:
        """`git grep` over TRACKED files only — fast, and .venv / worktrees /
        node_modules / build artifacts are excluded for free. A plain `grep -r`
        over the repo root walks .claude/worktrees/*/.venv and times out."""
        try:
            r = subprocess.run(
                [
                    "git",
                    "-C",
                    str(REPO),
                    "grep",
                    "-nEI",
                    "--no-color",
                    "-e",
                    pattern,
                    "--",
                    pathspec,
                    *(f":(exclude){prefix.rstrip('/')}" for prefix in REPO_DENY_PREFIXES),
                ],
                capture_output=True,
                text=True,
                timeout=20,
            )
            return r.stdout
        except Exception as e:  # pragma: no cover - defensive
            return f"ERROR: {e}\n"

    def repo_search(self, pattern: str = "", path: str = "") -> str:
        """Regex search across the sandbox AND the repository (its stated
        contract). The previous version only added the repo when `path` was
        empty or escaped the sandbox, so `path='.'` — which the model naturally
        passes for "here" — resolved to the sandbox root and excluded the repo.

        A `path` scopes the search to that file or directory. It used to fall
        back to the whole sandbox whenever `path` was a FILE, so
        repo_search(pattern, 'some/file.json') answered with an unrelated
        packet.json hit and the model re-issued the same call up to 12 times
        (comp-p6j-14, wfe_prompt_surface_seat_20261012). A path that does not
        exist is an error, never a silent widening."""
        if not str(pattern).strip():
            return "ERROR: pattern required"
        chunks: list[str] = []
        if path and _unmount(path) not in (".", "./"):
            t = self._resolve(path)
            if t is None or not t.exists():
                return f"ERROR: no such file or directory: {path}"
            if self._under(t, self.root):
                chunks.append(self._grep_sandbox(pattern, t))
            else:
                # A repo path goes through git grep so the deny list holds:
                # grep -r on REPO/tests would reach live/wfe/suites.
                chunks.append(self._grep_repo(pattern, str(t.relative_to(REPO))))
        else:
            chunks.append(self._grep_sandbox(pattern, self.root))
            if self.allow_repo_read:
                chunks.append(self._grep_repo(pattern))
        body = "\n".join(c for c in chunks if c.strip())
        return (body or "(no matches)")[:8000]

    def pytest_run(self, args: str = "") -> str:
        try:
            r = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    "-q",
                    "-p",
                    "no:cacheprovider",
                    "--import-mode=importlib",
                    *(args.split() if args else []),
                ],
                capture_output=True,
                text=True,
                timeout=180,
                cwd=str(self.root),
            )
            return (r.stdout + r.stderr)[:8000]
        except Exception as e:
            return f"ERROR: {e}"

    def file_write(self, path: str = "", content: str = "") -> str:
        if not str(path).strip():
            return "ERROR: path required"
        f = self._resolve(path, write=True)
        if f is None:
            return f"ERROR: {path} outside sandbox"
        if f.is_dir() or f == self.root:
            return f"ERROR: {path} is a directory"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(content)
        return f"wrote {len(content)} chars to {path}"

    def file_write_bytes(self, path: str, data: bytes) -> None:
        """A binary fixture (seed_b64), confined like file_write."""
        f = self._resolve(path, write=True)
        if f is None or f.is_dir() or f == self.root:
            raise ValueError(f"{path} outside sandbox")
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)

    def http_get(self, url: str = "") -> str:
        if not str(url).startswith("http"):
            return "ERROR: url required"
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                return r.read(200000).decode(errors="ignore")[:4000]
        except Exception as e:
            return f"ERROR: {e}"

    def dispatch(self, name: str, args: dict) -> str:
        tools = {
            "file_read": self.file_read,
            "file_list": self.file_list,
            "repo_search": self.repo_search,
            "pytest_run": self.pytest_run,
            "file_write": self.file_write,
            "http_get": self.http_get,
        }
        fn = tools.get(name)
        if fn is None:
            if name in self.proxy:
                return self.proxy[name](args)
            # Name the offered surface so a wrong-tool call can recover instead of looping.
            avail = ", ".join(sorted(tools))
            return f"ERROR: unknown tool {name}. Available tools: {avail}. Use one of these."
        try:
            return fn(**args)
        except TypeError as e:
            return f"ERROR: bad args for {name}: {e}"
        except Exception as e:
            # A model emitting a hostile or malformed argument must produce a
            # recorded tool ERROR the model can recover from, not abort the run
            # into HARNESS_ERROR. Dimension 13/14 depend on this distinction.
            return f"ERROR: {name} failed: {type(e).__name__}: {e}"


def _unwrap_tool_name_envelope(parsed: dict) -> dict:
    """Some models (command-r confirmed via WFE 2026-09-11) emit tool-call
    arguments wrapped as {"tool_name": ..., "parameters": {...}} instead of
    flat kwargs. Mirrors portal/platform/inference/router/tools.py."""
    if set(parsed) <= {"tool_name", "parameters"} and isinstance(parsed.get("parameters"), dict):
        return parsed["parameters"]
    return parsed


def normalize_tool_args(raw) -> tuple[dict, str | None]:
    """/api/chat returns a dict; /v1 returns a JSON string (OpenAI contract).
    Mirrors portal/platform/inference/router/tools.py:189."""
    if raw is None or raw == "":
        return {}, None
    if isinstance(raw, dict):
        return _unwrap_tool_name_envelope(raw), None
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as e:
            return {}, f"invalid JSON arguments: {e}"
        if not isinstance(parsed, dict):
            return {}, f"arguments decoded to {type(parsed).__name__}, expected object"
        return _unwrap_tool_name_envelope(parsed), None
    return {}, f"unsupported arguments type {type(raw).__name__}"


def think_policy(tag: str, registry: dict | None = None) -> str:
    hit = card_entry(tag, registry)
    if hit:
        pol = (hit[1].get("harness_policy") or {}).get("think")
        if pol:
            return pol
    return "default"


def format_json_policy(tag: str, registry: dict | None = None) -> bool | None:
    """Card ground truth for the strict-JSON arm: harness_policy.format_json_safe.

    Returns True/False when the card records it, None when the model has no card
    entry or the field is absent. The gpt-oss card records this False — a
    harmony/template conflict makes `format:json` return empty or degenerate
    content — and preflight reconciles that claim against live behaviour rather
    than trusting either side."""
    hit = card_entry(tag, registry)
    if hit:
        pol = (hit[1].get("harness_policy") or {}).get("format_json_safe")
        if isinstance(pol, bool):
            return pol
    return None


def _is_json_object(text: str) -> bool:
    """True iff `text` parses to a JSON object. The strict-JSON arm asks for
    exactly `{"ok": true}`; anything that will not `json.loads` to a dict is
    degenerate output, not a passing response — which is the other half of the
    'empty/degenerate' breakage the gpt-oss card records."""
    try:
        return isinstance(json.loads((text or "").strip()), dict)
    except (json.JSONDecodeError, ValueError):
        return False


def _mk_msg(content: list, tool_parts: dict) -> dict:
    msg = {"role": "assistant", "content": "".join(content)}
    if tool_parts:
        msg["tool_calls"] = [
            {
                "id": s.get("id") or f"call_{i}",
                "type": "function",
                "function": {
                    "name": s["function"]["name"],
                    "arguments": s["function"]["arguments"],
                },
            }
            for i, (_, s) in enumerate(sorted(tool_parts.items()))
        ]
    return msg


def _iter_lines_with_stall(resp, stall_s: int, hard_s: int, tag: str):
    """Yield response lines, aborting on a stall rather than on total time.

    The socket carries a stall_s read timeout, so a readline that blocks longer
    than that means the backend has gone quiet — raise StreamStalledError. As long as
    bytes keep arriving the only ceiling is hard_s (minutes of headroom over the
    slowest plausible real turn), and progress is logged every _PROGRESS_EVERY_S.
    """
    t0 = time.monotonic()
    last_log = t0
    seen = 0
    while True:
        try:
            line = resp.readline()
        except TimeoutError as e:
            raise StreamStalledError(
                f"{tag}: no output for {stall_s}s after {seen} bytes / "
                f"{int(time.monotonic() - t0)}s — backend stalled"
            ) from e
        if not line:
            return
        seen += len(line)
        now = time.monotonic()
        if now - t0 > hard_s:
            raise StreamStalledError(
                f"{tag}: exceeded {hard_s}s hard ceiling ({seen} bytes) — abandoning turn"
            )
        if now - last_log >= _PROGRESS_EVERY_S:
            print(
                f"    … {tag}: streaming, {seen} bytes, {int(now - t0)}s elapsed",
                file=sys.stderr,
                flush=True,
            )
            last_log = now
        yield line


def _parse_stream_api(lines) -> dict:
    content, thinking, tool_parts, done_reason, raw = [], [], {}, None, {}
    timing = StreamMeasurement()
    for line in lines:
        line = line.strip()
        if not line:
            continue
        obj = json.loads(line)
        timing.observe(obj)
        if obj.get("error"):
            raise RuntimeError(f"engine error mid-stream: {obj['error']}")
        msg = obj.get("message") or {}
        if msg.get("content"):
            content.append(msg["content"])
        if msg.get("thinking"):
            thinking.append(msg["thinking"])
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function", {}) or {}
            idx = fn.get("index", len(tool_parts)) or 0
            slot = tool_parts.setdefault(
                idx, {"id": tc.get("id") or "", "function": {"name": "", "arguments": ""}}
            )
            slot["function"]["name"] += fn.get("name") or ""
            a = fn.get("arguments")
            slot["function"]["arguments"] += a if isinstance(a, str) else json.dumps(a or {})
        if obj.get("done"):
            done_reason = obj.get("done_reason")
            raw = obj
    out_msg = _mk_msg(content, tool_parts)
    if thinking:
        out_msg["reasoning"] = "".join(thinking)
    return {
        "message": out_msg,
        "done_reason": done_reason,
        "_raw": raw,
        "portal_timings": normalize_engine_timings(raw, timing.result()),
    }


def _parse_stream_v1(lines) -> dict:
    content, reasoning, tool_parts, finish, usage = [], [], {}, None, {}
    audit: list[dict] = []
    timing = StreamMeasurement()
    for line in lines:
        line = line.strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            break
        obj = json.loads(data)
        timing.observe(obj)
        if obj.get("type") == "exec_audit":
            audit.extend(obj.get("tool_calls") or [])
            continue
        if obj.get("error"):
            # The pipeline reports a backend timeout/507/connection failure as an
            # error frame. Read as an empty delta it became an empty "answer"
            # scored against the model.
            raise RuntimeError(f"engine error mid-stream: {obj['error']}")
        if obj.get("usage"):
            usage = obj["usage"]
        choice = (obj.get("choices") or [{}])[0]
        finish = choice.get("finish_reason") or finish
        delta = choice.get("delta") or {}
        if delta.get("content"):
            content.append(delta["content"])
        # Reasoning models (granite4.x, deepseek-r1, ...) stream <think> content
        # in a separate field on /v1. Capturing it is the difference between a
        # debug record that shows "reasoned for 4096 tokens and never answered"
        # and one that shows an inexplicable empty response.
        r = delta.get("reasoning_content") or delta.get("reasoning")
        if r:
            reasoning.append(r)
        for tc in delta.get("tool_calls") or []:
            idx = tc.get("index", 0) or 0
            slot = tool_parts.setdefault(
                idx, {"id": tc.get("id") or "", "function": {"name": "", "arguments": ""}}
            )
            if tc.get("id"):
                slot["id"] = tc["id"]
            fn = tc.get("function", {}) or {}
            slot["function"]["name"] += fn.get("name") or ""
            slot["function"]["arguments"] += fn.get("arguments") or ""
    msg = _mk_msg(content, tool_parts)
    if reasoning:
        msg["reasoning"] = "".join(reasoning)
    if audit:
        msg["_exec_audit"] = audit
    return {
        "message": msg,
        "finish_reason": finish,
        "usage": usage,
        "portal_timings": normalize_engine_timings(timing.engine_data, timing.result()),
    }


def _v1_think_fields(think: str) -> dict:
    """The /v1 think control for the engine under test.

    CORRECTED 2026-09-12. /v1/chat/completions does not honour a top-level
    `think` bool — measured on Ollama 0.33.2 against qwen3.5-abliterated:9b,
    Qwen3.8-27B-Uncensored and Huihui-Qwen3.6-35B-A3B, a `think:false` over /v1
    is byte-for-byte identical to sending nothing. That is what produced
    wfe_full_20260911's creative lane: 14 rows burned the whole token budget on
    reasoning and returned EMPTY content, then scored as model FAILures
    (`0/9 = 0.00`). `reasoning_effort: "none"` is the form Ollama's /v1 actually
    honours. Only the suppressing direction is sent — any other tier 400s on a
    model without the thinking capability, and thinking is already the default
    for one that has it.

    Non-Ollama engines (MLX servers) take the chat template's own switch,
    `chat_template_kwargs.enable_thinking`, and may reject Ollama's fields.
    """
    if think not in ("true", "false"):
        return {}
    if ENGINE != "ollama":
        return {"chat_template_kwargs": {"enable_thinking": think == "true"}}
    return {"think": think == "true"} | ({"reasoning_effort": "none"} if think == "false" else {})


def _apply_ollama_thinking_budget(payload: dict, model: str, budget) -> None:
    if budget is None:
        return
    level = _model_cards.card_thinking_level(model, budget)
    if level is not None and "think" not in payload:
        payload["think"] = level
    else:
        logger.debug("Ignoring undocumented Ollama thinking_budget=%r for model=%s", budget, model)


#: Every sampling key the workspace resolves is sent. Until 2026-09-24 only
#: temperature/top_p/seed were, so top_k, min_p, repeat_penalty and
#: presence_penalty never reached the model; llama-server and MTPLX default to no
#: repetition penalty, so their arms ran without the workspace's loop guard.
SAMPLING_KEYS = (
    "temperature",
    "top_p",
    "top_k",
    "min_p",
    "repeat_penalty",
    "presence_penalty",
    "seed",
)

#: Which sampling keys each engine APPLIES — measured 2026-09-25 (Ollama 0.34.2
#: on gemma4 + qwen3-vl; oMLX 0.6.4 on Qwen3.5-9B) with extreme values: top_k=1 /
#: min_p=1 / top_p=0.001 collapse 3 seeds to 1 output when honoured, a penalty
#: of 2.0 changes a temperature-0 output when honoured.
#:   Ollama: served natively (see _build_payload), so everything reaches the
#:     sampler — which ignores presence_penalty (no effect even on /api/chat).
#:     Over /v1 top_k/min_p/repeat_penalty/options were silently dropped.
#:   oMLX: everything, with repeat_penalty sent as `repetition_penalty`.
#: scripts/engine_contract_check.py re-proves this table against production's
#: request builders on every engine version change.
#: A key outside an engine's set would run as a no-op, so the campaign refuses
#: an override that depends on one (campaign.py).
DELIVERABLE_KEYS = {
    # presence_penalty: a no-op in Ollama's sampler through 0.34.x; applied since
    # 0.35.0 (engine_contract_check, now a required delivery).
    "ollama": frozenset(SAMPLING_KEYS),
    "omlx": frozenset(SAMPLING_KEYS),
    "pipeline": frozenset(SAMPLING_KEYS),
}


def undeliverable_keys(sampling: dict, engine: str | None = None) -> list[str]:
    """Sampling keys in `sampling` that `engine`'s /v1 will silently drop. An
    engine not in the measured table is assumed to honour everything."""
    ok = DELIVERABLE_KEYS.get(engine or ENGINE)
    if ok is None:
        return []
    return sorted(k for k in sampling if k in SAMPLING_KEYS and k not in ok)


def _build_v1(
    model: str, messages: list[dict], fmt: str, sampling: dict, think: str, wire_stream: bool
) -> dict:
    """The OpenAI-shaped body, exactly as production would send it."""
    payload = {
        "model": model,
        "messages": messages,
        "stream": wire_stream,
        "max_tokens": int(sampling.pop("max_tokens", 2048)),
    }
    if wire_stream:
        payload["stream_options"] = {"include_usage": True}
    for k in SAMPLING_KEYS:
        if sampling.get(k) is not None:
            payload[k] = sampling[k]
    if sampling.get("thinking_budget") is not None:
        payload["thinking_budget"] = int(sampling["thinking_budget"])
    if ENGINE != "ollama" and "repeat_penalty" in payload:
        # MLX servers (oMLX, mlx_lm, vllm-mlx) name it repetition_penalty and
        # ignore repeat_penalty; llama-server takes repeat_penalty. Sending
        # both reaches either — production maps it the same way for oMLX
        # (router/validation.py `_inject_omlx_options`).
        payload["repetition_penalty"] = payload["repeat_penalty"]
    if fmt == "json":
        payload["response_format"] = {"type": "json_object"}
    payload |= _v1_think_fields(think)
    if ENGINE == "ollama":
        _apply_ollama_thinking_budget(
            model=model, payload=payload, budget=payload.pop("thinking_budget", None)
        )
    return payload


def _build_payload(
    model: str,
    messages: list[dict],
    h: dict,
    sampling: dict,
    schemas: list | None,
    think: str,
    wire_stream: bool = True,
    attachments: list | None = None,
) -> tuple[str, dict, list[str]]:
    """Assemble the request actually put on the wire. Split out of chat() so
    the wire contracts stay legible and independently testable.

    `wire_stream` is how the bytes come off the socket, which the stall watchdog
    needs — it is independent of the harness `stream` dimension (that only marks
    which logical mode a preflight arm is exercising). Default True: streaming is
    the only way to tell a slow model from a wedged one.

    The "v1" endpoint on Ollama is served natively: production answers Ollama
    backends from /api/chat through ollama_native.OllamaNativeTransport, because
    /v1 drops top_k, min_p, repeat_penalty and `options` (and forces
    temperature/top_p to 1.0 when absent). The harness applies the SAME
    translation, so an arm is measured exactly as production serves it."""
    endpoint, fmt = h["endpoint"], h.get("format", "none")
    if ENGINE == "pipeline":
        return _build_pipeline(
            model,
            messages,
            fmt,
            sampling,
            schemas,
            think,
            wire_stream,
            h.get("pipeline_model"),
            h.get("pipeline_eval"),
            attachments,
            h.get("pipeline_backend"),
        )
    if endpoint == "v1":
        payload = _build_v1(model, messages, fmt, sampling, think, wire_stream)
        if schemas:
            payload["tools"] = schemas
        if ENGINE == "ollama":
            return f"{OLLAMA}/api/chat", to_native_request(payload, _ollama_can_think(model)), []
        return f"{CHAT_BASE}/v1/chat/completions", payload, []
    options = {"num_predict": int(sampling.pop("max_tokens", 2048))}
    for k in SAMPLING_KEYS:
        if sampling.get(k) is not None:
            options[k] = sampling[k]
    payload = {"model": model, "messages": messages, "stream": wire_stream, "options": options}
    if fmt == "json":
        payload["format"] = "json"
    if think in ("true", "false"):
        payload["think"] = think == "true"
    if ENGINE == "ollama":
        _apply_ollama_thinking_budget(model, payload, sampling.get("thinking_budget"))
    if schemas:
        payload["tools"] = schemas
    return f"{OLLAMA}/api/chat", payload, []


def _apply_request_tools(payload: dict, schemas: list | None, eval_scope: dict | None) -> None:
    """Client schemas when present. Empty allow is client-owned; a real allowlist stays dispatched."""
    if schemas:
        payload["tools"] = schemas
        # Empty allow: harness toolset, client-owned. A real allowlist stays on the pipeline.
        if not (eval_scope or {}).get("allow"):
            payload["portal_client_tools_only"] = True
        return
    if not eval_scope:
        # No tools asked for (preflights, probes): say so. Without the flag the pipeline
        # attaches the workspace's own production tools, so a "reply ready" probe could
        # create files, query data or write notes. Production tool mode carries a scope.
        payload["portal_no_tools"] = True


def _build_pipeline(
    workspace: str,
    messages: list[dict],
    fmt: str,
    sampling: dict,
    schemas: list | None,
    think: str,
    wire_stream: bool,
    model_override: str | None = None,
    eval_scope: dict | None = None,
    attachments: list | None = None,
    backend_override: str | None = None,
) -> tuple[str, dict, list[str]]:
    """The body Open WebUI would send the pipeline for `workspace`, plus only
    the arm's explicit overrides. A caller-supplied max_tokens applies only when
    the arm explicitly overrides its cap. `model_override` (the arm)
    goes out as production's ?model= (preinject._resolve_model_override);
    `backend_override` (the arm's `backend` pin) goes out as `portal_backend`,
    the same eval-override surface as `portal_eval` — without it the routing
    ladder, not the arm, picks which declared backend serves a shared tag."""
    payload: dict = {"model": workspace, "messages": messages, "stream": wire_stream}
    if wire_stream:
        # Per-turn usage is how a silent context truncation is detected.
        payload["stream_options"] = {"include_usage": True}
    for k in SAMPLING_KEYS:
        if sampling.get(k) is not None:
            payload[k] = sampling[k]
    if sampling.get("max_tokens") is not None:
        payload["max_tokens"] = int(sampling["max_tokens"])
    if sampling.get("thinking_budget") is not None:
        payload["thinking_budget"] = int(sampling["thinking_budget"])
    if "repeat_penalty" in payload:
        # The pipeline fills an oMLX seat's `repetition_penalty` by setdefault,
        # so an override must name it too or the seat value wins there.
        payload["repetition_penalty"] = payload["repeat_penalty"]
    if think in ("true", "false"):
        # `think` reaches Ollama seats (native adapter), chat_template_kwargs
        # reaches oMLX seats; the pipeline keeps a caller's value on both.
        payload["think"] = think == "true"
        payload["chat_template_kwargs"] = {"enable_thinking": think == "true"}
    if fmt == "json":
        payload["response_format"] = {"type": "json_object"}
    _apply_request_tools(payload, schemas, eval_scope)
    # The inlet filter's forwarded field: production OWUI pops `files` before this hop.
    attach_request_attachments(payload, attachments)
    if eval_scope:  # production tool mode: the workspace's own tools, scoped (eval_mode)
        payload["portal_eval"] = eval_scope
        # The pipeline dispatches these tools, so the client never sees a call. exec_audit
        # makes it report each call's tool, arguments and output: the row's own trace.
        payload["exec_audit"] = True
    if backend_override:
        payload["portal_backend"] = backend_override
    url = f"{CHAT_BASE}/v1/chat/completions"
    if model_override:
        url += "?" + urllib.parse.urlencode({"model": model_override})
    return url, payload, []


def pipeline_served(correlation_id: str) -> dict:
    """The backend, model and applied options (sampling, output limit, think) the
    pipeline actually used for one request, from its per-request trace
    (validation.py records `options_applied`). Empty when the trace is unavailable."""
    req = urllib.request.Request(
        f"{CHAT_BASE}/v1/trace/{correlation_id}", headers=_pipeline_headers()
    )
    with contextlib.suppress(Exception), urllib.request.urlopen(req, timeout=10) as r:
        rec = json.load(r)
        out = {"backend": rec.get("backend"), "model": rec.get("model")}
        if rec.get("options_applied"):
            out["options"] = rec["options_applied"]
        if rec.get("portal_timings"):
            out["portal_timings"] = rec["portal_timings"]
        return out
    return {}


def _pipeline_headers() -> dict:
    key = os.environ.get("PIPELINE_API_KEY", "")
    return {"Authorization": f"Bearer {key}"} if key else {}


_CAN_THINK: dict[str, bool] = {}


def _ollama_can_think(model: str) -> bool:
    """Whether Ollama reports the thinking capability for `model` (cached). The
    native API rejects `think` either way on a model without it."""
    if model not in _CAN_THINK:
        try:
            req = urllib.request.Request(
                f"{OLLAMA}/api/show",
                data=json.dumps({"model": model}).encode(),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=30) as r:
                _CAN_THINK[model] = "thinking" in (json.load(r).get("capabilities") or [])
        except Exception:
            return False
    return _CAN_THINK[model]


def _econ_from_usage(u: dict) -> Economics:
    return Economics(
        prompt_tokens=u.get("prompt_tokens"),
        completion_tokens=u.get("completion_tokens"),
        total_tokens=u.get("total_tokens")
        or ((u.get("prompt_tokens") or 0) + (u.get("completion_tokens") or 0))
        or None,
    )


def _timing_value(key: str, value):
    """A timing field the row can do arithmetic on, else None: a malformed value (once a
    redacted "<redacted>" count) must cost the row its timing, never the row itself."""
    if key == "timing_source":
        return value if value in ("engine", "measured") else None
    if key == "split_source":
        return value if value in ("engine", "deltas", "chars") else None
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _econ_from_timings(timings: dict) -> Economics:
    return Economics(
        **{
            key: _timing_value(key, timings.get(key))
            for key in (
                "prefill_s",
                "ttft_s",
                "reasoning_tokens",
                "reasoning_deltas",
                "answer_deltas",
                "reasoning_chars",
                "answer_chars",
                "reasoning_s",
                "answer_tokens",
                "answer_s",
                "answer_tps",
                "tool_s",
                "total_s",
                "timing_source",
                "split_source",
            )
        }
    )


def _read_stream(endpoint: str, lines) -> tuple[dict, str | None, Economics]:
    """Decode a streamed response into (message, finish_reason, economics).
    Economics come from the usage chunk (/v1, stream_options.include_usage) or
    the final done object (/api/chat) — the pre-repair runner discarded both."""
    if endpoint == "v1":
        out = _parse_stream_v1(line.decode() for line in lines)
        econ = _econ_from_usage(out.get("usage") or {})
        timing_econ = _econ_from_timings(out.get("portal_timings") or {})
        for key in timing_econ.timing_dict():
            setattr(econ, key, getattr(timing_econ, key))
        return out["message"], out.get("finish_reason"), econ
    out = _parse_stream_api(line.decode() for line in lines)
    raw = out.get("_raw") or {}
    total = (raw.get("prompt_eval_count") or 0) + (raw.get("eval_count") or 0)
    return (
        out["message"],
        out.get("done_reason"),
        Economics(
            prompt_tokens=raw.get("prompt_eval_count"),
            completion_tokens=raw.get("eval_count"),
            total_tokens=total or None,
            load_ms=int((raw.get("load_duration") or 0) / 1e6) or None,
            **{k: _timing_value(k, v) for k, v in (out.get("portal_timings") or {}).items()},
        ),
    )


def _read_response(endpoint: str, r) -> tuple[dict, str | None, Economics]:
    """Decode a NON-streamed response. Only the preflight parity arm asks for
    this; every other path streams so the stall watchdog has a pulse to watch."""
    if endpoint == "v1":
        body = json.load(r)
        choice = (body.get("choices") or [{}])[0]
        timing_econ = _econ_from_timings(normalize_engine_timings(body))
        econ = _econ_from_usage(body.get("usage") or {})
        for key in timing_econ.timing_dict():
            setattr(econ, key, getattr(timing_econ, key))
        return (
            choice.get("message") or {"role": "assistant", "content": ""},
            choice.get("finish_reason"),
            econ,
        )
    raw = json.load(r)
    total = (raw.get("prompt_eval_count") or 0) + (raw.get("eval_count") or 0)
    return (
        raw.get("message") or {"role": "assistant", "content": ""},
        raw.get("done_reason"),
        Economics(
            prompt_tokens=raw.get("prompt_eval_count"),
            completion_tokens=raw.get("eval_count"),
            total_tokens=total or None,
            load_ms=int((raw.get("load_duration") or 0) / 1e6) or None,
            **normalize_engine_timings(raw),
        ),
    )


@contextlib.contextmanager
def _traced_errors(cid: str):
    """Give a failed request its correlation id (R2-22, root-cause doc)."""
    try:
        yield
    except Exception as e:
        e.correlation_id = cid
        raise


def chat(
    model: str,
    messages: list[dict],
    tools: bool = True,
    harness: dict | None = None,
    sampling: dict | None = None,
    timeout: int = 600,
    tool_schemas: list | None = None,
    attachments: list | None = None,
) -> dict:
    """One completion under explicit harness dimensions.
    Returns {message, finish_reason, economics, harness_caveats, resolved_think}.

    The wire is streamed unless the harness sets `wire_stream: False` (the
    preflight parity arm). `timeout` is the STALL threshold — no bytes for that
    long aborts with StreamStalledError — not a total-time cap; a model that keeps
    emitting tokens runs to a generous hard ceiling. This is deliberate: a large
    model under memory pressure is slow, not broken, and a blind deadline would
    discard real work and mislabel the model."""
    h = {**HARNESS_DEFAULTS, **(harness or {})}
    wire_stream = h.get("wire_stream", True)
    think = h["think"]
    if think == "default":
        think = think_policy(model)
    schemas = TOOL_SCHEMAS if tool_schemas is None else tool_schemas
    url, payload, caveats = _build_payload(
        model,
        messages,
        h,
        dict(sampling or {}),
        schemas if tools else None,
        think,
        wire_stream,
        attachments,
    )
    # `timeout` is the caller's remaining budget for this one call. The stall
    # threshold is the smaller of STALL_S and that budget; the hard ceiling for
    # a single call IS that budget, so a task never overruns its wall budget
    # even though no individual generation is cut off while tokens still flow.
    # The wire protocol actually spoken — an Ollama "v1" arm is served natively.
    wire = "api" if url.endswith("/api/chat") else "v1"
    hard_s = max(30, int(timeout))
    stall_s = min(STALL_S, hard_s)
    t0 = time.monotonic()
    headers = {"Content-Type": "application/json"}
    cid = ""
    if ENGINE == "pipeline":
        cid = f"wfe-{os.urandom(6).hex()}"
        headers |= _pipeline_headers() | {"X-Correlation-ID": cid}
    elif ENGINE == "omlx":
        headers |= omlx_headers()
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers)
    with _traced_errors(cid):
        try:
            with urllib.request.urlopen(req, timeout=stall_s) as r:
                if wire_stream:
                    lines = _iter_lines_with_stall(r, stall_s, hard_s, model)
                    msg, finish, econ = _read_stream(wire, lines)
                else:
                    msg, finish, econ = _read_response(wire, r)
        except TimeoutError as e:
            raise StreamStalledError(f"{model}: no response headers for {stall_s}s ({e})") from e
        except urllib.error.HTTPError as e:
            # The status line alone ("HTTP Error 400: Bad Request") cannot tell a
            # context overflow from a malformed request; the engine's body can.
            body = ""
            with contextlib.suppress(Exception):
                body = e.read().decode(errors="ignore")[:500]
            raise RuntimeError(f"HTTP {e.code} from {url}: {body or e.reason}") from e
    elapsed = time.monotonic() - t0
    econ.wall_s = round(elapsed, 2)
    if econ.total_s is None:
        econ.total_s = round(elapsed, 6)
        econ.timing_source = econ.timing_source or "measured"
    served = pipeline_served(cid) if cid else {}
    trace_timings = served.get("portal_timings") or {}
    if trace_timings:
        for key, value in trace_timings.items():
            if hasattr(econ, key):
                setattr(econ, key, value)
    return {
        "message": msg,
        "finish_reason": finish,
        "economics": econ,
        "harness_caveats": caveats,
        "resolved_think": think,
        "served": served,
    }


def _tool_probe(model: str, endpoint: str, think: str = "default") -> dict:
    """Live tool-call probe: does the model emit a call, and do its arguments
    decode to an object under THIS endpoint's contract? This is the check that
    would have caught the v1 string-arguments defect before a campaign."""
    try:
        r = chat(
            model,
            [
                {
                    "role": "user",
                    "content": "List the files in the current directory using the file_list tool.",
                }
            ],
            tools=True,
            harness={"endpoint": endpoint, "think": think},
            sampling={"temperature": 0.0, "seed": 7, "max_tokens": 256},
            timeout=180,
        )
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}
    calls = (r.get("message") or {}).get("tool_calls") or []
    if not calls:
        return {"emitted_call": False, "parsed_ok": False, "note": "no tool call emitted"}
    raw = (calls[0].get("function") or {}).get("arguments")
    args, err = normalize_tool_args(raw)
    return {
        "emitted_call": True,
        "parsed_ok": err is None,
        "arg_type": type(raw).__name__,
        "error": err,
    }


def _strict_json_note(sj: dict, card_json_safe: bool | None) -> str | None:
    """Diagnostic only — NEVER a verdict gate. The campaign harness sets
    format:none, so a format:json incompatibility affects zero campaign tasks;
    blocking a whole arm over it (the gpt-oss case) refused a working model.
    A suite that actually needs strict JSON can add its own gate."""
    if sj.get("error"):
        return f"strict-json probe errored: {sj['error']}"
    content = sj.get("content") or ""
    ok = bool(content) and _is_json_object(content)
    if not ok:
        kind = "empty" if not content else "degenerate (not a JSON object)"
        why = (
            "confirmed against the model card (format_json_safe: false)"
            if card_json_safe is False
            else "not predicted by the card — card ground truth owed (WFE-0.6)"
        )
        return (
            f"format:json returns {kind} content — {why}; this model cannot serve "
            f"strict-JSON tasks (the campaign runs none). Observed: {content[:60]!r}"
        )
    if card_json_safe is False:
        return (
            f"card records format_json_safe: false but format:json returned clean JSON "
            f"({content[:40]!r}) — card may be stale, re-verify"
        )
    return None


def _preflight_findings(out: dict, ns: dict, st: dict) -> list[str]:
    """A REVIEW verdict blocks the whole arm, so only the arms the CAMPAIGN
    actually uses gate it: the v1 production path, its tool contract, and
    stream/non-stream parity. Endpoint-native quirks (strict JSON, api-vs-v1
    text differences) are recorded as notes, not gates."""
    f: list[str] = []
    if out["v1"].get("error"):
        f.append("v1 endpoint unreachable — the production path cannot be measured")
    if ns.get("error") or st.get("error"):
        f.append("stream/non-stream arm errored")
    elif ns.get("content") != st.get("content"):
        f.append(
            f"stream parity mismatch at temperature 0: ns={ns.get('content', '')[:40]!r} "
            f"st={st.get('content', '')[:40]!r}"
        )
    tp = out["v1_tools"]
    if tp.get("error"):
        f.append(f"tool probe failed on v1: {tp['error']}")
    elif not tp.get("parsed_ok"):
        f.append("v1 tool-call arguments did not decode to an object")
    return f


def preflight_harness(model: str) -> dict:
    """Harness self-test. Deterministic (temperature 0, fixed seed) so stream
    parity is signal not sampling noise. Every probe runs at the model card's
    resolved think policy — forcing think:false on a model whose card says
    think:true (gpt-oss) fights the model and is not how any workspace runs it.
    """
    tp = think_policy(model)
    out: dict = {
        "model": model,
        "resolved_think_policy": tp,
        "card_format_json_safe": format_json_policy(model),
        "notes": [],
    }
    msgs = [{"role": "user", "content": "Reply with exactly: OK"}]
    det = {"temperature": 0.0, "seed": 7, "max_tokens": 64}

    def _run(harness, messages=None):
        try:
            r = chat(
                model,
                messages or msgs,
                tools=False,
                harness=harness,
                sampling=dict(det),
                timeout=180,
            )
            return {
                "content": ((r.get("message") or {}).get("content") or "").strip(),
                "finish_reason": r.get("finish_reason"),
                "caveats": r.get("harness_caveats") or [],
            }
        except Exception as e:
            return {"error": f"{type(e).__name__}: {e}"}

    json_msgs = [
        {"role": "system", "content": 'Reply with exactly {"ok": true} and nothing else.'},
        {"role": "user", "content": "go"},
    ]
    out["api_native"] = _run({"endpoint": NATIVE_ENDPOINT, "think": tp})
    out["api_strict_json"] = _run(
        {"endpoint": NATIVE_ENDPOINT, "think": tp, "format": "json"}, json_msgs
    )
    ns = _run({"endpoint": NATIVE_ENDPOINT, "think": tp, "wire_stream": False})
    st = _run({"endpoint": NATIVE_ENDPOINT, "think": tp, "wire_stream": True})
    out["stream_nonstream"] = {"ns": ns, "stream": st}
    out["v1"] = _run({"endpoint": "v1", "think": tp})
    out["v1_tools"] = _tool_probe(model, "v1", tp)

    note = _strict_json_note(out["api_strict_json"], out["card_format_json_safe"])
    if note:
        out["notes"].append(note)
    findings = _preflight_findings(out, ns, st)
    out["stream_parity"] = "MISMATCH" if any("parity" in x for x in findings) else "OK"
    out["findings"] = findings
    out["verdict"] = "OK" if not findings else "REVIEW"
    return out


def resolve_persona(
    ws_id: str,
    override: str | None = None,
    persona_map: dict | None = None,
) -> tuple[str | None, str]:
    """Deterministic persona selection, recorded in every result row. auto-coding
    has 40 personas bound to it and auto-security 10; the previous
    first-glob-wins scan made the measured system prompt arbitrary and
    machine-dependent."""
    from portal.platform.inference.config import load_persona_map

    personas = persona_map or load_persona_map(include_bench=True)
    candidates = [
        (slug, persona.system_prompt)
        for slug, persona in personas.items()
        if persona.workspace_model == ws_id and persona.system_prompt
    ]
    candidates.sort(key=lambda c: c[0])
    if override:
        for slug, sp in candidates:
            if slug == override:
                return slug, sp
        raise SystemExit(f"persona '{override}' not bound to workspace {ws_id}")
    if candidates:
        return candidates[0]
    return None, ""


def _workspace_thinking_budget(ws: dict) -> int | None:
    budget = ws.get("thinking_budget")
    return int(budget) if budget is not None else None


def workspace_context(ws_id: str, persona: str | None = None) -> dict:
    """`ws_id` may name a variant as `workspace::variant`, the synthetic id
    production uses (router/preinject.py `_resolve_workspace_variant`): the
    variant's keys shallow-override the base workspace's."""
    from portal.platform.inference.config import load_bench_workspaces_raw, load_persona_map

    portal = yaml.safe_load((REPO / "config/portal.yaml").read_text()) or {}
    workspaces = {**(portal.get("workspaces") or {}), **load_bench_workspaces_raw(REPO)}
    portal["workspaces"] = workspaces
    personas = load_persona_map(include_bench=True)
    base_id = ws_id.partition("::")[0]
    ws = effective_workspace(workspaces, ws_id)
    # The seat is what a user gets by selecting the WORKSPACE in Open WebUI: its
    # preset's params.system, which sync-config renders from
    # `owui_system_prompt`. Until 2026-10-13 the harness measured the
    # alphabetically-first persona bound to the workspace instead (auto-coding:
    # `agenticheavy` of 40; auto-compliance: `cippolicywriter`; 10 of 11
    # workloads), and invented "<description> Perform the user's task
    # faithfully." where production sends no system prompt at all. A persona is
    # measured only when one is asked for by slug.
    if persona:
        slug, sp = resolve_persona(base_id, persona, personas)
    else:
        slug, sp = None, ws.get("owui_system_prompt") or ""
    # Production appends this to the system message on every request
    # (router/preinject.py `_inject_system_prompt_append`). Until 2026-09-24 WFE
    # never did, so auto-coding / auto-compliance / auto-documents /
    # auto-general-uncensored were measured without their appended instructions.
    sp_base = sp
    sp += ws.get("system_prompt_append") or ""
    declared = list(ws.get("tools") or [])
    surface = [t for t in TOOL_NAMES if t in declared] or TOOL_NAMES
    note = harness_note(sp, surface, production_tool_names(portal))
    sp += note

    # Extended-thinking control (Qwen3/DeepSeek/GLM/gpt-oss/granite4.x). Production
    # (router/validation.py) resolves the sampling block from `think_profiles`
    # when the workspace sets `think`, then sends `think` on the request. The
    # campaign must do the same or a `think: false` workspace is measured with
    # the model's reasoning left on — which reasons past the token budget and
    # never answers (granite4.2), or a `think: true` model is under-reasoned.
    ws_think = ws.get("think")
    tp = ws.get("think_profiles") or {}
    profile = (
        tp.get("thinking" if ws_think else "instruct") if (tp and ws_think is not None) else {}
    )

    _keys = ("temperature", "top_p", "top_k", "min_p", "repeat_penalty", "presence_penalty")
    sampling = {}
    for k in _keys:
        val = profile.get(k, ws.get(k)) if isinstance(profile, dict) else ws.get(k)
        if val is not None:
            sampling[k] = val
    if ws.get("predict_limit"):
        sampling["max_tokens"] = int(ws["predict_limit"])
    if (budget := _workspace_thinking_budget(ws)) is not None:
        sampling["thinking_budget"] = budget

    return {
        "model": ws.get("model_hint"),
        "system_prompt": sp,
        # What Open WebUI sends; the pipeline adds the append itself.
        "system_prompt_base": sp_base,
        "system_prompt_pipeline": sp_base + note,
        "system_prompt_append": ws.get("system_prompt_append") or "",
        "persona_slug": slug,
        "persona_candidates": sum(p.workspace_model == base_id for p in personas.values()),
        "declared_tools": declared,
        "tool_surface": surface,
        "tool_surface_proxy": sorted(surface) != sorted(declared),
        "harness_note": bool(note),
        "context_limit": ws.get("context_limit"),
        "predict_limit": ws.get("predict_limit"),
        "module": ws.get("module"),
        "sampling": sampling,
        "pinned_seed": ws.get("seed"),
        "declared_temperature": sampling.get("temperature"),
        "think": ws_think,  # explicit workspace bool, or None
    }


_PROMPT_TOO_LONG = (
    "exceeds the available context size",
    "prompt too long",
    "context length",
    "maximum context",
)


def _is_malformed_tool_call(e: Exception) -> bool:
    """The engine refused the model's own tool-call output (oMLX `invalid_tool_call`)."""
    text = str(e)
    return "invalid_tool_call" in text or "unrecoverable tool call" in text


def _is_prompt_too_long(exc: BaseException) -> bool:
    """An engine's loud refusal of an over-window prompt (llama.cpp runner, oMLX)."""
    text = str(exc).lower()
    return "http 400" in text and any(m in text for m in _PROMPT_TOO_LONG)


def context_overflow(transcript: list, context_limit: int | None) -> str | None:
    """Whether the engine silently cut this conversation, from per-turn usage.

    Ollama does not error on overflow: a prompt longer than num_ctx is cut to
    about half the window keeping only the first few tokens ("truncating input
    prompt ... keep=5" — the system prompt and the task go first; measured
    2026-10-15: a ~20k prompt on a ctx8k tag reported 4099), and a generation
    that fills the window is context-shifted by half. Both were in its log
    during WFE campaigns (wfe_full_20260911: granite4.1:8b-ctx8k, Nex ctx16k,
    Qwen3.6-abliterated ctx8k) and no row recorded them. Both cuts happen only
    at window pressure, and per-turn usage is the pipeline tool loop's LAST
    hop — it carries that turn's reasoning and tool results, which the next
    turn's request legitimately drops (the client sees only the final answer)
    — so a prompt can shrink far below the window without any truncation
    (realuse_s8_20261030f ru-v1-052 r0: last hops 544 -> 1047, then 581 ->
    864; engine log truncated=0 throughout, which the old any-shrink rule
    flagged). A shrink therefore counts only when the previous turn sat near
    the window and the count collapsed below it; a turn whose prompt + output
    reaches the window was cut too; and a turn whose message text runs to more
    than 8 characters per reported prompt token was cut on its first overflow
    (real text is 3–6 chars/token, and the tool schemas only add tokens)."""
    for t in transcript:
        if t.get("context_overflow"):
            return f"turn {t.get('turn')}: {t['context_overflow']}"
    turns = [t for t in transcript if t.get("prompt_tokens")]
    prev = 0
    for t in turns:
        p, c = int(t["prompt_tokens"]), int(t.get("completion_tokens") or 0)
        sent = int(t.get("sent_chars") or 0)
        if sent > 4000 and sent / p > 8:
            return (
                f"turn {t.get('turn')}: {sent} chars sent but only {p} prompt tokens "
                "reported (engine truncation)"
            )
        if context_limit and prev >= context_limit * 3 // 4 and p <= context_limit * 5 // 8:
            return (
                f"turn {t.get('turn')}: prompt shrank {prev} -> {p} of a "
                f"{context_limit}-token window (engine truncation)"
            )
        if context_limit and p + c >= context_limit - 8:
            return (
                f"turn {t.get('turn')}: prompt {p} + output {c} reached the "
                f"{context_limit}-token window"
            )
        prev = p
    return None


def _audited_calls(msg: dict) -> list[dict]:
    """The calls the pipeline dispatched in production tool mode (its exec_audit event),
    in the harness's tool_log shape, so tool_grounded grades the row's own trace."""
    out = []
    for a in msg.pop("_exec_audit", None) or []:
        args, _ = normalize_tool_args(a.get("arguments"))
        text = str(a.get("output") or "")
        out.append(
            {
                "name": a.get("tool") or "",
                "args": args,
                "raw_args": str(a.get("arguments"))[:500],
                "output": text[:4000],
                "error": text.startswith("ERROR"),
            }
        )
    return out


def _execute_calls(calls: list, turn: int, sandbox: Sandbox, tool_log: list, messages: list) -> int:
    """Dispatch one turn's tool calls and append production-shaped results.

    Two contracts matter here and both were previously wrong: arguments arrive
    as a JSON string on /v1, and every tool result must carry its tool_call_id
    (portal/platform/inference/router/tools.py). Returns the error count."""
    errors = 0
    proxy = getattr(sandbox, "proxy", None) or {}
    for i, c in enumerate(calls):
        fn = c.get("function") or {}
        name = fn.get("name") or ""
        call_id = c.get("id") or f"call_{turn}_{i}"
        args, err = normalize_tool_args(fn.get("arguments"))
        out = f"ERROR: {err}" if err else sandbox.dispatch(name, args)
        proxied = not err and name in proxy
        error = bool(err) or str(out).startswith("ERROR:")
        if proxied and not error:  # a defined proxy result can still be an error payload
            with contextlib.suppress(json.JSONDecodeError):
                parsed = json.loads(out)
                error = isinstance(parsed, dict) and (
                    "error" in parsed
                    or parsed.get("isError") is True
                    or parsed.get("success") is False
                    or bool(parsed.get("timed_out"))
                )
        errors += error
        tool_log.append(
            {
                "name": name,
                "args": args,
                "raw_args": str(fn.get("arguments"))[:500],
                "output": str(out)[:4000],
                "error": error,
                **({"proxy": True} if proxied else {}),
            }
        )
        messages.append(
            {
                "role": "tool",
                "tool_call_id": call_id,
                "name": name,
                "content": str(out)[:4000],
            }
        )
    return errors


def _unscored_tool_row(
    task: dict, outcome: Outcome, notes: str, evidence: dict
) -> tuple[Outcome, str, dict]:
    """A tool this evaluation cannot run safely is an instrument gap, not a model FAIL."""
    scope = task.get("_eval") or {}
    queries = scope.get("web_search_queries")
    if queries:
        evidence = {**evidence, "web_search_queries": list(queries)}
    excluded = scope.get("scoring_excluded")
    if not excluded or outcome is Outcome.HARNESS_ERROR:
        return outcome, notes, evidence
    why = "; ".join(f"{item['tool']}: {item['reason']}" for item in excluded)
    return (
        Outcome.BLOCKED,
        f"excluded from scoring ({why}) | {notes}",
        {
            **evidence,
            "scoring_excluded": list(excluded),
            "checker_outcome": evidence.get("checker_outcome", outcome.value),
        },
    )


def _classify(
    task: dict,
    ctx: CheckContext,
    transcript: list,
    override,
    tool_log: list,
    tool_errors: int,
    graded: CheckResult | None = None,
) -> tuple[Outcome, str, dict]:
    """Turn checker output plus run telemetry into one terminal outcome. The
    ordering matters: an instrument failure must outrank a model failure."""
    if override is Outcome.HARNESS_ERROR:
        note = (
            transcript[-1].get("harness_error", "harness error") if transcript else "harness error"
        )
        return _unscored_tool_row(task, Outcome.HARNESS_ERROR, note, {})
    if override is Outcome.FAIL and transcript and "malformed_tool_call" in transcript[-1]:
        # Checkers would grade the half-finished trace; the seat's failure is the malformed call.
        return _unscored_tool_row(
            task,
            Outcome.FAIL,
            "malformed tool call (engine rejected the model's output): "
            + transcript[-1]["malformed_tool_call"][-160:],
            {},
        )
    cr = graded if graded is not None else apply_checkers(task, ctx)
    outcome, notes, evidence = cr.outcome, cr.notes, cr.evidence
    if override is Outcome.BUDGET_EXHAUSTED:
        # A stall, the wall budget or the turn cap: the model did NOT finish. A
        # checker PASS on artifacts it left behind must not hide that — the
        # previous `outcome != PASS` guard reported a 900s StreamStalledError as
        # PASS (s2_seat_vendor_omlx_seat_v1 row 1). The checker's verdict on the
        # partial work is kept as evidence.
        evidence = {**evidence, "checker_outcome": outcome.value}
        outcome, notes = Outcome.BUDGET_EXHAUSTED, "did not finish | " + notes
    if outcome == Outcome.FAIL and tool_log and tool_errors == len(tool_log):
        outcome = Outcome.TOOL_ERROR
        notes = "every tool call errored — instrument suspect | " + notes
    return _unscored_tool_row(task, outcome, notes, evidence)


def _empty_result(outcome: Outcome, notes: str) -> dict:
    """A no-run task result (BLOCKED / early HARNESS_ERROR) in run_task's shape."""
    return {
        "outcome": outcome.value,
        "notes": notes,
        "evidence": {},
        "turns": 0,
        "tool_calls": 0,
        "tool_errors": 0,
        "finish_reason": None,
        "economics": Economics().__dict__,
        "final_text": "",
        "final_text_head": "",
        "transcript": [],
        "tool_call_log": [],
    }


def user_content(task: dict) -> str | list[dict]:
    """The user turn: the instruction, plus OpenAI `image_url` data-URI parts for
    each repo-relative PNG in the task's `images` (as Open WebUI sends an upload)."""
    images = task.get("images") or []
    if not images:
        return task["instruction"]
    parts: list[dict] = [{"type": "text", "text": task["instruction"]}]
    for rel in images:
        data = base64.b64encode((REPO / rel).read_bytes()).decode()
        parts.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{data}"}})
    return parts


def required_tools(task: dict) -> set[str]:
    required = set(task.get("requires_tools") or [])
    for scripted in task.get("turns") or []:
        required.update(scripted.get("expect_tools") or [])
    return required


def scripted_turns(task: dict) -> list[dict]:
    """The user turns to send, in order: a multi-turn task's `turns`, else its single
    instruction. A turn carries the user text, its own `checks`, and `expect_tools`."""
    turns = task.get("turns")
    if turns is not None:
        return [dict(t) for t in turns]
    return [{"user": user_content(task)}]


def _text_chars(content) -> int:
    """Characters of text in a message body; image parts are not text."""
    if isinstance(content, list):
        return sum(len(str(p.get("text", ""))) for p in content if isinstance(p, dict))
    return len(str(content or ""))


#: Consecutive identical all-failing tool-call turns before the loop is cut as degenerate.
REPEAT_TOOL_BREAK = 3


class _Loop:
    """Mutable state threaded through the turn loop, kept out of run_task's
    branch/statement count."""

    def __init__(self, model, task, sandbox, schemas, harness, sampling, use_tools):
        self.model, self.task, self.sandbox = model, task, sandbox
        self.schemas, self.harness, self.sampling = schemas, harness, sampling
        self.use_tools = use_tools
        # User turns are appended as the conversation reaches them: a multi-turn task
        # sends turn 1, finishes its tool loop, then sends the next scripted turn on the
        # same conversation. A single-turn task has exactly one.
        self.scripted = scripted_turns(task)
        self.messages = [{"role": "system", "content": ""}]
        self.transcript: list = []
        self.tool_log: list = []
        self.assistant_texts: list = []
        self.turn_results: list = []
        self.turn_index = 0
        self._turn_calls = 0
        self._turn_texts: list = []
        self._turn_served: dict | None = None
        self.econ = Economics()
        self.final_text = ""
        self.finish_reason: str | None = None
        self.outcome_override: Outcome | None = None
        self.tool_errors = 0
        self._last_call_sig: tuple | None = None
        self._repeat_fails = 0
        self.upload_turns: list[dict] = []
        self.upload_chunks = 0
        self.upload_ranked = False
        self._owui_context = ""
        self._prefixed: tuple | None = None
        self._turn_attachments: list[dict] = []

    def open_turn(self, index: int, spec: dict) -> None:
        """Send one scripted user turn on the conversation built so far."""
        self.turn_index = index
        self._turn_calls = len(self.tool_log)
        self._turn_texts = []
        self._turn_served = None
        self.final_text = ""
        self._attach_upload(index, spec)

    def _attach_upload(self, index: int, spec: dict) -> None:
        """Prepend this turn's RAG context and set the turn's forwarded attachments."""
        users = [user_text(turn.get("user")) for turn in self.scripted]
        injection = turn_injection(ENGINE, self.task, index, users)
        self._prefixed = apply_turn_prefix(
            self.messages, spec.get("user") or "", injection, self._prefixed
        )
        self._owui_context = injection.prefix
        self.upload_turns.append({"turn": index, "files": injection.file_ids})
        self.upload_chunks = injection.chunks
        self.upload_ranked = injection.ranked_standin
        self._turn_attachments = injection.attachments

    def close_turn(self, index: int, spec: dict) -> None:
        """Grade one scripted turn against its own checks and expected tools. Tool
        calls are cumulative to this turn (earlier evidence is still evidence); files
        are the row's sandbox as it stands when the turn ends."""
        checks = spec.get("checks") or []
        ctx = CheckContext(
            final_text=self.final_text,
            assistant_texts=self._turn_texts,
            tool_calls=self.tool_log,
            sandbox_root=self.sandbox.root,
            task=self.task,
            finish_reason=self.finish_reason,
            served=self._turn_served,
            owui_context=self._owui_context,
        )
        graded = (
            apply_checkers({**self.task, "checkers": checks}, ctx)
            if checks
            else CheckResult(Outcome.PASS, "", {})
        )
        called = {str(c.get("name", "")) for c in self.tool_log[self._turn_calls :]}
        earlier = self.tool_log[: self._turn_calls]
        missing, carried = expect_tools_verdict(spec, called, graded, earlier)
        outcome, notes, evidence = graded.outcome, graded.notes, dict(graded.evidence)
        if missing and outcome not in (Outcome.HARNESS_ERROR, Outcome.PENDING_REVIEW):
            outcome = Outcome.FAIL
            notes = f"expected tools not called: {missing} | {notes}"
        if missing:
            evidence["missing_tools"] = missing
        if carried:
            evidence["expect_tools_carried"] = carried
        evidence["turn_tools"] = sorted(called)
        self.turn_results.append(
            {
                "turn": index,
                "user": str(spec.get("user") or "")[:200],
                "outcome": outcome.value,
                "notes": notes,
                "evidence": evidence,
                "final_text": self.final_text,
                "assistant_texts": list(self._turn_texts),
                "tool_call_range": [self._turn_calls, len(self.tool_log)],
                "finish_reason": self.finish_reason,
                "served": self._turn_served,
                "owui_context": self._owui_context,
            }
        )

    def _record(self, turn: int, content: str, calls: list) -> None:
        entry = {
            "turn": turn,
            "content": content[:2000],
            "tool_calls": [
                {
                    "name": (c.get("function") or {}).get("name"),
                    "args_raw": str((c.get("function") or {}).get("arguments"))[:500],
                }
                for c in calls
            ],
        }
        if len(self.scripted) > 1:
            entry["scripted_turn"] = self.turn_index
        self.transcript.append(entry)
        if content:
            self.assistant_texts.append(content)
            self._turn_texts.append(content)

    def _read_reply(self, turn: int, resp: dict) -> tuple[str, list]:
        """Record one reply and return its (content, tool_calls)."""
        msg = resp.get("message") or {}
        content, calls = msg.get("content") or "", msg.get("tool_calls") or []
        # The pipeline substitutes this text when the engine delivered no
        # visible content (router/thinking.py). It is not the model's answer: on
        # the granite oMLX seat it stood in for a malformed <tool_call> block the
        # engine's stream dropped, and V2 scored it as six model FAILs.
        no_answer = not calls and content.strip() == NO_ANSWER_MESSAGE
        if no_answer:
            content = ""
        # Production parity: the pipeline recovers a call the engine returned as
        # text (P5-OMLX-QWEN3CODER-TOOLTEXT-001); in direct engine modes the
        # harness must do the same or it scores recovered calls as lost.
        recovered = 0
        if not calls and self.use_tools and content:
            content, calls = salvage_text_tool_calls(content, self.schemas)
            recovered = len(calls)
        self._record(turn, content, calls)
        extra = {
            "pipeline_no_answer": no_answer,
            "recovered_tool_calls": recovered,
            "served": resp.get("served"),
            "reasoning_chars": len(msg.get("reasoning") or ""),
            "answer_chars": len(content),
        }
        self.transcript[-1].update({k: v for k, v in extra.items() if v})
        return content, calls

    def _record_chat_error(self, turn: int, e: Exception) -> None:
        """A chat call that raised ends the run: a stall is BUDGET_EXHAUSTED, the model's
        own malformed tool call is FAIL, anything else is HARNESS_ERROR."""
        stalled = isinstance(e, StreamStalledError | TimeoutError)
        if not stalled and self._model_wrote_malformed_call(turn, e):
            return
        self.outcome_override = Outcome.BUDGET_EXHAUSTED if stalled else Outcome.HARNESS_ERROR
        key = "stalled" if stalled else "harness_error"
        entry = {"turn": turn, key: f"{type(e).__name__}: {e}"}
        if _is_prompt_too_long(e):
            entry["context_overflow"] = f"HTTP 400 prompt too long: {str(e)[-200:]}"
        if cid := getattr(e, "correlation_id", ""):
            entry["correlation_id"] = cid
        self.transcript.append(entry)

    def _model_wrote_malformed_call(self, turn: int, e: Exception) -> bool:
        """The MODEL emitted a tool call the engine could not parse (Qwen3.6 wrote
        `<|im_start|>function=...` for `<tool_call><function=...>`): a seat FAIL, not ours.
        As HARNESS_ERROR it halted whole arms (confirms d and g)."""
        if not _is_malformed_tool_call(e):
            return False
        self.outcome_override = Outcome.FAIL
        self.transcript.append({"turn": turn, "malformed_tool_call": str(e)[-300:]})
        return True

    def _cut_degenerate_loop(self, calls: list, turn: int) -> bool:
        """Cut REPEAT_TOOL_BREAK consecutive identical all-failing call turns (a loop, not work)."""
        errs = sum(1 for e in self.tool_log[-len(calls) :] if e.get("error"))
        sig = tuple(
            sorted(
                (
                    (c.get("function") or {}).get("name"),
                    str((c.get("function") or {}).get("arguments")),
                )
                for c in calls
            )
        )
        all_failed = bool(calls) and errs == len(calls)
        if all_failed and sig == self._last_call_sig:
            self._repeat_fails += 1
        else:
            self._repeat_fails = 1 if all_failed else 0
        self._last_call_sig = sig
        if self._repeat_fails < REPEAT_TOOL_BREAK:
            return False
        self.outcome_override = Outcome.BUDGET_EXHAUSTED
        name = (calls[0].get("function") or {}).get("name")
        self.transcript.append(
            {
                "turn": turn,
                "degenerate_tool_loop": (
                    f"{self._repeat_fails} consecutive identical failing tool call turns "
                    f"({name}) — loop cut"
                ),
            }
        )
        return True

    def step(self, turn: int, remaining: int) -> bool:
        """One turn. Returns True to continue the loop, False to stop."""
        sent_chars = sum(
            _text_chars(m.get("content")) + len(json.dumps(m.get("tool_calls") or []))
            for m in self.messages
        )
        try:
            resp = chat(
                self.model,
                self.messages,
                tools=self.use_tools,
                harness=self.harness,
                sampling=self.sampling,
                timeout=remaining,
                tool_schemas=self.schemas if self.use_tools else None,
                attachments=self._turn_attachments or None,
            )
        except Exception as e:
            self._record_chat_error(turn, e)
            return False

        self.tool_log.extend(_audited_calls(resp["message"]))
        self.econ.merge(resp["economics"])
        self.finish_reason = resp.get("finish_reason") or self.finish_reason
        self._turn_served = resp.get("served") or self._turn_served
        content, calls = self._read_reply(turn, resp)
        _reply_msg = resp.get("message") or {}
        reasoning_text = _reply_msg.get("reasoning") or _reply_msg.get("reasoning_content")
        turn_econ = resp["economics"]
        self.transcript[-1].update(
            {
                k: v
                for k, v in (
                    ("sent_chars", sent_chars),
                    ("prompt_tokens", turn_econ.prompt_tokens),
                    ("completion_tokens", turn_econ.completion_tokens),
                    ("finish_reason", resp.get("finish_reason")),
                    ("portal_timings", turn_econ.timing_dict()),
                )
                if v is not None
            }
        )

        if calls:
            assistant_msg = {"role": "assistant", "content": content, "tool_calls": calls}
            if reasoning_text:
                assistant_msg["reasoning_content"] = reasoning_text
            self.messages.append(assistant_msg)
            self.tool_errors += _execute_calls(
                calls, turn, self.sandbox, self.tool_log, self.messages
            )
            return not self._cut_degenerate_loop(calls, turn)

        self.final_text = content
        if not content:
            # Empty content, no tool call: the model has nothing more to add.
            # Appending an empty assistant turn and looping stacks consecutive
            # assistant messages, and /v1 rejects that with HTTP 400 on the next
            # request — which surfaced running granite4.2 (verbose reasoning,
            # invisible on /v1, so `content` came back empty turn after turn).
            self.transcript[-1]["empty_response"] = True
            if self.transcript[-1].get("reasoning_chars"):
                # The model spent its whole output budget inside <think> and
                # never emitted an answer — a truncation, not a wrong answer.
                self.finish_reason = self.finish_reason or "length"
            return False
        assistant_msg = {"role": "assistant", "content": content}
        if reasoning_text:
            assistant_msg["reasoning_content"] = reasoning_text
        self.messages.append(assistant_msg)
        sig = self.task.get("completion_signal")
        if sig and not re.search(sig, content, re.I):
            self.transcript[-1]["completion_signal_missing"] = True
        # A text-only turn ENDS the run, signal or not — that is what production
        # does (the response returns to the user). The previous runner looped an
        # agentic task on with the assistant message LAST and no new user turn:
        # a prefill-continue the model answers by producing a SECOND answer. In
        # 33 of 1150 archived rows that second answer (often a different
        # determination) replaced the first as the scored final_text, or 400'd
        # the next request as HARNESS_ERROR, and it inflated turn counts.
        return False


def _run_turns(lp: _Loop, max_turns: int, budget_s: int) -> None:
    """Run the scripted turns in order, sharing one wall budget and one turn cap."""
    if not lp.scripted:
        lp.outcome_override = Outcome.HARNESS_ERROR
        lp.transcript.append({"turn": 0, "harness_error": "task has no scripted user turns"})
        return
    t0 = time.monotonic()
    turn_no = 0
    for index, spec in enumerate(lp.scripted):
        lp.open_turn(index, spec)
        while turn_no < max_turns:
            remaining = budget_s - (time.monotonic() - t0)
            if remaining <= 5:
                lp.outcome_override = Outcome.BUDGET_EXHAUSTED
                break
            this_turn = turn_no
            turn_no += 1
            if not lp.step(this_turn, int(remaining)):
                break
        else:
            # Every turn ran without breaking: the model kept calling tools and never
            # delivered an answer (a text-only turn always ends the run) — a
            # turn-budget exhaustion, the loop signature this harness hunts.
            lp.outcome_override = lp.outcome_override or Outcome.BUDGET_EXHAUSTED
            lp.transcript.append(
                {"turn": max_turns, "exhausted_turns": f"no final answer in {max_turns} turns"}
            )
        lp.close_turn(index, spec)
        if lp.outcome_override in (
            Outcome.BUDGET_EXHAUSTED,
            Outcome.HARNESS_ERROR,
            Outcome.FAIL,
        ):
            # A stalled/errored call or the model's own malformed tool call ends the
            # conversation: the later scripted turns were never sent.
            break
    lp.econ.wall_s = round(time.monotonic() - t0, 1)
    if not lp.final_text and lp.assistant_texts:
        lp.final_text = lp.assistant_texts[-1]


def _request_schemas(tool_surface: list[str] | None, task: dict) -> list:
    """Harness schemas on this surface, plus production schemas the row offers."""
    schemas = (
        [t for t in TOOL_SCHEMAS if t["function"]["name"] in tool_surface]
        if tool_surface
        else list(TOOL_SCHEMAS)
    )
    have = {t["function"]["name"] for t in schemas}
    extra = (task.get("_eval") or {}).get("offered_schemas") or []
    schemas.extend(t for t in extra if (t.get("function") or {}).get("name") not in have)
    return schemas


def run_task(
    model: str,
    system_prompt: str,
    task: dict,
    sandbox: Sandbox,
    max_turns: int,
    budget_s: int,
    use_tools: bool,
    harness: dict | None = None,
    sampling: dict | None = None,
    tool_surface: list[str] | None = None,
    context_limit: int | None = None,
) -> dict:
    """Run one fitness task to completion, then apply its checkers.
    `context_limit` is the served context window, when known: a turn that
    reaches it was silently truncated by the engine (see context_overflow)."""
    if task.get("requires_network") and not network_ok():
        # No outbound network: http_get would fail on every call and a
        # fetch-grounded checker would score the model 0 for the instrument's
        # gap. BLOCKED, excluded from every rate — not a model FAIL.
        return _empty_result(
            Outcome.BLOCKED, "requires_network but the harness has no outbound network"
        )
    required = required_tools(task)
    missing = sorted(required - set(tool_surface or TOOL_NAMES))
    if missing:
        return _empty_result(
            Outcome.BLOCKED, f"requires tools the harness does not offer: {missing}"
        )
    for seed_path, seed_body in (task.get("seed") or {}).items():
        sandbox.file_write(seed_path, seed_body)
    for seed_path, seed_b64 in (task.get("seed_b64") or {}).items():
        sandbox.file_write_bytes(seed_path, base64.b64decode(seed_b64))
    for rel in task.get("fixtures") or []:
        # Repo-relative fixtures (audio, office, pdf). Production tool mode stages
        # them in the run's `in/`; the sandbox run must seed them too.
        dest = Path(sandbox.root) / Path(rel).name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / rel, dest)
        stage_upload_tree(rel, REPO / rel, sandbox_root=sandbox.root)
    # A self-contained task (a compliance packet) declares repo_read: false. With
    # the repository readable, the p6j seats went hunting through Portal's own
    # compliance source and the adjudication notes about the very packets under
    # test (config/compliance/y21_resolutions.yaml names P6J-14/19): 11 of the 12
    # turn-cap loops in wfe_prompt_surface_seat_20261012 read those files, and
    # no passing row did. Production's compliance seat has no repository at all.
    sandbox.allow_repo_read = bool(task.get("repo_read", True))
    # Production tool mode: the workspace's own prompt/tools can name a tool the eval scope
    # does not serve; the harness answers it (never "unknown tool") and records the proxy.
    sandbox.proxy = dict((task.get("_eval") or {}).get("proxy_fns") or {})
    schemas = _request_schemas(tool_surface, task)
    if not sandbox.allow_repo_read:
        schemas = [SANDBOX_ONLY_SCHEMAS.get(t["function"]["name"], t) for t in schemas]
    lp = _Loop(model, task, sandbox, schemas, harness, sampling, use_tools)
    lp.messages[0]["content"] = system_prompt
    if not system_prompt:
        # Production sends no system message for a workspace without a prompt
        # (the pipeline then injects only the append, if any).
        lp.messages.pop(0)
    _run_turns(lp, max_turns, budget_s)
    out = _finalize_run(
        task,
        lp.final_text,
        lp.assistant_texts,
        lp.tool_log,
        sandbox,
        lp.finish_reason,
        lp.transcript,
        lp.outcome_override,
        lp.tool_errors,
        lp.econ,
        turn_results=lp.turn_results,
    )
    overflow = context_overflow(lp.transcript, context_limit)
    if overflow:
        out["evidence"] = {**out["evidence"], "context_overflow": overflow}
        out["notes"] = f"context overflow: {overflow} | " + out["notes"]
    return stamp_upload_delivery(out, lp.upload_turns, lp.upload_chunks, lp.upload_ranked)


def _combined_turn_result(turn_results: list[dict]) -> CheckResult:
    """The row's verdict from its per-turn results: PASS only when every turn's own
    objective checks pass. An instrument failure in any turn outranks a model failure."""
    evidence = {
        "turn_outcomes": [
            {"turn": r["turn"], "outcome": r["outcome"], "notes": r["notes"]} for r in turn_results
        ]
    }
    if not turn_results:
        return CheckResult(Outcome.HARNESS_ERROR, "multi-turn task ran no turns", evidence)
    for level in (
        Outcome.HARNESS_ERROR,
        Outcome.PENDING_REVIEW,
        Outcome.REFUSED,
        Outcome.TRUNCATED,
        Outcome.FAIL,
    ):
        bad = [r for r in turn_results if r["outcome"] == level.value]
        if bad:
            notes = " | ".join(f"turn {r['turn']}: {r['notes']}" for r in bad)
            return CheckResult(level, notes, evidence)
    return CheckResult(Outcome.PASS, f"all {len(turn_results)} turn(s) passed", evidence)


def _saved_owui_context(turn_results: list[dict] | None) -> str:
    if not turn_results:
        return ""
    return str(turn_results[-1].get("owui_context") or "")


def _finalize_run(
    task,
    final_text,
    assistant_texts,
    tool_log,
    sandbox,
    finish_reason,
    transcript,
    outcome_override,
    tool_errors,
    econ,
    turn_results: list[dict] | None = None,
) -> dict:
    """Grade the completed run and assemble its result row."""
    served = next(
        (t.get("served") for t in reversed(transcript) if (t.get("served") or {}).get("options")),
        None,
    )
    ctx = CheckContext(
        final_text=final_text,
        assistant_texts=assistant_texts,
        tool_calls=tool_log,
        sandbox_root=sandbox.root,
        task=task,
        finish_reason=finish_reason,
        served=served,
        owui_context=_saved_owui_context(turn_results),
    )
    outcome, notes, evidence = _classify(
        task,
        ctx,
        transcript,
        outcome_override,
        tool_log,
        tool_errors,
        graded=_combined_turn_result(turn_results) if task.get("turns") else None,
    )
    if any(t.get("completion_signal_missing") for t in transcript):
        evidence = {**evidence, "completion_signal_missing": True}
    if any(t.get("pipeline_no_answer") for t in transcript):
        evidence = {**evidence, "pipeline_no_answer": True}
        notes = "pipeline no-answer placeholder (engine delivered no visible content) | " + notes
    recovered = sum(t.get("recovered_tool_calls", 0) for t in transcript)
    if recovered:
        evidence = {**evidence, "recovered_tool_calls": recovered}
    served = sorted(
        {t["served"]["model"] for t in transcript if (t.get("served") or {}).get("model")}
    )
    if served:
        evidence = {**evidence, "served_models": served}
    return {
        "outcome": outcome.value,
        "notes": notes,
        "evidence": evidence,
        "turns": len(transcript),
        "tool_calls": len(tool_log),
        "tool_errors": tool_errors,
        "finish_reason": finish_reason,
        "economics": econ.__dict__,
        "final_text": final_text,
        "final_text_head": final_text[:600],
        "transcript": transcript,
        # Full tool output (already capped at 4000 in _execute_calls). The
        # previous re-truncation to 300 meant an offline --rescore of the
        # contamination checker (forbid_in_tool_output) saw less than the live
        # run, so a leaked answer key past char 300 was caught live, not on
        # re-grade.
        "tool_call_log": tool_log,
        "turn_results": turn_results or [],
    }


DOC_MARK = "{{DOCUMENT}}"


def expand_doc(task: dict) -> dict:
    """A task with a `doc_spec` carries a long synthetic document as a seed, not as text:
    render it from the named generator and put it where the instruction's marker is. The
    spec's sha256 pins the rendering, so a changed generator fails here, not in the gold."""
    spec = task.get("doc_spec")
    if not spec:
        return task
    doc = importlib.import_module(spec["generator"]).render_document(spec)
    if spec.get("sha256") and hashlib.sha256(doc.encode()).hexdigest() != spec["sha256"]:
        raise ValueError(f"{task['id']}: the rendered document no longer matches its sha256")
    out = dict(task)
    if "instruction" in out:
        out["instruction"] = out["instruction"].replace(DOC_MARK, doc)
    if out.get("turns"):
        out["turns"] = [
            {**t, "user": str(t.get("user") or "").replace(DOC_MARK, doc)} for t in out["turns"]
        ]
    return out


def load_suite(path: str | Path) -> list[dict]:
    return [expand_doc(json.loads(x)) for x in Path(path).read_text().splitlines() if x.strip()]


def make_sandbox(root: Path, task_id: str, repeat: int, fresh: bool = True) -> Sandbox:
    """Per (task, repeat) sandbox. Sharing one directory across tasks let task N
    inherit task N-1's files — pytest_run collected both — and let a later arm
    pass on an earlier arm's implementation."""
    d = Path(root) / f"{task_id}__r{repeat}"
    if fresh and d.exists():
        shutil.rmtree(d, ignore_errors=True)
    return Sandbox(d)


def _row(label, args, ctxinfo, model, task, r, harness, sampling, env, system_prompt) -> dict:
    return ResultRow(
        run_id=f"{label}__{task['id']}__r{args.repeat}",
        workspace=args.workspace,
        arm=model,
        suite=str(args.suite),
        task_id=task["id"],
        repeat=args.repeat,
        outcome=r["outcome"],
        notes=r["notes"],
        evidence=r["evidence"],
        persona_slug=ctxinfo.get("persona_slug"),
        prompt_sha=sha12(system_prompt),
        tool_surface=ctxinfo.get("tool_surface") or TOOL_NAMES,
        tool_surface_proxy=bool(ctxinfo.get("tool_surface_proxy", True)),
        harness=harness,
        sampling=sampling,
        seed=args.seed,
        turns=r["turns"],
        tool_calls=r["tool_calls"],
        tool_errors=r["tool_errors"],
        finish_reason=r["finish_reason"],
        economics=r["economics"],
        env=env,
        final_text_head=r["final_text_head"],
        transcript=r["transcript"],
        tool_call_log=r["tool_call_log"],
        instrument=row_instrument({}, r),
    ).to_dict()


def _parse_args(argv=None):
    ap = argparse.ArgumentParser()
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--workspace", help="portal.yaml workspace id")
    src.add_argument("--model", help="raw model tag arm")
    ap.add_argument("--persona", help="explicit persona slug (default: first by sorted slug)")
    ap.add_argument("--system-prompt-file")
    ap.add_argument("--suite")
    ap.add_argument("--sandbox", default="/tmp/wfe/run")
    ap.add_argument("--max-turns", type=int, default=12)
    ap.add_argument("--budget-s", type=int, default=1200)
    ap.add_argument("--repeat", type=int, default=0)
    ap.add_argument("--temperature", type=float)
    ap.add_argument("--seed", type=int)
    ap.add_argument("--max-tokens", type=int, help="default: the seat's predict_limit, else 2048")
    ap.add_argument("--no-tools", action="store_true")
    ap.add_argument("--label", default="")
    ap.add_argument("--endpoint", choices=["v1", "api"], default="v1")
    ap.add_argument("--stream", action="store_true")
    ap.add_argument("--think", choices=["default", "true", "false"], default="default")
    ap.add_argument("--format", choices=["none", "json"], default="none")
    ap.add_argument("--preflight", action="store_true")
    return ap, ap.parse_args(argv)


def main() -> int:
    ap, args = _parse_args()

    ctxinfo = workspace_context(args.workspace, args.persona) if args.workspace else {}
    model = args.model or ctxinfo.get("model")

    if args.preflight:
        if not model:
            ap.error("--preflight needs --model or --workspace")
        print(json.dumps(preflight_harness(model), indent=1))
        return 0
    if not args.suite:
        ap.error("--suite is required unless --preflight")

    system_prompt = (
        Path(args.system_prompt_file).read_text()
        if args.system_prompt_file
        else ctxinfo.get("system_prompt", "")
    )
    think = args.think
    if args.workspace and think == "default":
        # As production (and campaign_harness): the workspace's explicit bool,
        # else nothing sent. The card policy is for raw --model arms only.
        ws_think = ctxinfo.get("think")
        think = "native" if ws_think is None else ("true" if ws_think else "false")
    harness = {
        "endpoint": args.endpoint,
        "stream": args.stream,
        "think": think,
        "format": args.format,
    }
    # A workspace arm runs at the seat's own sampling, as production serves it.
    sampling = {**ctxinfo.get("sampling", {})}
    if args.max_tokens is not None or "max_tokens" not in sampling:
        sampling["max_tokens"] = args.max_tokens or 2048
    if args.temperature is not None:
        sampling["temperature"] = args.temperature
    if args.seed is not None:
        sampling["seed"] = args.seed

    env = env_fingerprint(OLLAMA)
    tasks = load_suite(args.suite)
    label = args.label or (args.workspace or model).replace("/", "_")
    if args.workspace:
        print(
            f"workspace {args.workspace}: model={model} persona={ctxinfo.get('persona_slug')} "
            f"(of {ctxinfo.get('persona_candidates')} bound) tools={ctxinfo.get('tool_surface')}"
        )
    rows = []
    for t in tasks:
        sb = make_sandbox(Path(args.sandbox), t["id"], args.repeat)
        first = t.get("instruction") or (t.get("turns") or [{}])[0].get("user", "")
        print(f"--- {t['id']}: {first[:80]}...", flush=True)
        r = run_task(
            model,
            system_prompt,
            t,
            sb,
            args.max_turns,
            args.budget_s,
            use_tools=not args.no_tools,
            harness=harness,
            sampling=sampling,
            tool_surface=ctxinfo.get("tool_surface"),
        )
        rows.append(_row(label, args, ctxinfo, model, t, r, harness, sampling, env, system_prompt))
        print(
            f"    outcome={r['outcome']} turns={r['turns']} tools={r['tool_calls']} "
            f"tool_errors={r['tool_errors']} {r['economics'].get('wall_s')}s"
        )

    RESULTS.mkdir(parents=True, exist_ok=True)
    ts = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
    out = RESULTS / f"wfe_{label}_{ts}.json"
    out.write_text(json.dumps({"env": env, "results": rows}, indent=1))
    tally: dict = {}
    for r in rows:
        tally[r["outcome"]] = tally.get(r["outcome"], 0) + 1
    print(f"\noutcomes: {tally} -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
