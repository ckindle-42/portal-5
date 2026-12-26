#!/usr/bin/env python3
"""Live proof that the values Portal sends reach the model, per inference engine.

Why this exists: on 2026-09-25 it was found that Ollama's /v1 had silently
dropped every Ollama workspace's sampling for its whole life (the `options`
object is ignored; missing temperature/top_p are forced to 1.0), and that the
WFE harness sent oMLX a `repeat_penalty` it ignores. Nothing failed loudly —
the requests all returned 200. Only a behavioural probe catches this class, and
it has to be re-run whenever an engine changes, because Ollama ships often and
oMLX has major versions ahead.

Every probe builds its request with PRODUCTION's own code
(`router.validation._inject_ollama_options` / `_inject_omlx_options` from a
synthetic workspace) and sends it the way production does (Ollama through
`ollama_native.OllamaNativeTransport`). A key counts as delivered only when it
visibly changes the output, against a control that shows the probe could have
seen the difference:
  top_k=1 / min_p=1 / top_p=0.001 / temperature=0 -> 3 seeds collapse to 1 output
  repeat_penalty / presence_penalty at 2.0        -> a temperature-0 output changes
  seed                                            -> same seed, same output at 1.5
  max_tokens                                      -> completion_tokens <= cap
  think false / true                              -> reasoning absent / present
  gemma4_tools                                    -> a Gemma-4 tools turn comes back as a
     structured tool_calls entry; raw <|tool_call> markup in content is the leak that
     reached an OWUI user on 2026-11-19 (p2-wave34)
  tool_choice: required (oMLX)                    -> the reply is a tool call, not prose.
     oMLX 0.8.4 ignores the field (jundot/omlx#2877); scripts/engine_autoupdate.py
     re-applies scripts/omlx/tool_choice_required_<ver>.patch after an upgrade, and a
     pass here without a patch means upstream fixed it and the patch can be retired.
   structured output                               -> a response_format json_schema request
      returns JSON that parses and validates against the schema — the casefile engine
      and the Pipeline's JSON consumers depend on it.
Ollama additionally proves the adapter answers exactly as /v1 would (content,
tool calls, finish_reason, prompt_tokens — equal prompt tokens mean the
messages rendered identically) for text, tools, a tool-result turn, a
non-thinking model and image parts.

Usage:
  uv run python scripts/engine_contract_check.py                 # both engines
  uv run python scripts/engine_contract_check.py ollama
  uv run python scripts/engine_contract_check.py --if-changed    # launchd: only
      when an engine version differs from the last verified one, or the last
      pass is older than 7 days
Exit 0 = all delivered; 1 = a contract failure (Pushover when configured);
2 = could not run (engine down, probe model missing).
State: ~/.portal5/engine_contract.json. Probe models: config/engine_contract.yaml.
The Ollama arm ends with a report-only Modelfile-drift sweep: each served tag is
compared against its committed stable recipe in config/modelfiles/ (2026-12-17
incident safeguard); drift is reported, never failed.
"""

from __future__ import annotations

import asyncio
import base64
import datetime as dt
import json
import os
import re
import struct
import sys
import zlib
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import jsonschema  # type: ignore[import-untyped]
import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from portal.platform.inference.ollama_native import OllamaNativeTransport  # noqa: E402
from portal.platform.inference.omlx_auth import omlx_headers  # noqa: E402
from portal.platform.inference.router import validation, workspaces  # noqa: E402
from portal.platform.inference.router.text_tool_calls import GEMMA_TOOL_CALL_OPEN  # noqa: E402

# Host-side URLs. Deliberately NOT OLLAMA_URL/OMLX_URL: .env sets those to the
# container-facing host.docker.internal, which a host process cannot resolve.
OLLAMA = os.environ.get("ENGINE_CONTRACT_OLLAMA_URL", "http://localhost:11434").rstrip("/")
OMLX = os.environ.get("ENGINE_CONTRACT_OMLX_URL", "http://localhost:8085").rstrip("/")
_OMLX_AUTH = omlx_headers()
STATE = Path.home() / ".portal5" / "engine_contract.json"
PROBES = REPO / "config" / "engine_contract.yaml"
MAX_AGE_DAYS = 7
_CHAT = "/v1/chat/completions"
_WS = "__engine_contract_probe__"
_SENTENCE = "Write one unusual sentence about a lighthouse."
_LIST = "List ten fruits, one per line, then list them again."
# Structured-output probe: the casefile engine and Pipeline JSON consumers depend on it.
_SCHEMA = {
    "type": "object",
    "properties": {"city": {"type": "string"}, "temp_c": {"type": "number"}},
    "required": ["city", "temp_c"],
}
_STRUCTURED_ASK = (
    "Report the current weather as a JSON object with exactly two keys: "
    'city (a string) and temp_c (a number), e.g. {"city": "Paris", "temp_c": 18}.'
)


@dataclass
class Result:
    name: str
    ok: bool
    detail: str


class CannotRunError(RuntimeError):
    """The check could not be performed (engine down, probe model missing)."""


# ── shared probe mechanics ──────────────────────────────────────────────────


Send = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


def _text(r: dict[str, Any]) -> str:
    return (r["choices"][0]["message"].get("content") or "").strip()


def _reasoning(r: dict[str, Any]) -> str:
    m = r["choices"][0]["message"]
    return str(m.get("reasoning") or m.get("reasoning_content") or "")


async def _distinct(send: Send, base: dict[str, Any], seeds: int = 3) -> int:
    return len({_text(await send(base | {"seed": s})) for s in range(seeds)})


async def _delivery(
    send: Send,
    build: Callable[[dict[str, Any]], dict[str, Any]],
    unimplemented: frozenset[str] = frozenset(),
) -> list[Result]:
    """The behavioural delivery probes. `build(ws_cfg)` returns the request body
    production would send for a workspace configured with `ws_cfg`."""
    out: list[Result] = []
    hot = {"messages": [{"role": "user", "content": _SENTENCE}], "max_tokens": 30}
    control = await _distinct(send, build({"temperature": 1.5, "think": False}) | hot)
    if control < 2:
        raise CannotRunError(f"control produced {control} distinct output(s) at temperature 1.5")
    for key, val in (("top_k", 1), ("min_p", 1.0), ("top_p", 0.001)):
        n = await _distinct(send, build({"temperature": 1.5, key: val, "think": False}) | hot)
        out.append(
            Result(f"{key} delivered", n == 1, f"{n} distinct over 3 seeds (control {control})")
        )
    n = await _distinct(send, build({"temperature": 0.0, "think": False}) | hot)
    out.append(Result("temperature delivered", n == 1, f"{n} distinct at 0 (control {control})"))
    a = _text(await send(build({"temperature": 1.5, "think": False}) | hot | {"seed": 11}))
    b = _text(await send(build({"temperature": 1.5, "think": False}) | hot | {"seed": 11}))
    out.append(Result("seed delivered", a == b, "same seed reproduced" if a == b else "differed"))

    lst = {"messages": [{"role": "user", "content": _LIST}], "max_tokens": 80}
    base_txt = _text(await send(build({"temperature": 0.0, "think": False}) | lst))
    for key in ("repeat_penalty", "presence_penalty"):
        # Escalate: an additive penalty only flips a greedy output once it beats the
        # model's margin, which shifts with engine numerics (oMLX 0.7.0 needed >2.0).
        changed = False
        for strength in (2.0, 5.0, 10.0):
            pen = _text(
                await send(build({"temperature": 0.0, key: strength, "think": False}) | lst)
            )
            if pen != base_txt:
                changed = True
                break
        if key in unimplemented:
            # Reaches the engine but its sampler does nothing with it — a known
            # engine limitation (KNOWN_LIMITATIONS.md), not a delivery failure.
            # If it starts working, that is news worth surfacing.
            detail = (
                "NOW HAS EFFECT — update the limitation" if changed else "known: engine ignores it"
            )
            out.append(Result(f"info: {key}", True, detail))
            continue
        out.append(
            Result(f"{key} delivered", changed, "output changed" if changed else "no effect")
        )
    r = await send(build({"think": False}) | hot | {"max_tokens": 5})
    ct = (r.get("usage") or {}).get("completion_tokens")
    out.append(
        Result("max_tokens delivered", ct is not None and ct <= 5, f"completion_tokens={ct}")
    )

    think_q = {"messages": [{"role": "user", "content": "What is 17*23?"}], "max_tokens": 2000}
    off = _reasoning(await send(build({"temperature": 0.0, "think": False}) | think_q))
    on = _reasoning(await send(build({"temperature": 0.0, "think": True}) | think_q))
    out.append(Result("think:false delivered", not off, f"{len(off)} reasoning chars"))
    out.append(Result("think:true delivered", bool(on), f"{len(on)} reasoning chars"))
    return out


def _probe_workspace(cfg: dict[str, Any]) -> None:
    workspaces.WORKSPACES[_WS] = cfg


async def _structured_output(send: Send, model: str, extra: dict[str, Any] | None = None) -> Result:
    """A response_format json_schema request must come back schema-valid JSON."""
    body: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "user", "content": _STRUCTURED_ASK}],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "weather", "schema": _SCHEMA},
        },
        "temperature": 0,
        "seed": 1,
        "max_tokens": 300,
    } | (extra or {})
    try:
        content = _text(await send(body))
    except Exception as e:
        return Result("structured output delivered", False, f"request failed: {e}")
    try:
        obj = json.loads(content)
    except ValueError:
        return Result("structured output delivered", False, f"not JSON: {content[:120]!r}")
    try:
        jsonschema.validate(obj, _SCHEMA)
    except jsonschema.ValidationError as e:
        return Result("structured output delivered", False, f"schema violation: {e.message[:120]}")
    return Result("structured output delivered", True, f"parsed and validated: {sorted(obj)}")


async def _gemma4_tool_format(send: Send, model: str) -> Result:
    """Gemma-4's native call format must parse engine-side: a tools turn comes
    back as a structured ``tool_calls`` entry, never as raw ``<|tool_call>``
    markup in content (p2-wave34, 2026-11-19). The probe re-runs on every engine
    version change, so an upgrade that breaks the ``gemma4`` parser gates it."""
    tools = [
        {
            "type": "function",
            "function": {
                "name": "get_weather",
                "description": "Get the current weather for a city.",
                "parameters": {
                    "type": "object",
                    "properties": {"city": {"type": "string"}},
                    "required": ["city"],
                },
            },
        }
    ]
    body = {
        "model": model,
        "messages": [
            {"role": "user", "content": "What is the weather in Paris right now? Use the tool."}
        ],
        "tools": tools,
        "temperature": 0,
        "seed": 1,
        "max_tokens": 300,
    }
    r = await send(body)
    msg = (r.get("choices") or [{}])[0].get("message") or {}
    calls = msg.get("tool_calls") or []
    content = str(msg.get("content") or "")
    leaked = GEMMA_TOOL_CALL_OPEN in content
    first = (calls[0].get("function") or {}) if calls else {}
    if not calls:
        ok, detail = False, f"no tool_calls; content head {content[:120]!r}"
    elif leaked:
        ok, detail = False, f"{len(calls)} call(s) but raw <|tool_call> markup also in content"
    else:
        ok = first.get("name") == "get_weather"
        detail = f"parsed {first.get('name')!r} args={first.get('arguments')!r}"
    return Result("gemma4 native tool call parsed", ok, detail)


async def _omlx_tool_choice_required(send: Send, model: str) -> Result:
    """oMLX must turn ``tool_choice: "required"`` into a call (jundot/omlx#2877).

    Upstream 0.8.4 accepts the field and ignores it, so the reply is prose; the
    repo's patch is what enforces it and engine_autoupdate re-applies it after an
    upgrade. A pass here with no patch installed means upstream fixed #2877 and
    the patch can be dropped.
    """
    tools = [
        {
            "type": "function",
            "function": {
                "name": "get_weather",
                "description": "Get the current weather for a city.",
                "parameters": {
                    "type": "object",
                    "properties": {"city": {"type": "string"}},
                    "required": ["city"],
                },
            },
        }
    ]
    body = {
        "model": model,
        "messages": [
            {"role": "user", "content": "What is the weather in Paris right now? Use the tool."}
        ],
        "tools": tools,
        "tool_choice": "required",
        "temperature": 0,
        "seed": 1,
        "max_tokens": 300,
    }
    r = await send(body)
    msg = (r.get("choices") or [{}])[0].get("message") or {}
    calls = msg.get("tool_calls") or []
    content = str(msg.get("content") or "")
    first = (calls[0].get("function") or {}) if calls else {}
    if not calls:
        ok, detail = False, f"no tool_calls; content head {content[:120]!r}"
    else:
        ok = first.get("name") == "get_weather"
        detail = f"parsed {first.get('name')!r} args={first.get('arguments')!r}"
    return Result("tool_choice:required enforced", ok, detail)


# ── Ollama ──────────────────────────────────────────────────────────────────


def _ollama_version() -> tuple[str, str | None]:
    try:
        served = str(httpx.get(f"{OLLAMA}/api/version", timeout=5).json()["version"])
    except Exception as e:
        raise CannotRunError(f"Ollama unreachable at {OLLAMA}: {e}") from e
    return served, None


def _png(rgb: tuple[int, int, int], side: int = 32) -> str:
    raw = b"".join(b"\x00" + bytes(rgb) * side for _ in range(side))

    def chunk(tag: bytes, data: bytes) -> bytes:
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
    return "data:image/png;base64," + base64.b64encode(png).decode()


def _view(r: httpx.Response) -> dict[str, Any]:
    j = r.json()
    ch = j["choices"][0]
    m = ch["message"]
    return {
        "status": r.status_code,
        "content": m.get("content"),
        "tools": [
            (t["function"]["name"], t["function"]["arguments"]) for t in m.get("tool_calls") or []
        ],
        "finish": ch["finish_reason"],
        "prompt_tokens": j["usage"]["prompt_tokens"],
    }


async def _parity(
    raw: httpx.AsyncClient, nat: httpx.AsyncClient, models: dict[str, str]
) -> list[Result]:
    """Adapter vs Ollama's own /v1 on identical requests (temperature 0)."""
    tools = [
        {
            "type": "function",
            "function": {
                "name": "get_weather",
                "description": "weather",
                "parameters": {
                    "type": "object",
                    "properties": {"city": {"type": "string"}},
                    "required": ["city"],
                },
            },
        }
    ]
    tm = models["thinking_tools"]
    ask = [{"role": "user", "content": "What's the weather in Paris? Use the tool."}]
    first = await raw.post(
        OLLAMA + _CHAT,
        json={"model": tm, "messages": ask, "tools": tools, "temperature": 0, "seed": 1},
    )
    calls = first.json()["choices"][0]["message"].get("tool_calls") or []
    cases: list[tuple[str, dict[str, Any]]] = [
        (
            "text",
            {
                "model": tm,
                "messages": [{"role": "user", "content": "Name three primary colors."}],
                "reasoning_effort": "none",
            },
        ),
        ("tool call", {"model": tm, "messages": ask, "tools": tools}),
        (
            "non-thinking model",
            {
                "model": models["non_thinking"],
                "messages": [{"role": "user", "content": "Say hello."}],
                "reasoning_effort": "none",
            },
        ),
        (
            "image parts",
            {
                "model": models["vision"],
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": "What color is this image?"},
                            {"type": "image_url", "image_url": {"url": _png((220, 20, 20))}},
                        ],
                    }
                ],
            },
        ),
    ]
    if calls:
        turn = ask + [
            {"role": "assistant", "content": "", "tool_calls": calls},
            {"role": "tool", "tool_call_id": calls[0]["id"], "content": "18C, light rain"},
        ]
        cases.append(
            (
                "tool-result turn",
                {"model": tm, "messages": turn, "tools": tools, "reasoning_effort": "none"},
            )
        )
    out = [Result("tool call emitted for parity", bool(calls), f"{len(calls)} call(s)")]
    for name, body in cases:
        body = body | {"temperature": 0, "seed": 1, "max_tokens": 300}
        a = _view(await raw.post(OLLAMA + _CHAT, json=body))
        b = _view(await nat.post(OLLAMA + _CHAT, json=body))
        diff = {k: (a[k], b[k]) for k in a if a[k] != b[k]}
        out.append(
            Result(
                f"parity: {name}", not diff, "identical" if not diff else f"v1 vs adapter {diff}"
            )
        )
    return out


async def check_ollama(models: dict[str, str]) -> list[Result]:
    async with (
        httpx.AsyncClient(timeout=600) as raw,
        httpx.AsyncClient(
            timeout=600,
            transport=OllamaNativeTransport(httpx.AsyncHTTPTransport(), lambda b: b == OLLAMA),
        ) as nat,
    ):
        tags = {m["name"] for m in (await raw.get(f"{OLLAMA}/api/tags")).json()["models"]}
        missing = sorted(set(models.values()) - tags)
        if missing:
            raise CannotRunError(f"Ollama probe model(s) not installed: {missing}")

        async def send(body: dict[str, Any]) -> dict[str, Any]:
            r = await nat.post(OLLAMA + _CHAT, json=body)
            r.raise_for_status()
            return dict(r.json())

        def build(cfg: dict[str, Any]) -> dict[str, Any]:
            _probe_workspace(cfg)
            return validation._inject_ollama_options({"model": models["thinking_tools"]}, _WS)

        # presence_penalty: ignored by Ollama's sampler through 0.34.x (measured
        # 2026-09-25, 0.34.2); applied since 0.35.0 (this check, 2026-10-07 on
        # 0.40.0) — now a required delivery so a regression fails the contract.
        results = await _delivery(send, build)
        results += await _parity(raw, nat, models)
        results.append(await _gemma4_tool_format(send, models["gemma4_tools"]))
        # think off: reasoning has its own probe and, on a thinking seat, spends the
        # token budget before the JSON (live 12-17: 289 of 300 tokens). oMLX rejects `think`.
        results.append(await _structured_output(send, models["thinking_tools"], {"think": False}))
        # Informational: if Ollama's /v1 ever starts honouring top_k natively the
        # adapter's reason to exist has shrunk — worth knowing, not a failure.
        hot = {
            "model": models["thinking_tools"],
            "messages": [{"role": "user", "content": _SENTENCE}],
            "max_tokens": 30,
            "temperature": 1.5,
            "top_k": 1,
            "reasoning_effort": "none",
        }
        seen = {
            _text((await raw.post(OLLAMA + _CHAT, json=hot | {"seed": s})).json()) for s in range(3)
        }
        results.append(
            Result(
                "info: raw /v1 honours top_k",
                True,
                "YES — review adapter" if len(seen) == 1 else "no (adapter still required)",
            )
        )
        try:
            results += await modelfile_drift_results(raw)
        except Exception as e:  # report-only: a drift-sweep failure must not fail the contract
            results.append(Result("info: modelfile drift", True, f"skipped: {e}"))
        return results


# ── Modelfile drift (report-only) ───────────────────────────────────────────

_RECIPE_DIR = REPO / "config" / "modelfiles"
_RESEAT = "-reseat-20261217"
# Known-good drift per docs/MODEL_TUNING_LEDGER_20261217.md: exempt rows, never DRIFT findings.
_DRIFT_EXEMPT = {
    "huihui_ai/tongyi-deepresearch-abliterated:latest": (
        "recipe adds RENDERER/PARSER qwen3-coder the live tag cannot keep (conformance probe)"
    ),
    "huihui_ai/tongyi-deepresearch-abliterated:latest-ctx64k": (
        "recipe adds RENDERER/PARSER qwen3-coder the live tag cannot keep (conformance probe)"
    ),
    "hf.co/fdtn-ai/Foundation-Sec-8B-Reasoning-Q8_0-GGUF:Q8_0-ctx8k": (
        "recipe pins pre-loss weight eaa07ba4; live pull history documented open"
    ),
}
# classify() semantics from scripts/recover_models_20261217.sh, ported verbatim.
_TEMPLATE_RESUME = re.compile(
    r"^(PARAMETER|RENDERER|PARSER|SYSTEM|CAPABILITY|ADAPTER|LICENSE|FROM)\b"
)
_PARAM_LINE = re.compile(r"^(PARAMETER \S+ )(.+)$")
_SHA = re.compile(r"sha256-([0-9a-f]{64})")
# Tag->recipe tiers (naming is not uniform, e.g. glm-4.7-flash.Q4_K_M-*); collisions -> None.
RecipeIndex = tuple[
    dict[str, Path | None],
    dict[str, Path | None],
    dict[str, Path | None],
    dict[frozenset[str], list[Path]],
    dict[Path, str],
]


def _norm_param(line: str) -> str:
    m = _PARAM_LINE.match(line)
    if not m:
        return line
    try:
        num = float(m.group(2).strip())
    except ValueError:
        return line
    return m.group(1) + (str(int(num)) if num.is_integer() else format(num, "g"))


def _drop_template(text: str) -> str:
    out: list[str] = []
    skip = False
    for line in text.splitlines():
        if line.startswith("TEMPLATE"):
            skip = True
            continue
        if skip and not _TEMPLATE_RESUME.match(line):
            continue
        skip = False
        out.append(line)
    return "\n".join(out)


def _directives(text: str, ignore_template: bool) -> list[str]:
    """Comment/blank/FROM/LICENSE lines stripped, PARAMETER values normalized."""
    if ignore_template:
        text = _drop_template(text)
    lines = text.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if not line.strip() or line.startswith("#") or line.startswith("FROM "):
            continue
        if line.startswith("LICENSE"):
            if '"""' in line and line.count('"""') < 2:
                while i < len(lines) and '"""' not in lines[i]:
                    i += 1
                i += 1
            continue
        out.append(_norm_param(line))
    return out


def _norm_stem(stem: str) -> str:
    return re.sub(r"[._-]+", "-", stem.lower())


def _from_shas(text: str) -> frozenset[str]:
    return frozenset(
        _SHA.findall("\n".join(ln for ln in text.splitlines() if ln.startswith("FROM")))
    )


def _recipe_index() -> RecipeIndex:
    derived: dict[str, Path | None] = {}
    ci: dict[str, Path | None] = {}
    norm: dict[str, Path | None] = {}
    by_sha: dict[frozenset[str], list[Path]] = {}
    texts: dict[Path, str] = {}

    def put(table: dict[str, Path | None], key: str, val: Path) -> None:
        if key not in table or table[key] == val:
            table[key] = val
        else:
            table[key] = None  # ambiguous: two files normalize to the same name

    for f in sorted(_RECIPE_DIR.glob("*.Modelfile")):
        if ".preloss." in f.name:  # kat-coder lost-original records, not a seated tag's recipe
            continue
        try:
            text = f.read_text()
        except OSError:
            continue
        texts[f] = text
        stem = f.name[: -len(".Modelfile")]
        put(derived, stem, f)
        put(ci, stem.lower(), f)
        put(norm, _norm_stem(stem), f)
        by_sha.setdefault(_from_shas(text), []).append(f)
    return derived, ci, norm, by_sha, texts


def _match_by_name(
    tag: str, live: str, index: RecipeIndex, claimed: set[Path]
) -> tuple[Path | None, str]:
    del live  # names only; the sha tier keys on the show text
    stem = tag.replace("/", "-").replace(":", "-")
    for table, key, how in (
        (index[0], stem, "derived name"),
        (index[1], stem.lower(), "case-insensitive name"),
        (index[2], _norm_stem(stem), "normalized name"),
    ):
        f = table.get(key)
        if f is not None and f not in claimed:
            return f, how
    return None, ""


def _match_by_sha(
    tag: str, live: str, index: RecipeIndex, claimed: set[Path]
) -> tuple[Path | None, str]:
    del tag  # keyed by weight identity only
    key = _from_shas(live)
    if not key:  # never fall into the tag-name-FROM bucket (no shas to match on)
        return None, ""
    free = [p for p in index[3].get(key, []) if p not in claimed]
    return (free[0], "FROM weight sha") if len(free) == 1 else (None, "")


def _verdict(recipe: str, live: str) -> tuple[str, str]:
    """classify(): exact first, then subset + ignore-template; drift = recipe missing from live."""
    exp, got = _directives(recipe, False), _directives(live, False)
    exp_shas, got_shas = _SHA.findall(recipe), _SHA.findall(live)
    if sorted(exp) == sorted(got) and set(exp_shas) == set(got_shas):
        return "match", "matches committed recipe"
    exp_r, got_r = _directives(recipe, True), _directives(live, True)
    missing = [ln for ln in exp_r if ln not in got_r]
    absent = [s for s in exp_shas if s not in got_shas]
    if missing or absent:
        detail = "DRIFT (report-only):"
        if missing:
            detail += " missing " + " | ".join(missing[:4])
        if absent:
            detail += " from-sha missing " + ",".join(s[:12] for s in absent)
        return "drift", detail
    note = "recipe lines all present"
    if extras := [ln for ln in got_r if ln not in exp_r][:3]:
        note += "; live-only " + " | ".join(extras)
    if extra := [s for s in got_shas if s not in exp_shas][:2]:
        note += "; live-only weight sha " + ",".join(s[:12] for s in extra)
    has_tpl = any(ln.startswith("TEMPLATE") for ln in got)
    if has_tpl and not any(ln.startswith("TEMPLATE") for ln in exp):
        note += "; TEMPLATE in show only (library bake)"
    return "intact", note


async def modelfile_drift_results(client: httpx.AsyncClient) -> list[Result]:
    """Report-only drift sweep; ok stays True so drift never fails the contract."""
    try:
        served = [m["name"] for m in (await client.get(f"{OLLAMA}/api/tags")).json()["models"]]
    except Exception as e:
        return [Result("info: modelfile drift", True, f"skipped: /api/tags failed: {e}")]
    tags = sorted(t for t in served if not t.endswith(_RESEAT))
    reseat = len(served) - len(tags)
    index = _recipe_index()
    if not index[4]:
        return [Result("info: modelfile drift", True, f"skipped: no recipes in {_RECIPE_DIR}")]
    shows: dict[str, str] = {}
    failed: list[str] = []
    for tag in tags:
        try:
            body = (await client.post(f"{OLLAMA}/api/show", json={"model": tag})).json()
            shows[tag] = str(body.get("modelfile") or "")
        except Exception:
            failed.append(tag)
    claimed: set[Path] = set()
    pairs: dict[str, tuple[Path, str]] = {}
    for tier_fn in (_match_by_name, _match_by_sha):
        for tag in tags:
            if tag in pairs or not shows.get(tag):
                continue
            f, how = tier_fn(tag, shows[tag], index, claimed)
            if f is not None:
                pairs[tag] = (f, how)
                claimed.add(f)
    rows: list[Result] = []
    for tag, (recipe, how) in sorted(pairs.items()):
        tier, detail = _verdict(index[4][recipe], shows[tag])
        if tier == "drift" and tag in _DRIFT_EXEMPT:
            detail = f"exempt — {detail}; {_DRIFT_EXEMPT[tag]}"
        else:
            detail += f" (recipe {recipe.name} via {how})"
        rows.append(Result(f"info: modelfile {tag}", True, detail))
    rows.append(
        Result(
            "info: modelfile drift coverage",
            True,
            f"{len(pairs)} of {len(tags)} served tags vs committed recipes; "
            f"{len(tags) - len(pairs) - len(failed)} without a recipe (exempt by rule); "
            f"{reseat} {_RESEAT.lstrip('-')} copies skipped; {len(failed)} show failures; "
            f"{len(index[4]) - len(claimed)} recipes without a served tag",
        )
    )
    return rows


# ── oMLX ────────────────────────────────────────────────────────────────────


def _omlx_installed_version() -> str | None:
    """Package the active service would start: venv wheel, else the Homebrew keg."""
    try:
        from scripts.engine_autoupdate import omlx_running  # noqa: PLC0415
    except Exception as e:
        raise CannotRunError(f"could not read installed oMLX version: {e}") from e
    try:
        return omlx_running()
    except RuntimeError as e:
        raise CannotRunError(f"could not read installed oMLX version: {e}") from e
    except OSError:
        return None


def _omlx_version() -> tuple[str, str | None]:
    """Version the running server serves, plus the installed package if readable."""
    try:
        response = httpx.get(f"{OMLX}/api/status", headers=_OMLX_AUTH, timeout=5)
        response.raise_for_status()
        served = str((response.json() or {}).get("version") or "").strip()
    except Exception as e:
        raise CannotRunError(f"oMLX unreachable at {OMLX}: {e}") from e
    if not served:
        raise CannotRunError(f"oMLX {OMLX}/api/status returned no version")
    return served, _omlx_installed_version()


def _version_label(served: str, installed: str | None) -> str:
    if installed and installed != served:
        return f"{served} (installed {installed}; changed — needs verify/restart)"
    return served


def _needs_probe(state: dict[str, Any], engine: str, served: str, installed: str | None) -> bool:
    """A package/process split is due even when the served version was verified."""
    if installed and installed != served:
        return True
    return _due(state, engine, served)


async def check_omlx(models: dict[str, str]) -> list[Result]:
    async with httpx.AsyncClient(timeout=600, headers=_OMLX_AUTH) as client:
        served = {m["id"] for m in (await client.get(f"{OMLX}/v1/models")).json()["data"]}
        missing = sorted(set(models.values()) - served)
        if missing:
            raise CannotRunError(f"oMLX probe model(s) not served: {missing}")

        async def send(body: dict[str, Any]) -> dict[str, Any]:
            r = await client.post(OMLX + _CHAT, json=body)
            r.raise_for_status()
            return dict(r.json())

        def build(cfg: dict[str, Any]) -> dict[str, Any]:
            _probe_workspace(cfg)
            return validation._inject_omlx_options({"model": models["thinking_tools"]}, _WS)

        results = await _delivery(send, build)
        results.append(await _gemma4_tool_format(send, models["gemma4_tools"]))
        results.append(await _structured_output(send, models["thinking_tools"]))
        results.append(await _omlx_tool_choice_required(send, models["thinking_tools"]))
        return results


# ── runner ──────────────────────────────────────────────────────────────────

ENGINES: dict[
    str,
    tuple[
        Callable[[], tuple[str, str | None]],
        Callable[[dict[str, str]], Coroutine[Any, Any, list[Result]]],
    ],
] = {
    "ollama": (_ollama_version, check_ollama),
    "omlx": (_omlx_version, check_omlx),
}


def _load_state() -> dict[str, Any]:
    try:
        return dict(json.loads(STATE.read_text()))
    except Exception:
        return {}


def _due(state: dict[str, Any], engine: str, version: str) -> bool:
    last = state.get(engine) or {}
    if last.get("version") != version or not last.get("ok"):
        return True
    try:
        age = dt.datetime.now(dt.UTC) - dt.datetime.fromisoformat(last["verified_utc"])
    except Exception:
        return True
    return age > dt.timedelta(days=MAX_AGE_DAYS)


def _notify(title: str, message: str) -> None:
    try:
        from scripts.check_updates import _pushover  # noqa: PLC0415

        _pushover(title, message, high=True)
    except Exception as e:  # never let alerting mask the verdict
        print(f"notify failed: {e}", file=sys.stderr)


def main(argv: list[str]) -> int:
    if_changed = "--if-changed" in argv
    wanted = [a for a in argv if not a.startswith("-")] or list(ENGINES)
    probes = yaml.safe_load(PROBES.read_text()) or {}
    state = _load_state()
    worst = 0
    for engine in wanted:
        version_fn, check = ENGINES[engine]
        try:
            served, installed = version_fn()
            if if_changed and not _needs_probe(state, engine, served, installed):
                print(f"[SKIP] {engine} {served}: verified {state[engine]['verified_utc']}")
                continue
            results = asyncio.run(check(dict(probes.get(engine) or {})))
        except CannotRunError as e:
            print(f"[CANNOT RUN] {engine}: {e}")
            worst = max(worst, 2)
            # A probe model that vanished after an engine change is most often the
            # macOS data01 permission popup waiting for 'Allow'.
            _notify(
                f"Engine contract cannot verify {engine}",
                f"{e}\nIf the engine was just updated, check the Mac for a data01 "
                "access popup and click Allow.",
            )
            continue
        failed = [r for r in results if not r.ok]
        label = _version_label(served, installed)
        print(f"[{'FAIL' if failed else 'OK'}] {engine} {label}")
        for r in results:
            print(f"    {'ok  ' if r.ok else 'FAIL'} {r.name}: {r.detail}")
        state[engine] = {
            "version": served,
            "ok": not failed,
            "verified_utc": dt.datetime.now(dt.UTC).isoformat(),
            "failed": [f"{r.name}: {r.detail}" for r in failed],
        }
        if failed:
            worst = max(worst, 1)
            _notify(
                f"Engine contract FAILED: {engine} {label}",
                "Values Portal sends are not reaching the model:\n"
                + "\n".join(f"- {r.name}: {r.detail}" for r in failed),
            )
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=1))
    return worst


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
