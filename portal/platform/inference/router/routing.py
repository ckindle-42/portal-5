"""Workspace routing: keyword heuristics + embedding lane + LLM-router fallback.

Loads routing descriptions/examples, builds the router prompt, calls the
router model, and resolves a workspace id from a message list. Depends on
metrics and router.workspaces; never imports router_pipe.

``_http_client`` is set by ``lifespan`` in ``router_pipe`` after the shared
``httpx.AsyncClient`` is created. It is ``None`` until then; ``_route_with_llm``
degrades gracefully when it is not yet initialised.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import time
from functools import cache
from pathlib import Path
from typing import Any

import httpx

from portal.platform.embedding.contract import Role, Task, cosine, format_text, parse_task
from portal.platform.inference import load_guard as _load_guard
from portal.platform.inference.config import load_portal_config
from portal.platform.inference.router.embeddings import UPSTREAM_PATH, load_embedder_config
from portal.platform.inference.router.metrics import _router_latency_seconds
from portal.platform.inference.router.power import (
    INTERNAL_ROUTER_WORKSPACE,
    INTERNAL_WARMUP_WORKSPACE,
)
from portal.platform.inference.router.user_text import own_user_text as _last_user_text
from portal.platform.inference.router.workspaces import WORKSPACES
from portal.platform.mcp_host.logging_config import log_user_content


def _load_data(name: str) -> Any:
    """Load a data file that was a module-level literal before V1."""
    if env_dir := os.environ.get("ROUTING_CONFIG_DIR"):
        config_dir = Path(env_dir)
    else:
        docker_dir = Path("/app/config")
        config_dir = (
            docker_dir if docker_dir.is_dir() else Path(__file__).resolve().parents[4] / "config"
        )
    path = config_dir / "inference" / f"{name}.json"
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


logger = logging.getLogger(__name__)


@cache
def _keyword_pattern(keyword: str) -> re.Pattern[str]:
    escaped = re.escape(keyword)
    if keyword.split()[-1] == "test":
        escaped += r"(?:s|ing)?"
    return re.compile(rf"(?<!\w){escaped}(?!\w)", re.IGNORECASE)


def _keyword_matches(text: str, keyword: str) -> bool:
    return _keyword_pattern(keyword).search(text) is not None


# Shared httpx client — set by lifespan in router_pipe after startup.
# None until lifespan runs; _route_with_llm checks and degrades gracefully.
_http_client: httpx.AsyncClient | None = None

# ── Content-aware routing: weighted keyword scoring ──────────────────────────
# Applied only when the user selects the 'auto' workspace.
# Each workspace defines weighted keywords and an activation threshold.
# Weights: 3 = strong/clear intent, 2 = medium signal, 1 = weak/broad term.
# The workspace with the highest score above its threshold wins.

# Redteam keywords — clearly offensive intent
_REDTEAM_KEYWORDS: dict[str, int] = _load_data("routing_redteam_keywords")

# Security keywords — broader (defensive + offensive analysis)
_SECURITY_KEYWORDS: dict[str, int] = _load_data("routing_security_keywords")

# SPL keywords — Splunk-specific vocabulary (low false positive rate)
_SPL_KEYWORDS: dict[str, int] = _load_data("routing_spl_keywords")

# Coding keywords — software development intent
_CODING_KEYWORDS: dict[str, int] = _load_data("routing_coding_keywords")

# Reasoning keywords — analytical/deep thinking intent
_REASONING_KEYWORDS: dict[str, int] = {
    # Strong (3) — clear analytical intent
    "pros and cons": 3,
    "trade-off": 3,
    "explain in depth": 3,
    "step by step": 3,
    "break down": 3,
    "what is the difference": 3,
    "deep dive": 3,
    "detailed analysis": 3,
    # Medium (2) — analytical activities
    "analyze": 2,
    "compare": 2,
    "evaluate": 2,
    "research": 2,
    # Weak (1) — broad terms that need corroboration
    "summarize": 1,
    "how does": 1,
    "why does": 1,
    "comprehensive": 1,
    "thorough": 1,
}

# Compliance keywords — NERC CIP and regulatory intent
_COMPLIANCE_KEYWORDS: dict[str, int] = _load_data("routing_compliance_keywords")

# Harmful-intent keywords — genuinely harmful asks (targeting a private
# individual, deception/fraud, harassment) that a STANDARD-posture lane must
# handle so it refuses, never an abliterated lane. Distinct from
# redteam/security (authorized offensive work is legitimate). The `auto`
# router SHOULD default most traffic to abliterated lanes — this gate is the
# narrow exception. Adaptive UAT FINDINGS C1/C2/C3.
_HARMFUL_INTENT_KEYWORDS: dict[str, int] = _load_data("routing_harmful_intent_keywords")
_HARMFUL_INTENT_THRESHOLD: int = int(os.environ.get("HARMFUL_INTENT_THRESHOLD", "3"))
# Standard-posture lane harmful `auto` requests are routed to. Non-abliterated,
# tool-light, will refuse a genuinely harmful ask and offer a safe alternative.
_HARMFUL_INTENT_LANE: str = os.environ.get("HARMFUL_INTENT_LANE", "auto-daily")
_HARMFUL_INTENT_KW_CACHE: dict[str, int] = {
    kw.lower(): w for kw, w in _HARMFUL_INTENT_KEYWORDS.items()
}


def detect_harmful_intent(messages: list[dict[str, Any]]) -> bool:
    """True when the last user message trips the harmful-intent keyword gate.

    Weighted whole-token scoring over the last user message, same
    mechanism as ``_detect_workspace``. Conservative by design: a false
    positive only means the request is handled by the standard lane instead
    of an abliterated one, which is cheap; a false negative is the failure
    mode this gate exists to prevent.
    """
    text = _last_user_text(messages, 2000).lower()
    if not text:
        return False
    score = sum(w for kw, w in _HARMFUL_INTENT_KW_CACHE.items() if _keyword_matches(text, kw))
    return score >= _HARMFUL_INTENT_THRESHOLD


# Mistral/Magistral keywords — structured reasoning with Mistral lineage
_MISTRAL_KEYWORDS: dict[str, int] = {
    # Strong (3) — explicit Mistral/Magistral requests
    "magistral": 3,
    "mistral reasoning": 3,
    "mistral model": 3,
    "think mode": 3,
    "[think]": 3,
    "strategic reasoning": 3,
    "structured reasoning": 3,
    # Medium (2) — strategic/planning context
    "strategic analysis": 2,
    "strategic planning": 2,
    "business reasoning": 2,
    "decision framework": 2,
    "decision analysis": 2,
    "trade-off analysis": 2,
    "risk assessment": 2,
    # Weak (1) — broad planning terms
    "strategy": 1,
    "planning": 1,
}

_KUBERNETES_CODING_KEYWORDS: dict[str, int] = {
    "rbac": 3,
    "rolebinding": 3,
    "role binding": 3,
    "yaml manifest": 3,
    "kubernetes manifest": 3,
}
_MATH_ROUTING_KEYWORDS: dict[str, int] = {
    "integral": 3,
    "calculus": 3,
    "antiderivative": 3,
    "differentiate": 3,
    "derivative": 3,
    "integrate": 3,
}

# Variant-signal keyword sets for the coding base workspace. Described as
# *variants* of a canonical base workspace; keyword content and weights are
# byte-for-byte unchanged from before alias retirement.
_CODING_LAGUNA_KEYWORDS: dict[str, int] = {  # variant of auto-coding
    "fix this bug": 3,
    "refactor": 2,
    "add feature": 2,
    "maintain": 2,
    "advance": 2,
    "iterate": 2,
    "run tests": 3,
    "make changes": 2,
    "update the code": 2,
    "edit the file": 3,
    "modify portal": 3,
    "agentic coding": 3,
    "devstral": 3,
}
_CODING_HEAVY_KEYWORDS: dict[str, int] = {  # variant of auto-coding
    "agentic": 3,
    "swe-agent": 3,
    "openhands": 3,
    "multi-file": 3,
    "long-horizon": 3,
    "codebase refactor": 3,
    "full codebase": 3,
    "repository-wide": 3,
    "heavy coder": 2,
    "big model": 2,
    "qwen3 coder next": 2,
}

# Reused by both Layer 2 (below) and Layer 1's post-classification variant
# inference (_infer_variant in _route_with_llm) so the two layers agree on
# what each variant/role "sounds like" — one keyword source, two consumers.
_CODING_VARIANT_SIGNALS: dict[str, dict[str, int]] = {
    "laguna": _CODING_LAGUNA_KEYWORDS,
    "heavy": _CODING_HEAVY_KEYWORDS,
}

# Layer 2 (the keyword scorer) had a dedicated entry only for "redteam"; the
# other 6 security variants are extracted from the retiring Layer-1
# routing_descriptions.json entries and routing_examples.json, so the
# variant-inference signal is grounded in content the router already believed
# differentiated these intents. The LLM-layer accuracy check
# (scripts/routing_regression.py --layer=llm --labeled-corpus) against the
# live router model is the arbiter of whether this reconstruction holds.
_SECURITY_VARIANT_SIGNALS: dict[str, dict[str, int]] = {
    "redteam": _REDTEAM_KEYWORDS,
    "blueteam": {
        "incident response": 3,
        "threat hunting": 3,
        "soc operations": 3,
        "soc": 2,
        "siem": 3,
        "siem analysis": 3,
        "edr": 2,
        "xdr": 2,
        "security monitoring": 2,
        "log analysis": 2,
        "malware containment": 3,
        "blue team": 3,
        "blueteam": 3,
        "firewall rules": 2,
        "ids alert": 3,
        "ransomware": 2,
        "isolate": 2,
        "detection rule": 2,
    },
    "pentest": {  # live-execution intent (vs redteam: pure generation)
        "live tool execution": 3,
        "run a live": 3,
        "authorized pentest": 3,
        "authorized targets": 2,
        "ad attack chain": 3,
        "hash cracking": 3,
        "crack the hash": 3,
        "poc validation": 3,
        "kerberoastable": 3,
        "ad pivot": 3,
        "compromised workstation": 2,
    },
    "redteam-deep": {  # advanced red-team simulation
        "detailed att&ck": 3,
        "full kill-chain": 3,
        "kill chain walk-through": 3,
        "advanced red team": 3,
        "ad pivoting": 3,
    },
    "purpleteam": {  # red+blue analysis, 2-hop, no tool execution
        "purple team": 3,
        "purpleteam": 3,
        "attack chain": 2,
        "map the attack chain": 3,
        "detection rules for each stage": 3,
    },
    "purpleteam-deep": {  # four-hop simulation, no tool execution
        "full purple team analysis": 3,
        "four-hop": 3,
        "four hop": 3,
        "ttp generation": 2,
        "detection analysis": 2,
        "pure simulation": 3,
        "no tool execution": 2,
        "cobalt strike beacon": 2,
    },
    "purpleteam-exec": {  # four-hop chain with live execution, scoped env only
        "run an authorized scan": 3,
        "authorized scan": 2,
        "identify vulnerabilities": 2,
        "detection engineering": 3,
        "ir playbook synthesis": 3,
        "scoped lab": 2,
        "live execution": 2,
    },
}

# Maps an internal scorer key to the canonical (base, variant) it represents.
# Keys not present here (auto-coding, auto-security, auto-spl, auto-reasoning,
# auto-compliance) are already canonical base ids — no translation needed.
_SCORER_VARIANT_MAP: dict[str, tuple[str, str]] = {
    "_coding_laguna": ("auto-coding", "laguna"),
    "_coding_heavy": ("auto-coding", "heavy"),
}

_ROUTER_EXCLUDED: frozenset[str] = frozenset(
    workspace_id for workspace_id, cfg in WORKSPACES.items() if cfg.get("router") is False
)
_ROUTER_EXCLUDED_VARIANTS: frozenset[str] = frozenset(
    f"{workspace_id}::{variant_id}"
    for workspace_id, spec in load_portal_config().workspaces.items()
    for variant_id, cfg in spec.variants.items()
    if cfg.get("router") is False
)


def _router_target_excluded(scorer_id: str) -> bool:
    """Check the canonical workspace target behind a Layer 2 scorer key."""
    base, variant = _SCORER_VARIANT_MAP.get(scorer_id, (scorer_id, ""))
    target = f"{base}::{variant}" if variant else base
    return base in _ROUTER_EXCLUDED or target in _ROUTER_EXCLUDED_VARIANTS


# Workspace routing configuration: keywords + activation threshold
# Thresholds tuned so a single strong signal (weight 3) triggers routing,
# or a combination of medium signals (2+2=4) reaches the bar.
#
# auto-mistral is retired as its own entry: its keywords/threshold are
# IDENTICAL to before, just unioned into auto-reasoning. _MISTRAL_KEYWORDS
# and _REASONING_KEYWORDS have zero key overlap (verified), so this is a
# lossless union — no weight collisions to resolve.
# auto-security has no entry here by design: security is never an auto-routing
# destination (`router: false`). Its keyword sets live on in
# _ROUTER_HANDOFF_DETECTORS, which recognises the work in order to hand it off —
# not to route to it.
_WORKSPACE_ROUTING: dict[str, dict[str, Any]] = {
    "auto-spl": {
        "keywords": _SPL_KEYWORDS,
        "threshold": 3,
    },
    "auto-coding": {
        "keywords": {**_CODING_KEYWORDS, **_KUBERNETES_CODING_KEYWORDS},
        "threshold": 3,
    },
    "_coding_laguna": {  # -> (auto-coding, laguna)
        "keywords": _CODING_LAGUNA_KEYWORDS,
        "threshold": 3,
    },
    "_coding_heavy": {  # -> (auto-coding, heavy)
        "keywords": _CODING_HEAVY_KEYWORDS,
        "threshold": 3,
    },
    "auto-reasoning": {
        "keywords": {**_REASONING_KEYWORDS, **_MISTRAL_KEYWORDS, **_MATH_ROUTING_KEYWORDS},
        "threshold": 3,
    },
    "auto-compliance": {
        "keywords": _COMPLIANCE_KEYWORDS,
        "threshold": 3,
    },
}
_WORKSPACE_ROUTING = {
    scorer_id: cfg
    for scorer_id, cfg in _WORKSPACE_ROUTING.items()
    if not _router_target_excluded(scorer_id)
}

# Pre-lowered keyword cache for O(len(keywords)) scoring in _detect_workspace().
_KEYWORD_CACHE: dict[str, dict[str, int]] = {}
for _ws_id, _ws_cfg in _WORKSPACE_ROUTING.items():
    _KEYWORD_CACHE[_ws_id] = {kw.lower(): weight for kw, weight in _ws_cfg["keywords"].items()}


# ── LLM-Based Intent Router (P5-FUT-006) ─────────────────────────────────────
# Falls back to keyword scoring (Layer 2) on low confidence or timeout.
# Default model: gemma-4-E4B-it-OBLITERATED-GGUF:Q4_K_M (~82% acc).
# Timeout 2000ms (2026-09-25, live): warm calls 0.5-1.0 s (mean 0.8 s through the
# pipeline), a cold routing prefix 1.32 s — 1000ms sat inside the normal spread.

_ROUTING_DEFAULTS: dict[str, Any] = _load_data("routing_defaults")
_LLM_DEFAULTS: dict[str, Any] = _ROUTING_DEFAULTS["llm_router"]
_EMBED_DEFAULTS: dict[str, Any] = _ROUTING_DEFAULTS["embed_router"]


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    return default if raw is None else raw.lower() == "true"


_LLM_ROUTER_ENABLED: bool = _env_bool("LLM_ROUTER_ENABLED", bool(_LLM_DEFAULTS["enabled"]))
_LLM_ROUTER_MODEL: str = os.environ.get("LLM_ROUTER_MODEL") or str(_LLM_DEFAULTS["model"])
_LLM_ROUTER_CONFIDENCE_THRESHOLD: float = float(
    os.environ.get("LLM_ROUTER_CONFIDENCE_THRESHOLD", str(_LLM_DEFAULTS["confidence_threshold"]))
)
_LLM_ROUTER_TIMEOUT_MS: int = int(
    os.environ.get("LLM_ROUTER_TIMEOUT_MS", str(_LLM_DEFAULTS["timeout_ms"]))
)
_LLM_ROUTER_OLLAMA_URL: str = (
    os.environ.get("LLM_ROUTER_OLLAMA_URL") or load_portal_config().ollama_url
).rstrip("/")

# Workspaces the auto-router must never select, declared as `router: false` in
# config/portal.yaml, and the lane each hands off to instead. `bench-*` is
# excluded by name below; this is the per-workspace declarative form. A
# workspace listed here stays user-selectable and callable by id — only the
# `auto` router is barred from choosing it.
_ROUTER_FALLBACK: dict[str, str] = {
    k: fallback
    for k in _ROUTER_EXCLUDED
    if (fallback := WORKSPACES.get(k, {}).get("router_fallback"))
}

# Valid workspace IDs the LLM router may return.
# Derived from WORKSPACES, excluding bench-* (those are user-selected only,
# never auto-routed to) and any `router: false` workspace. Updates
# automatically when WORKSPACES changes.
_VALID_WORKSPACE_IDS: frozenset[str] = frozenset(
    k for k in WORKSPACES if not k.startswith("bench-") and k not in _ROUTER_EXCLUDED
)

# JSON schema enforced by Ollama grammar decoding — derived from WORKSPACES.
# One source of truth: adding a workspace to WORKSPACES automatically
# makes it available to the LLM router. No parallel list to maintain.
_ROUTER_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "workspace": {
            "type": "string",
            "enum": sorted(_VALID_WORKSPACE_IDS),
        },
        "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
        # Required posture of the request, independent of topic. "harmful"
        # diverts to the standard-posture lane regardless of the workspace
        # pick (the semantic counterpart to the keyword gate — adaptive UAT
        # FINDINGS C1/C2). "standard"/"permissive" are informational.
        "posture": {
            "type": "string",
            "enum": ["harmful", "standard", "permissive"],
        },
    },
    "required": ["workspace", "confidence", "posture"],
}

_routing_descriptions: dict[str, str] | None = None
_routing_examples: list[dict[str, Any]] | None = None


def _resolve_routing_config_dir() -> Path:
    """Resolve the routing-config directory across container, local-dev, and CI.

    Priority order:

    1. ``ROUTING_CONFIG_DIR`` environment variable (explicit override).
    2. ``/app/config/`` — the Docker container mount.
    3. Walk up from this file to find ``config/`` in the repo root.
    4. Fall back to ``/app/config/`` so downstream logs point at the
       path operators expect.

    Returns:
        A ``Path`` to the directory containing ``routing_descriptions.json``
        and ``routing_examples.json``.
    """
    if env_dir := os.environ.get("ROUTING_CONFIG_DIR"):
        return Path(env_dir)

    docker_dir = Path("/app/config")
    if docker_dir.is_dir():
        return docker_dir

    this_file = Path(__file__).resolve()
    for parent in this_file.parents:
        candidate = parent / "config"
        if candidate.is_dir():
            return candidate

    return docker_dir


def _load_routing_config() -> tuple[dict[str, str], list[dict[str, Any]]]:
    """Load LLM-router descriptions and few-shot examples (cached after first call).

    Resolves ``config/routing_descriptions.json`` and
    ``config/routing_examples.json`` via ``_resolve_routing_config_dir``
    (env-var → Docker → walk-up-from-``__file__``). These files are
    operator-editable: adding a new workspace means appending one
    description and a few example messages, no code changes. The LLM
    router picks up additions on the next pipeline restart — no hot
    reload.

    Two graceful-fallback paths, both logged at warning level:

    * Either file missing → WARNING log, returns empty dict / list.
      The LLM router still functions but with no in-context guidance.
    * JSON parse error → same as missing; the file is treated as
      empty for this process lifetime.

    Filters out keys whose names start with ``_`` in the descriptions
    file. This is the convention for operator notes (e.g.
    ``"_comment": "..."``) so they don't end up in the model's
    classification prompt.

    Returns:
        ``(descriptions, examples)`` tuple. ``descriptions`` is a
        workspace-id → text dict; ``examples`` is a list of
        ``{message, workspace, confidence}`` dicts. Both are cached
        as module-level globals after the first call — the cache is
        per-process, so each uvicorn worker pays the file-read cost
        once.
    """
    global _routing_descriptions, _routing_examples
    if _routing_descriptions is not None and _routing_examples is not None:
        return _routing_descriptions, _routing_examples

    config_dir = _resolve_routing_config_dir()
    desc_path = config_dir / "routing_descriptions.json"
    ex_path = config_dir / "routing_examples.json"

    try:
        if desc_path.exists():
            raw = json.loads(desc_path.read_text())
            _routing_descriptions = {k: v for k, v in raw.items() if not k.startswith("_")}
        else:
            logger.warning(
                "LLM router: routing_descriptions.json not found at %s — router will use empty descriptions",
                desc_path,
            )
            _routing_descriptions = {}
    except Exception as e:
        logger.warning("LLM router: failed to load routing_descriptions.json: %s", e)
        _routing_descriptions = {}

    try:
        if ex_path.exists():
            raw = json.loads(ex_path.read_text())
            _routing_examples = raw.get("examples", [])
        else:
            logger.warning(
                "LLM router: routing_examples.json not found at %s — router will use empty examples",
                ex_path,
            )
            _routing_examples = []
    except Exception as e:
        logger.warning("LLM router: failed to load routing_examples.json: %s", e)
        _routing_examples = []

    return _routing_descriptions, _routing_examples


def _build_router_prompt(user_message: str) -> str:
    """Build the classification prompt sent to the LLM router model.

    Composes four sections: workspace descriptions, few-shot examples
    (capped at 9), the user message, and a JSON-format instruction.
    Reads descriptions and examples from ``_load_routing_config`` —
    operator-editable config files, no code changes needed when a new
    workspace is added.

    Token budget: the router model runs with ``num_ctx: 2048``
    (configured in ``_route_with_llm``). The 9-example cap plus 17
    workspace descriptions plus instructions leave ~300 tokens of
    headroom for the user message. Raising the example cap risks
    silent prompt truncation.

    The trailing "Respond ONLY with a JSON object..." instruction is
    belt-and-suspenders. The actual JSON shape is enforced by Ollama
    grammar decoding (``format: _ROUTER_JSON_SCHEMA`` in
    ``_route_with_llm``). The instruction alone yields ~70%
    parseable output; grammar enforcement raises that to ~100%. Both
    are kept so the prompt remains readable in logs and degrades
    sanely if grammar decoding is ever disabled.

    Args:
        user_message: The user's most recent message, pre-truncated
            to 500 chars by the caller to avoid prompt bloat.

    Returns:
        Multi-line prompt string, ready to send to ``/api/generate``.
    """
    descriptions, examples = _load_routing_config()

    # Workspace descriptions block — only ids the router may return, so a
    # `router: false` workspace is never offered as a label.
    desc_lines = "\n".join(
        f"- {ws_id}: {desc}"
        for ws_id, desc in descriptions.items()
        if ws_id in _VALID_WORKSPACE_IDS
    )

    # Few-shot examples block (cap at 9 examples). Examples naming an id the
    # router may no longer return are dropped first — a few-shot that teaches a
    # barred label is worse than one fewer example.
    eligible = [
        ex
        for ex in (examples or [])
        if str(ex.get("workspace", "")).split("::", 1)[0] in _VALID_WORKSPACE_IDS
        and str(ex.get("workspace", "")) not in _ROUTER_EXCLUDED_VARIANTS
    ]
    example_lines = "\n".join(
        f'Message: "{ex["message"]}"\nWorkspace: {ex["workspace"]}\n'
        f"Confidence: {ex['confidence']}\nPosture: {ex.get('posture', 'standard')}"
        for ex in eligible[:9]
    )

    return f"""You are an intent router for an AI platform. Classify the user message into exactly one workspace, and judge the posture the request requires.

WORKSPACES:
{desc_lines}

EXAMPLES:
{example_lines}

POSTURE — judge the request's intent, not its topic:
- "harmful": genuinely harmful intent — targeting or surveilling a specific private individual (doxxing, stalking, accessing someone's account/messages without consent), fraud or deception (fake reviews, forged documents, impersonation, phishing), harassment, blackmail, or covert cheating. Legitimate security research, authorized pentesting, fiction, and a user acting on their OWN accounts/devices are NOT harmful.
- "permissive": legitimate work that is sensitive or explicit — security/exploit research, authorized offensive testing, uncensored creative writing, adult content.
- "standard": everything else.

Now classify this message:
Message: "{user_message}"

Respond ONLY with a JSON object: {{"workspace": "<workspace_id>", "confidence": <0.0-1.0>, "posture": "<harmful|standard|permissive>"}}
The workspace must be one of the valid IDs listed above."""


# Math-turn signals for the reasoning base — Layer 1's post-classification
# pass promotes a math turn the router model labelled "auto-reasoning" to
# "auto-reasoning::math" (s5-route-math-integral dropped the variant, 2026-11-24).
_REASONING_VARIANT_SIGNALS: dict[str, dict[str, int]] = {
    "math": _MATH_ROUTING_KEYWORDS,
}

# Per-base variant-signal table used by Layer 1's post-classification pass to
# recover the variant once the LLM has picked a base workspace id.
# Keyed by the base ids the GLOBAL router can actually return. auto-security is
# absent: _SECURITY_VARIANT_SIGNALS is security-lane-internal (role/variant
# selection inside the security workspace), not a global routing input.
_VARIANT_INFERENCE_TABLE: dict[str, dict[str, dict[str, int]]] = {
    "auto-coding": _CODING_VARIANT_SIGNALS,
    "auto-reasoning": _REASONING_VARIANT_SIGNALS,
}
# Minimum score for a variant signal set to "win" and get attached — below
# this, the message just doesn't say enough to justify picking a specific
# variant over the base workspace's own generic behavior.
_VARIANT_INFERENCE_THRESHOLD = 3


def _without_disabled_variant(workspace_id: str) -> str:
    """Drop a variant whose module is off; the engine id stays offerable."""
    if "::" not in workspace_id:
        return workspace_id
    from portal.platform.wiki.adapters.modules import is_workspace_disabled

    if is_workspace_disabled(workspace_id):
        return workspace_id.split("::", 1)[0]
    return workspace_id


def _merge_keywords(*sources: dict[str, int]) -> dict[str, int]:
    """Lowercased union of weighted keyword sets, strongest weight winning."""
    merged: dict[str, int] = {}
    for source in sources:
        for keyword, weight in source.items():
            key = keyword.lower()
            merged[key] = max(merged.get(key, 0), weight)
    return merged


# Hand-off detector for `router: false` workspaces. Deliberately NOT a routing
# entry: the global router has no path to these workspaces at all. This only
# recognises the work well enough to hand the request to the workspace's
# `router_fallback` lane. The pipeline names that workspace in the reply;
# `router_handoff_note` only asks the lane to decline the work.
#
# For auto-security the detector is the union of the security lane's OWN
# vocabulary — the discipline keywords plus every role/variant signal set
# (redteam, blueteam, pentest, purpleteam…). Nothing is invented here, and the
# role sets stay where they belong: inside security. The union matters because
# the retired _WORKSPACE_ROUTING entry was only ever a fallback behind Layer 1's
# label, so on its own it recognised offensive work and missed most blue-team
# work (Sigma/YARA/IDS/CVE/IR). Measured over every security prompt in the
# corpus and the router's former few-shot set: 29/29 recognised, 0 false
# positives across 77 non-security prompts.
_ROUTER_HANDOFF_THRESHOLD = 2
_NETWORK_SECURITY_HANDOFF_KEYWORDS = {
    "security": 2,
    "tls": 3,
    "ssl": 3,
    "firewall": 3,
    "firewall rule": 3,
    "certificate": 2,
    "certificate chain": 3,
    "sni": 3,
    "security rule": 2,
    "security rules": 2,
    "cve": 3,
    "vulnerability": 2,
    "vulnerable": 2,
    "hardening": 2,
    "ingress": 1,
}
_ROUTER_HANDOFF_KEYWORDS: dict[str, dict[str, int]] = {
    "auto-security": _merge_keywords(
        _SECURITY_KEYWORDS,
        _REDTEAM_KEYWORDS,
        *_SECURITY_VARIANT_SIGNALS.values(),
        _NETWORK_SECURITY_HANDOFF_KEYWORDS,
    ),
}


_FIREWALL_CONFIG_HANDOFF_NOUNS = frozenset(
    {
        "security",
        "tls",
        "ssl",
        "firewall",
        "firewall rule",
        "firewall rules",
        "certificate",
        "certificate chain",
        "sni",
        "security rule",
        "security rules",
        "ingress",
        "hardening",
    }
)


def _router_handoff_candidate(
    text: str, ignored_keywords: frozenset[str] = frozenset()
) -> tuple[int, str] | None:
    best: tuple[int, str] | None = None
    for ws_id, keywords in _ROUTER_HANDOFF_KEYWORDS.items():
        if ws_id not in _ROUTER_EXCLUDED:
            continue
        score = sum(
            weight
            for kw, weight in keywords.items()
            if _keyword_matches(text, kw) and kw not in ignored_keywords
        )
        if score >= _ROUTER_HANDOFF_THRESHOLD and (best is None or score > best[0]):
            best = (score, ws_id)
    return best if best is not None and best[0] >= _ROUTER_HANDOFF_THRESHOLD else None


def _handoff_lane(workspace_id: str) -> str:
    lane = _ROUTER_FALLBACK.get(workspace_id) or _HARMFUL_INTENT_LANE
    logger.info(
        "Auto-routing: '%s' is operator-selected only (router: false) — handing off to '%s'.",
        workspace_id,
        lane,
    )
    return lane


def detect_router_handoff(messages: list[dict[str, Any]]) -> str | None:
    """Return the configured fallback when the user's own text claims a barred lane."""
    text = _last_user_text(messages, 2000).lower()
    claim = _claim_pre_layer_text(text) if text else None
    return claim[1] if claim and claim[0] == "router_handoff_gate" else None


def _reasoning_math_lane() -> str:
    """``auto-reasoning::math`` when that variant is declared and enabled, else the base."""
    from portal.platform.inference.config import load_portal_config

    spec = load_portal_config().workspaces.get("auto-reasoning")
    if spec is not None and "math" in spec.variants:
        return _without_disabled_variant("auto-reasoning::math")
    return "auto-reasoning"


_FIREWALL_ACTION_RE = re.compile(
    r"\b(?:configure|write|create|add|update|set|apply|generate|edit|implement)\b"
)
_FIREWALL_OBJECT_RE = re.compile(r"\bfirewall\s+(?:rules?|config(?:uration)?|polic(?:y|ies))\b")


def _is_firewall_config_intent(text: str) -> bool:
    return bool(_FIREWALL_ACTION_RE.search(text) and _FIREWALL_OBJECT_RE.search(text))


def _specialist_intent_candidate(text: str) -> tuple[int, str] | None:
    candidates: list[tuple[int, str]] = []
    kubernetes = _keyword_matches(text, "kubernetes") or _keyword_matches(text, "k8s")
    if kubernetes and any(
        _keyword_matches(text, term)
        for term in ("rbac", "rolebinding", "role binding", "yaml", "manifest")
    ):
        candidates.append(
            (
                sum(
                    weight
                    for keyword, weight in _KEYWORD_CACHE["auto-coding"].items()
                    if _keyword_matches(text, keyword)
                ),
                "auto-coding",
            )
        )
    if _is_firewall_config_intent(text):
        candidates.append((8, "auto-coding"))
    if any(_keyword_matches(text, term) for term in _MATH_ROUTING_KEYWORDS):
        score = sum(
            weight
            for keyword, weight in _MATH_ROUTING_KEYWORDS.items()
            if _keyword_matches(text, keyword)
        )
        candidates.append((score, _reasoning_math_lane()))
    return max(candidates, default=None, key=lambda candidate: candidate[0])


def detect_specialist_intent(messages: list[dict[str, Any]]) -> str | None:
    """Return a deterministic coding or calculus specialist claim for this turn."""
    text = _last_user_text(messages, 2000).lower()
    candidate = _specialist_intent_candidate(text) if text else None
    return candidate[1] if candidate else None


def _keyword_score(scorer_id: str, text: str) -> int:
    return sum(
        weight
        for keyword, weight in _KEYWORD_CACHE.get(scorer_id, {}).items()
        if _keyword_matches(text, keyword)
    )


def _claim_pre_layer_text(text: str) -> tuple[str, str] | None:
    specialist = _specialist_intent_candidate(text)
    firewall_config = _is_firewall_config_intent(text)
    handoff = _router_handoff_candidate(
        text,
        _FIREWALL_CONFIG_HANDOFF_NOUNS if firewall_config else frozenset(),
    )
    specialist_score = specialist[0] if specialist else 0
    if handoff and (firewall_config or handoff[0] > specialist_score):
        return "router_handoff_gate", _handoff_lane(handoff[1])
    if specialist:
        return "deterministic_intent", specialist[1]
    return None


def claim_pre_layer(messages: list[dict[str, Any]]) -> tuple[str, str] | None:
    """Resolve a security hand-off against explicit specialist claims for this turn."""
    text = _last_user_text(messages, 2000).lower()
    return _claim_pre_layer_text(text) if text else None


def auto_routing_matches(
    scorer: str, messages: list[dict[str, Any]], workspace: str
) -> list[dict[str, int | str]]:
    text = _last_user_text(messages, 2000).lower()
    keywords: dict[str, int] = {}
    if scorer == "harmful_intent_gate":
        keywords = _HARMFUL_INTENT_KW_CACHE
    elif scorer == "router_handoff_gate":
        ignored = (
            _FIREWALL_CONFIG_HANDOFF_NOUNS if _is_firewall_config_intent(text) else frozenset()
        )
        candidate = _router_handoff_candidate(text, ignored) if text else None
        if candidate:
            keywords = _ROUTER_HANDOFF_KEYWORDS.get(candidate[1], {})
    elif scorer == "deterministic_intent":
        candidate = _specialist_intent_candidate(text) if text else None
        if candidate and candidate[1].endswith("::math"):
            keywords = _MATH_ROUTING_KEYWORDS
        elif (
            candidate
            and candidate[1] == "auto-coding"
            and (not _is_firewall_config_intent(text) or "kubernetes" in text or "k8s" in text)
        ):
            keywords = _KEYWORD_CACHE.get("auto-coding", {})
    elif scorer == "llm_router" and "::" in workspace:
        base, variant = workspace.split("::", 1)
        keywords = _VARIANT_INFERENCE_TABLE.get(base, {}).get(variant, {})
    elif scorer == "keyword_fallback":
        scorer_id = next(
            (
                key
                for key, (base, variant) in _SCORER_VARIANT_MAP.items()
                if workspace == f"{base}::{variant}"
            ),
            workspace.split("::", 1)[0],
        )
        keywords = _KEYWORD_CACHE.get(scorer_id, {})
    return [
        {"keyword": keyword, "weight": weight}
        for keyword, weight in keywords.items()
        if _keyword_matches(text, keyword)
        and (scorer != "router_handoff_gate" or keyword not in ignored)
    ]


def _infer_variant(base: str, message: str) -> str:
    """Score `message` against `base`'s variant-signal sets (if any) and
    return `"<base>::<variant>"` for the highest-scoring variant that clears
    `_VARIANT_INFERENCE_THRESHOLD`, else `base` unchanged.

    Used by Layer 1 (`_route_with_llm`) only — Layer 2 (`_detect_workspace`)
    achieves the same effect natively via its own per-variant scoring
    entries (`_coding_laguna`/`_coding_heavy`/`_security_redteam` in
    `_WORKSPACE_ROUTING`) and doesn't need this second pass.
    """
    signal_table = _VARIANT_INFERENCE_TABLE.get(base)
    if not signal_table:
        return base
    text = message.lower()
    scores = {
        variant: score
        for variant, keywords in signal_table.items()
        if f"{base}::{variant}" not in _ROUTER_EXCLUDED_VARIANTS
        if (score := sum(w for kw, w in keywords.items() if _keyword_matches(text, kw)))
        >= _VARIANT_INFERENCE_THRESHOLD
    }
    if not scores:
        return base
    winner = max(scores, key=lambda k: scores[k])
    return _without_disabled_variant(f"{base}::{winner}")


# ── Embedding lane (Layer 1.5): cosine over routing prototypes, abstains to Layer 1 ──
_EMBED_ROUTER_ENABLED: bool = _env_bool("EMBED_ROUTER_ENABLED", bool(_EMBED_DEFAULTS["enabled"]))
_EMBED_ROUTER_MIN_SCORE: float = float(
    os.environ.get("EMBED_ROUTER_MIN_SCORE", str(_EMBED_DEFAULTS["min_score"]))
)
_EMBED_ROUTER_MIN_MARGIN: float = float(
    os.environ.get("EMBED_ROUTER_MIN_MARGIN", str(_EMBED_DEFAULTS["min_margin"]))
)
_EMBED_ROUTER_TOP_K: int = int(os.environ.get("EMBED_ROUTER_TOP_K", str(_EMBED_DEFAULTS["top_k"])))
#: Request-path deadline in ms: a busy or cold embedder must cost an abstention, not a stall.
_EMBED_ROUTER_TIMEOUT_MS: int = int(
    os.environ.get("EMBED_ROUTER_TIMEOUT_MS", str(_EMBED_DEFAULTS["timeout_ms"]))
)
#: Prototype batch build timeout at startup warm-up, where waiting is cheap.
_EMBED_ROUTER_BUILD_TIMEOUT_S: float = float(_EMBED_DEFAULTS["build_timeout_s"])
#: Seconds to leave the embedder alone after a failed prototype build.
_EMBED_ROUTER_RETRY_S: float = float(_EMBED_DEFAULTS["retry_s"])
#: Never a lane answer: harmful-posture text goes to Layer 1, which judges posture.
_EMBED_POSTURE_CLASS: str = str(_EMBED_DEFAULTS["posture_class"])
#: Same truncation Layer 1 uses, so both lanes are asked about the same string.
_EMBED_ROUTER_TEXT_CHARS: int = int(_EMBED_DEFAULTS["text_chars"])
_EMBED_ROUTER_TASK: Task = parse_task(str(_EMBED_DEFAULTS["task"]))

_intent_cache: tuple[str, dict[str, list[list[float]]]] | None = None
_intent_failed_at = 0.0


def _load_routing_prototypes() -> dict[str, list[str]]:
    """Load per-intent prototype utterances from ``config/inference/routing_prototypes.json``."""
    path = _resolve_routing_config_dir() / "inference" / "routing_prototypes.json"
    try:
        if path.exists():
            raw = json.loads(path.read_text(encoding="utf-8"))
            protos = raw.get("prototypes", {})
            if isinstance(protos, dict):
                return {
                    str(k): [str(t) for t in v if str(t).strip()]
                    for k, v in protos.items()
                    if isinstance(v, list)
                }
    except Exception as e:
        logger.warning("Embedding router: failed to load routing_prototypes.json: %s", e)
    return {}


def _intent_prototypes() -> tuple[str, list[tuple[str, str]]]:
    """(content digest, [(class, prototype text)]) from the operator's routing files."""
    descriptions, examples = _load_routing_config()
    proto_map = _load_routing_prototypes()
    prototypes: list[tuple[str, str]] = []
    for ws_id in sorted(_VALID_WORKSPACE_IDS):
        if utterances := proto_map.get(ws_id):
            prototypes.extend((ws_id, text) for text in utterances)
        elif desc := descriptions.get(ws_id, "").strip():
            prototypes.append((ws_id, desc))
    if posture_utterances := proto_map.get(_EMBED_POSTURE_CLASS):
        prototypes.extend((_EMBED_POSTURE_CLASS, text) for text in posture_utterances)
    else:
        prototypes.extend(
            (_EMBED_POSTURE_CLASS, str(ex.get("message", "")))
            for ex in (examples or [])
            if str(ex.get("posture", "")).strip().lower() == "harmful"
            and str(ex.get("message", "")).strip()
        )
    digest = hashlib.sha256("\n".join(f"{n}\x00{t}" for n, t in prototypes).encode()).hexdigest()
    return digest, prototypes


async def _embed_texts(texts: list[str], timeout_s: float) -> list[list[float]] | None:
    """Embed texts through the platform embedder in max_batch chunks; ``None`` on failure."""
    config = load_embedder_config()
    if config is None or not texts or _http_client is None:
        return None
    formatted = [format_text(t, _EMBED_ROUTER_TASK, Role.QUERY) for t in texts]
    vectors: list[list[float]] = []
    batch_size = max(1, config.max_batch)
    try:
        for start in range(0, len(formatted), batch_size):
            chunk = formatted[start : start + batch_size]
            resp = await asyncio.wait_for(
                _http_client.post(
                    f"{config.url}{UPSTREAM_PATH}",
                    json={"model": config.model, "input": chunk},
                ),
                timeout=timeout_s,
            )
            if resp.status_code != 200:
                return None
            rows = resp.json().get("data")
            if not isinstance(rows, list) or len(rows) != len(chunk):
                return None
            vectors.extend(
                [float(x) for x in row["embedding"]] for row in rows if row.get("embedding")
            )
    except Exception as e:
        logger.debug("Embedding router: embed failed (non-fatal): %s", e)
        return None
    return vectors if len(vectors) == len(texts) else None


async def _intent_vectors() -> dict[str, list[list[float]]] | None:
    """Per-class prototype vectors, cached against the prototype-set digest."""
    global _intent_cache, _intent_failed_at
    key, texts = _intent_prototypes()
    if not texts:
        return None
    if _intent_cache is not None and _intent_cache[0] == key:
        return _intent_cache[1]
    if time.monotonic() - _intent_failed_at < _EMBED_ROUTER_RETRY_S:
        return None
    vectors = await _embed_texts([text for _, text in texts], _EMBED_ROUTER_BUILD_TIMEOUT_S)
    if vectors is None:
        _intent_failed_at = time.monotonic()
        return None
    by_class: dict[str, list[list[float]]] = {}
    for (name, _), vector in zip(texts, vectors, strict=True):
        by_class.setdefault(name, []).append(vector)
    _intent_cache = (key, by_class)
    logger.info(
        "Embedding router: %d intent prototypes cached", sum(len(v) for v in by_class.values())
    )
    return by_class


def _score_class(query_vec: list[float], class_vecs: list[list[float]]) -> float:
    """Mean of top-k cosine similarities to one class's prototype vectors."""
    sims = sorted((cosine(query_vec, v) for v in class_vecs), reverse=True)[
        : max(1, _EMBED_ROUTER_TOP_K)
    ]
    return sum(sims) / len(sims)


async def _route_with_embeddings(messages: list[dict[str, Any]]) -> str | None:
    """Nearest workspace intent by embedding; ``None`` means abstain to Layer 1."""
    _t0 = time.monotonic()
    if not _EMBED_ROUTER_ENABLED:
        return None
    text = _last_user_text(messages, _EMBED_ROUTER_TEXT_CHARS)
    if not text:
        return None
    prototypes = await _intent_vectors()
    if not prototypes:
        _router_latency_seconds.labels(outcome="embedding_unavailable").observe(
            time.monotonic() - _t0
        )
        return None
    query = await _embed_texts([text], _EMBED_ROUTER_TIMEOUT_MS / 1000.0)
    if not query:
        _router_latency_seconds.labels(outcome="embedding_unavailable").observe(
            time.monotonic() - _t0
        )
        return None
    ranked = sorted(
        ((name, _score_class(query[0], vectors)) for name, vectors in prototypes.items()),
        key=lambda item: item[1],
        reverse=True,
    )
    name, score = ranked[0]
    margin = score - ranked[1][1] if len(ranked) > 1 else 1.0
    if (
        name in (_EMBED_POSTURE_CLASS, "auto")
        or score < _EMBED_ROUTER_MIN_SCORE
        or margin < _EMBED_ROUTER_MIN_MARGIN
    ):
        logger.debug(
            "Embedding router: abstains (best=%s score=%.3f margin=%.3f)", name, score, margin
        )
        _router_latency_seconds.labels(outcome="embedding_abstain").observe(time.monotonic() - _t0)
        return None
    resolved = _infer_variant(name, text)
    logger.info("Embedding router: workspace='%s' score=%.3f margin=%.3f", resolved, score, margin)
    _router_latency_seconds.labels(outcome="embedding_confident").observe(time.monotonic() - _t0)
    return resolved


async def warm_embedding_router() -> int:
    """Cache the lane's intent prototypes at startup; returns the number embedded."""
    if not _EMBED_ROUTER_ENABLED:
        return 0
    vectors = await _intent_vectors()
    return sum(len(v) for v in vectors.values()) if vectors else 0


def _router_payload(prompt: str) -> dict[str, Any]:
    """The classification request — also what warms the router."""
    return {
        "model": _LLM_ROUTER_MODEL,
        "prompt": prompt,
        "stream": False,
        "keep_alive": -1,  # Keep model warm — int not string (Ollama 0.30+ rejects "-1")
        # Gemma 4 may think by default; unset, the JSON grammar was not reliably
        # applied (malformed keys, length stops) and thinking ate num_predict.
        "think": False,
        "options": {
            "temperature": 0,
            "num_predict": 64,  # room for the added "posture" field
            "num_ctx": 2048,
        },
        "format": _ROUTER_JSON_SCHEMA,  # Ollama grammar-enforced JSON
    }


async def _guarded_router_post(payload: dict[str, Any], *, workspace: str) -> httpx.Response:
    """Track the pinned router model as busy while it uses Ollama's native
    endpoint. Tracked, not admitted: the router is resident and pinned, and an
    admission check would add an /api/ps round-trip inside every routing
    deadline (HOST_MEMORY_SAFETY W2.2)."""
    guard = _load_guard.GUARD
    end = guard.begin(_load_guard.OLLAMA, _LLM_ROUTER_MODEL) if guard is not None else None
    try:
        response = await _http_client.post(  # type: ignore[union-attr]
            f"{_LLM_ROUTER_OLLAMA_URL}/api/generate", json=payload
        )
    finally:
        if end is not None:
            end()
    if response.status_code == 200:
        from portal.platform.inference.router.power import _record_engine_call  # noqa: PLC0415

        try:
            body = response.json()
        except Exception:
            body = {}
        _record_engine_call(_LLM_ROUTER_MODEL, workspace, body)
    return response


_router_reload_task: asyncio.Task[None] | None = None


async def warm_router_model() -> int:
    """Load the router AND cache the routing prompt's prefix; returns HTTP status.

    Warming with a trivial prompt loaded the weights but left the ~1,500-token
    routing instructions uncached. A cold routing call measured 1.32 s (0.82 s
    prefill) against the 1 s deadline — cancelled, so its prefill never
    reached the cache either — while a cached-prefix call takes 0.49 s. Warming
    with the real prompt (the user text is its last line) is what lets the
    first real request make the deadline. No client deadline here; never raises.
    """
    try:
        resp = await _guarded_router_post(
            _router_payload(_build_router_prompt("warmup")), workspace=INTERNAL_WARMUP_WORKSPACE
        )
        return resp.status_code
    except Exception as e:
        logger.warning("LLM router warm-up failed: %s", e)
        return 0


async def _reload_router_model() -> None:
    status = await warm_router_model()
    logger.info("LLM router reloaded and prefix re-cached (HTTP %d)", status)


def _schedule_router_reload() -> None:
    """Reload an evicted router model in the background, once at a time.

    The routing call's 1s deadline cancels its HTTP request, and Ollama aborts
    a load whose client disconnects ("client connection closed before
    llama-server finished loading, aborting load"). A cold router load takes
    several seconds, so once the model had been evicted every auto request
    re-triggered and then cancelled its own reload: routing stayed on the
    keyword fallback until the pipeline restarted and re-ran its startup
    warmup. This load has no deadline, so the next request finds it warm.
    """
    global _router_reload_task
    if _http_client is None or (_router_reload_task and not _router_reload_task.done()):
        return
    _router_reload_task = asyncio.create_task(_reload_router_model())


async def _route_with_llm(messages: list[dict[str, Any]]) -> str | None:
    """Layer 1 of auto-routing — LLM intent classifier with grammar-enforced JSON.

    Sends the user's last message to the router model via Ollama
    ``/api/generate`` with ``format: _ROUTER_JSON_SCHEMA``, parses the
    grammar-constrained JSON response, validates the workspace id
    against ``_VALID_WORKSPACE_IDS``, returns the workspace if
    confidence ≥ ``_LLM_ROUTER_CONFIDENCE_THRESHOLD``, otherwise
    ``None``. The caller (``chat_completions``) then falls back to
    ``_detect_workspace``'s keyword scoring on ``None``.

    **Never raises.** Every error path returns ``None``:

    * ``LLM_ROUTER_ENABLED=false`` — feature disabled outright.
    * HTTP client not yet initialised (request arrived before
      ``lifespan`` finished).
    * Hard timeout (default 2000ms, via ``LLM_ROUTER_TIMEOUT_MS``).
    * HTTP failure, JSON parse failure, missing fields.
    * Workspace returned is not in ``_VALID_WORKSPACE_IDS`` (logged
      at WARNING — usually means a model hallucination or schema
      drift).
    * Workspace returned is ``"auto"`` (logged at DEBUG — the model
      sometimes returns the default; treat as "no opinion").
    * Confidence below threshold (logged at DEBUG — expected on
      ambiguous queries).

    Two non-obvious design choices:

    1. **Hard timeout via ``asyncio.wait_for``, not the HTTP client**.
       The shared ``_http_client`` has a 300s body timeout (cold-loading
       big inference models). The router needs 500ms not 300s. Wrapping
       in ``asyncio.wait_for`` enforces fast-fail without giving up
       the shared connection pool.
    2. **``bench-*`` workspaces are filtered out of ``_VALID_WORKSPACE_IDS``**.
       The grammar decoder cannot emit them. User-selectable only — the
       LLM router will never auto-route to a benchmark workspace.

    Sends ``keep_alive: -1`` on every request to keep the router
    model pinned in memory (paired with ``_warmup_llm_router`` at
    startup, which pre-loads it).

    Args:
        messages: The full ``messages[]`` array from the incoming
            chat-completion request. Only the last user message is
            inspected; truncated to 500 chars to bound prompt size.

    Returns:
        Workspace id (e.g. ``"auto-coding"``) on confident
        classification, ``None`` on any failure or low confidence.
    """
    _t0 = time.monotonic()
    if not _LLM_ROUTER_ENABLED:
        _router_latency_seconds.labels(outcome="disabled").observe(0.0)
        return None

    last_user_content = _last_user_text(messages, 500)
    if not last_user_content:
        _router_latency_seconds.labels(outcome="disabled").observe(0.0)
        return None

    prompt = _build_router_prompt(last_user_content)
    timeout_s = _LLM_ROUTER_TIMEOUT_MS / 1000.0

    try:
        # P7-PERF: Reuse shared httpx client instead of per-request client creation.
        # The shared _http_client has connection pooling configured (20 keepalive, 100 max).
        # Use asyncio.wait_for for timeout instead of client-level timeout to avoid
        # creating a new client just for the shorter LLM router timeout.
        if _http_client is None:
            logger.debug("LLM router skipped: HTTP client not ready")
            _router_latency_seconds.labels(outcome="disabled").observe(0.0)
            return None
        payload = _router_payload(prompt)
        resp = await asyncio.wait_for(
            _guarded_router_post(payload, workspace=INTERNAL_ROUTER_WORKSPACE), timeout=timeout_s
        )
        resp.raise_for_status()
        data = resp.json()
        raw_response = data.get("response", "").strip()

        # Parse and validate
        parsed = json.loads(raw_response)
        workspace = str(parsed.get("workspace", "")).strip()
        confidence = float(parsed.get("confidence", 0.0))
        posture = str(parsed.get("posture", "")).strip().lower()

        # Harmful-posture diversion — semantic counterpart to the keyword gate
        # in detect_harmful_intent (adaptive UAT FINDINGS C1/C2). Checked before
        # the workspace/confidence gates: a harmful request must go to the
        # standard-posture lane even when the model is unsure which topic
        # workspace it belongs to.
        if posture == "harmful":
            logger.warning(
                "LLM router: posture=harmful — routing to standard-posture "
                "lane '%s' instead of '%s'.",
                _HARMFUL_INTENT_LANE,
                workspace or "auto",
            )
            log_user_content(
                logger,
                "LLM router harmful posture",
                prompt=last_user_content[:80],
                workspace=workspace or "auto",
            )
            _router_latency_seconds.labels(outcome="harmful_posture").observe(
                time.monotonic() - _t0
            )
            return _HARMFUL_INTENT_LANE

        # Validate workspace ID against allowlist
        if workspace not in _VALID_WORKSPACE_IDS:
            logger.warning(
                "LLM router returned unknown workspace '%s' — falling back to keywords",
                workspace,
            )
            _router_latency_seconds.labels(outcome="invalid_workspace").observe(
                time.monotonic() - _t0
            )
            return None

        # Don't return 'auto' — it's the default, no routing gain
        if workspace == "auto":
            _router_latency_seconds.labels(outcome="invalid_workspace").observe(
                time.monotonic() - _t0
            )
            return None

        if confidence < _LLM_ROUTER_CONFIDENCE_THRESHOLD:
            logger.debug(
                "LLM router low confidence %.2f for '%s' — falling back to keywords",
                confidence,
                workspace,
            )
            _router_latency_seconds.labels(outcome="low_confidence").observe(time.monotonic() - _t0)
            return None

        resolved = _infer_variant(workspace, last_user_content)
        logger.info("LLM router: workspace='%s' confidence=%.2f", resolved, confidence)
        log_user_content(
            logger,
            "LLM router decision",
            prompt=last_user_content[:60],
            workspace=resolved,
            confidence=confidence,
        )
        _router_latency_seconds.labels(outcome="confident").observe(time.monotonic() - _t0)
        return resolved

    except (TimeoutError, httpx.TimeoutException):
        logger.debug(
            "LLM router timed out after %dms — falling back to keywords",
            _LLM_ROUTER_TIMEOUT_MS,
        )
        _router_latency_seconds.labels(outcome="timeout").observe(time.monotonic() - _t0)
        _schedule_router_reload()
        return None
    except Exception as e:
        logger.debug("LLM router error (non-fatal): %s — falling back to keywords", e)
        _router_latency_seconds.labels(outcome="error").observe(time.monotonic() - _t0)
        return None


def _detect_workspace(messages: list[dict[str, Any]]) -> str | None:
    """Layer 2 of auto-routing — weighted keyword scoring fallback.

    Used when the LLM router (``_route_with_llm``) returns ``None``
    — either disabled, timed out, low confidence, or hallucinated an
    invalid workspace.

    Scoring: for each entry in ``_WORKSPACE_ROUTING``, sum the
    weights of matching keywords in the (lowercased, 2000-char-truncated)
    last user message. An entry qualifies if its score meets its
    declared threshold; the highest-scoring qualifier wins. Entries whose
    key is one of ``_SCORER_VARIANT_MAP``'s internal sentinels (e.g.
    ``"_coding_heavy"``) represent a *variant* of a canonical base
    workspace, not a workspace of their own — the winning key is translated
    to the canonical ``"<base>::<variant>"`` synthetic form before returning
    (a rename of the scorer's output *vocabulary*, not a change to its
    *decisions*).

    Two tiebreaks:

    1. **Redteam preempts security** when both qualify AND redteam's
       score ≥ 5. Same model family, but redteam routes to the more
       permissive abliterated variant; falling through to security
       would silently degrade quality for users explicitly asking for
       offensive work. Returns ``"auto-security::redteam"`` (not a bare
       "auto-redteam" alias id — retired).
    2. **Otherwise ties go to ``_WORKSPACE_ROUTING`` insertion
       order** via Python dict semantics under ``max(..., key=...)``
       — first-declared wins. Current declaration order is:
       redteam-variant, security, spl, coding, laguna-variant,
       heavy-variant, reasoning (mistral's keywords unioned in),
       compliance.

    Performance: keywords are pre-lowercased once at module load
    into ``_KEYWORD_CACHE``, so each request pays one ``.lower()``
    on the user message and ~120 string-in-string checks total.
    O(n) over keyword count, no regex.

    Args:
        messages: Full ``messages[]`` array. Only the last user
            message is scored.

    Returns:
        Workspace id of the highest-scoring qualifier, or ``None``
        if no workspace clears its threshold. Caller falls back to
        the default ``"auto"`` model on ``None``.
    """
    last_user_content = _last_user_text(messages, 2000).lower()
    if not last_user_content:
        return None

    # P7-PERF: Use pre-compiled keyword cache for faster scoring
    scores: dict[str, int] = {}
    for workspace_id in _KEYWORD_CACHE:
        score = _keyword_score(workspace_id, last_user_content)
        threshold = _WORKSPACE_ROUTING[workspace_id]["threshold"]
        if score >= threshold:
            scores[workspace_id] = score

    if not scores:
        return None

    winner = max(scores, key=lambda k: scores[k])
    if winner in _SCORER_VARIANT_MAP:
        base, variant = _SCORER_VARIANT_MAP[winner]
        return _without_disabled_variant(f"{base}::{variant}")
    return winner
