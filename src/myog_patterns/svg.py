"""SVG sheet layout and rendering for pattern pieces."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import svgwrite

from .geometry import left_normal
from .piece import BuildResult, Piece
from .units import format_length, from_mm, get_units, to_mm, unit_label

TABLE_FONT_SIZE = 2.5
TABLE_ROW_HEIGHT = 3.4
TABLE_TOP_GAP = 3.0
TABLE_CHAR_WIDTH = TABLE_FONT_SIZE * 0.62
TABLE_COLUMNS = (
    (0.0, "start"),   # Edge
    (9.0, "start"),   # Name
    (36.5, "end"),    # Length
    (48.5, "end"),    # Seam
    (51.5, "start"),  # Type
)
TABLE_TYPE_X = 51.5


def _table_rows(result: BuildResult) -> list[tuple[str, str, str, str, str]]:
    rows: list[tuple[str, str, str, str, str]] = [("Edge", "Name", "Length", "Seam", "Type")]

    def edge_row(edge, letter: str) -> tuple[str, str, str, str, str]:
        return (
            letter,
            (edge.label or edge.kind)[:12],
            format_length(edge.length, 2),
            format_length(edge.allowance, None),
            edge.kind,
        )

    for edge in result.edges:
        rows.append(edge_row(edge, edge.letter))
    for hole_index, hole in enumerate(result.holes, start=1):
        for edge in hole.edges:
            rows.append(edge_row(edge, f"H{hole_index}.{edge.letter}"))
    return rows


def _table_extra_height(result: BuildResult) -> float:
    return TABLE_TOP_GAP + len(_table_rows(result)) * TABLE_ROW_HEIGHT + 1.0


def _table_width(result: BuildResult) -> float:
    kinds = [edge.kind for edge in result.edges]
    for hole in result.holes:
        kinds.extend(edge.kind for edge in hole.edges)
    longest_type = max((len(kind) for kind in kinds), default=4)
    return TABLE_TYPE_X + max(longest_type, 4) * TABLE_CHAR_WIDTH + 1.0


def _polyline_point(points: np.ndarray, fraction: float) -> tuple[np.ndarray, np.ndarray]:
    pts = np.asarray(points, dtype=float)
    segments = np.diff(pts, axis=0)
    seg_len = np.linalg.norm(segments, axis=1)
    total = float(seg_len.sum())
    if total < 1e-12:
        return pts[0], np.array([1.0, 0.0])
    target = min(max(fraction, 0.0), 1.0) * total
    cumulative = np.concatenate([[0.0], np.cumsum(seg_len)])
    index = int(np.searchsorted(cumulative, target, side="right") - 1)
    index = min(max(index, 0), len(segments) - 1)
    if seg_len[index] < 1e-15:
        index = int(np.argmax(seg_len > 1e-15))
    local = (target - cumulative[index]) / seg_len[index] if seg_len[index] > 0 else 0.0
    local = min(max(local, 0.0), 1.0)
    point = pts[index] + local * segments[index]
    tangent = segments[index] / seg_len[index]
    return point, tangent


@dataclass
class _Placed:
    result: BuildResult
    shift: np.ndarray
    low: np.ndarray
    high: np.ndarray


@dataclass(frozen=True)
class _PlacementSpec:
    """Explicit sheet placement inputs (already converted to mm)."""

    x: float
    y: float
    rotation: float = 0.0
    mirror: bool = False


@dataclass
class _NoteLine:
    kind: str  # "title", "first", "continuation"
    text: str
    checked: bool = False
    size: float = 4.0
    height: float = 5.0


@dataclass
class _NoteSpec:
    title: str
    items: list[tuple[str, bool]]
    checklist: bool
    show_title: bool
    font_size: float
    width: float
    line_height: float
    color: str
    x: float
    y: float
    rotation: float
    lines: list[_NoteLine]
    height: float
    gap_after_title: float


@dataclass
class _PlacedNote:
    index: int
    spec: _NoteSpec
    anchor: np.ndarray
    low: np.ndarray
    high: np.ndarray


def _wrap_note_text(text: str, max_width: float, font_size: float, ratio: float = 0.56) -> list[str]:
    """Wrap a single note line into lines that fit the requested width."""
    clean = " ".join(str(text).split())
    if not clean:
        return [""]
    char_width = max(font_size * ratio, 1e-6)
    max_chars = max(1, int(max_width / char_width))
    words = clean.split(" ")
    lines: list[str] = []
    current = ""
    for word in words:
        while len(word) > max_chars:
            if current:
                lines.append(current)
                current = ""
            lines.append(word[:max_chars])
            word = word[max_chars:]
        candidate = word if not current else f"{current} {word}"
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current or not lines:
        lines.append(current)
    return lines


def _build_note_lines(
    title: str,
    items: list[tuple[str, bool]],
    *,
    font_size: float,
    width: float,
    line_height: float,
    show_title: bool,
) -> tuple[list[_NoteLine], float, float]:
    title_size = font_size * 1.25
    lines: list[_NoteLine] = []
    if show_title and title.strip():
        for text in _wrap_note_text(title, width, title_size, 0.58):
            lines.append(_NoteLine("title", text, False, title_size, title_size * line_height * 1.08))
    title_count = len(lines)
    for raw_text, checked in items:
        wrapped = _wrap_note_text(raw_text, max(width - font_size * 1.25, font_size), font_size, 0.56)
        for index, text in enumerate(wrapped):
            lines.append(
                _NoteLine(
                    "first" if index == 0 else "continuation",
                    text,
                    bool(checked),
                    font_size,
                    font_size * line_height,
                )
            )
    gap = font_size * 0.45 if title_count > 0 and len(lines) > title_count else 0.0
    height = sum(line.height for line in lines) + gap
    if not lines:
        height = font_size * line_height
    return lines, height, gap


class Sheet:
    """Places pattern pieces in a grid and renders them to an SVG sheet (mm units)."""

    def __init__(
        self,
        *,
        width: float | None = None,
        height: float | None = None,
        margin: float | None = None,
        gap: float | None = None,
        columns: int | None = None,
        title: str | None = None,
        show_points: bool = False,
        show_notches: bool = True,
        notch_color: str = "#1565c0",
        notch_overhang: float | None = None,
        show_edge_labels: bool = False,
        edge_label_color: str = "#0d47a1",
        show_length_table: bool = False,
        show_darts: bool = True,
        dart_color: str = "#6a1b9a",
        show_fold_lines: bool = True,
        show_internal_seams: bool = True,
        internal_seam_color: str = "#0f766e",
        calibration_square: bool = True,
        stitch_color: str = "#d32f2f",
        cut_color: str = "#000000",
        fold_color: str = "#1565c0",
    ):
        # Defaults are physical millimetres; explicit values use the project unit.
        margin_mm = 15.0 if margin is None else to_mm(margin)
        gap_mm = 20.0 if gap is None else to_mm(gap)
        overhang_mm = 2.0 if notch_overhang is None else to_mm(notch_overhang)
        if not math.isfinite(margin_mm) or margin_mm < 0.0:
            raise ValueError("margin must be a non-negative length")
        if not math.isfinite(gap_mm) or gap_mm < 0.0:
            raise ValueError("gap must be a non-negative length")
        if columns is not None and (not isinstance(columns, int) or columns < 1):
            raise ValueError("columns must be a positive integer or None")
        if not math.isfinite(overhang_mm) or overhang_mm < 0.0:
            raise ValueError("notch_overhang must be a non-negative length")
        if (width is None) != (height is None):
            raise ValueError("width and height must both be provided for a fixed-size sheet")
        fixed_width = None if width is None else to_mm(width)
        fixed_height = None if height is None else to_mm(height)
        if fixed_width is not None:
            if not math.isfinite(fixed_width) or fixed_width <= 0.0:
                raise ValueError("sheet width must be a positive length")
            if not math.isfinite(fixed_height) or fixed_height <= 0.0:
                raise ValueError("sheet height must be a positive length")
        self.fixed_width = fixed_width
        self.fixed_height = fixed_height
        self.margin = margin_mm
        self.gap = gap_mm
        self.columns = columns
        self.title = title
        self.show_points = show_points
        self.show_notches = show_notches
        self.notch_color = notch_color
        self.notch_overhang = overhang_mm
        self.show_edge_labels = show_edge_labels
        self.edge_label_color = edge_label_color
        self.show_length_table = show_length_table
        self.show_darts = show_darts
        self.dart_color = dart_color
        self.show_fold_lines = bool(show_fold_lines)
        self.show_internal_seams = bool(show_internal_seams)
        self.internal_seam_color = internal_seam_color
        self.calibration_square = calibration_square
        self.stitch_color = stitch_color
        self.cut_color = cut_color
        self.fold_color = fold_color
        self._results: list[BuildResult] = []
        self._placements: list[_PlacementSpec | None] = []
        self._notes: list[_NoteSpec] = []
        self._placed_notes: list[_PlacedNote] = []

    @staticmethod
    def _validate_placement(position, rotation, mirror) -> _PlacementSpec:
        if not isinstance(mirror, bool):
            raise ValueError("mirror must be True or False")
        if isinstance(rotation, bool) or not isinstance(rotation, (int, float)):
            raise ValueError("rotation must be a finite number of degrees")
        rotation_value = float(rotation)
        if not math.isfinite(rotation_value):
            raise ValueError("rotation must be a finite number of degrees")
        try:
            values = list(position)
        except TypeError:
            raise ValueError("position must be a pair (x, y) of finite lengths") from None
        if len(values) != 2:
            raise ValueError("position must be a pair (x, y) of finite lengths")
        converted: list[float] = []
        for value in values:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError("position coordinates must be finite lengths")
            number = float(value)
            if not math.isfinite(number):
                raise ValueError("position coordinates must be finite")
            converted.append(to_mm(number))
        return _PlacementSpec(x=converted[0], y=converted[1], rotation=rotation_value, mirror=mirror)

    def add(
        self,
        piece: Piece | BuildResult,
        *,
        position: tuple[float, float] | None = None,
        rotation: float = 0.0,
        mirror: bool = False,
    ) -> BuildResult:
        """Add a piece to the sheet, either automatically or at an explicit position.

        Without ``position`` the sheet uses the automatic grid layout.  With
        ``position=(x, y)`` (project units) it switches to manual layout and
        cannot be mixed with automatic placements.  ``x`` and ``y`` give the
        top-left corner of the transformed piece's bounding box relative to a
        fixed logical content origin.  Coordinates may be negative; the sheet
        then grows to the left/up and content is shifted inside the margins.
        ``rotation`` is clockwise in degrees around the piece's bounding-box
        centre; ``mirror=True`` flips the piece horizontally about the same
        centre before rotating.
        """
        if position is None and (rotation != 0.0 or mirror):
            raise ValueError("Sheet.add(): rotation and mirror require an explicit position=(x, y)")
        spec = None if position is None else self._validate_placement(position, rotation, mirror)
        if self._placements:
            has_auto = any(existing is None for existing in self._placements)
            has_manual = any(existing is not None for existing in self._placements)
            if spec is not None and has_auto:
                raise ValueError(
                    "Sheet.add(): cannot mix automatic and explicit placements on one sheet"
                )
            if spec is None and has_manual:
                raise ValueError(
                    "Sheet.add(): cannot mix automatic and explicit placements on one sheet"
                )
        if isinstance(piece, Piece):
            result = piece.build()
        elif isinstance(piece, BuildResult):
            result = piece
        else:
            raise TypeError("Sheet.add() expects a Piece or a BuildResult")
        if any(existing.name == result.name for existing in self._results):
            raise ValueError(f"Sheet already contains a piece named {result.name!r}")
        self._results.append(result)
        self._placements.append(spec)
        return result

    def add_note(
        self,
        title: str = "",
        items=None,
        *,
        position: tuple[float, float] = (0.0, 0.0),
        rotation: float = 0.0,
        checklist: bool = False,
        show_title: bool = True,
        font_size: float | None = None,
        width: float | None = None,
        line_height: float = 1.35,
        color: str = "#222222",
    ) -> None:
        """Place a bullet or checklist note block at an explicit sheet position.

        ``position`` is the top-left anchor in project units (the same coordinate
        system as manual piece placements). ``items`` accepts strings or
        ``(text, checked)`` pairs. ``font_size`` and ``width`` are lengths in the
        project unit; rotation is clockwise in degrees around the anchor.
        """
        if not isinstance(title, str):
            raise ValueError("note title must be a string")
        if not isinstance(checklist, bool):
            raise ValueError("note checklist must be True or False")
        if not isinstance(show_title, bool):
            raise ValueError("note show_title must be True or False")
        try:
            raw_items = list(items or [])
        except TypeError:
            raise ValueError("note items must be a sequence") from None
        parsed_items: list[tuple[str, bool]] = []
        for item in raw_items:
            if isinstance(item, (tuple, list)) and len(item) == 2:
                text, checked = item
                parsed_items.append((str(text), bool(checked)))
            else:
                parsed_items.append((str(item), False))
        if isinstance(rotation, bool) or not isinstance(rotation, (int, float)):
            raise ValueError("note rotation must be a finite number of degrees")
        rotation_value = float(rotation)
        if not math.isfinite(rotation_value):
            raise ValueError("note rotation must be a finite number of degrees")
        font_mm = 4.0 if font_size is None else to_mm(float(font_size))
        width_mm = 80.0 if width is None else to_mm(float(width))
        line_height_value = float(line_height)
        if not math.isfinite(font_mm) or font_mm <= 0.0:
            raise ValueError("note font_size must be a positive length")
        if not math.isfinite(width_mm) or width_mm <= 0.0:
            raise ValueError("note width must be a positive length")
        if not math.isfinite(line_height_value) or line_height_value <= 0.0:
            raise ValueError("note line_height must be a positive number")
        if not isinstance(color, str) or not color.strip():
            raise ValueError("note color must be a non-empty string")
        try:
            values = list(position)
        except TypeError:
            raise ValueError("note position must be a pair (x, y)") from None
        if len(values) != 2:
            raise ValueError("note position must be a pair (x, y)")
        x_mm = to_mm(float(values[0]))
        y_mm = to_mm(float(values[1]))
        lines, height, gap = _build_note_lines(
            title.strip(),
            parsed_items,
            font_size=font_mm,
            width=width_mm,
            line_height=line_height_value,
            show_title=show_title,
        )
        self._notes.append(
            _NoteSpec(
                title=title.strip(),
                items=parsed_items,
                checklist=checklist,
                show_title=show_title,
                font_size=font_mm,
                width=width_mm,
                line_height=line_height_value,
                color=color.strip(),
                x=x_mm,
                y=y_mm,
                rotation=rotation_value,
                lines=lines,
                height=height,
                gap_after_title=gap,
            )
        )

    @property
    def placed_notes(self) -> list[_PlacedNote]:
        """Notes positioned in sheet coordinates (available after ``_layout()``)."""
        return list(self._placed_notes)

    @property
    def manual_layout(self) -> bool:
        """True when pieces were added with explicit positions."""
        return bool(self._placements) and all(spec is not None for spec in self._placements)

    @staticmethod
    def _oriented_result(
        result: BuildResult, rotation: float, mirror: bool
    ) -> tuple[BuildResult, np.ndarray, np.ndarray]:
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

    @staticmethod
    def _note_bounds(spec: _NoteSpec) -> tuple[np.ndarray, np.ndarray]:
        angle = math.radians(spec.rotation)
        cosine, sine = math.cos(angle), math.sin(angle)
        corners = np.array(
            [(0.0, 0.0), (spec.width, 0.0), (spec.width, spec.height), (0.0, spec.height)],
            dtype=float,
        )
        rot = np.array([[cosine, -sine], [sine, cosine]], dtype=float)
        points = corners @ rot.T + np.array([spec.x, spec.y], dtype=float)
        return points.min(axis=0), points.max(axis=0)

    def _manual_layout(self) -> tuple[list[_Placed], float, float, float, float]:
        prepared: list[tuple[BuildResult, np.ndarray, np.ndarray, float, float]] = []
        min_x = 0.0
        min_y = 0.0
        max_x = 0.0
        max_y = 0.0
        for result, spec in zip(self._results, self._placements):
            assert spec is not None
            oriented, low, high = self._oriented_result(result, spec.rotation, spec.mirror)
            width = float(high[0] - low[0])
            height = float(high[1] - low[1])
            extent_width = width
            extent_height = height
            if self.show_length_table:
                extent_width = max(extent_width, _table_width(oriented))
                extent_height += _table_extra_height(oriented)
            prepared.append((oriented, low, high, spec.x, spec.y))
            min_x = min(min_x, spec.x)
            min_y = min(min_y, spec.y)
            max_x = max(max_x, spec.x + extent_width)
            max_y = max(max_y, spec.y + extent_height)
        note_bounds: list[tuple[np.ndarray, np.ndarray]] = []
        for note_spec in self._notes:
            note_low, note_high = self._note_bounds(note_spec)
            note_bounds.append((note_low, note_high))
            min_x = min(min_x, float(note_low[0]))
            min_y = min(min_y, float(note_low[1]))
            max_x = max(max_x, float(note_high[0]))
            max_y = max(max_y, float(note_high[1]))

        # Explicit x/y are measured from a fixed logical content origin; on an
        # auto-sized sheet the content grows in all directions when placements
        # are negative and is shifted inside the margins. On a fixed-size sheet
        # (0, 0) is the top-left corner of the paper and anything outside is clipped.
        content_width = max_x - min_x
        content_height = max_y - min_y
        placed: list[_Placed] = []
        placed_notes: list[_PlacedNote] = []
        if self.fixed_width is not None:
            assert self.fixed_height is not None
            for oriented, low, high, x_mm, y_mm in prepared:
                shift = np.array(
                    [x_mm - float(low[0]), y_mm - float(low[1])],
                    dtype=float,
                )
                placed.append(_Placed(result=oriented, shift=shift, low=low, high=high))
            for note_index, (note_spec, (note_low, note_high)) in enumerate(
                zip(self._notes, note_bounds)
            ):
                placed_notes.append(
                    _PlacedNote(
                        index=note_index,
                        spec=note_spec,
                        anchor=np.array([note_spec.x, note_spec.y], dtype=float),
                        low=note_low,
                        high=note_high,
                    )
                )
            self._placed_notes = placed_notes
            return placed, self.fixed_width, self.fixed_height, content_width, content_height

        for oriented, low, high, x_mm, y_mm in prepared:
            shift = np.array(
                [
                    self.margin + (x_mm - min_x) - float(low[0]),
                    self.margin + (y_mm - min_y) - float(low[1]),
                ],
                dtype=float,
            )
            placed.append(_Placed(result=oriented, shift=shift, low=low, high=high))
        note_shift = np.array([self.margin - min_x, self.margin - min_y], dtype=float)
        for note_index, (note_spec, (note_low, note_high)) in enumerate(
            zip(self._notes, note_bounds)
        ):
            placed_notes.append(
                _PlacedNote(
                    index=note_index,
                    spec=note_spec,
                    anchor=np.array([note_spec.x, note_spec.y], dtype=float) + note_shift,
                    low=note_low + note_shift,
                    high=note_high + note_shift,
                )
            )
        self._placed_notes = placed_notes

        sheet_width = self.margin * 2.0 + content_width
        footer = self._calibration_size() if self.calibration_square else 0.0
        if footer > 0.0:
            sheet_height = self.margin + content_height + self.gap + footer + self.margin
        else:
            sheet_height = self.margin * 2.0 + content_height
        return placed, sheet_width, sheet_height, content_width, content_height

    def _layout(self) -> tuple[list[_Placed], float, float, float, float]:
        """Compute piece placements and sheet dimensions.

        Returns (placed, sheet_width, sheet_height, content_width, content_height).
        """
        count = len(self._results)
        has_notes = bool(self._notes)
        if count == 0:
            if has_notes:
                return self._manual_layout()
            if self.fixed_width is not None:
                assert self.fixed_height is not None
                return [], self.fixed_width, self.fixed_height, 0.0, 0.0
            raise ValueError("Sheet has no pieces; call add() first")
        if self.manual_layout:
            return self._manual_layout()
        if has_notes:
            raise ValueError("Sheet.add_note() requires explicit piece positions (or an empty/fixed sheet)")
        self._placed_notes = []
        cols = count if self.columns is None else min(self.columns, count)
        rows = int(math.ceil(count / cols))

        bounds: list[tuple[np.ndarray, np.ndarray]] = []
        cell_widths: list[float] = []
        cell_heights: list[float] = []
        for result in self._results:
            low, high = result.bounds
            bounds.append((low, high))
            width = float(high[0] - low[0])
            height = float(high[1] - low[1])
            if self.show_length_table:
                width = max(width, _table_width(result))
                height += _table_extra_height(result)
            cell_widths.append(width)
            cell_heights.append(height)

        col_widths = [0.0] * cols
        row_heights = [0.0] * rows
        for index, (width, height) in enumerate(zip(cell_widths, cell_heights)):
            row, col = divmod(index, cols)
            col_widths[col] = max(col_widths[col], width)
            row_heights[row] = max(row_heights[row], height)

        col_x: list[float] = []
        cursor = self.margin
        for col in range(cols):
            col_x.append(cursor)
            cursor += col_widths[col] + self.gap
        row_y: list[float] = []
        cursor = self.margin
        for row in range(rows):
            row_y.append(cursor)
            cursor += row_heights[row] + self.gap

        content_width = sum(col_widths) + self.gap * (cols - 1)
        content_height = sum(row_heights) + self.gap * (rows - 1)
        sheet_width = self.margin * 2.0 + content_width

        placed: list[_Placed] = []
        for index, (result, (low, high)) in enumerate(zip(self._results, bounds)):
            row, col = divmod(index, cols)
            piece_width = float(high[0] - low[0])
            # Center the piece inside its cell if the length table is wider than the piece.
            left = col_x[col] + max(0.0, 0.5 * (col_widths[col] - piece_width))
            shift = np.array([left - low[0], row_y[row] - low[1]], dtype=float)
            placed.append(_Placed(result=result, shift=shift, low=low, high=high))

        footer = self._calibration_size() if self.calibration_square else 0.0
        if self.fixed_width is not None:
            assert self.fixed_height is not None
            sheet_width = self.fixed_width
            sheet_height = self.fixed_height
        elif footer > 0.0:
            sheet_height = self.margin + content_height + self.gap + footer + self.margin
        else:
            sheet_height = self.margin * 2.0 + content_height
        return placed, sheet_width, sheet_height, content_width, content_height

    @staticmethod
    def _calibration_size() -> float:
        return 50.8 if get_units() == "in" else 50.0

    def _svg_drawing(self) -> svgwrite.Drawing:
        placed, sheet_width, sheet_height, _content_width, content_height = self._layout()
        dwg = svgwrite.Drawing(
            size=(f"{sheet_width:.2f}mm", f"{sheet_height:.2f}mm"),
            viewBox=f"0 0 {sheet_width:.2f} {sheet_height:.2f}",
        )
        dwg.set_desc(title=self.title or "myog_patterns pattern sheet")
        fixed = self.fixed_width is not None
        clip_id = "sheet-clip" if fixed else None
        if fixed:
            dwg.attribs["overflow"] = "hidden"
            clip = dwg.clipPath(id=clip_id)
            clip.add(dwg.rect(insert=(0, 0), size=(sheet_width, sheet_height)))
            dwg.defs.add(clip)

        for item in placed:
            self._draw_piece(dwg, item, clip_path=f"url(#{clip_id})" if clip_id else None)
        for note in self._placed_notes:
            self._draw_note(dwg, dwg, note, clip_path=f"url(#{clip_id})" if clip_id else None)
        if self.calibration_square and (placed or self._placed_notes or not fixed):
            if fixed:
                footer_top = sheet_height - self.margin - self._calibration_size()
            else:
                footer_top = self.margin + content_height + self.gap
            self._draw_footer(dwg, footer_top)
        return dwg

    def to_svg(self) -> str:
        """Render the sheet as an SVG string without writing any file."""
        return self._svg_drawing().tostring()

    def save(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.to_svg(), encoding="utf-8")
        return target

    def save_pdf(self, path: str | Path) -> Path:
        """Render the whole sheet as a single-page PDF (needs reportlab + svglib)."""
        from .tiling import save_full_pdf

        return save_full_pdf(self, path)

    def render_tiled_pages(
        self,
        *,
        page: str = "A4",
        orientation: str = "portrait",
        overlap: float | None = None,
        printable_margin: float | None = None,
    ):
        """Render tiled print pages as SVG strings without writing files."""
        from .tiling import render_tiled_pages

        return render_tiled_pages(
            self,
            page=page,
            orientation=orientation,
            overlap=overlap,
            printable_margin=printable_margin,
        )

    def save_tiled(self, directory: str | Path, **kwargs):
        """Split the sheet into printable pages (SVG pages and a multipage PDF)."""
        from .tiling import save_tiled

        return save_tiled(self, directory, **kwargs)

    def to_dxf(self, *, include_text: bool = True, units: str | None = None) -> str:
        """Export the sheet layout as an ASCII DXF (R12) string."""
        from .dxf import sheet_to_dxf

        return sheet_to_dxf(self, include_text=include_text, units=units)

    def save_dxf(self, path: str | Path, *, include_text: bool = True, units: str | None = None) -> Path:
        """Export the sheet layout to an ASCII DXF (R12) file."""
        from .dxf import export_dxf

        return export_dxf(self, path, include_text=include_text, units=units)

    @property
    def results(self) -> list[BuildResult]:
        """Built results of the pieces added to the sheet."""
        return list(self._results)

    def fabric_layout(
        self,
        fabric_width: float,
        *,
        spacing: float = 0.0,
        allow_rotation: bool = True,
        lock_grainline: bool = True,
        use_quantity: bool = True,
    ):
        """Lay the sheet pieces out in a fabric strip of the given width (project units)."""
        from .fabric import layout_fabric

        return layout_fabric(
            self._results,
            fabric_width,
            spacing=spacing,
            allow_rotation=allow_rotation,
            lock_grainline=lock_grainline,
            use_quantity=use_quantity,
        )

    def overview(
        self,
        *,
        fabric_width: float | None = None,
        fabric_spacing: float = 0.0,
        allow_rotation: bool = True,
        lock_grainline: bool = True,
        use_quantity: bool = True,
    ):
        """Build an overview table of all pieces with optional fabric consumption."""
        from .overview import build_overview

        return build_overview(
            self,
            fabric_width=fabric_width,
            fabric_spacing=fabric_spacing,
            allow_rotation=allow_rotation,
            lock_grainline=lock_grainline,
            use_quantity=use_quantity,
        )

    def save_csv(self, path: str | Path, *, fabric_width: float | None = None, **kwargs) -> Path:
        """Write the overview table as CSV (see `Sheet.overview`)."""
        return self.overview(fabric_width=fabric_width, **kwargs).save_csv(path)

    def save_json(self, path: str | Path, *, fabric_width: float | None = None, **kwargs) -> Path:
        """Write the overview table as JSON (see `Sheet.overview`)."""
        return self.overview(fabric_width=fabric_width, **kwargs).save_json(path)

    def _draw_note(
        self,
        dwg,
        parent,
        note: _PlacedNote,
        *,
        offset: np.ndarray | None = None,
        clip_path: str | None = None,
    ) -> None:
        spec = note.spec
        anchor = note.anchor if offset is None else note.anchor + offset
        attributes = {
            "id": f"note_{note.index}",
            "class_": "sheet-note",
            "transform": (
                f"translate({float(anchor[0]):.3f} {float(anchor[1]):.3f}) "
                f"rotate({spec.rotation:g})"
            ),
        }
        if clip_path:
            attributes["clip-path"] = clip_path
        group = dwg.g(**attributes)
        font_size = spec.font_size
        title_count = sum(1 for line in spec.lines if line.kind == "title")
        cursor = 0.0
        for line_index, line in enumerate(spec.lines):
            if line_index == title_count and spec.gap_after_title > 0.0:
                cursor += spec.gap_after_title
            baseline = cursor + line.size * 0.92
            if line.kind == "title":
                group.add(
                    dwg.text(
                        line.text,
                        insert=(0.0, round(baseline, 3)),
                        font_size=str(line.size),
                        font_weight="bold",
                        font_family="sans-serif",
                        fill=spec.color,
                        class_="note-title",
                    )
                )
            else:
                if line.kind == "first":
                    if spec.checklist:
                        box = font_size * 0.78
                        box_y = cursor + (line.height - box) / 2.0
                        group.add(
                            dwg.rect(
                                insert=(0.0, round(box_y, 3)),
                                size=(round(box, 3), round(box, 3)),
                                fill="none",
                                stroke=spec.color,
                                stroke_width=round(font_size * 0.07, 3),
                                class_="note-checkbox",
                            )
                        )
                        if line.checked:
                            group.add(
                                dwg.polyline(
                                    points=[
                                        (round(box * 0.2, 3), round(box_y + box * 0.52, 3)),
                                        (round(box * 0.43, 3), round(box_y + box * 0.76, 3)),
                                        (round(box * 0.83, 3), round(box_y + box * 0.24, 3)),
                                    ],
                                    fill="none",
                                    stroke=spec.color,
                                    stroke_width=round(font_size * 0.1, 3),
                                    stroke_linecap="round",
                                    stroke_linejoin="round",
                                    class_="note-check",
                                )
                            )
                    else:
                        group.add(
                            dwg.circle(
                                center=(round(font_size * 0.32, 3), round(cursor + line.height * 0.5, 3)),
                                r=round(font_size * 0.1, 3),
                                fill=spec.color,
                                class_="note-bullet",
                            )
                        )
                indent = font_size * 1.25 if line.kind == "first" else font_size * 1.25
                if line.kind == "first" and not spec.checklist:
                    indent = font_size * 1.05
                group.add(
                    dwg.text(
                        line.text,
                        insert=(round(indent, 3), round(baseline, 3)),
                        font_size=str(line.size),
                        font_family="sans-serif",
                        fill=spec.color,
                        class_="note-text",
                    )
                )
            cursor += line.height
        parent.add(group)

    def _draw_piece(self, dwg: svgwrite.Drawing, item: _Placed, *, clip_path: str | None = None) -> None:
        result = item.result
        shift = item.shift
        group = dwg.g(id=result.name)
        if clip_path:
            group.attribs["clip-path"] = clip_path
        cut = [(float(x), float(y)) for x, y in result.cut + shift]
        stitch = [(float(x), float(y)) for x, y in result.stitch + shift]
        shape = dwg.polygon if result.closed else dwg.polyline
        group.add(
            shape(
                cut,
                fill="none",
                stroke=self.cut_color,
                stroke_width=0.5,
                stroke_linejoin="round",
                class_="cut",
            )
        )
        group.add(
            shape(
                stitch,
                fill="none",
                stroke=self.stitch_color,
                stroke_width=0.4,
                stroke_dasharray="4,3",
                stroke_linejoin="round",
                class_="stitch",
            )
        )
        self._draw_holes(dwg, group, item)
        self._draw_fold_edges(dwg, group, item)
        if self.show_fold_lines:
            self._draw_fold_lines(dwg, group, item)
        if self.show_internal_seams:
            self._draw_internal_seams(dwg, group, item)
        self._draw_notches(dwg, group, item)
        if self.show_darts:
            self._draw_darts(dwg, group, item)
        if self.show_edge_labels:
            self._draw_edge_labels(dwg, group, item)
        if result.grainline:
            self._draw_grainline(dwg, group, item)
        self._draw_metadata(dwg, group, item)
        if result.annotations:
            self._draw_annotations(dwg, group, item)
        if self.show_points:
            self._draw_points(dwg, group, item)
        if self.show_length_table:
            self._draw_length_table(dwg, group, item)
        dwg.add(group)

    def _draw_holes(self, dwg: svgwrite.Drawing, group, item: _Placed) -> None:
        result = item.result
        shift = item.shift
        for hole in result.holes:
            cut = [(float(x), float(y)) for x, y in hole.cut + shift]
            stitch = [(float(x), float(y)) for x, y in hole.stitch + shift]
            group.add(
                dwg.polygon(
                    cut,
                    fill="none",
                    stroke=self.cut_color,
                    stroke_width=0.5,
                    stroke_linejoin="round",
                    class_="cut hole-cut",
                )
            )
            group.add(
                dwg.polygon(
                    stitch,
                    fill="none",
                    stroke=self.stitch_color,
                    stroke_width=0.4,
                    stroke_dasharray="4,3",
                    stroke_linejoin="round",
                    class_="stitch hole-stitch",
                )
            )

    def _draw_darts(self, dwg: svgwrite.Drawing, group, item: _Placed) -> None:
        result = item.result
        shift = item.shift
        for dart in result.darts:
            point_a = dart.point_a + shift
            point_b = dart.point_b + shift
            center = dart.center + shift
            apex = dart.apex + shift
            group.add(
                dwg.line(
                    start=(round(float(point_a[0]), 3), round(float(point_a[1]), 3)),
                    end=(round(float(apex[0]), 3), round(float(apex[1]), 3)),
                    stroke=self.dart_color,
                    stroke_width=0.35,
                    class_="dart",
                )
            )
            group.add(
                dwg.line(
                    start=(round(float(point_b[0]), 3), round(float(point_b[1]), 3)),
                    end=(round(float(apex[0]), 3), round(float(apex[1]), 3)),
                    stroke=self.dart_color,
                    stroke_width=0.35,
                    class_="dart",
                )
            )
            group.add(
                dwg.line(
                    start=(round(float(center[0]), 3), round(float(center[1]), 3)),
                    end=(round(float(apex[0]), 3), round(float(apex[1]), 3)),
                    stroke=self.dart_color,
                    stroke_width=0.25,
                    stroke_dasharray="2,2",
                    class_="dart-center",
                )
            )
            if dart.label:
                direction = apex - center
                length = float(np.linalg.norm(direction))
                label_point = center + direction * (0.35 if length > 0 else 0.0)
                group.add(
                    dwg.text(
                        dart.label,
                        insert=(round(float(label_point[0]), 3), round(float(label_point[1]), 3)),
                        text_anchor="middle",
                        font_size="2.6",
                        font_family="sans-serif",
                        fill=self.dart_color,
                        class_="dart-label",
                    )
                )

    def _draw_fold_edges(self, dwg: svgwrite.Drawing, group, item: _Placed) -> None:
        result = item.result
        shift = item.shift
        for edge in result.edges:
            if not edge.fold:
                continue
            points = [(float(x), float(y)) for x, y in edge.points + shift]
            group.add(
                dwg.polyline(
                    points,
                    fill="none",
                    stroke=self.fold_color,
                    stroke_width=0.45,
                    stroke_dasharray="6,2,1.5,2",
                    stroke_linejoin="round",
                    class_="fold",
                )
            )
            middle, tangent = _polyline_point(edge.points, 0.5)
            outward = left_normal(tangent) * result.outward_sign
            label_point = middle - outward * 3.6 + shift
            angle = math.degrees(math.atan2(float(tangent[1]), float(tangent[0])))
            if angle > 90.0 or angle < -90.0:
                angle += 180.0
            x, y = float(label_point[0]), float(label_point[1])
            group.add(
                dwg.text(
                    "cut on fold",
                    insert=(round(x, 3), round(y, 3)),
                    text_anchor="middle",
                    font_size="2.8",
                    font_family="sans-serif",
                    fill=self.fold_color,
                    transform=f"rotate({angle:.2f} {x:.2f} {y:.2f})",
                    class_="fold-label",
                )
            )

    def _draw_fold_lines(self, dwg: svgwrite.Drawing, group, item: _Placed) -> None:
        result = item.result
        shift = item.shift
        for fold_line in result.fold_lines:
            points = [(round(float(x), 3), round(float(y), 3)) for x, y in fold_line.points + shift]
            shape = dwg.polygon if fold_line.closed else dwg.polyline
            group.add(
                shape(
                    points,
                    fill="none",
                    stroke=self.fold_color,
                    stroke_width=0.35,
                    stroke_dasharray="2,1.6",
                    stroke_linejoin="round",
                    class_="hem-fold",
                )
            )
            if len(fold_line.points) >= 2:
                middle, tangent = _polyline_point(fold_line.points, 0.5)
                outward = left_normal(tangent) * result.outward_sign
                label_point = middle - outward * 2.4 + shift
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
                        fill=self.fold_color,
                        transform=f"rotate({angle:.2f} {lx:.2f} {ly:.2f})",
                        class_="hem-fold-label",
                    )
                )

    def _draw_internal_seams(self, dwg: svgwrite.Drawing, group, item: _Placed) -> None:
        result = item.result
        shift = item.shift
        for seam in result.internal_seams:
            points = [(round(float(x), 3), round(float(y), 3)) for x, y in seam.points + shift]
            group.add(
                dwg.polyline(
                    points,
                    fill="none",
                    stroke=self.internal_seam_color,
                    stroke_width=0.4,
                    stroke_dasharray="5,2,1.2,2",
                    stroke_linejoin="round",
                    stroke_linecap="round",
                    class_="internal-seam",
                )
            )
            if len(seam.points) >= 2 and seam.label:
                middle, tangent = _polyline_point(seam.points, 0.5)
                normal = left_normal(tangent)
                label_point = middle - normal * 2.6 + shift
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
                        fill=self.internal_seam_color,
                        transform=f"rotate({angle:.2f} {lx:.2f} {ly:.2f})",
                        class_="internal-seam-label",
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
                        stroke=self.internal_seam_color,
                        stroke_width=0.35,
                        class_="internal-seam-notch",
                    )
                )
                if notch.label:
                    label_point = end + notch.normal * 1.6
                    group.add(
                        dwg.text(
                            notch.label,
                            insert=(round(float(label_point[0]), 3), round(float(label_point[1]), 3)),
                            text_anchor="middle",
                            font_size="2.2",
                            font_family="sans-serif",
                            fill=self.internal_seam_color,
                            class_="internal-seam-notch-label",
                        )
                    )

    def _draw_notches(self, dwg: svgwrite.Drawing, group, item: _Placed) -> None:
        if not self.show_notches:
            return
        result = item.result
        shift = item.shift
        notch_groups = [(result.notches, "notch", "notch-label")]
        for hole in result.holes:
            notch_groups.append((hole.notches, "notch hole-notch", "notch-label"))
        for notches, line_class, label_class in notch_groups:
            for notch in notches:
                point = notch.point + shift
                normal = notch.normal
                start = point - normal * self.notch_overhang
                end = point + normal * (notch.allowance + self.notch_overhang)
                group.add(
                    dwg.line(
                        start=(round(float(start[0]), 3), round(float(start[1]), 3)),
                        end=(round(float(end[0]), 3), round(float(end[1]), 3)),
                        stroke=self.notch_color,
                        stroke_width=0.35,
                        class_=line_class,
                    )
                )
                if notch.label:
                    label_point = end + normal * 1.6
                    group.add(
                        dwg.text(
                            notch.label,
                            insert=(round(float(label_point[0]), 3), round(float(label_point[1]), 3)),
                            text_anchor="middle",
                            font_size="2.6",
                            font_family="sans-serif",
                            fill=self.notch_color,
                            class_=label_class,
                        )
                    )

    def _draw_edge_labels(self, dwg: svgwrite.Drawing, group, item: _Placed) -> None:
        result = item.result
        shift = item.shift
        groups = [(result.edges, result.outward_sign)]
        for hole in result.holes:
            groups.append((hole.edges, hole.outward_sign))
        for edges, outward_sign in groups:
            for edge in edges:
                middle, tangent = _polyline_point(edge.points, 0.5)
                outward = left_normal(tangent) * outward_sign
                label_point = middle - outward * 3.4 + shift
                group.add(
                    dwg.text(
                        edge.letter,
                        insert=(round(float(label_point[0]), 3), round(float(label_point[1]), 3)),
                        text_anchor="middle",
                        font_size="3.2",
                        font_family="sans-serif",
                        font_weight="bold",
                        fill=self.edge_label_color,
                        class_="edge-label",
                    )
                )

    def _draw_points(self, dwg: svgwrite.Drawing, group, item: _Placed) -> None:
        result = item.result
        shift = item.shift
        for joint in result.joints:
            point = joint.point + shift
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

    def _draw_grainline(self, dwg: svgwrite.Drawing, group, item: _Placed) -> None:
        result = item.result
        low = item.low + item.shift
        high = item.high + item.shift
        center_x = 0.5 * float(low[0] + high[0])
        center_y = 0.5 * float(low[1] + high[1])
        size_x = float(high[0] - low[0])
        size_y = float(high[1] - low[1])
        color = "#444444"
        if result.grainline == "vertical":
            x = max(float(low[0]) + 5.0, center_x - 0.3 * size_x)
            length = max(10.0, min(30.0, 0.45 * size_y))
            y0, y1 = center_y - 0.5 * length, center_y + 0.5 * length
            group.add(dwg.line(start=(x, y0), end=(x, y1), stroke=color, stroke_width=0.35, class_="grainline"))
            for sign in (-1.0, 1.0):
                group.add(
                    dwg.line(
                        start=(x, y0 if sign < 0 else y1),
                        end=(x + 1.4, y0 + 2.8 if sign < 0 else y1 - 2.8),
                        stroke=color,
                        stroke_width=0.35,
                    )
                )
                group.add(
                    dwg.line(
                        start=(x, y0 if sign < 0 else y1),
                        end=(x - 1.4, y0 + 2.8 if sign < 0 else y1 - 2.8),
                        stroke=color,
                        stroke_width=0.35,
                    )
                )
            group.add(
                dwg.text(
                    "grain",
                    insert=(round(x - 1.2, 3), round(center_y, 3)),
                    text_anchor="middle",
                    font_size="2.2",
                    font_family="sans-serif",
                    fill=color,
                    transform=f"rotate(-90 {x - 1.2:.2f} {center_y:.2f})",
                )
            )
        else:
            y = max(float(low[1]) + 5.0, center_y - 0.3 * size_y)
            length = max(12.0, min(34.0, 0.5 * size_x))
            x0, x1 = center_x - 0.5 * length, center_x + 0.5 * length
            group.add(dwg.line(start=(x0, y), end=(x1, y), stroke=color, stroke_width=0.35, class_="grainline"))
            for sign in (-1.0, 1.0):
                group.add(
                    dwg.line(
                        start=(x0 if sign < 0 else x1, y),
                        end=(x0 + 2.8 if sign < 0 else x1 - 2.8, y + 1.4),
                        stroke=color,
                        stroke_width=0.35,
                    )
                )
                group.add(
                    dwg.line(
                        start=(x0 if sign < 0 else x1, y),
                        end=(x0 + 2.8 if sign < 0 else x1 - 2.8, y - 1.4),
                        stroke=color,
                        stroke_width=0.35,
                    )
                )
            group.add(
                dwg.text(
                    "grain",
                    insert=(round(center_x, 3), round(y - 1.2, 3)),
                    text_anchor="middle",
                    font_size="2.2",
                    font_family="sans-serif",
                    fill=color,
                )
            )

    def _draw_metadata(self, dwg: svgwrite.Drawing, group, item: _Placed) -> None:
        result = item.result
        low = item.low + item.shift
        high = item.high + item.shift
        center_x = 0.5 * float(low[0] + high[0])
        center_y = 0.5 * float(low[1] + high[1])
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
            lines.append(("Cut on fold", 2.8, "normal", self.fold_color))
        if result.note:
            lines.append((f"Note: {result.note}", 2.8, "normal", "#444444"))
        heights = [font_size * 1.2 + 0.8 for _text, font_size, _weight, _color in lines]
        total = sum(heights)
        cursor = center_y - 0.5 * total
        for (text, font_size, weight, color), height in zip(lines, heights):
            baseline = cursor + font_size * 0.95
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

    def _draw_annotations(self, dwg: svgwrite.Drawing, group, item: _Placed) -> None:
        shift = item.shift
        for annotation in item.result.annotations:
            x = round(float(annotation.point[0] + shift[0]), 3)
            y = round(float(annotation.point[1] + shift[1]), 3)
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

    def _draw_length_table(self, dwg: svgwrite.Drawing, group, item: _Placed) -> None:
        result = item.result
        low = item.low + item.shift
        high = item.high + item.shift
        rows = _table_rows(result)
        x = float(low[0])
        baseline = float(high[1]) + TABLE_TOP_GAP + TABLE_FONT_SIZE
        for row_index, row in enumerate(rows):
            y = baseline + row_index * TABLE_ROW_HEIGHT
            for column_index, (dx, anchor) in enumerate(TABLE_COLUMNS):
                group.add(
                    dwg.text(
                        row[column_index],
                        insert=(round(x + dx, 3), round(y, 3)),
                        text_anchor=anchor,
                        font_size=str(TABLE_FONT_SIZE),
                        font_family="monospace",
                        fill="#222222" if row_index == 0 else "#333333",
                        class_="length-table",
                    )
                )

    def _draw_footer(self, dwg: svgwrite.Drawing, top: float) -> None:
        self._footer_into(dwg, dwg, top)

    def _footer_into(
        self,
        dwg: svgwrite.Drawing,
        parent,
        top: float,
        square_size: float | None = None,
        calibration_text: str | None = None,
    ) -> None:
        square_x = self.margin
        square_y = top
        size = self._calibration_size() if square_size is None else square_size
        if calibration_text is None:
            calibration_text = {"mm": "50 x 50 mm", "cm": "5 x 5 cm", "in": "2 x 2 in"}[get_units()]
        parent.add(
            dwg.rect(
                insert=(square_x, square_y),
                size=(size, size),
                fill="none",
                stroke="#1565c0",
                stroke_width=0.3,
                class_="calibration",
            )
        )
        parent.add(
            dwg.text(
                calibration_text,
                insert=(square_x + 0.5 * size, square_y + 0.5 * size + 2.0),
                text_anchor="middle",
                font_size="4",
                font_family="sans-serif",
                fill="#1565c0",
            )
        )
        text_x = square_x + size + 8
        legend = [
            ("Cut line (solid black) - cut along this line", 3.4, "normal", "#222222"),
            ("Stitch line (dashed red) - sewing line", 3.4, "normal", "#222222"),
        ]
        if self.title:
            legend.append((self.title, 4.5, "bold", "#111111"))
        y = square_y + 9
        for text, font_size, weight, color in legend:
            parent.add(
                dwg.text(
                    text,
                    insert=(text_x, y),
                    font_size=str(font_size),
                    font_weight=weight,
                    font_family="sans-serif",
                    fill=color,
                )
            )
            y += font_size + 3.5
