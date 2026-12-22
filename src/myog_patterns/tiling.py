"""Tiled printing: split a sheet into pages of a chosen paper format (SVG + PDF)."""

from __future__ import annotations

import io
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import svgwrite

from .geometry import left_normal
from .svg import (
    TABLE_COLUMNS,
    TABLE_FONT_SIZE,
    TABLE_ROW_HEIGHT,
    TABLE_TOP_GAP,
    Sheet,
    _polyline_point,
    _table_rows,
)
from .units import format_length, from_mm, get_units, to_mm, unit_label

# Paper sizes in millimetres (portrait: width x height).
PAPER_SIZES_MM: dict[str, tuple[float, float]] = {
    "A0": (841.0, 1189.0),
    "A1": (594.0, 841.0),
    "A2": (420.0, 594.0),
    "A3": (297.0, 420.0),
    "A4": (210.0, 297.0),
    "A5": (148.0, 210.0),
    "A6": (105.0, 148.0),
    "Letter": (215.9, 279.4),
    "Legal": (215.9, 355.6),
    "Tabloid": (279.4, 431.8),
    "Ledger": (431.8, 279.4),
    "Executive": (184.15, 266.7),
}
_PAPER_ALIASES = {name.lower(): name for name in PAPER_SIZES_MM}
_PAPER_ALIASES.update(
    {
        "a0": "A0",
        "a1": "A1",
        "a2": "A2",
        "a3": "A3",
        "a4": "A4",
        "a5": "A5",
        "a6": "A6",
        "letter": "Letter",
        "us letter": "Letter",
        "legal": "Legal",
        "us legal": "Legal",
        "tabloid": "Tabloid",
        "ledger": "Ledger",
        "executive": "Executive",
    }
)


@dataclass
class TiledPage:
    index: int
    column: int
    row: int
    x0: float
    y0: float
    svg_path: Path | None = None
    svg: str | None = None
    page_width: float = 0.0
    page_height: float = 0.0


@dataclass
class TiledOutput:
    directory: Path
    page_name: str
    page_width: float
    page_height: float
    columns: int
    rows: int
    overlap: float
    printable_margin: float
    pages: list[TiledPage] = field(default_factory=list)
    svg_paths: list[Path] = field(default_factory=list)
    pdf_path: Path | None = None

    @property
    def page_count(self) -> int:
        return len(self.pages)

    def summary(self) -> str:
        lines = [
            f"Tiled print: {self.page_name} {self.page_width:.2f} x {self.page_height:.2f} mm, "
            f"{self.columns} x {self.rows} = {self.page_count} pages",
            f"  overlap: {self.overlap:.1f} mm, printable margin: {self.printable_margin:.1f} mm",
        ]
        if self.svg_paths:
            lines.append(f"  SVG pages: {self.directory} ({len(self.svg_paths)} files)")
        if self.pdf_path is not None:
            lines.append(f"  PDF: {self.pdf_path}")
        return "\n".join(lines)


def resolve_paper(page: str) -> tuple[str, float, float]:
    if not isinstance(page, str):
        raise ValueError(f"Unsupported paper format {page!r}")
    key = page.strip().lower()
    if key not in _PAPER_ALIASES:
        supported = ", ".join(PAPER_SIZES_MM)
        raise ValueError(f"Unsupported paper format {page!r}; supported: {supported}")
    name = _PAPER_ALIASES[key]
    return (name, *PAPER_SIZES_MM[name])


def _clip_segment(p0, p1, rect):
    xmin, ymin, xmax, ymax = rect
    x0, y0 = float(p0[0]), float(p0[1])
    x1, y1 = float(p1[0]), float(p1[1])
    dx, dy = x1 - x0, y1 - y0
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x0 - xmin), (dx, xmax - x0), (-dy, y0 - ymin), (dy, ymax - y0)):
        if abs(p) < 1e-15:
            if q < 0.0:
                return None
            continue
        r = q / p
        if p < 0.0:
            if r > t1:
                return None
            if r > t0:
                t0 = r
        else:
            if r < t0:
                return None
            if r < t1:
                t1 = r
    return (x0 + t0 * dx, y0 + t0 * dy), (x0 + t1 * dx, y0 + t1 * dy)


def _clip_polyline(points, rect, closed: bool = False) -> list[np.ndarray]:
    pts = [tuple(map(float, p)) for p in points]
    if len(pts) < 2:
        return []
    if closed and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) > 1e-9:
        pts.append(pts[0])
    result: list[np.ndarray] = []
    current: list[tuple[float, float]] = []
    for a, b in zip(pts[:-1], pts[1:]):
        clipped = _clip_segment(a, b, rect)
        if clipped is None:
            if len(current) > 1:
                result.append(np.array(current, dtype=float))
            current = []
            continue
        ca, cb = clipped
        if not current:
            current = [ca, cb]
        elif math.hypot(ca[0] - current[-1][0], ca[1] - current[-1][1]) < 1e-7:
            current.append(cb)
        else:
            if len(current) > 1:
                result.append(np.array(current, dtype=float))
            current = [ca, cb]
    if len(current) > 1:
        result.append(np.array(current, dtype=float))
    return result


def _inside(point, rect, pad: float = 0.0) -> bool:
    xmin, ymin, xmax, ymax = rect
    return xmin - pad <= point[0] <= xmax + pad and ymin - pad <= point[1] <= ymax + pad


def _draw_polylines(container, dwg, polylines, stroke, width, dash=None, css_class=None, linecap="round"):
    for pts in polylines:
        if len(pts) < 2:
            continue
        attributes = dict(
            points=[(round(float(x), 3), round(float(y), 3)) for x, y in pts],
            fill="none",
            stroke=stroke,
            stroke_width=width,
            stroke_linejoin="round",
            stroke_linecap=linecap,
        )
        if dash:
            attributes["stroke_dasharray"] = dash
        if css_class:
            attributes["class_"] = css_class
        container.add(dwg.polyline(**attributes))


def _add_scissors(dwg, container, x: float, y: float, angle: float, color: str) -> None:
    """Draw a small vector scissors symbol beside a trim guide line."""
    group = dwg.g(
        class_="trim-scissors",
        transform=f"translate({x:.3f} {y:.3f}) rotate({angle:g})",
    )
    stroke = dict(stroke=color, stroke_width=0.28, stroke_linecap="round", fill="none")
    # Blades cross at the pivot (0, 0) and point towards negative x.
    group.add(dwg.line(start=(-3.0, -1.2), end=(1.2, 0.48), **stroke))
    group.add(dwg.line(start=(-3.0, 1.2), end=(1.2, -0.48), **stroke))
    # Pivot and the two finger rings.
    group.add(dwg.circle(center=(0.0, 0.0), r=0.3, fill=color, stroke="none"))
    group.add(dwg.circle(center=(1.95, 1.0), r=0.68, **stroke))
    group.add(dwg.circle(center=(1.95, -1.0), r=0.68, **stroke))
    group.add(dwg.line(start=(1.2, 0.48), end=(1.45, 0.72), **stroke))
    group.add(dwg.line(start=(1.2, -0.48), end=(1.45, -0.72), **stroke))
    container.add(group)


def _metadata_lines(result) -> list[tuple[str, float, str, str]]:
    lines: list[tuple[str, float, str, str]] = [(result.label, 4.0, "normal", "#222222")]
    size = result.size
    lines.append(
        (
            f"{from_mm(float(size[0])):.1f} x {from_mm(float(size[1])):.1f} {unit_label()}",
            2.8,
            "normal",
            "#666666",
        )
    )
    if result.qty:
        lines.append((result.qty, 3.0, "normal", "#222222"))
    if result.material:
        lines.append((f"Material: {result.material}", 2.8, "normal", "#444444"))
    if result.on_fold:
        lines.append(("Cut on fold", 2.8, "normal", "#1565c0"))
    if result.note:
        lines.append((f"Note: {result.note}", 2.8, "normal", "#444444"))
    return lines


def _render_tile(
    sheet: Sheet,
    placed,
    sheet_width: float,
    sheet_height: float,
    page_width: float,
    page_height: float,
    margin: float,
    tile_w: float,
    tile_h: float,
    x0: float,
    y0: float,
    page_number: int,
    page_count: int,
    column_index: int,
    row_index: int,
    columns: int,
    rows: int,
    overlap: float,
    sheet_name: str,
) -> str:
    dwg = svgwrite.Drawing(
        size=(f"{page_width:.2f}mm", f"{page_height:.2f}mm"),
        viewBox=f"0 0 {page_width:.2f} {page_height:.2f}",
    )
    dwg.set_desc(title=f"Tiled pattern sheet - page {page_number}/{page_count}")
    tile_rect = (margin, margin, margin + tile_w, margin + tile_h)
    tx = margin - x0
    ty = margin - y0
    content_shift = np.array([tx, ty], dtype=float)

    # ---- clipped sheet content -------------------------------------------
    for item in placed:
        result = item.result
        shift = item.shift + content_shift
        group = dwg.g(id=f"tile_{page_number}_{result.name}")

        def stroke_points(points, color, width, dash=None, css_class=None, closed=False):
            polys = _clip_polyline(points, tile_rect, closed=closed)
            _draw_polylines(group, dwg, polys, color, width, dash=dash, css_class=css_class)

        stroke_points(result.cut + shift, sheet.cut_color, 0.5, css_class="cut", closed=result.closed)
        stroke_points(
            result.stitch + shift,
            sheet.stitch_color,
            0.4,
            dash="4,3",
            css_class="stitch",
            closed=result.closed,
        )
        for hole in result.holes:
            stroke_points(hole.cut + shift, sheet.cut_color, 0.5, css_class="cut hole-cut", closed=True)
            stroke_points(
                hole.stitch + shift,
                sheet.stitch_color,
                0.4,
                dash="4,3",
                css_class="stitch hole-stitch",
                closed=True,
            )
        # fold edges
        for edge in result.edges:
            if edge.fold:
                stroke_points(
                    edge.points + shift,
                    sheet.fold_color,
                    0.45,
                    dash="6,2,1.5,2",
                    css_class="fold",
                )
                middle, tangent = _polyline_point(edge.points, 0.5)
                outward = left_normal(tangent) * result.outward_sign
                label_point = middle - outward * 3.6 + shift
                if _inside(label_point, tile_rect, pad=1.0):
                    angle = math.degrees(math.atan2(float(tangent[1]), float(tangent[0])))
                    if angle > 90.0 or angle < -90.0:
                        angle += 180.0
                    lx, ly = float(label_point[0]), float(label_point[1])
                    group.add(
                        dwg.text(
                            "cut on fold",
                            insert=(round(lx, 3), round(ly, 3)),
                            text_anchor="middle",
                            font_size="2.8",
                            font_family="sans-serif",
                            fill=sheet.fold_color,
                            transform=f"rotate({angle:.2f} {lx:.2f} {ly:.2f})",
                            class_="fold-label",
                        )
                    )
        # hem fold lines
        if sheet.show_fold_lines:
            for fold_line in result.fold_lines:
                stroke_points(
                    fold_line.points + shift,
                    sheet.fold_color,
                    0.35,
                    dash="2,1.6",
                    css_class="hem-fold",
                    closed=fold_line.closed,
                )
                if len(fold_line.points) >= 2:
                    middle, tangent = _polyline_point(fold_line.points, 0.5)
                    outward = left_normal(tangent) * result.outward_sign
                    label_point = middle - outward * 2.4 + shift
                    if _inside(label_point, tile_rect, pad=1.0):
                        angle = math.degrees(math.atan2(float(tangent[1]), float(tangent[0])))
                        if angle > 90.0 or angle < -90.0:
                            angle += 180.0
                        lx, ly = float(label_point[0]), float(label_point[1])
                        group.add(
                            dwg.text(
                                "fold",
                                insert=(round(lx, 3), round(ly, 3)),
                                text_anchor="middle",
                                font_size="2.4",
                                font_family="sans-serif",
                                fill=sheet.fold_color,
                                transform=f"rotate({angle:.2f} {lx:.2f} {ly:.2f})",
                                class_="hem-fold-label",
                            )
                        )
        # internal seams
        if getattr(sheet, "show_internal_seams", True):
            seam_color = getattr(sheet, "internal_seam_color", "#0f766e")
            for seam in result.internal_seams:
                stroke_points(
                    seam.points + shift,
                    seam_color,
                    0.4,
                    dash="5,2,1.2,2",
                    css_class="internal-seam",
                )
                if len(seam.points) >= 2 and seam.label:
                    middle, tangent = _polyline_point(seam.points, 0.5)
                    normal = left_normal(tangent)
                    label_point = middle - normal * 2.6 + shift
                    if _inside(label_point, tile_rect, pad=1.0):
                        angle = math.degrees(math.atan2(float(tangent[1]), float(tangent[0])))
                        if angle > 90.0 or angle < -90.0:
                            angle += 180.0
                        lx, ly = float(label_point[0]), float(label_point[1])
                        group.add(
                            dwg.text(
                                seam.label,
                                insert=(round(lx, 3), round(ly, 3)),
                                text_anchor="middle",
                                font_size="2.4",
                                font_family="sans-serif",
                                fill=seam_color,
                                transform=f"rotate({angle:.2f} {lx:.2f} {ly:.2f})",
                                class_="internal-seam-label",
                            )
                        )
                for notch in seam.notches:
                    point = notch.point + shift
                    start = point - notch.normal * 2.0
                    end = point + notch.normal * 2.0
                    clipped = _clip_segment(start, end, tile_rect)
                    if clipped is not None:
                        _draw_polylines(
                            group,
                            dwg,
                            [np.array(clipped)],
                            seam_color,
                            0.35,
                            css_class="internal-seam-notch",
                        )
        # notches
        if sheet.show_notches:
            notch_lists = [result.notches] + [hole.notches for hole in result.holes]
            for notches in notch_lists:
                for notch in notches:
                    point = notch.point + shift
                    normal = notch.normal
                    start = point - normal * sheet.notch_overhang
                    end = point + normal * (notch.allowance + sheet.notch_overhang)
                    stroke_points([start, end], sheet.notch_color, 0.35, css_class="notch")
                    if notch.label:
                        label_point = end + normal * 1.6
                        if _inside(label_point, tile_rect, pad=1.0):
                            group.add(
                                dwg.text(
                                    notch.label,
                                    insert=(round(float(label_point[0]), 3), round(float(label_point[1]), 3)),
                                    text_anchor="middle",
                                    font_size="2.6",
                                    font_family="sans-serif",
                                    fill=sheet.notch_color,
                                    class_="notch-label",
                                )
                            )
        # darts
        if sheet.show_darts:
            for dart in result.darts:
                point_a = dart.point_a + shift
                point_b = dart.point_b + shift
                center = dart.center + shift
                apex = dart.apex + shift
                for p0, p1, width, dash, css in (
                    (point_a, apex, 0.35, None, "dart"),
                    (point_b, apex, 0.35, None, "dart"),
                    (center, apex, 0.25, "2,2", "dart-center"),
                ):
                    clipped = _clip_segment(p0, p1, tile_rect)
                    if clipped is not None:
                        _draw_polylines(
                            group,
                            dwg,
                            [np.array(clipped)],
                            sheet.dart_color,
                            width,
                            dash=dash,
                            css_class=css,
                        )
                if dart.label:
                    direction = apex - center
                    length = float(np.linalg.norm(direction))
                    label_point = center + direction * (0.35 if length > 0 else 0.0)
                    if _inside(label_point, tile_rect, pad=1.0):
                        group.add(
                            dwg.text(
                                dart.label,
                                insert=(round(float(label_point[0]), 3), round(float(label_point[1]), 3)),
                                text_anchor="middle",
                                font_size="2.6",
                                font_family="sans-serif",
                                fill=sheet.dart_color,
                                class_="dart-label",
                            )
                        )
        # edge labels
        if sheet.show_edge_labels:
            groups = [(result.edges, result.outward_sign)] + [
                (hole.edges, hole.outward_sign) for hole in result.holes
            ]
            for edges, outward_sign in groups:
                for edge in edges:
                    middle, tangent = _polyline_point(edge.points, 0.5)
                    outward = left_normal(tangent) * outward_sign
                    label_point = middle - outward * 3.4 + shift
                    if _inside(label_point, tile_rect, pad=1.0):
                        group.add(
                            dwg.text(
                                edge.letter,
                                insert=(round(float(label_point[0]), 3), round(float(label_point[1]), 3)),
                                text_anchor="middle",
                                font_size="3.2",
                                font_family="sans-serif",
                                font_weight="bold",
                                fill=sheet.edge_label_color,
                                class_="edge-label",
                            )
                        )
        # grainline
        if result.grainline:
            low = item.low + shift
            high = item.high + shift
            center_x = 0.5 * float(low[0] + high[0])
            center_y = 0.5 * float(low[1] + high[1])
            size_x = float(high[0] - low[0])
            size_y = float(high[1] - low[1])
            color = "#444444"
            grain_segments: list[tuple[tuple[float, float], tuple[float, float]]] = []
            grain_text = None
            if result.grainline == "vertical":
                x = max(float(low[0]) + 5.0, center_x - 0.3 * size_x)
                length = max(10.0, min(30.0, 0.45 * size_y))
                y_a, y_b = center_y - 0.5 * length, center_y + 0.5 * length
                grain_segments.extend(
                    [
                        ((x, y_a), (x, y_b)),
                        ((x, y_a), (x + 1.4, y_a + 2.8)),
                        ((x, y_a), (x - 1.4, y_a + 2.8)),
                        ((x, y_b), (x + 1.4, y_b - 2.8)),
                        ((x, y_b), (x - 1.4, y_b - 2.8)),
                    ]
                )
                grain_text = ("grain", (x - 1.2, center_y), f"rotate(-90 {x - 1.2:.2f} {center_y:.2f})")
            else:
                y = max(float(low[1]) + 5.0, center_y - 0.3 * size_y)
                length = max(12.0, min(34.0, 0.5 * size_x))
                x_a, x_b = center_x - 0.5 * length, center_x + 0.5 * length
                grain_segments.extend(
                    [
                        ((x_a, y), (x_b, y)),
                        ((x_a, y), (x_a + 2.8, y + 1.4)),
                        ((x_a, y), (x_a + 2.8, y - 1.4)),
                        ((x_b, y), (x_b - 2.8, y + 1.4)),
                        ((x_b, y), (x_b - 2.8, y - 1.4)),
                    ]
                )
                grain_text = ("grain", (center_x, y - 1.2), None)
            for a, b in grain_segments:
                clipped = _clip_segment(a, b, tile_rect)
                if clipped is not None:
                    _draw_polylines(group, dwg, [np.array(clipped)], color, 0.35, css_class="grainline")
            if grain_text is not None and _inside(grain_text[1], tile_rect, pad=1.0):
                attributes = dict(
                    insert=(round(grain_text[1][0], 3), round(grain_text[1][1], 3)),
                    text_anchor="middle",
                    font_size="2.2",
                    font_family="sans-serif",
                    fill=color,
                )
                if grain_text[2]:
                    attributes["transform"] = grain_text[2]
                group.add(dwg.text(grain_text[0], **attributes))
        # metadata block
        low = item.low + shift
        high = item.high + shift
        center_x = 0.5 * float(low[0] + high[0])
        center_y = 0.5 * float(low[1] + high[1])
        lines = _metadata_lines(result)
        heights = [font_size * 1.2 + 0.8 for _text, font_size, _weight, _color in lines]
        cursor = center_y - 0.5 * sum(heights)
        for (text, font_size, weight, color), height in zip(lines, heights):
            baseline = cursor + font_size * 0.95
            if _inside((center_x, baseline), tile_rect, pad=1.0):
                group.add(
                    dwg.text(
                        text,
                        insert=(round(center_x, 3), round(baseline, 3)),
                        text_anchor="middle",
                        font_size=str(font_size),
                        font_weight=weight,
                        font_family="sans-serif",
                        fill=color,
                        class_="piece-label",
                    )
                )
            cursor += height
        # free text annotations
        for annotation in result.annotations:
            point = annotation.point + shift
            if not _inside(point, tile_rect, pad=1.0):
                continue
            x = round(float(point[0]), 3)
            y = round(float(point[1]), 3)
            attributes = dict(
                insert=(x, y),
                text_anchor=annotation.anchor,
                font_size=str(annotation.size),
                font_family="sans-serif",
                fill=annotation.color,
                class_="annotation",
            )
            if annotation.rotation:
                attributes["transform"] = f"rotate({annotation.rotation:g} {x} {y})"
            group.add(dwg.text(annotation.text, **attributes))
        # point markers
        if sheet.show_points:
            for joint in result.joints:
                point = joint.point + shift
                if _inside(point, tile_rect, pad=1.0):
                    group.add(
                        dwg.circle(
                            center=(round(float(point[0]), 3), round(float(point[1]), 3)),
                            r=0.8,
                            fill="#ffffff",
                            stroke="#555555",
                            stroke_width=0.2,
                        )
                    )
                    group.add(
                        dwg.text(
                            f"p{joint.index}",
                            insert=(round(float(point[0]) + 1.3, 3), round(float(point[1]) - 1.1, 3)),
                            font_size="2.6",
                            font_family="sans-serif",
                            fill="#555555",
                        )
                    )
        # length table
        if sheet.show_length_table:
            table_rows = _table_rows(result)
            x = float(low[0])
            baseline = float(high[1]) + TABLE_TOP_GAP + TABLE_FONT_SIZE
            for row_index_local, row in enumerate(table_rows):
                y = baseline + row_index_local * TABLE_ROW_HEIGHT
                if not _inside((x, y), tile_rect, pad=0.5):
                    continue
                for column_index_local, (dx, anchor) in enumerate(TABLE_COLUMNS):
                    group.add(
                        dwg.text(
                            row[column_index_local],
                            insert=(round(x + dx, 3), round(y, 3)),
                            text_anchor=anchor,
                            font_size=str(TABLE_FONT_SIZE),
                            font_family="monospace",
                            fill="#222222" if row_index_local == 0 else "#333333",
                            class_="length-table",
                        )
                    )
        dwg.add(group)

    if getattr(sheet, "_placed_notes", None):
        notes_clip = dwg.clipPath(id=f"tile_notes_clip_{page_number}")
        notes_clip.add(dwg.rect(insert=(margin, margin), size=(tile_w, tile_h)))
        dwg.defs.add(notes_clip)
        notes_group = dwg.g(clip_path=f"url(#tile_notes_clip_{page_number})")
        for note in sheet._placed_notes:
            sheet._draw_note(dwg, notes_group, note, offset=content_shift)
        dwg.add(notes_group)

    # ---- footer: calibration square and legend (clipped like the content) --
    if sheet.calibration_square:
        footer_top = sheet.margin + (sheet_height - sheet.margin * 2.0 - sheet._calibration_size()) + content_shift[1]
        # recompute footer top from the layout: footer sits below content
        # (sheet_height - margin - calibration_size) in sheet coordinates
        footer_top = (sheet_height - sheet.margin - sheet._calibration_size()) + ty
        square_size = sheet._calibration_size()
        square_x = sheet.margin + tx
        calibration_text = {"mm": "50 x 50 mm", "cm": "5 x 5 cm", "in": "2 x 2 in"}[get_units()]
        square_pts = np.array(
            [
                (square_x, footer_top),
                (square_x + square_size, footer_top),
                (square_x + square_size, footer_top + square_size),
                (square_x, footer_top + square_size),
            ]
        )
        _draw_polylines(
            dwg,
            dwg,
            _clip_polyline(square_pts, tile_rect, closed=True),
            "#1565c0",
            0.3,
            css_class="calibration",
        )
        calibration_point = (square_x + 0.5 * square_size, footer_top + 0.5 * square_size + 2.0)
        if _inside(calibration_point, tile_rect, pad=1.0):
            dwg.add(
                dwg.text(
                    calibration_text,
                    insert=(round(calibration_point[0], 3), round(calibration_point[1], 3)),
                    text_anchor="middle",
                    font_size="4",
                    font_family="sans-serif",
                    fill="#1565c0",
                )
            )
        text_x = square_x + square_size + 8
        legend = [
            ("Cut line (solid black) - cut along this line", 3.4, "normal", "#222222"),
            ("Stitch line (dashed red) - sewing line", 3.4, "normal", "#222222"),
        ]
        if sheet.title:
            legend.append((sheet.title, 4.5, "bold", "#111111"))
        y = footer_top + 9
        for text, font_size, weight, color in legend:
            if _inside((text_x, y), tile_rect, pad=1.0):
                dwg.add(
                    dwg.text(
                        text,
                        insert=(round(text_x, 3), round(y, 3)),
                        font_size=str(font_size),
                        font_weight=weight,
                        font_family="sans-serif",
                        fill=color,
                    )
                )
            y += font_size + 3.5

    # ---- page frame: registration marks and instructions -------------------
    frame = dwg.g(id=f"page_frame_{page_number}")
    marks = [
        (margin, margin),
        (margin + tile_w, margin),
        (margin, margin + tile_h),
        (margin + tile_w, margin + tile_h),
    ]
    for mx, my in marks:
        frame.add(
            dwg.line(start=(mx - 3, my), end=(mx + 3, my), stroke="#000000", stroke_width=0.2, class_="reg-mark")
        )
        frame.add(
            dwg.line(start=(mx, my - 3), end=(mx, my + 3), stroke="#000000", stroke_width=0.2, class_="reg-mark")
        )
    # centre marks for easier alignment across large pages
    for mx, my in ((margin + 0.5 * tile_w, margin), (margin + 0.5 * tile_w, margin + tile_h)):
        frame.add(
            dwg.line(start=(mx - 2.5, my), end=(mx + 2.5, my), stroke="#000000", stroke_width=0.2, class_="reg-mark")
        )
        frame.add(
            dwg.line(start=(mx, my - 2.0), end=(mx, my + 2.0), stroke="#000000", stroke_width=0.2, class_="reg-mark")
        )
    # Trim/cut guides: only on the right and bottom edges that border another
    # page, so every shared seam has a guide on just one of the two pages.
    trim_color = "#b91c1c"
    trim_offset = margin * 0.5 if margin >= 4.0 else -3.0
    if column_index < columns - 1:
        cut_x = margin + tile_w
        frame.add(
            dwg.line(
                start=(round(cut_x, 3), round(margin, 3)),
                end=(round(cut_x, 3), round(margin + tile_h, 3)),
                stroke=trim_color,
                stroke_width=0.3,
                stroke_dasharray="3,2",
                class_="trim-cut",
            )
        )
        _add_scissors(
            dwg,
            frame,
            cut_x + trim_offset,
            margin + tile_h * 0.25,
            90.0,
            trim_color,
        )
    if row_index < rows - 1:
        cut_y = margin + tile_h
        frame.add(
            dwg.line(
                start=(round(margin, 3), round(cut_y, 3)),
                end=(round(margin + tile_w, 3), round(cut_y, 3)),
                stroke=trim_color,
                stroke_width=0.3,
                stroke_dasharray="3,2",
                class_="trim-cut",
            )
        )
        _add_scissors(
            dwg,
            frame,
            margin + tile_w * 0.25,
            cut_y + trim_offset,
            0.0,
            trim_color,
        )

    top_baseline = max(2.5, margin * 0.55)
    frame.add(
        dwg.text(
            f"Print at 100% (actual size) / Tisknout 100 %  -  page {page_number}/{page_count} "
            f"(column {column_index + 1}/{columns}, row {row_index + 1}/{rows})",
            insert=(margin, round(top_baseline, 3)),
            font_size="3.0",
            font_family="sans-serif",
            fill="#000000",
            class_="print-instruction",
        )
    )
    # Scale check bar in the top right margin (50 mm / 5 cm / 2 in)
    unit = get_units()
    check_mm = 50.8 if unit == "in" else 50.0
    check_label = {"mm": "50 mm check", "cm": "5 cm check", "in": "2 in check"}[unit]
    bar_x1 = page_width - margin
    bar_x0 = bar_x1 - check_mm
    bar_y = top_baseline - 1.0
    frame.add(dwg.line(start=(bar_x0, bar_y), end=(bar_x1, bar_y), stroke="#000000", stroke_width=0.25))
    for bx in (bar_x0, bar_x1):
        frame.add(dwg.line(start=(bx, bar_y - 1.5), end=(bx, bar_y + 1.5), stroke="#000000", stroke_width=0.25))
    frame.add(
        dwg.text(
            check_label,
            insert=(round(bar_x0 - 1.5, 3), round(bar_y - 0.4, 3)),
            text_anchor="end",
            font_size="2.5",
            font_family="sans-serif",
            fill="#000000",
        )
    )
    bottom_baseline = page_height - max(2.2, margin * 0.35)
    frame.add(
        dwg.text(
            f"myog-patterns | {sheet_name} | tile col {column_index + 1}/{columns}, row {row_index + 1}/{rows} | "
            f"overlap {from_mm(overlap):.1f} {unit_label()} | align registration marks (+), tape overlapping pages",
            insert=(margin, round(bottom_baseline, 3)),
            font_size="2.5",
            font_family="sans-serif",
            fill="#000000",
            class_="print-instruction",
        )
    )
    dwg.add(frame)
    return dwg.tostring()


@dataclass
class _TiledPlan:
    page_name: str
    page_width: float
    page_height: float
    margin: float
    tile_w: float
    tile_h: float
    overlap: float
    columns: int
    rows: int
    xs: list[float]
    ys: list[float]
    placed: list
    sheet_width: float
    sheet_height: float
    sheet_name: str


def _plan_tiled(
    sheet: Sheet,
    *,
    page: str = "A4",
    orientation: str = "portrait",
    overlap: float | None = None,
    printable_margin: float | None = None,
) -> _TiledPlan:
    page_name, paper_w, paper_h = resolve_paper(page)
    orientation_key = str(orientation).strip().lower()
    if orientation_key in ("landscape", "l"):
        page_w, page_h = max(paper_w, paper_h), min(paper_w, paper_h)
    elif orientation_key in ("portrait", "p"):
        page_w, page_h = min(paper_w, paper_h), max(paper_w, paper_h)
    else:
        raise ValueError("orientation must be 'portrait' or 'landscape'")
    overlap_mm = 5.0 if overlap is None else to_mm(overlap)
    margin_mm = 10.0 if printable_margin is None else to_mm(printable_margin)
    if not math.isfinite(overlap_mm) or overlap_mm < 0.0:
        raise ValueError("overlap must be a non-negative length")
    if not math.isfinite(margin_mm) or margin_mm < 0.0:
        raise ValueError("printable_margin must be a non-negative length")
    tile_w = page_w - 2.0 * margin_mm
    tile_h = page_h - 2.0 * margin_mm
    if tile_w <= 5.0 or tile_h <= 5.0:
        raise ValueError("printable margin is too large for the chosen paper format")
    if overlap_mm >= tile_w or overlap_mm >= tile_h:
        raise ValueError("overlap must be smaller than the printable tile area")

    placed, sheet_width, sheet_height, _content_w, _content_h = sheet._layout()
    step_x = tile_w - overlap_mm
    step_y = tile_h - overlap_mm
    xs = [0.0]
    while xs[-1] + tile_w < sheet_width - 1e-6:
        xs.append(xs[-1] + step_x)
    ys = [0.0]
    while ys[-1] + tile_h < sheet_height - 1e-6:
        ys.append(ys[-1] + step_y)
    return _TiledPlan(
        page_name=page_name,
        page_width=page_w,
        page_height=page_h,
        margin=margin_mm,
        tile_w=tile_w,
        tile_h=tile_h,
        overlap=overlap_mm,
        columns=len(xs),
        rows=len(ys),
        xs=xs,
        ys=ys,
        placed=placed,
        sheet_width=sheet_width,
        sheet_height=sheet_height,
        sheet_name=sheet.title or "myog-patterns sheet",
    )


def _render_plan_pages(sheet: Sheet, plan: _TiledPlan) -> list[TiledPage]:
    pages: list[TiledPage] = []
    page_count = plan.columns * plan.rows
    page_index = 0
    for row_index, y0 in enumerate(plan.ys):
        for column_index, x0 in enumerate(plan.xs):
            page_index += 1
            svg = _render_tile(
                sheet,
                plan.placed,
                plan.sheet_width,
                plan.sheet_height,
                plan.page_width,
                plan.page_height,
                plan.margin,
                plan.tile_w,
                plan.tile_h,
                x0,
                y0,
                page_index,
                page_count,
                column_index,
                row_index,
                plan.columns,
                plan.rows,
                plan.overlap,
                plan.sheet_name,
            )
            pages.append(
                TiledPage(
                    index=page_index,
                    column=column_index,
                    row=row_index,
                    x0=x0,
                    y0=y0,
                    svg=svg,
                    page_width=plan.page_width,
                    page_height=plan.page_height,
                )
            )
    return pages


def render_tiled_pages(
    sheet: Sheet,
    *,
    page: str = "A4",
    orientation: str = "portrait",
    overlap: float | None = None,
    printable_margin: float | None = None,
) -> list[TiledPage]:
    """Render tiled print pages as SVG strings without writing any files.

    Each returned :class:`TiledPage` carries its ``svg`` markup, page
    dimensions in millimetres and its tile position.  Explicit ``overlap`` and
    ``printable_margin`` values use the project unit just like :func:`save_tiled`.
    """
    plan = _plan_tiled(
        sheet,
        page=page,
        orientation=orientation,
        overlap=overlap,
        printable_margin=printable_margin,
    )
    return _render_plan_pages(sheet, plan)


def save_tiled(
    sheet: Sheet,
    directory: str | Path,
    *,
    page: str = "A4",
    orientation: str = "portrait",
    overlap: float | None = None,
    printable_margin: float | None = None,
    pdf: bool = True,
    svg: bool = True,
    filename_prefix: str = "page",
) -> TiledOutput:
    """Split the sheet into pages of the chosen paper size for home printing.

    Each page is rendered at 1:1 scale with registration marks, a 50 mm scale
    check, page/tile numbers and a "Print at 100%" instruction. Explicit
    `overlap` and `printable_margin` values are given in the project unit;
    when omitted they default to 5 mm and 10 mm (physical).
    """
    if pdf:
        _require_pdf_deps()
    plan = _plan_tiled(
        sheet,
        page=page,
        orientation=orientation,
        overlap=overlap,
        printable_margin=printable_margin,
    )
    output_dir = Path(directory)
    if svg or pdf:
        output_dir.mkdir(parents=True, exist_ok=True)
    output = TiledOutput(
        directory=output_dir,
        page_name=plan.page_name,
        page_width=plan.page_width,
        page_height=plan.page_height,
        columns=plan.columns,
        rows=plan.rows,
        overlap=plan.overlap,
        printable_margin=plan.margin,
    )
    pages = _render_plan_pages(sheet, plan)
    for page in pages:
        filename = f"{filename_prefix}_{page.index:03d}.svg"
        if svg:
            svg_path = output_dir / filename
            svg_path.write_text(page.svg or "", encoding="utf-8")
            page.svg_path = svg_path
            output.svg_paths.append(svg_path)
        output.pages.append(page)
    if pdf:
        pdf_path = output_dir / f"{filename_prefix}_tiled.pdf"
        _pages_to_pdf([page.svg or "" for page in pages], pdf_path, plan.page_width, plan.page_height)
        output.pdf_path = pdf_path
    return output


_PDF_INSTALL_HINT = (
    "PDF export requires the optional 'pdf' extra (reportlab, svglib and lxml). "
    "Install it with: pip install \"myog-patterns[pdf]\" "
    "or, in the source checkout, run: uv sync --extra pdf"
)


def _require_pdf_deps():
    """Import PDF dependencies lazily and raise a helpful error when missing."""
    try:
        from reportlab.graphics import renderPDF
        from reportlab.pdfgen import canvas
        from svglib.svglib import svg2rlg
    except ImportError as exc:
        raise RuntimeError(_PDF_INSTALL_HINT) from exc
    return renderPDF, canvas, svg2rlg


def _pages_to_pdf(svg_pages: list[str], pdf_path: Path, page_w_mm: float, page_h_mm: float) -> None:
    renderPDF, canvas, svg2rlg = _require_pdf_deps()
    point = 72.0 / 25.4
    pdf_canvas = canvas.Canvas(str(pdf_path), pagesize=(page_w_mm * point, page_h_mm * point))
    pdf_canvas.setTitle("myog-patterns tiled pattern sheet")
    for svg_page in svg_pages:
        drawing = svg2rlg(io.BytesIO(svg_page.encode("utf-8")))
        if drawing is None:
            raise RuntimeError("Failed to convert a tiled SVG page to a PDF drawing")
        scale_x = (page_w_mm * point) / drawing.width if drawing.width else 1.0
        scale_y = (page_h_mm * point) / drawing.height if drawing.height else 1.0
        pdf_canvas.saveState()
        pdf_canvas.scale(scale_x, scale_y)
        renderPDF.draw(drawing, pdf_canvas, 0, 0)
        pdf_canvas.restoreState()
        pdf_canvas.showPage()
    pdf_canvas.save()


def save_full_pdf(sheet: Sheet, path: str | Path) -> Path:
    """Render the whole (untiled) sheet to a single-page PDF (needs the pdf extra)."""
    renderPDF, _canvas, svg2rlg = _require_pdf_deps()
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    drawing = svg2rlg(io.BytesIO(sheet.to_svg().encode("utf-8")))
    if drawing is None:
        raise RuntimeError("Failed to convert the sheet SVG to a PDF drawing")
    renderPDF.drawToFile(drawing, str(target), title=sheet.title or "myog-patterns sheet")
    return target
