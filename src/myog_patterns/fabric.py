"""Simple fabric strip layout: place pieces side by side into a roll of given width."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import svgwrite

from .geometry import signed_area
from .piece import BuildResult, Piece
from .units import (
    format_area,
    format_length,
    from_mm,
    from_mm2,
    get_units,
    to_mm,
    unit_label,
    using_units,
)


def _oriented_result(
    result: BuildResult, rotation: float, mirror: bool
) -> tuple[BuildResult, np.ndarray, np.ndarray]:
    """Mirror horizontally (about the bounds centre) and rotate clockwise around it."""
    low, high = result.bounds
    if rotation == 0.0 and not mirror:
        return result, low, high
    center = 0.5 * (low + high)
    angle = math.radians(rotation)
    cosine, sine = math.cos(angle), math.sin(angle)
    rotate = np.array([[cosine, -sine], [sine, cosine]], dtype=float)
    flip = np.diag([-1.0, 1.0]) if mirror else np.eye(2)
    matrix = rotate @ flip

    def point_fn(point):
        return center + (np.asarray(point, dtype=float) - center) @ matrix.T

    oriented = result._transformed(point_fn, matrix)
    oriented_low, oriented_high = oriented.bounds
    return oriented, oriented_low, oriented_high


def piece_material_area_mm2(result: BuildResult) -> float:
    """Approximate material area of a closed piece: area inside its cut line (holes subtracted)."""
    if not result.closed:
        return 0.0
    area = abs(signed_area(result.cut))
    for hole in result.holes:
        area -= abs(signed_area(hole.cut))
    return max(area, 0.0)


@dataclass
class FabricPlacement:
    """One piece placed in the fabric strip.

    ``x`` and ``y`` (project units at construction time) give the top-left
    corner of the placed bounding box in fabric coordinates: ``x`` runs across
    the roll width and ``y`` along the roll length.  ``rotation`` is clockwise
    in degrees around the piece's bounding-box centre; ``mirror=True`` flips
    the piece horizontally about that centre before rotating.

    The oriented geometry is available as ``result`` and the placed bounds in
    millimetres as ``low`` and ``high``; ``shift`` translates ``result`` to the
    roll.
    """

    original: BuildResult | Piece
    x: float = 0.0
    y: float = 0.0
    rotation: float = 0.0
    mirror: bool = False
    index: int = 0
    row: int = 0
    result: BuildResult = field(init=False)
    rotated: bool = field(init=False)
    shift: np.ndarray = field(init=False)
    low: np.ndarray = field(init=False)
    high: np.ndarray = field(init=False)

    def __post_init__(self) -> None:
        original = self.original
        if isinstance(original, Piece):
            original = original.build()
        elif not isinstance(original, BuildResult):
            raise TypeError("FabricPlacement expects a Piece or a BuildResult")
        self.original = original
        if isinstance(self.x, bool) or not isinstance(self.x, (int, float)):
            raise ValueError("fabric placement x must be a finite non-negative length")
        if isinstance(self.y, bool) or not isinstance(self.y, (int, float)):
            raise ValueError("fabric placement y must be a finite non-negative length")
        x_raw, y_raw = float(self.x), float(self.y)
        if not math.isfinite(x_raw) or not math.isfinite(y_raw) or x_raw < 0.0 or y_raw < 0.0:
            raise ValueError("fabric placement x and y must be finite non-negative lengths")
        if isinstance(self.rotation, bool) or not isinstance(self.rotation, (int, float)):
            raise ValueError("fabric placement rotation must be a finite number of degrees")
        rotation = float(self.rotation)
        if not math.isfinite(rotation):
            raise ValueError("fabric placement rotation must be a finite number of degrees")
        if not isinstance(self.mirror, bool):
            raise ValueError("fabric placement mirror must be True or False")
        self.rotation = rotation
        x_mm, y_mm = to_mm(x_raw), to_mm(y_raw)
        oriented, oriented_low, oriented_high = _oriented_result(original, rotation, self.mirror)
        shift = np.array([x_mm - float(oriented_low[0]), y_mm - float(oriented_low[1])], dtype=float)
        self.result = oriented
        self.rotated = not math.isclose(rotation % 360.0, 0.0, abs_tol=1e-9)
        self.shift = shift
        self.low = oriented_low + shift
        self.high = oriented_high + shift

    @property
    def size(self) -> np.ndarray:
        return self.high - self.low

    @property
    def width(self) -> float:
        return float(self.high[0] - self.low[0])

    @property
    def height(self) -> float:
        return float(self.high[1] - self.low[1])


@dataclass
class FabricLayout:
    """Result of `layout_fabric`: placements in a strip of width `fabric_width` mm and `length` mm."""

    fabric_width: float
    length: float
    placements: list[FabricPlacement] = field(default_factory=list)
    spacing: float = 0.0

    @property
    def area_mm2(self) -> float:
        """Total fabric strip area used (width x length)."""
        return self.fabric_width * self.length

    @property
    def material_area_mm2(self) -> float:
        return float(sum(piece_material_area_mm2(item.result) for item in self.placements))

    @property
    def utilization(self) -> float:
        """Fraction 0..1 of the fabric strip area occupied by piece material (cut outlines)."""
        if self.area_mm2 <= 0.0:
            return 0.0
        return self.material_area_mm2 / self.area_mm2

    @classmethod
    def from_placements(
        cls,
        fabric_width: float,
        placements,
        *,
        spacing: float = 0.0,
    ) -> "FabricLayout":
        """Build a layout from explicit :class:`FabricPlacement` objects.

        ``fabric_width`` and ``spacing`` are in project units.  Each placement
        must lie inside the roll width (its low/high bounds in millimetres are
        checked); overlap between placements is not rejected so interactive
        editors can lay out pieces first and warn separately.  The consumed
        length is the farthest placed ``high`` bound along the roll.
        """
        if isinstance(fabric_width, bool) or not isinstance(fabric_width, (int, float)):
            raise ValueError("fabric_width must be a positive length")
        width_mm = to_mm(float(fabric_width))
        spacing_mm = to_mm(float(spacing))
        if not math.isfinite(width_mm) or width_mm <= 0.0:
            raise ValueError("fabric_width must be a positive length")
        if not math.isfinite(spacing_mm) or spacing_mm < 0.0:
            raise ValueError("spacing must be a non-negative length")
        items = list(placements)
        if not items:
            raise ValueError("FabricLayout.from_placements() needs at least one placement")
        normalized: list[FabricPlacement] = []
        for item in items:
            if not isinstance(item, FabricPlacement):
                raise TypeError("FabricLayout.from_placements() expects FabricPlacement objects")
            if float(item.low[0]) < -1e-7 or float(item.high[0]) > width_mm + 1e-7:
                raise ValueError(
                    f"piece '{item.original.name}' ({format_length(item.width, 2)} wide at "
                    f"{format_length(float(item.low[0]), 2)}) does not fit in the fabric width "
                    f"{format_length(width_mm, 2)}"
                )
            if float(item.low[1]) < -1e-7:
                raise ValueError(f"fabric placement for '{item.original.name}' has a negative y position")
            normalized.append(item)
        for index, item in enumerate(normalized):
            item.index = index
        length = max(float(item.high[1]) for item in normalized)
        return cls(fabric_width=width_mm, length=length, placements=normalized, spacing=spacing_mm)

    def summary(self) -> str:
        lines = [
            f"Fabric layout: width {format_length(self.fabric_width, 2)}, "
            f"length used {format_length(self.length, 2)}",
            f"  pieces: {len(self.placements)}, spacing: {format_length(self.spacing, None)}",
            f"  material area: {format_area(self.material_area_mm2, 2)}, "
            f"fabric area: {format_area(self.area_mm2, 2)}, "
            f"utilization: {self.utilization * 100.0:.1f} %",
        ]
        for item in self.placements:
            rotated = " rotated" if item.rotated else ""
            lines.append(
                f"  {item.index + 1}. '{item.original.name}' {format_length(item.width, 2)} x "
                f"{format_length(item.height, 2)} at ({format_length(float(item.low[0]), 2)}, "
                f"{format_length(float(item.low[1]), 2)}) row {item.row + 1}{rotated}"
            )
        return "\n".join(lines)

    def to_dict(self) -> dict:
        unit = get_units()
        return {
            "units": unit,
            "fabric_width": from_mm(self.fabric_width),
            "length": from_mm(self.length),
            "spacing": from_mm(self.spacing),
            "fabric_area": from_mm2(self.area_mm2),
            "material_area": from_mm2(self.material_area_mm2),
            "utilization": self.utilization,
            "placements": [
                {
                    "name": item.original.name,
                    "label": item.original.label,
                    "x": from_mm(float(item.low[0])),
                    "y": from_mm(float(item.low[1])),
                    "width": from_mm(item.width),
                    "height": from_mm(item.height),
                    "rotated": item.rotated,
                    "rotation": item.rotation,
                    "mirror": item.mirror,
                    "row": item.row,
                }
                for item in self.placements
            ],
        }

    def to_svg_string(
        self,
        *,
        margin: float | None = None,
        title: str | None = None,
        show_info: bool = True,
    ) -> str:
        """Render the fabric strip layout as an SVG string (1:1 mm viewBox).

        Set ``margin=0`` and ``show_info=False`` for a page that matches the
        roll rectangle exactly (used by interactive editors).
        """
        margin_mm = 15.0 if margin is None else to_mm(margin)
        width = self.fabric_width
        length = max(self.length, 1.0)
        page_w = width + 2.0 * margin_mm
        page_h = length + 2.0 * margin_mm + (12.0 if show_info else 0.0)
        dwg = svgwrite.Drawing(
            size=(f"{page_w:.2f}mm", f"{page_h:.2f}mm"),
            viewBox=f"0 0 {page_w:.2f} {page_h:.2f}",
        )
        dwg.set_desc(title=title or "myog-patterns fabric layout")
        dwg.add(
            dwg.rect(
                insert=(margin_mm, margin_mm),
                size=(width, length),
                fill="#fafafa",
                stroke="#000000",
                stroke_width=0.5,
                class_="fabric",
            )
        )
        for item in self.placements:
            shift = item.shift + np.array([margin_mm, margin_mm], dtype=float)
            group = dwg.g(id=f"fabric_piece_{item.index + 1}")
            for points, color, dash, css, closed in (
                (item.result.cut, "#000000", None, "cut", item.result.closed),
                (item.result.stitch, "#d32f2f", "4,3", "stitch", item.result.closed),
            ):
                pts = [(round(float(x), 3), round(float(y), 3)) for x, y in points + shift]
                shape = dwg.polygon if closed else dwg.polyline
                attributes = dict(fill="none", stroke=color, stroke_width=0.5 if color == "#000000" else 0.4, stroke_linejoin="round", class_=css)
                if dash:
                    attributes["stroke_dasharray"] = dash
                group.add(shape(pts, **attributes))
            for hole in item.result.holes:
                for points, color, dash, css in (
                    (hole.cut, "#000000", None, "cut hole-cut"),
                    (hole.stitch, "#d32f2f", "4,3", "stitch hole-stitch"),
                ):
                    pts = [(round(float(x), 3), round(float(y), 3)) for x, y in points + shift]
                    attributes = dict(fill="none", stroke=color, stroke_width=0.5 if color == "#000000" else 0.4, stroke_linejoin="round", class_=css)
                    if dash:
                        attributes["stroke_dasharray"] = dash
                    group.add(dwg.polygon(pts, **attributes))
            for fold_line in item.result.fold_lines:
                pts = [(round(float(x), 3), round(float(y), 3)) for x, y in fold_line.points + shift]
                shape = dwg.polygon if fold_line.closed else dwg.polyline
                group.add(
                    shape(
                        pts,
                        fill="none",
                        stroke="#1565c0",
                        stroke_width=0.35,
                        stroke_dasharray="2,1.6",
                        stroke_linejoin="round",
                        class_="hem-fold",
                    )
                )
            for seam in item.result.internal_seams:
                pts = [(round(float(x), 3), round(float(y), 3)) for x, y in seam.points + shift]
                group.add(
                    dwg.polyline(
                        pts,
                        fill="none",
                        stroke="#0f766e",
                        stroke_width=0.4,
                        stroke_dasharray="5,2,1.2,2",
                        stroke_linejoin="round",
                        stroke_linecap="round",
                        class_="internal-seam",
                    )
                )
                for notch in seam.notches:
                    point = notch.point + shift
                    start = point - notch.normal * 2.0
                    end = point + notch.normal * 2.0
                    group.add(
                        dwg.line(
                            start=(round(float(start[0]), 3), round(float(start[1]), 3)),
                            end=(round(float(end[0]), 3), round(float(end[1]), 3)),
                            stroke="#0f766e",
                            stroke_width=0.35,
                            class_="internal-seam-notch",
                        )
                    )
            center_x = 0.5 * float(item.low[0] + item.high[0]) + margin_mm
            center_y = 0.5 * float(item.low[1] + item.high[1]) + margin_mm
            group.add(
                dwg.text(
                    item.original.label,
                    insert=(round(center_x, 3), round(center_y, 3)),
                    text_anchor="middle",
                    font_size="4",
                    font_family="sans-serif",
                    fill="#222222",
                )
            )
            group.add(
                dwg.text(
                    f"{from_mm(item.width):.1f} x {from_mm(item.height):.1f} {unit_label()}",
                    insert=(round(center_x, 3), round(center_y + 4.4, 3)),
                    text_anchor="middle",
                    font_size="2.8",
                    font_family="sans-serif",
                    fill="#666666",
                )
            )
            dwg.add(group)
        if show_info:
            info = (
                f"Fabric: {format_length(width, 2)} wide x {format_length(length, 2)} long | "
                f"utilization {self.utilization * 100.0:.1f} %"
            )
            if title:
                info = f"{title} | {info}"
            dwg.add(
                dwg.text(
                    info,
                    insert=(margin_mm, round(page_h - margin_mm - 1.0, 3)),
                    font_size="4",
                    font_family="sans-serif",
                    fill="#111111",
                )
            )
        return dwg.tostring()

    def save_svg(
        self,
        path: str | Path,
        *,
        margin: float | None = None,
        title: str | None = None,
        show_info: bool = True,
    ) -> Path:
        """Render the fabric strip layout to an SVG file (see `to_svg_string`)."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            self.to_svg_string(margin=margin, title=title, show_info=show_info),
            encoding="utf-8",
        )
        return target


def layout_fabric(
    pieces,
    fabric_width: float,
    *,
    spacing: float = 0.0,
    allow_rotation: bool = True,
    lock_grainline: bool = True,
    use_quantity: bool = True,
) -> FabricLayout:
    """Lay pieces out in a fabric strip of `fabric_width` (project units, e.g. 150 cm).

    Simple shelf packing: pieces are sorted by their largest bounding-box
    dimension (descending) and placed left to right across the fabric width.
    When a piece does not fit into the remaining space of the current shelf a
    new shelf is started; the total shelf heights give the fabric length
    consumed. With `allow_rotation=True` a piece may be rotated by 90 degrees
    to fit better; with `lock_grainline=True` (default) pieces that have
    ``grainline`` set are never rotated automatically. `spacing` is a clearance
    between pieces and shelves. With ``use_quantity=True`` (default) each piece
    is repeated according to its structured ``quantity`` field; set it to
    False for one placement per input item. The layout uses axis-aligned
    bounding boxes of the cut line.

    The result uses :class:`FabricPlacement` objects with explicit x/y/rotation
    coordinates, so it can be edited or re-created with
    :meth:`FabricLayout.from_placements`.
    """
    from .svg import Sheet

    if isinstance(pieces, Sheet):
        results = pieces.results
    elif isinstance(pieces, (Piece, BuildResult)):
        results = [pieces]
    else:
        results = list(pieces)
    if not results:
        raise ValueError("layout_fabric() needs at least one piece")
    normalized: list[BuildResult] = []
    for item in results:
        if isinstance(item, Piece):
            normalized.append(item.build())
        elif isinstance(item, BuildResult):
            normalized.append(item)
        else:
            raise TypeError("layout_fabric() expects Piece or BuildResult objects")
    if use_quantity:
        expanded: list[BuildResult] = []
        for result in normalized:
            expanded.extend([result] * result.quantity)
        normalized = expanded
    if isinstance(fabric_width, bool) or not isinstance(fabric_width, (int, float)):
        raise ValueError("fabric_width must be a positive length")
    if isinstance(spacing, bool) or not isinstance(spacing, (int, float)):
        raise ValueError("spacing must be a non-negative length")
    width_mm = to_mm(float(fabric_width))
    spacing_mm = to_mm(float(spacing))
    if not math.isfinite(width_mm) or width_mm <= 0.0:
        raise ValueError("fabric_width must be a positive length")
    if not math.isfinite(spacing_mm) or spacing_mm < 0.0:
        raise ValueError("spacing must be a non-negative length")

    items_info = []
    for index, result in enumerate(normalized):
        low, high = result.bounds
        w, h = float(high[0] - low[0]), float(high[1] - low[1])
        options: list[tuple[float, float, float]] = []
        if w <= width_mm + 1e-9:
            options.append((w, h, 0.0))
        grainline_locked = bool(lock_grainline and result.grainline is not None)
        if allow_rotation and not grainline_locked and h <= width_mm + 1e-9:
            options.append((h, w, 90.0))
        if not options:
            hint = " (rotation locked by grainline)" if grainline_locked and not allow_rotation else ""
            if grainline_locked and allow_rotation:
                hint = " (rotation locked by grainline)"
            raise ValueError(
                f"piece '{result.name}' ({format_length(w, 2)} x {format_length(h, 2)}) is wider than "
                f"the fabric ({format_length(width_mm, 2)}){hint}"
            )
        items_info.append((index, result, options))
    items_info.sort(
        key=lambda entry: (
            -max(entry[2][0][0], entry[2][0][1]),
            -(entry[2][0][0] * entry[2][0][1]),
            entry[0],
        )
    )

    placements: list[FabricPlacement] = []
    current_x = 0.0
    current_y = 0.0
    current_row_height = 0.0
    row_index = 0
    # FabricPlacement takes x/y in project units; internal coordinates are mm.
    with using_units("mm"):
        for index, result, options in items_info:
            chosen = None
            if current_x > 1e-9:
                fitting = [option for option in options if current_x + option[0] <= width_mm + 1e-9]
                if fitting:
                    fitting.sort(
                        key=lambda option: (max(0.0, option[1] - current_row_height), option[1], option[0])
                    )
                    chosen = fitting[0]
            if chosen is None:
                if current_row_height > 0.0 or current_x > 1e-9:
                    current_y += current_row_height + spacing_mm
                    row_index += 1
                current_x = 0.0
                current_row_height = 0.0
                options_sorted = sorted(options, key=lambda option: (option[1], option[0]))
                chosen = options_sorted[0]
            option_width, option_height, rotation = chosen
            placements.append(
                FabricPlacement(
                    original=result,
                    x=current_x,
                    y=current_y,
                    rotation=rotation,
                    mirror=False,
                    index=index,
                    row=row_index,
                )
            )
            current_x += option_width + spacing_mm
            current_row_height = max(current_row_height, option_height)
    total_length = current_y + current_row_height
    placements.sort(key=lambda item: (item.low[1], item.low[0], item.index))
    for new_index, item in enumerate(placements):
        item.index = new_index
    return FabricLayout(
        fabric_width=width_mm,
        length=float(total_length),
        placements=placements,
        spacing=spacing_mm,
    )
