# Examples

The `examples/` directory contains short, self-contained scripts. Each one
writes its SVG into `examples/output/` (ignored by git) and can be run from the
repository root with `uv run python examples/<script>.py`.

| Script | Features shown |
| --- | --- |
| `demo.py` | Overview: bag panel (line, parabola, rounded corner), biarc flap, rounded pouch, tangent-arc arch. |
| `01_bag_panel_notches.py` | Notches specified on connections (`notches=[0.5, Notch(distance=30, label="strap")]`) and added later with `result.add_notch(edge=..., at/distance=..., label=...)`. |
| `02_join_styles.py` | The same square with `join_style="miter"`, `"bevel"` and `"round"`, plus an allowance step (0 mm -> 10 mm) at a corner. |
| `03_rounded_corners.py` | Four convex corners rounded with `corner_radius` (start corner with `corner_allowance`, others inheriting it) and a concave reflex corner rounded by radius. |
| `04_open_strip.py` | An open piece without `close()`, `offset_side="right"` and `"left"`, round join and notches with labels. |
| `05_tarp_catenary.py` | Cat-cut tarp with four `catenary_to` edges (inward sag), edge labels, length table and notches. |
| `06_smooth_transitions.py` | Single `tangent_arc_to` vs. `biarc_to` between straight sections. |
| `07_mirror_half_piece.py` | Half pattern completed with `mirror_join`, then `rotated`, `mirrored`, `translated` and `renamed` copies on one sheet. |
| `08_metadata_on_fold.py` | Piece metadata (`qty`, `on_fold`, `material`, `note`, `grainline`), a fold edge (`fold=True`), edge labels and the length table. |
| `09_curve_corner_rounding.py` | `corner_radius` between a line and a parabola, a parabola and a line, and between a parabola and a catenary. |
| `10_window_hole.py` | `Piece.add_hole` with a closed `Piece` contour (vinyl window with radii and notches) and with a point polygon (handle), cut line offset inward. |
| `11_darts.py` | `BuildResult.add_dart` by fraction, by distance with an explicit apex, and the dart rendering. |
| `12_seam_matching.py` | `match_seam`, `suggest_notches`, `add_notches`, mismatch reporting and matching parts of edges. |
| `13_units_cm.py` | Project units `cm` via `using_units("cm")`: inputs, summary, SVG labels, length table and calibration square in centimetres. |
| `14_print_tiled.py` | `sheet.save_tiled(...)` into A4 pages with registration marks, "Print at 100 %" and a PDF; plus `sheet.save_pdf(...)`. |
| `15_dxf_export.py` | `sheet.save_dxf(...)` with cut, stitch, notch, fold, dart and label layers. |
| `16_fabric_layout.py` | `layout_fabric(...)` on a 150 cm roll with spacing and rotation, `summary()` and `save_svg()`. |
| `17_overview_csv_json.py` | `sheet.overview(fabric_width=...)`, the overview table and CSV/JSON exports with fabric consumption. |
| `18_parameters.py` | `evaluate_variables` with global and `base=` piece-local scopes, `evaluate_expression`, and a parametric panel built from the resolved numbers. |
| `19_in_memory_exports.py` | In-memory export strings: `sheet.to_svg()`, `sheet.render_tiled_pages(...)`, `sheet.to_dxf(...)`, overview `to_csv_string()` / `to_json_string()`, and `fabric.to_svg_string(...)`, written to `examples/output/19_*`. |
| `20_piece_spec.py` | Piece spec round trip in `cm`: `to_spec()`, JSON dump/load, rebuild with `Piece.from_spec()` under another unit, and a full spec with `add_notch`, `add_dart`, `rotate`, `translate`, `rename` and annotations via `build_from_spec()`, saved to `examples/output/20_piece_spec.svg`. |
| `21_manual_layouts.py` | Manual `Sheet` placements with rotation/mirror and rendered tiled pages; manual `FabricPlacement` / `FabricLayout.from_placements()` with arbitrary rotation/mirror, plus automatic layout with `quantity`, `lock_grainline` and `use_quantity`, saved to `examples/output/21_*.svg`. |

## Running all examples

```bash
for f in examples/*.py; do uv run python "$f"; done
```

Each script prints the path of the SVG it wrote, and some print
`result.summary()`. Open the SVG files in a browser or Inkscape to see the
result; the cut line is solid black, the stitch line dashed red, notches and
edge labels blue, fold lines dash-dot blue, annotations in their configured
colour, and the footer contains the calibration square (50 x 50 mm / 5 x 5 cm /
2 x 2 in depending on the project unit).

## Minimal starting template

```python
from pathlib import Path

from myog_patterns import Notch, Piece, Sheet

OUTPUT = Path(__file__).with_name("output") / "my_piece.svg"

A = (0, 0)
B = (100, 0)
C = (100, 60)
D = (0, 60)

piece = (
    Piece("my_piece", label="My piece", qty=2, material="ripstop")
    .start(A)
    .line_to(B, allowance=10, notches=[0.5])
    .line_to(C, allowance=10, corner_radius=12)
    .line_to(D, allowance=10)
    .close(allowance=10)
)

sheet = Sheet(title="My piece", show_edge_labels=True, show_length_table=True)
result = sheet.add(piece)
print(result.summary())
print(f"Saved: {sheet.save(OUTPUT)}")
```
