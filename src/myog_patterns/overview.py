"""Overview table of pieces: dimensions, areas, edge lengths, fabric consumption; CSV/JSON export."""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .fabric import FabricLayout, layout_fabric, piece_material_area_mm2
from .geometry import polyline_length
from .piece import BuildResult, Piece
from .units import (
    format_area,
    format_length,
    from_mm,
    from_mm2,
    get_units,
    to_mm,
)


@dataclass
class Overview:
    """Overview of one or more pieces, optionally with a fabric layout."""

    unit: str
    rows: list[dict] = field(default_factory=list)
    totals: dict = field(default_factory=dict)
    fabric: FabricLayout | None = None
    use_quantity: bool = True

    # ------------------------------------------------------------- summary

    def summary(self) -> str:
        headers = ("Piece", "Qty", "Size", "Area", "Stitch", "Cut", "Edges", "Holes", "Darts")
        table_rows = []
        for row in self.rows:
            table_rows.append(
                (
                    row["label"],
                    row["qty"] or (f"{row['quantity']}x" if row["quantity"] > 1 else "-"),
                    f"{format_length(row['width_mm'], 2, self.unit)} x {format_length(row['height_mm'], 2, self.unit)}",
                    format_area(row["area_mm2"], 2, self.unit),
                    format_length(row["stitch_perimeter_mm"], 2, self.unit),
                    format_length(row["cut_perimeter_mm"], 2, self.unit),
                    str(row["edge_count"]),
                    str(row["hole_count"]),
                    str(row["dart_count"]),
                )
            )
        widths = [len(h) for h in headers]
        for values in table_rows:
            widths = [max(width, len(value)) for width, value in zip(widths, values)]
        lines = [
            f"Overview ({self.unit})",
            "  ".join(header.ljust(width) for header, width in zip(headers, widths)).rstrip(),
            "  ".join("-" * width for width in widths),
        ]
        for values in table_rows:
            lines.append("  ".join(value.ljust(width) for value, width in zip(values, widths)).rstrip())
        lines.append("  ".join("-" * width for width in widths))
        totals = self.totals
        lines.append(
            f"Totals: {totals['piece_count']} pieces, area {format_area(totals['area_mm2'], 2, self.unit)}, "
            f"cut area {format_area(totals['cut_area_mm2'], 2, self.unit)}, "
            f"holes {totals['hole_count']}, darts {totals['dart_count']}"
        )
        if self.fabric is not None:
            fabric = self.fabric
            lines.append(
                f"Fabric: width {format_length(fabric.fabric_width, 2, self.unit)}, "
                f"length {format_length(fabric.length, 2, self.unit)}, "
                f"consumption {format_area(fabric.area_mm2, 2, self.unit)}, "
                f"utilization {fabric.utilization * 100.0:.1f} %"
            )
        return "\n".join(lines)

    # --------------------------------------------------------------- exports

    def to_dict(self) -> dict:
        unit = self.unit

        def edge_dict(edge) -> dict:
            return {
                "letter": edge.letter,
                "name": edge.name,
                "kind": edge.kind,
                "length": from_mm(edge.length, unit),
                "allowance": from_mm(edge.allowance, unit),
                "fold": bool(edge.fold),
            }

        pieces = []
        for row in self.rows:
            result: BuildResult = row["result"]
            pieces.append(
                {
                    "name": row["name"],
                    "label": row["label"],
                    "qty": row["qty"],
                    "quantity": row["quantity"],
                    "material": row["material"],
                    "note": row["note"],
                    "closed": row["closed"],
                    "width": from_mm(row["width_mm"], unit),
                    "height": from_mm(row["height_mm"], unit),
                    "area": from_mm2(row["area_mm2"], unit),
                    "total_area": from_mm2(row["total_area_mm2"], unit),
                    "outer_area": from_mm2(row["outer_area_mm2"], unit),
                    "cut_area": from_mm2(row["cut_area_mm2"], unit),
                    "total_cut_area": from_mm2(row["total_cut_area_mm2"], unit),
                    "stitch_perimeter": from_mm(row["stitch_perimeter_mm"], unit),
                    "cut_perimeter": from_mm(row["cut_perimeter_mm"], unit),
                    "edges": [edge_dict(edge) for edge in result.edges],
                    "holes": [
                        {
                            "label": hole.label,
                            "width": from_mm(float(hole.size[0]), unit),
                            "height": from_mm(float(hole.size[1]), unit),
                            "area": from_mm2(hole.area, unit),
                            "edges": [edge_dict(edge) for edge in hole.edges],
                        }
                        for hole in result.holes
                    ],
                    "darts": [
                        {
                            "edge": dart.edge_letter,
                            "at": dart.at,
                            "distance": from_mm(dart.distance, unit),
                            "width": from_mm(dart.width, unit),
                            "depth": from_mm(dart.depth, unit),
                            "label": dart.label,
                        }
                        for dart in result.darts
                    ],
                }
            )
        totals = {
            "piece_count": self.totals["piece_count"],
            "row_count": self.totals["row_count"],
            "area": from_mm2(self.totals["area_mm2"], unit),
            "cut_area": from_mm2(self.totals["cut_area_mm2"], unit),
            "stitch_perimeter": from_mm(self.totals["stitch_perimeter_mm"], unit),
            "cut_perimeter": from_mm(self.totals["cut_perimeter_mm"], unit),
            "hole_count": self.totals["hole_count"],
            "dart_count": self.totals["dart_count"],
        }
        data = {
            "units": unit,
            "use_quantity": self.use_quantity,
            "pieces": pieces,
            "totals": totals,
            "fabric": None,
        }
        if self.fabric is not None:
            fabric = self.fabric
            data["fabric"] = {
                "width": from_mm(fabric.fabric_width, unit),
                "length": from_mm(fabric.length, unit),
                "spacing": from_mm(fabric.spacing, unit),
                "consumption": from_mm2(fabric.area_mm2, unit),
                "material_area": from_mm2(fabric.material_area_mm2, unit),
                "utilization": fabric.utilization,
                "placements": [
                    {
                        "name": item.original.name,
                        "label": item.original.label,
                        "x": from_mm(float(item.low[0]), unit),
                        "y": from_mm(float(item.low[1]), unit),
                        "width": from_mm(item.width, unit),
                        "height": from_mm(item.height, unit),
                        "rotated": item.rotated,
                        "rotation": item.rotation,
                        "mirror": item.mirror,
                        "row": item.row,
                    }
                    for item in fabric.placements
                ],
            }
        return data

    def to_json_string(self) -> str:
        """Return the overview JSON document as a string without file I/O."""
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n"

    def save_json(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.to_json_string(), encoding="utf-8")
        return target

    def to_csv_string(self) -> str:
        """Return the overview CSV document as a string without file I/O."""
        unit = self.unit
        output = io.StringIO(newline="")
        header = [
            "name",
            "label",
            "qty",
            "material",
            "closed",
            "width",
            "height",
            "area",
            "cut_area",
            "stitch_perimeter",
            "cut_perimeter",
            "edge_count",
            "hole_count",
            "dart_count",
            "quantity",
            "total_area",
            "total_cut_area",
            "edge_lengths",
            "fabric_width",
            "fabric_length",
            "fabric_area",
            "fabric_utilization",
            "units",
        ]
        fabric = self.fabric
        fabric_fields = (
            [
                from_mm(fabric.fabric_width, unit),
                from_mm(fabric.length, unit),
                from_mm2(fabric.area_mm2, unit),
                fabric.utilization,
            ]
            if fabric is not None
            else ["", "", "", ""]
        )
        writer = csv.writer(output)
        writer.writerow(header)
        for row in self.rows:
            result: BuildResult = row["result"]
            edge_parts = [
                f"{edge.letter}={format_length(edge.length, 2, unit)}" for edge in result.edges
            ]
            for hole_index, hole in enumerate(result.holes, start=1):
                edge_parts.extend(
                    f"H{hole_index}.{edge.letter}={format_length(edge.length, 2, unit)}"
                    for edge in hole.edges
                )
            writer.writerow(
                [
                    row["name"],
                    row["label"],
                    row["qty"] or "",
                    row["material"] or "",
                    "yes" if row["closed"] else "no",
                    f"{from_mm(row['width_mm'], unit):.4f}",
                    f"{from_mm(row['height_mm'], unit):.4f}",
                    f"{from_mm2(row['area_mm2'], unit):.4f}",
                    f"{from_mm2(row['cut_area_mm2'], unit):.4f}",
                    f"{from_mm(row['stitch_perimeter_mm'], unit):.4f}",
                    f"{from_mm(row['cut_perimeter_mm'], unit):.4f}",
                    row["edge_count"],
                    row["hole_count"],
                    row["dart_count"],
                    row["quantity"],
                    f"{from_mm2(row['total_area_mm2'], unit):.4f}",
                    f"{from_mm2(row['total_cut_area_mm2'], unit):.4f}",
                    "; ".join(edge_parts),
                    *fabric_fields,
                    unit,
                ]
            )
        totals = self.totals
        writer.writerow(
            [
                "TOTAL",
                f"{totals['piece_count']} pieces",
                "",
                "",
                "",
                "",
                "",
                f"{from_mm2(totals['area_mm2'], unit):.4f}",
                f"{from_mm2(totals['cut_area_mm2'], unit):.4f}",
                f"{from_mm(totals['stitch_perimeter_mm'], unit):.4f}",
                f"{from_mm(totals['cut_perimeter_mm'], unit):.4f}",
                sum(row["edge_count"] * (row["quantity"] if self.use_quantity else 1) for row in self.rows),
                totals["hole_count"],
                totals["dart_count"],
                totals["piece_count"],
                f"{from_mm2(totals['area_mm2'], unit):.4f}",
                f"{from_mm2(totals['cut_area_mm2'], unit):.4f}",
                "",
                *fabric_fields,
                unit,
            ]
        )
        return output.getvalue()

    def save_csv(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.to_csv_string(), encoding="utf-8", newline="")
        return target


def build_overview(
    pieces,
    *,
    fabric_width: float | None = None,
    fabric_spacing: float = 0.0,
    allow_rotation: bool = True,
    lock_grainline: bool = True,
    use_quantity: bool = True,
) -> Overview:
    """Build an overview table for pieces (or a Sheet), optionally with fabric consumption.

    `fabric_width` (in project units) enables the fabric strip layout and adds
    length, area and utilization of the fabric consumed. With
    ``use_quantity=True`` (default), structured piece quantities multiply
    totals, counts and the automatic fabric layout; set it to False to treat
    every input item as a single copy.
    """
    from .svg import Sheet

    if isinstance(pieces, Sheet):
        results = pieces.results
    elif isinstance(pieces, (Piece, BuildResult)):
        results = [pieces]
    else:
        results = list(pieces)
    if not results:
        raise ValueError("build_overview() needs at least one piece")
    normalized: list[BuildResult] = []
    for item in results:
        if isinstance(item, Piece):
            normalized.append(item.build())
        elif isinstance(item, BuildResult):
            normalized.append(item)
        else:
            raise TypeError("build_overview() expects Piece or BuildResult objects")

    rows: list[dict] = []
    for result in normalized:
        low, high = result.bounds
        outer_area = result.area if result.closed else 0.0
        holes_stitch_area = float(sum(hole.area for hole in result.holes))
        net_area = max(outer_area - holes_stitch_area, 0.0)
        cut_area = piece_material_area_mm2(result)
        factor = result.quantity if use_quantity else 1
        rows.append(
            {
                "result": result,
                "name": result.name,
                "label": result.label,
                "qty": result.qty,
                "quantity": result.quantity,
                "material": result.material,
                "note": result.note,
                "closed": result.closed,
                "width_mm": float(high[0] - low[0]),
                "height_mm": float(high[1] - low[1]),
                "area_mm2": net_area,
                "total_area_mm2": net_area * factor,
                "outer_area_mm2": outer_area,
                "cut_area_mm2": cut_area,
                "total_cut_area_mm2": cut_area * factor,
                "stitch_perimeter_mm": float(sum(edge.length for edge in result.edges)),
                "cut_perimeter_mm": polyline_length(
                    np.vstack([result.cut, result.cut[0]]) if result.closed else result.cut
                ),
                "edge_count": len(result.edges),
                "hole_count": len(result.holes),
                "dart_count": len(result.darts),
            }
        )
    fabric = None
    if fabric_width is not None:
        fabric = layout_fabric(
            normalized,
            fabric_width,
            spacing=fabric_spacing,
            allow_rotation=allow_rotation,
            lock_grainline=lock_grainline,
            use_quantity=use_quantity,
        )

    def row_factor(row: dict) -> int:
        return row["quantity"] if use_quantity else 1

    totals = {
        "piece_count": int(sum(row_factor(row) for row in rows)),
        "row_count": len(rows),
        "area_mm2": float(sum(row["area_mm2"] * row_factor(row) for row in rows)),
        "cut_area_mm2": float(sum(row["cut_area_mm2"] * row_factor(row) for row in rows)),
        "stitch_perimeter_mm": float(
            sum(row["stitch_perimeter_mm"] * row_factor(row) for row in rows)
        ),
        "cut_perimeter_mm": float(sum(row["cut_perimeter_mm"] * row_factor(row) for row in rows)),
        "hole_count": int(sum(row["hole_count"] * row_factor(row) for row in rows)),
        "dart_count": int(sum(row["dart_count"] * row_factor(row) for row in rows)),
    }
    return Overview(
        unit=get_units(),
        rows=rows,
        totals=totals,
        fabric=fabric,
        use_quantity=use_quantity,
    )
