"""Compile dimensioned finned plates to reproducible build123d scripts."""

from __future__ import annotations

from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Length = Annotated[float, Field(gt=0, allow_inf_nan=False)]
Radius = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class CornerHoles(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    diameter: Length
    inset: Length


class FinnedPlate(BaseModel):
    """A rectangular plate with full-depth fins along Y and symmetric X spacing.

    root_radius (0 = sharp) and corner_holes (null = none) are required decisions.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    width: Length
    depth: Length
    base_thickness: Length
    fin_count: Annotated[int, Field(gt=0)]
    fin_thickness: Length
    fin_height: Length
    root_radius: Radius
    corner_holes: CornerHoles | None

    @model_validator(mode="after")
    def validate_clearance(self) -> Self:
        pitch = self.width / (self.fin_count + 1)
        if self.fin_thickness / 2 + self.root_radius >= pitch:
            raise ValueError("the fin and its root fillets must fit between the outside edges")
        if self.fin_count > 1 and self.fin_thickness + 2 * self.root_radius >= pitch:
            raise ValueError(
                "the fins and their root fillets must fit between adjacent fin centers"
            )
        if self.root_radius >= self.fin_height:
            raise ValueError("the root fillet radius must be smaller than the fin height")
        if self.corner_holes:
            radius = self.corner_holes.diameter / 2
            inset = self.corner_holes.inset
            if inset <= radius or min(self.width, self.depth) <= 2 * (inset + radius):
                raise ValueError("the four corner bores must fit inside the plate without overlap")
        return self

    def applied_features(self) -> dict[str, object]:
        """What the compiled script applies, with explicit absence for skipped features."""
        return {
            "fin_count": self.fin_count,
            "root_radius": self.root_radius,
            "root_fillet_edge_count": 2 * self.fin_count if self.root_radius else 0,
            "corner_holes": self.corner_holes.model_dump() if self.corner_holes else None,
            "corner_hole_count": 4 if self.corner_holes else 0,
        }

    def script(self) -> str:
        """Produce the same self-contained source that is executed and delivered."""
        code = f"""from build123d import *

width = {self.width!r}
depth = {self.depth!r}
base_thickness = {self.base_thickness!r}
fin_count = {self.fin_count}
fin_thickness = {self.fin_thickness!r}
fin_height = {self.fin_height!r}
root_radius = {self.root_radius!r}


def corner_box(w, d, h):
    return Box(w, d, h, align=(Align.MIN, Align.MIN, Align.MIN))


base = corner_box(width, depth, base_thickness)
pitch = width / (fin_count + 1)
fins = [
    Pos((index + 1) * pitch - fin_thickness / 2, 0, base_thickness)
    * corner_box(fin_thickness, depth, fin_height)
    for index in range(fin_count)
]
part = base.fuse(*fins)
if root_radius:
    # Select the internal Y-directed edges only, excluding the plate perimeter.
    tolerance = 1e-7
    roots = (
        part.edges()
        .filter_by(Axis.Y)
        .filter_by_position(Axis.Z, base_thickness - tolerance, base_thickness + tolerance)
        .filter_by_position(Axis.X, tolerance, width - tolerance)
    )
    if len(roots) != 2 * fin_count:
        raise ValueError(f"Expected {{2 * fin_count}} fin root edges, got {{len(roots)}}")
    part = fillet(roots, root_radius)
"""
        if self.corner_holes:
            code += f"""
corner_inset = {self.corner_holes.inset!r}
hole_radius = {self.corner_holes.diameter / 2!r}
cutters = [
    Pos(x, y, -base_thickness) * Cylinder(
        hole_radius, 2 * base_thickness, align=(Align.CENTER, Align.CENTER, Align.MIN)
    )
    for x in (corner_inset, width - corner_inset)
    for y in (corner_inset, depth - corner_inset)
]
part = part.cut(*cutters)
"""
        return code + "\nshow(part, 'part')\n"
