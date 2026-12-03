"""Hosts divided into parts by which sources they send and how much, and never by what the events mean."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

#: How much of one host's sources another host must share to join its part.
LIKE_THRESHOLD = 0.4


@dataclass
class Part:
    """One part of an estate: the hosts that log alike, and what they send between them."""

    hosts: list[str] = field(default_factory=list)
    sources: set[str] = field(default_factory=set)
    events: int = 0


def _alike(profile: Mapping[str, Mapping[str, int]], host: str, group: Part) -> float:
    """The share of sources ``host`` and ``group`` have in common, 0.0 when neither sends any."""
    sources = set(profile[host])
    union = sources | group.sources
    return len(sources & group.sources) / len(union) if union else 0.0


def group_hosts(
    profile: Mapping[str, Mapping[str, int]], most: int, like: float = LIKE_THRESHOLD
) -> list[Part]:
    """At most ``most`` parts, largest first; the smallest merges into the part with least to look at."""
    groups: list[Part] = []
    for host in sorted(profile, key=lambda name: (-len(profile[name]), name)):
        sources = set(profile[host])
        best: Part | None = None
        score = 0.0
        for group in groups:
            shared = _alike(profile, host, group)
            if shared > score:
                best, score = group, shared
        if best is not None and score >= like:
            best.hosts.append(host)
            best.sources |= sources
        else:
            groups.append(Part([host], sources))
    for group in groups:
        group.events = sum(sum(profile[host].values()) for host in group.hosts)
    groups.sort(key=lambda group: (-group.events, group.hosts[0]))
    while len(groups) > most:
        small = groups.pop()
        near = min(groups[1:] or groups, key=lambda group: len(group.hosts) + len(group.sources))
        near.hosts += small.hosts
        near.sources |= small.sources
        near.events += small.events
    return groups
