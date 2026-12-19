"""SVG sheet layout and rendering for pattern pieces."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import svgwrite

from .piece import BuildResult, Piece


@dataclass
class _Placed:
    result: BuildResult
    shift: np.ndarray
    low: np.ndarray
    high: np.ndarray


class Sheet:
    """Places pattern pieces in a grid and renders them to an SVG sheet (mm units)."""

    def __init__(
        self,
        *,
        margin: float = 15.0,
        gap: float = 20.0,
        columns: int | None = None,
        title: str | None = None,
        show_points: bool = False,
        calibration_square: bool = True,
        stitch_color: str = "#d32f2f",
        cut_color: str = "#000000",
    ):
        if not math.isfinite(margin) or margin < 0.0:
            raise ValueError("margin must be a non-negative number of mm")
        if not math.isfinite(gap) or gap < 0.0:
            raise ValueError("gap must be a non-negative number of mm")
        if columns is not None and (not isinstance(columns, int) or columns < 1):
            raise ValueError("columns must be a positive integer or None")
        self.margin = float(margin)
        self.gap = float(gap)
        self.columns = columns
        self.title = title
        self.show_points = show_points
        self.calibration_square = calibration_square
        self.stitch_color = stitch_color
        self.cut_color = cut_color
        self._results: list[BuildResult] = []

    def add(self, piece: Piece | BuildResult) -> BuildResult:
        if isinstance(piece, Piece):
            result = piece.build()
        elif isinstance(piece, BuildResult):
            result = piece
        else:
            raise TypeError("Sheet.add() expects a Piece or a BuildResult")
        if any(existing.name == result.name for existing in self._results):
            raise ValueError(f"Sheet already contains a piece named {result.name!r}")
        self._results.append(result)
        return result

    def _layout(self) -> tuple[list[_Placed], float, float, float, float]:
        """Compute piece placements and sheet dimensions.

        Returns (placed, sheet_width, sheet_height, content_width, content_height).
        """
        count = len(self._results)
        if count == 0:
            raise ValueError("Sheet has no pieces; call add() first")
        cols = count if self.columns is None else min(self.columns, count)
        rows = int(math.ceil(count / cols))

        sizes: list[np.ndarray] = []
        bounds: list[tuple[np.ndarray, np.ndarray]] = []
        for result in self._results:
            low, high = result.bounds
            bounds.append((low, high))
            sizes.append(high - low)

        col_widths = [0.0] * cols
        row_heights = [0.0] * rows
        for index, size in enumerate(sizes):
            row, col = divmod(index, cols)
            col_widths[col] = max(col_widths[col], float(size[0]))
            row_heights[row] = max(row_heights[row], float(size[1]))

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
            shift = np.array([col_x[col] - low[0], row_y[row] - low[1]], dtype=float)
            placed.append(_Placed(result=result, shift=shift, low=low, high=high))

        footer = 50.0 if self.calibration_square else 0.0
        if footer > 0.0:
            sheet_height = self.margin + content_height + self.gap + footer + self.margin
        else:
            sheet_height = self.margin * 2.0 + content_height
        return placed, sheet_width, sheet_height, content_width, content_height

    def save(self, path: str | Path) -> Path:
        placed, sheet_width, sheet_height, _content_width, content_height = self._layout()
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        dwg = svgwrite.Drawing(
            str(target),
            size=(f"{sheet_width:.2f}mm", f"{sheet_height:.2f}mm"),
            viewBox=f"0 0 {sheet_width:.2f} {sheet_height:.2f}",
        )
        dwg.set_desc(title=self.title or "myog_patterns pattern sheet")

        for item in placed:
            self._draw_piece(dwg, item)
        if self.calibration_square:
            self._draw_footer(dwg, self.margin + content_height + self.gap)

        dwg.save(pretty=True)
        return target

    def _draw_piece(self, dwg: svgwrite.Drawing, item: _Placed) -> None:
        result = item.result
        shift = item.shift
        group = dwg.g(id=result.name)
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
        low = item.low + shift
        high = item.high + shift
        center_x = 0.5 * float(low[0] + high[0])
        center_y = 0.5 * float(low[1] + high[1])
        group.add(
            dwg.text(
                result.label,
                insert=(round(center_x, 3), round(center_y, 3)),
                text_anchor="middle",
                font_size="4",
                font_family="sans-serif",
                fill="#222222",
            )
        )
        size = result.size
        group.add(
            dwg.text(
                f"{float(size[0]):.1f} x {float(size[1]):.1f} mm",
                insert=(round(center_x, 3), round(center_y + 4.4, 3)),
                text_anchor="middle",
                font_size="2.8",
                font_family="sans-serif",
                fill="#666666",
            )
        )
        if self.show_points:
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
        dwg.add(group)

    def _draw_footer(self, dwg: svgwrite.Drawing, top: float) -> None:
        square_x = self.margin
        square_y = top
        dwg.add(
            dwg.rect(
                insert=(square_x, square_y),
                size=(50, 50),
                fill="none",
                stroke="#1565c0",
                stroke_width=0.3,
                class_="calibration",
            )
        )
        dwg.add(
            dwg.text(
                "50 x 50 mm",
                insert=(square_x + 25, square_y + 27),
                text_anchor="middle",
                font_size="4",
                font_family="sans-serif",
                fill="#1565c0",
            )
        )
        text_x = square_x + 50 + 8
        legend = [
            ("Cut line (solid black) - cut along this line", 3.4, "normal", "#222222"),
            ("Stitch line (dashed red) - sewing line", 3.4, "normal", "#222222"),
        ]
        if self.title:
            legend.append((self.title, 4.5, "bold", "#111111"))
        y = square_y + 9
        for text, font_size, weight, color in legend:
            dwg.add(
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
