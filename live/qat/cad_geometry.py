"""Mesh measurements for the Stage 5 finned heatsink."""

from __future__ import annotations

import math
import re
import struct
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations, product

Vertex = tuple[float, float, float]
Point = tuple[float, float]
Loop = list[Point]

# Allow for the tessellated STL surface and ordinary CAD export rounding.
DIM_TOL_MM = 0.10
PROFILE_TOL_MM = 0.07


@dataclass(frozen=True)
class Heatsink:
    base: tuple[float, float, float]
    fins: int
    fin_width: float
    fin_height: float
    fillet: float
    hole_diameter: float
    hole_inset: float


def _section(vertices: list[Vertex], axis: int, plane: float) -> list[Loop]:
    """Intersect an STL triangle soup with a plane and join segments into loops."""
    axes = [index for index in range(3) if index != axis]
    neighbors: dict[Point, set[Point]] = defaultdict(set)
    for offset in range(0, len(vertices), 3):
        hits: set[Point] = set()
        for start, end in combinations(vertices[offset : offset + 3], 2):
            if (start[axis] > plane) == (end[axis] > plane):
                continue
            fraction = (plane - start[axis]) / (end[axis] - start[axis])
            u, v = axes
            hits.add(
                (
                    round(start[u] + fraction * (end[u] - start[u]), 5),
                    round(start[v] + fraction * (end[v] - start[v]), 5),
                )
            )
        if len(hits) == 2:
            a, b = hits
            neighbors[a].add(b)
            neighbors[b].add(a)
    if any(len(adjacent) != 2 for adjacent in neighbors.values()):
        return []
    loops: list[Loop] = []
    unvisited = set(neighbors)
    while unvisited:
        start = min(unvisited)
        loop = [start]
        previous, current = start, min(neighbors[start])
        while current != start:
            loop.append(current)
            next_point = next(iter(neighbors[current] - {previous}))
            previous, current = current, next_point
        unvisited.difference_update(loop)
        loops.append(loop)
    return loops


def _bounds(loop: Loop) -> tuple[float, float, float, float]:
    u, v = zip(*loop, strict=True)
    return min(u), max(u), min(v), max(v)


def _near(actual: float, expected: float, tolerance: float = DIM_TOL_MM) -> bool:
    return abs(actual - expected) <= tolerance


def _rectangular(loop: Loop) -> bool:
    x0, x1, y0, y1 = _bounds(loop)
    sides = ((0, x0), (0, x1), (1, y0), (1, y1))
    return all(
        any(_near(start[axis], side) and _near(end[axis], side) for axis, side in sides)
        for start, end in zip(loop, loop[1:] + loop[:1], strict=True)
    )


def _base_holes(loops: list[Loop], origin: Vertex, spec: Heatsink) -> list[Loop]:
    x, y, _ = origin
    width, depth, _ = spec.base
    perimeter = (x, x + width, y, y + depth)
    return [
        loop
        for loop in loops
        if not _rectangular(loop)
        or not all(
            _near(actual, expected)
            for actual, expected in zip(_bounds(loop), perimeter, strict=True)
        )
    ]


def _holes_match(loops: list[Loop], origin: Vertex, spec: Heatsink) -> bool:
    if len(loops) != 5:
        return False
    holes = _base_holes(loops, origin, spec)
    if len(holes) != 4:
        return False
    x, y, _ = origin
    width, depth, _ = spec.base
    inset = spec.hole_inset
    remaining = list(product((x + inset, x + width - inset), (y + inset, y + depth - inset)))
    for loop in holes:
        x0, x1, y0, y1 = _bounds(loop)
        center = ((x0 + x1) / 2, (y0 + y1) / 2)
        match = next((point for point in remaining if math.dist(point, center) <= DIM_TOL_MM), None)
        if match is None:
            return False
        remaining.remove(match)
        if not all(_near(span, spec.hole_diameter) for span in (x1 - x0, y1 - y0)):
            return False
        if not all(_near(math.dist(vertex, match), spec.hole_diameter / 2) for vertex in loop):
            return False
    return not remaining


def _fin_spans(loops: list[Loop], origin: Vertex, spec: Heatsink) -> list[tuple[float, float]]:
    x, y, _ = origin
    if len(loops) != spec.fins or not all(map(_rectangular, loops)):
        return []
    spans = []
    for x0, x1, y0, y1 in sorted(map(_bounds, loops)):
        if not (_near(x1 - x0, spec.fin_width) and _near(y0, y) and _near(y1, y + spec.base[1])):
            return []
        spans.append((x0, x1))
    gaps = [right[0] - left[1] for left, right in zip(spans, spans[1:], strict=False)]
    if gaps:
        widest_gap = max(gaps)
        largest_margin = max(spans[0][0] - x, x + spec.base[0] - spans[-1][1])
        if (
            min(gaps) <= 0
            or widest_gap - min(gaps) > DIM_TOL_MM
            or largest_margin > spec.fin_width + widest_gap + DIM_TOL_MM
        ):
            return []
    return spans


def _same_spans(actual: list[tuple[float, float]], expected: list[tuple[float, float]]) -> bool:
    return len(actual) == len(expected) and all(
        _near(a0, e0) and _near(a1, e1) for (a0, a1), (e0, e1) in zip(actual, expected, strict=True)
    )


def _horizontal_crossings(loops: list[Loop], height: float) -> list[float]:
    crossings = []
    for loop in loops:
        for start, end in zip(loop, loop[1:] + loop[:1], strict=True):
            if (start[1] > height) != (end[1] > height):
                fraction = (height - start[1]) / (end[1] - start[1])
                crossings.append(start[0] + fraction * (end[0] - start[0]))
    return sorted(crossings)


def _roots_match(
    loops: list[Loop], spans: list[tuple[float, float]], base_top: float, radius: float
) -> bool:
    # A root is tangent at z=base_top + radius. Its outward width decreases along
    # the quarter circle toward the unfilleted fin width.
    for fraction in (0.071, 0.219, 0.443, 0.707):
        dz = fraction * radius
        width = radius - math.sqrt(2 * radius * dz - dz * dz)
        expected = [edge for left, right in spans for edge in (left - width, right + width)]
        crossings = _horizontal_crossings(loops, base_top + dz)
        if len(crossings) != len(expected) or not all(
            _near(actual, target, PROFILE_TOL_MM)
            for actual, target in zip(crossings, expected, strict=True)
        ):
            return False
    return True


def heatsink_mesh_deviations(vertices: list[Vertex], spec: Heatsink) -> list[tuple[str, str]]:
    """Check the delivered geometry independently of the CAD source and answer."""
    if (
        not vertices
        or len(vertices) % 3
        or not all(math.isfinite(value) for vertex in vertices for value in vertex)
    ):
        return [("mesh", "STL contains no finite, readable triangles")]
    edges = Counter(
        tuple(sorted(edge))
        for offset in range(0, len(vertices), 3)
        for edge in combinations(vertices[offset : offset + 3], 2)
    )
    if any(count != 2 for count in edges.values()):
        return [("mesh", "STL does not form a closed surface")]
    x, y, z = (min(vertex[axis] for vertex in vertices) for axis in range(3))
    origin = (x, y, z)
    width, depth, thickness = spec.base
    target = (x + width, y + depth, z + thickness + spec.fin_height)
    if any(
        not _near(max(vertex[axis] for vertex in vertices), expected)
        for axis, expected in enumerate(target)
    ):
        return [("dimensions", "STL X/Y/Z bounds do not match the requested heatsink")]
    deviations = []
    if not all(
        _holes_match(_section(vertices, 2, z + thickness * fraction), origin, spec)
        for fraction in (0.001, 0.313, 0.691, 0.999)
    ):
        deviations.append(
            (
                "hole",
                f"STL does not have four {spec.hole_diameter:g} mm cylindrical through-holes "
                f"{spec.hole_inset:g} mm from the base corners",
            )
        )
    base_top = z + thickness
    spans = _fin_spans(_section(vertices, 2, base_top + spec.fin_height * 0.999), origin, spec)
    if not spans or not all(
        _same_spans(
            _fin_spans(_section(vertices, 2, base_top + spec.fin_height * fraction), origin, spec),
            spans,
        )
        for fraction in (0.237, 0.513)
    ):
        deviations.append(("fin", f"STL does not have {spec.fins} straight, full-depth fins"))
    if not spans or not all(
        _roots_match(_section(vertices, 1, y + depth * fraction), spans, base_top, spec.fillet)
        for fraction in (0.031, 0.287, 0.619, 0.973)
    ):
        deviations.append(
            ("fillet", f"STL does not have {spec.fillet:g} mm fillets along every fin root")
        )
    return deviations


def stl_vertices(data: bytes) -> list[Vertex]:
    vertices: list[Vertex] = []
    if len(data) >= 84:
        count = int.from_bytes(data[80:84], "little")
        if len(data) == 84 + 50 * count:
            for index in range(count):
                base = 84 + index * 50 + 12
                vertices.extend(struct.iter_unpack("<fff", data[base : base + 36]))
    if not vertices and data.startswith(b"solid"):
        for match in re.finditer(rb"vertex\s+([-+\deE.]+)\s+([-+\deE.]+)\s+([-+\deE.]+)", data):
            values = match.groups()
            vertices.append((float(values[0]), float(values[1]), float(values[2])))
    return vertices


def cube_mesh_deviations(vertices: list[Vertex], side_mm: float = 10.0) -> list[tuple[str, str]]:
    """Check a delivered cube independently of the CAD source and answer."""
    if (
        not vertices
        or len(vertices) % 3
        or not all(math.isfinite(value) for vertex in vertices for value in vertex)
    ):
        return [("mesh", "STL contains no finite, readable triangles")]
    edges = Counter(
        tuple(sorted(edge))
        for offset in range(0, len(vertices), 3)
        for edge in combinations(vertices[offset : offset + 3], 2)
    )
    if any(count != 2 for count in edges.values()):
        return [("mesh", "STL does not form a closed surface")]
    extents = [
        max(vertex[axis] for vertex in vertices) - min(vertex[axis] for vertex in vertices)
        for axis in range(3)
    ]
    if any(not _near(extent, side_mm) for extent in extents):
        return [("dimensions", f"STL extents {extents!r} are not a {side_mm:g} mm cube")]
    volume6 = 0.0
    for offset in range(0, len(vertices), 3):
        a, b, c = vertices[offset : offset + 3]
        volume6 += (
            a[0] * (b[1] * c[2] - b[2] * c[1])
            + a[1] * (b[2] * c[0] - b[0] * c[2])
            + a[2] * (b[0] * c[1] - b[1] * c[0])
        )
    volume = abs(volume6) / 6.0
    if abs(volume - side_mm**3) > 3 * side_mm * side_mm * DIM_TOL_MM:
        return [("volume", f"STL volume {volume:g} mm³ is not a {side_mm:g} mm cube")]
    return []
