"""Model-makeup section classifier (S0–S9) for zero-thrash unified UAT.

Groups every QAT/UAT scenario across all stages by its resolved backend model
family so each heavy model is loaded once, drained of all applicable checks
(smoke, tool/MCP, persona, security, compliance, adaptive, human-grade UAT),
and cleanly evicted before the next section loads.
"""

from __future__ import annotations

from dataclasses import dataclass

from .models import QATScenario


@dataclass(frozen=True)
class ModelSection:
    id: str
    rank: int
    title: str
    description: str


SECTIONS: tuple[ModelSection, ...] = (
    ModelSection(
        "S0",
        0,
        "Platform, Preflight, Hardening & Offline ARM",
        "Zero-LLM checks: config/exposure audit, /health/all, auth & negative probes, "
        "Obscura SSRF/redaction, MCP fleet health, Playwright UI roster, offline ARM rig.",
    ),
    ModelSection(
        "S1",
        1,
        "Shared oMLX Anchor (Qwen4-35B-A3B)",
        "Loads once for Security Analyst (security-reviewer, security-investigator, "
        "S01–S06 Casefile) and Compliance Mapping (compliance-mapping).",
    ),
    ModelSection(
        "S2",
        2,
        "Qwen3.8-27B Family (Ollama ctx96k/ctx32k + oMLX)",
        "auto-compliance (C01–C03, C05–C06, C08), auto-coding, auto-daily::deep, "
        "ai-council, compliance-mapping::qwen38, auto-spl, auto-coding::heavy.",
    ),
    ModelSection(
        "S3",
        3,
        "Qwen3.6-35B-A3B Family (ctx128k / ctx96k / ctx32k)",
        "auto-compliance::reading (C04, C07), auto-daily::fast, tools-specialist, "
        "auto-research::data.",
    ),
    ModelSection(
        "S4",
        4,
        "Gemma 4 Family (26B-A4B / 31B / 12B / E4B / oMLX)",
        "auto-documents, auto-daily::gemma-fast, hunt-reasoning, auto-council, "
        "auto-vision::gemma_vision, auto-audio (STT/TTS), tools-specialist::fast.",
    ),
    ModelSection(
        "S5",
        5,
        "Daily, Research & Reasoning Specialists",
        "Nemotron-3.5-Lightning, Nex-N2-mini, K2-Horizon-MoVA, glm-4.7-flash, "
        "GLM-Z1-32B, Magistral-Small, DeepSeek-R1.",
    ),
    ModelSection(
        "S6",
        6,
        "Coding, CAD & BigFix Specialists",
        "qwen3-coder:30b-a3b (auto-coding::cad, ::bigfix) and coding specialist variants.",
    ),
    ModelSection(
        "S7",
        7,
        "Security Fleet & Uncensored Lanes",
        "Inkling-2-Mini (std + abliterated), granite4.1, qwen3.5-abliterated, "
        "supergemma4-26b-uncensored, Foundation-Sec-8B, mistral-small3.2, LFM2.5.",
    ),
    ModelSection(
        "S8",
        8,
        "Vision & Heavy MLX Media (Isolated Final Pass)",
        "qwen3-vl:32b (auto-vision) and Qwen3.5-9B + native MLX image/music/video "
        "engines (isolated last to prevent VRAM/RAM fragmentation).",
    ),
    ModelSection(
        "S9",
        9,
        "Cross-Model Routing & Orchestration ARM Live",
        "auto intent-routing multi-lane checks and live Orchestration ARM coding-lane "
        "dispatch after all single-model sections are proven green.",
    ),
)

SECTION_BY_ID: dict[str, ModelSection] = {s.id: s for s in SECTIONS}
ALL_SECTION_IDS: frozenset[str] = frozenset(SECTION_BY_ID)


def classify_section(scenario: QATScenario) -> str:
    """Assign a scenario to its unified model-makeup section (S0–S9)."""
    if scenario.kind in {"preflight", "hardening", "infra", "arm_offline"} or scenario.stage <= 1:
        return "S0"
    if scenario.kind == "arm_live":
        return "S9"
    if scenario.browser and scenario.scenario_id == "s2-p1-ui-roster":
        return "S0"

    slug = (scenario.model_slug or "").casefold()
    base = slug.split("::", 1)[0]
    model = (scenario.resolved_model or "").casefold()

    # Cross-model `auto` router & redirect tests run in S9 after single-model sections.
    if base == "auto" or scenario.scenario_id.startswith("s5-auto-route-"):
        return "S9"

    # S8: Vision (qwen3-vl) and heavy MLX media (image/music/video + Qwen3.5-9B)
    if (
        "qwen3-vl" in model
        or "qwen3.5-9b" in model
        or slug in {"auto-audio::image", "auto-audio::music", "auto-audio::video"}
        or "media_heavy" in scenario.phase
        and slug != "auto-audio"
        and scenario.kind != "tts"
    ):
        return "S8"

    # S1: Shared oMLX anchor (Qwen4-35B-A3B-oQ4e-mtp)
    if (
        "qwen4-35b" in model
        or base in {"security-reviewer", "security-investigator", "compliance-mapping"}
        and "::qwen38" not in slug
    ):
        return "S1"

    # S2: Qwen3.8-27B family (Ollama ctx96k/ctx32k + oMLX oQ4e-mtp/4bit)
    if "qwen3.8-27b" in model or slug in {
        "auto-compliance",
        "auto-coding",
        "auto-daily::deep",
        "ai-council",
        "compliance-mapping::qwen38",
        "auto-spl",
        "auto-coding::heavy",
        "auto-coding::qwen38coder",
        "auto-coding::qwen38coder-dflash",
    }:
        return "S2"

    # S3: Qwen3.6-35B-A3B family (non-uncensored UD-Q4_K_XL)
    if (
        "qwen3.6-35b" in model
        and "uncensored" not in model
        and "hauhaucs" not in model
        and "abliterated" not in model
    ) or slug in {
        "auto-compliance::reading",
        "auto-daily::fast",
        "tools-specialist",
        "auto-research::data",
    }:
        return "S3"

    # S4: Gemma 4 family (excluding uncensored/heretic variants -> S7)
    if (
        ("gemma4" in model or "gemma-4" in model)
        and "uncensored" not in model
        and "heretic" not in model
        and "obliterated" not in model
    ) or slug in {
        "auto-documents",
        "auto-daily::gemma-fast",
        "hunt-reasoning",
        "compliance-reading-overflow",
        "auto-council",
        "auto-audio",
        "tools-specialist::fast",
    }:
        return "S4"

    # S5: Daily, Research & Reasoning specialists
    if (
        any(
            tok in model
            for tok in (
                "nemotron",
                "nex-n2",
                "k2-horizon",
                "glm-4.7",
                "glm-z1",
                "magistral",
                "deepseek-r1",
            )
        )
        or base in {"auto-daily", "auto-research", "auto-reasoning"}
        and "inkling" not in slug
    ):
        return "S5"

    # S6: Coding, CAD & BigFix specialists
    if (
        any(
            tok in model
            for tok in (
                "qwen3-coder",
                "kat-coder",
                "north-mini-code",
                "ornith",
                "agentworld",
                "laguna",
                "omnicoder",
                "devstral",
            )
        )
        or base == "auto-coding"
        and "uncensored" not in slug
    ):
        return "S6"

    # S7: Security fleet & uncensored lanes
    if (
        any(
            tok in model
            for tok in (
                "inkling",
                "granite4.1",
                "abliterated",
                "uncensored",
                "heretic",
                "hauhaucs",
                "foundation-sec",
                "mistral-small3.2",
                "lfm2.5",
                "qwen3.6:27b",
                "orcacyber",
            )
        )
        or base in {"auto-security", "auto-general-uncensored"}
        or "uncensored" in slug
    ):
        return "S7"

    # Default fallback: S5 (general)
    return "S5"


def model_order_key(scenario: QATScenario) -> tuple[int, str, str, int, int, str]:
    """Sort key that drains one resident model completely before swapping."""
    sec_id = scenario.section or classify_section(scenario)
    sec_rank = SECTION_BY_ID[sec_id].rank
    # Group exact resolved model together; put shorter/cheaper stages (smoke) before deep UAT
    # while keeping identical models contiguous.
    model_key = scenario.resolved_model or scenario.model_slug or ""
    return (
        sec_rank,
        model_key,
        scenario.model_slug,
        scenario.stage,
        scenario.tier,
        scenario.scenario_id,
    )


def parse_sections(raw: str | None) -> set[str]:
    """Parse comma-separated section IDs like 'S0,S1,S2'."""
    if not raw or raw.strip().lower() == "all":
        return set()
    parsed = {part.strip().upper() for part in raw.split(",") if part.strip()}
    unknown = parsed - ALL_SECTION_IDS
    if unknown:
        valid = ", ".join(s.id for s in SECTIONS)
        raise SystemExit(f"unknown section(s): {sorted(unknown)}; valid: {valid}")
    return parsed
