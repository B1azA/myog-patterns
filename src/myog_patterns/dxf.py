"""DXF export of sheet pieces (cut, stitch, notches, fold, darts and labels)."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from .units import get_units, normalize_unit, unit_factor

_INSUNITS = {"mm": 4, "cm": 5, "in": 1}
_LAYERS = (
    ("CUT", 7),
    ("STITCH", 1),
    ("NOTCH", 5),
    ("FOLD", 5),
    ("FOLD_LINE", 5),
    ("SEAM", 3),
    ("DART", 6),
    ("LABEL", 3),
)


def _num(value: float) -> str:
    return f"{float(value):.4f}"


class _DxfWriter:
    def __init__(self, units: str):
        self.unit = normalize_unit(units)
        self.factor = unit_factor(self.unit)
        self.lines: list[str] = []

    def pair(self, code: int, value) -> None:
        self.lines.append(str(code))
        self.lines.append(str(value))

    def point(self, code: int, x: float, y: float) -> None:
        self.pair(code, _num(x))
        self.pair(code + 10, _num(y))
        self.pair(code + 20, "0.0")

    def header(self) -> None:
        metric = 1 if self.unit in ("mm", "cm") else 0
        self.pair(0, "SECTION")
        self.pair(2, "HEADER")
        self.pair(9, "$ACADVER")
        self.pair(1, "AC1009")
        self.pair(9, "$INSUNITS")
        self.pair(70, _INSUNITS[self.unit])
        self.pair(9, "$MEASUREMENT")
        self.pair(70, metric)
        self.pair(0, "ENDSEC")
        self.pair(0, "SECTION")
        self.pair(2, "TABLES")
        self.pair(0, "TABLE")
        self.pair(2, "LAYER")
        self.pair(70, len(_LAYERS))
        for name, color in _LAYERS:
            self.pair(0, "LAYER")
            self.pair(2, name)
            self.pair(70, 0)
            self.pair(62, color)
            self.pair(6, "CONTINUOUS")
        self.pair(0, "ENDTAB")
        self.pair(0, "ENDSEC")
        self.pair(0, "SECTION")
        self.pair(2, "ENTITIES")

    def finish(self) -> None:
        self.pair(0, "ENDSEC")
        self.pair(0, "EOF")

    def polyline(self, layer: str, points: np.ndarray, closed: bool) -> None:
        pts = np.asarray(points, dtype=float)
        if len(pts) < 2:
            return
        self.pair(0, "POLYLINE")
        self.pair(8, layer)
        self.pair(66, 1)
        self.pair(70, 1 if closed else 0)
        self.point(10, 0.0, 0.0)
        for x, y in pts:
            self.pair(0, "VERTEX")
            self.pair(8, layer)
            self.point(10, float(x), float(y))
        self.pair(0, "SEQEND")
        self.pair(8, layer)

    def line(self, layer: str, x1: float, y1: float, x2: float, y2: float) -> None:
        self.pair(0, "LINE")
        self.pair(8, layer)
        self.point(10, float(x1), float(y1))
        self.point(11, float(x2), float(y2))

    def text(
        self, layer: str, x: float, y: float, height: float, value: str, rotation: float = 0.0
    ) -> None:
        safe = value.replace("\n", " ")
        self.pair(0, "TEXT")
        self.pair(8, layer)
        self.point(10, float(x), float(y))
        self.pair(40, _num(height))
        self.pair(1, safe)
        if rotation:
            self.pair(50, _num(rotation))
        self.pair(7, "STANDARD")

    def dump(self) -> str:
        return "\n".join(self.lines) + "\n"


def sheet_to_dxf(
    source,
    *,
    include_text: bool = True,
    units: str | None = None,
) -> str:
    """Return pattern pieces as an ASCII DXF (R12) string without file I/O.

    `source` may be a `Sheet` (pieces are exported at their sheet layout
    positions) or any `Piece`, `BuildResult` or iterable of them (placed into a
    temporary row layout). The coordinate system is converted from SVG y-down
    to CAD y-up; coordinates and the header `$INSUNITS` use the project unit
    (or an explicit `units=` override: 'mm', 'cm' or 'inch').
    """
    from .piece import BuildResult, Piece
    from .svg import Sheet

    if isinstance(source, Sheet):
        sheet = source
    else:
        sheet = Sheet()
        items = source if isinstance(source, (list, tuple)) else [source]
        for item in items:
            if not isinstance(item, (Piece, BuildResult)):
                raise TypeError("export_dxf() expects a Sheet, Piece, BuildResult or an iterable of them")
            sheet.add(item)
    unit = normalize_unit(units) if units is not None else get_units()
    placed, sheet_width, sheet_height, _content_w, _content_h = sheet._layout()
    factor = unit_factor(unit)

    def x_form(value: float) -> float:
        return float(value) / factor

    def y_form(value: float) -> float:
        # SVG y grows downwards, CAD y grows upwards
        return float(sheet_height - value) / factor

    writer = _DxfWriter(unit)
    writer.header()
    clip_rect = (
        (0.0, 0.0, float(sheet_width), float(sheet_height))
        if sheet.fixed_width is not None
        else None
    )
    if clip_rect is not None:
        from .tiling import _clip_polyline, _clip_segment

    def add_line(layer: str, start, end) -> None:
        if clip_rect is not None:
            clipped = _clip_segment(start, end, clip_rect)
            if clipped is None:
                return
            start, end = clipped
        writer.line(
            layer,
            x_form(start[0]),
            y_form(start[1]),
            x_form(end[0]),
            y_form(end[1]),
        )

    def inside_sheet(point) -> bool:
        if clip_rect is None:
            return True
        xmin, ymin, xmax, ymax = clip_rect
        return xmin <= point[0] <= xmax and ymin <= point[1] <= ymax

    for item in placed:
        result = item.result
        shift = item.shift

        def add_polyline(layer: str, points, closed: bool) -> None:
            pts = np.asarray(points, dtype=float) + shift
            if clip_rect is not None:
                clipped = _clip_polyline(pts, clip_rect, closed=closed)
                for piece in clipped:
                    converted = np.column_stack(
                        [piece[:, 0] / factor, (sheet_height - piece[:, 1]) / factor]
                    )
                    writer.polyline(layer, converted, False)
                return
            converted = np.column_stack([pts[:, 0] / factor, (sheet_height - pts[:, 1]) / factor])
            writer.polyline(layer, converted, closed)

        add_polyline("CUT", result.cut, result.closed)
        add_polyline("STITCH", result.stitch, result.closed)
        for hole in result.holes:
            add_polyline("CUT", hole.cut, True)
            add_polyline("STITCH", hole.stitch, True)
        for edge in result.edges:
            if edge.fold:
                add_polyline("FOLD", edge.points, False)
        for fold_line in result.fold_lines:
            add_polyline("FOLD_LINE", fold_line.points, fold_line.closed)
        for seam in result.internal_seams:
            add_polyline("SEAM", seam.points, False)
            for notch in seam.notches:
                start = notch.point + shift - notch.normal * 2.0
                end = notch.point + shift + notch.normal * 2.0
                add_line("SEAM", start, end)
        if sheet.show_notches:
            notch_lists = [result.notches] + [hole.notches for hole in result.holes]
            for notches in notch_lists:
                for notch in notches:
                    start = notch.point + shift - notch.normal * sheet.notch_overhang
                    end = notch.point + shift + notch.normal * (notch.allowance + sheet.notch_overhang)
                    add_line("NOTCH", start, end)
        if sheet.show_darts:
            for dart in result.darts:
                center = dart.center + shift
                apex = dart.apex + shift
                for opening in (dart.point_a + shift, dart.point_b + shift):
                    add_line("DART", opening, apex)
                add_line("DART", center, apex)
        if include_text:
            low, high = result.bounds
            center_x = 0.5 * float(low[0] + high[0]) + shift[0]
            center_y = 0.5 * float(low[1] + high[1]) + shift[1]
            if inside_sheet((center_x, center_y)):
                writer.text("LABEL", x_form(center_x), y_form(center_y), 4.0 / factor, result.label)
            for annotation in result.annotations:
                width = max(len(annotation.text), 1) * annotation.size * 0.62
                if annotation.anchor == "middle":
                    offset = -0.5 * width
                elif annotation.anchor == "end":
                    offset = -width
                else:
                    offset = 0.0
                angle = np.radians(float(annotation.rotation))
                x_mm = float(annotation.point[0] + shift[0]) + math.cos(angle) * offset
                y_mm = float(annotation.point[1] + shift[1]) + math.sin(angle) * offset
                if not inside_sheet((x_mm, y_mm)):
                    continue
                writer.text(
                    "LABEL",
                    x_form(x_mm),
                    y_form(y_mm),
                    annotation.size / factor,
                    annotation.text,
                    rotation=annotation.rotation,
                )

    writer.finish()
    return writer.dump()


def export_dxf(
    source,
    path: str | Path,
    *,
    include_text: bool = True,
    units: str | None = None,
) -> Path:
    """Export pattern pieces to an ASCII DXF (R12) file (see `sheet_to_dxf`)."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(sheet_to_dxf(source, include_text=include_text, units=units), encoding="utf-8")
    return target
