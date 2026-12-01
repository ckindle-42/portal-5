"""Cross-generator merge: one final ranking from per-generator ranked lists."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from .generators import Notable, _interleave

MERGE_METHODS = ("blocks", "interleave", "rrf", "weighted")
DEFAULT_MERGE = "weighted"  # leave-one-family-out winner; docs/hunt/GENERATOR_WEIGHTS_REPORT.md
UNMEASURED_WEIGHT = 1  # a generator the weights were never measured for keeps a unit share
DEFAULT_WEIGHTS = {
    "deviation": 26,
    "misfit": 6,
    "similar_to_known": 31,
    "alerts": UNMEASURED_WEIGHT,
    "peer_rare": 0,
}  # measured LOFO step coverage at top 50 x100; docs/hunt/GENERATOR_WEIGHTS_REPORT.md
MEASURED_SOURCE = "measured"  # the vector came from the scoreboard's marginal pass
RRF_K = 60  # reciprocal-rank fusion constant (Cormack et al. 2009); never per-corpus
# The families whose labelled runs may train merge weights (LOFO). botsv2 and any proof index
# are never build families and never contribute to a fold.
BUILD_FAMILIES = frozenset({"kyoushi", "santos", "russell"})


def remerge_without(
    notables: Sequence[Notable],
    priority: Sequence[str],
    method: str,
    weights: Mapping[str, int] | None,
    generator: str,
) -> list[Notable]:
    """The same merge with one generator's list removed, its weight share not redistributed."""
    kept = [notable for notable in notables if notable.generator != generator]
    chosen = (
        None
        if weights is None
        else {name: value for name, value in weights.items() if name != generator}
    )
    return merge_notables(kept, priority, method, chosen)[0]


def marginal_weights(
    families: Sequence[Mapping[str, Any]], fallback: Mapping[str, int] | None = None
) -> dict[str, int]:
    """Mean re-merge marginal@50 over families where the generator had candidates.

    Each family carries one ``{"candidates", "marginal@50"}`` row per generator; a family
    where ``candidates`` is zero does not enter that generator's mean, and a generator whose
    only hit was outside the head keeps a unit weight rather than being zeroed.
    """
    base = dict(DEFAULT_WEIGHTS if fallback is None else fallback)
    if not families:
        return base
    names = set(base)
    for family in families:
        names.update(str(name) for name in family.get("marginal_generators") or {})
    weights: dict[str, int] = {}
    for name in sorted(names):
        margins: list[int] = []
        for family in families:
            detail = (family.get("marginal_generators") or {}).get(name)
            if not isinstance(detail, Mapping):
                continue
            if int(detail.get("candidates") or 0) <= 0:
                continue
            margins.append(int(detail.get("marginal@50") or 0))
        weights[name] = (
            max(UNMEASURED_WEIGHT, round(sum(margins) / len(margins)))
            if margins
            else UNMEASURED_WEIGHT
        )
    return weights


def _weighted(groups: Sequence[Sequence[Notable]], weights: Sequence[int]) -> list[Notable]:
    """Deficit round-robin: each group's share of the merged head follows its measured weight."""
    taken = [0] * len(groups)
    position = [0] * len(groups)
    kept: list[Notable] = []
    while True:
        choice = -1
        for index, group in enumerate(groups):
            if position[index] >= len(group) or weights[index] <= 0:
                continue
            if choice < 0 or taken[index] * weights[choice] < taken[choice] * weights[index]:
                choice = index
        if choice < 0:
            break
        kept.append(groups[choice][position[choice]])
        position[choice] += 1
        taken[choice] += 1
    for index, group in enumerate(groups):
        kept.extend(group[position[index] :])
    return kept


def group_by_generator(notables: Sequence[Notable], priority: Sequence[str]) -> list[list[Notable]]:
    """Per-generator lists in within-generator order, groups in priority order."""
    groups: dict[str, list[Notable]] = {}
    for notable in notables:
        groups.setdefault(notable.generator, []).append(notable)

    def order(name: str) -> tuple[int, str]:
        return (priority.index(name) if name in priority else len(priority), name)

    return [groups[name] for name in sorted(groups, key=order)]


def duplicate_key(notable: Notable) -> tuple[str, str] | None:
    """What two generators must both name for their notables to be one finding."""
    if not notable.evidence:
        return None
    line = str(notable.evidence[0].get("line") or "")
    return (notable.source_id, line) if line else None


def _rrf(groups: Sequence[Sequence[Notable]]) -> tuple[list[Notable], int]:
    """Reciprocal-rank fusion; one finding raised by several generators fuses into one entry."""
    entries: list[tuple[int, int, Notable]] = [
        (group_position, rank, notable)
        for group_position, group in enumerate(groups)
        for rank, notable in enumerate(group)
    ]
    by_key: dict[tuple[str, str] | int, list[int]] = {}
    for position, (_group_position, _rank, notable) in enumerate(entries):
        duplicate = duplicate_key(notable)
        by_key.setdefault(duplicate if duplicate is not None else position, []).append(position)
    scored: list[tuple[float, int, int, Notable]] = []
    fused = 0
    for group_key, positions in by_key.items():
        if isinstance(group_key, tuple) and len(positions) > 1:
            fused += 1
        score = sum(1.0 / (RRF_K + entries[position][1] + 1) for position in positions)
        group_position, rank, notable = min(entries[position] for position in positions)
        scored.append((-score, group_position, rank, notable))
    scored.sort(key=lambda item: item[:3])
    return [notable for _score, _group_position, _rank, notable in scored], fused


def _chosen_weights(
    weights: Mapping[str, int] | None,
    weights_source: str | None,
    names: Sequence[str],
) -> tuple[dict[str, int], list[str]]:
    """The vector a run merges with, and the generators it had no measured weight for.

    A declared vector that is empty fails loud: merging on defaults while claiming a
    measured file is how a run silently threw the marginal away (RC6).
    """
    if weights is None:
        return dict(DEFAULT_WEIGHTS), []
    if not weights:
        raise ValueError(
            f"merge weights are declared {weights_source or 'override'} but none parsed; "
            f"refusing to merge on defaults"
        )
    chosen = dict(weights)
    defaulted = sorted({name for name in names if name not in chosen})
    for name in defaulted:
        chosen[name] = DEFAULT_WEIGHTS.get(name, UNMEASURED_WEIGHT)
    return chosen, defaulted


def merge_notables(
    notables: Sequence[Notable],
    priority: Sequence[str],
    method: str,
    weights: Mapping[str, int] | None = None,
    weights_source: str | None = None,
) -> tuple[list[Notable], dict[str, Any]]:
    """Merge every generator's ranked list into one final ranking, declaring how."""
    groups = group_by_generator(notables, priority)
    fused = 0
    chosen: dict[str, int] = {}
    defaulted: list[str] = []
    if method == "blocks":
        merged = [notable for group in groups for notable in group]
    elif method == "interleave":
        merged = _interleave(groups, sum(len(group) for group in groups))
    elif method == "weighted":
        chosen, defaulted = _chosen_weights(
            weights, weights_source, [group[0].generator for group in groups if group]
        )
        merged = _weighted(
            groups, [chosen.get(group[0].generator, UNMEASURED_WEIGHT) for group in groups]
        )
    elif method == "rrf":
        merged, fused = _rrf(groups)
    else:
        raise ValueError(f"unknown merge method: {method!r} (known: {', '.join(MERGE_METHODS)})")
    receipt = {
        "method": method,
        "priority": list(priority),
        "groups": {group[0].generator: len(group) for group in groups if group},
        "merged": len(merged),
        "fused": fused,
    }
    if chosen:
        receipt["weights"] = dict(sorted(chosen.items()))
        receipt["weights_source"] = (
            "default" if weights is None else str(weights_source or "override")
        )
        if defaulted:
            receipt["weights_defaulted"] = defaulted
    return merged, receipt
