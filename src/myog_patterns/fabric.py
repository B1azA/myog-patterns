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
)

_ROTATE_90 = np.array([[0.0, -1.0], [1.0, 0.0]], dtype=float)  # 90 degrees clockwise on an SVG screen


def _rotated_90(result: BuildResult) -> BuildResult:
    return result._transformed(lambda p: p @ _ROTATE_90.T, _ROTATE_90)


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
    """One piece placed in the fabric strip (coordinates in millimetres)."""

    index: int
    result: BuildResult          # oriented (possibly rotated 90 deg) piece geometry before the shift
    original: BuildResult        # original piece geometry
    rotated: bool
    row: int
    shift: np.ndarray            # translation to add to `result` points to place it in the strip
    low: np.ndarray              # placed bounds minimum (fabric coordinates, mm)
    high: np.ndarray             # placed bounds maximum (fabric coordinates, mm)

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
                    "row": item.row,
                }
                for item in self.placements
            ],
        }

    def save_svg(self, path: str | Path, *, margin: float | None = None, title: str | None = None) -> Path:
        """Render the fabric strip layout to an SVG (1:1 mm viewBox, labels in project units)."""
        margin_mm = 15.0 if margin is None else to_mm(margin)
        width = self.fabric_width
        length = max(self.length, 1.0)
        page_w = width + 2.0 * margin_mm
        page_h = length + 2.0 * margin_mm + 12.0
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        dwg = svgwrite.Drawing(
            str(target),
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
        dwg.save(pretty=True)
        return target


def layout_fabric(
    pieces,
    fabric_width: float,
    *,
    spacing: float = 0.0,
    allow_rotation: bool = True,
) -> FabricLayout:
    """Lay pieces out in a fabric strip of `fabric_width` (project units, e.g. 150 cm).

    Simple shelf packing: pieces are sorted by their largest bounding-box
    dimension (descending) and placed left to right across the fabric width.
    When a piece does not fit into the remaining space of the current shelf a
    new shelf is started; the total shelf heights give the fabric length
    consumed. With `allow_rotation=True` a piece may be rotated by 90 degrees
    to fit better. `spacing` is a clearance between pieces and shelves.
    The layout uses axis-aligned bounding boxes of the cut line.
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
    width_mm = to_mm(fabric_width)
    spacing_mm = to_mm(spacing)
    if not math.isfinite(width_mm) or width_mm <= 0.0:
        raise ValueError("fabric_width must be a positive length")
    if not math.isfinite(spacing_mm) or spacing_mm < 0.0:
        raise ValueError("spacing must be a non-negative length")

    items_info = []
    for index, result in enumerate(normalized):
        low, high = result.bounds
        w, h = float(high[0] - low[0]), float(high[1] - low[1])
        options = []
        if w <= width_mm + 1e-9:
            options.append((w, h, False, result, low, high))
        if allow_rotation and h <= width_mm + 1e-9:
            rotated = _rotated_90(result)
            r_low, r_high = rotated.bounds
            options.append((h, w, True, rotated, r_low, r_high))
        if not options:
            raise ValueError(
                f"piece '{result.name}' ({format_length(w, 2)} x {format_length(h, 2)}) is wider than "
                f"the fabric ({format_length(width_mm, 2)})"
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
    for index, result, options in items_info:
        chosen = None
        if current_x > 1e-9:
            fitting = [option for option in options if current_x + option[0] <= width_mm + 1e-9]
            if fitting:
                fitting.sort(key=lambda option: (max(0.0, option[1] - current_row_height), option[1], option[0]))
                chosen = fitting[0]
        if chosen is None:
            if current_row_height > 0.0 or current_x > 1e-9:
                current_y += current_row_height + spacing_mm
                row_index += 1
            current_x = 0.0
            current_row_height = 0.0
            options_sorted = sorted(options, key=lambda option: (option[1], option[0]))
            chosen = options_sorted[0]
        option_width, option_height, rotated, oriented, oriented_low, oriented_high = chosen
        shift = np.array([current_x - float(oriented_low[0]), current_y - float(oriented_low[1])], dtype=float)
        placed_low = oriented_low + shift
        placed_high = oriented_high + shift
        placements.append(
            FabricPlacement(
                index=index,
                result=oriented,
                original=result,
                rotated=rotated,
                row=row_index,
                shift=shift,
                low=placed_low,
                high=placed_high,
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
