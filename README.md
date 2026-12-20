# myog-patterns

Python library for drafting sewing patterns for MYOG (Make Your Own Gear) projects
such as tents, tarps, bags and pouches.

A pattern piece is described as a simple chain of points: each connection has a
type (line, parabola, catenary, tangent arc, biarc) and its own seam allowance.
The library computes the stitch line, offsets the cut line, validates the
geometry and renders one or more pieces to an SVG sheet in millimetres at 1:1
scale, ready for printing or plotting.

```python
from myog_patterns import Notch, Piece, Sheet

panel = (
    Piece("bag_panel", label="Bag panel", qty=2, material="silnylon")
    .start((30, 0))
    .line_to((180, 0), allowance=0, notches=[0.5, Notch(distance=30, label="strap")])
    .parabola_to((180, 110), sag=10, allowance=10)
    .line_to((30, 110), allowance=0, corner_radius=30, corner_allowance=10)
    .close(allowance=10)
)

result = panel.build()
result.add_notch(edge=2, distance=20, label="bottom")
print(result.summary())

sheet = Sheet(
    columns=2,
    title="My pattern",
    show_edge_labels=True,
    show_length_table=True,
)
sheet.add(result)
sheet.save("pattern.svg")
```

## Features

- **Connections**: `line_to`, `parabola_to`, `catenary_to`, `tangent_arc_to`,
  `biarc_to`, `close` - with automatic radius solving, tangent-continuous biarcs
  and per-edge seam allowances.
- **Rounded corners** by radius only: `corner_radius` / `corner_allowance` on a
  connection (or on `start`), including concave (reflex) corners and corners
  involving curves (line-curve and curve-curve: parabola, catenary, arc, biarc).
- **Cut line** offset with miter / bevel / round joins, miter limit, steps
  between different allowances and outward offset independent of point order.
- **Holes and windows**: `Piece.add_hole(contour, allowance=..., label=...)`
  with a closed `Piece` or a point polygon; the hole cut line is offset inward.
- **Darts**: `result.add_dart(edge=..., at/distance=..., width=..., depth/apex=...)`
  marks a wedge-shaped tuck from an edge to an apex inside the piece.
- **Seam matching**: `match_seams()` / `result.match_seam()` compare stitch
  lengths of edges or their parts, warn on mismatches and suggest or add
  matching notches on both seams (`suggest_notches`, `add_notches`).
- **Units**: `set_units("cm")`, `set_units("inch")`, `using_units(...)`; the
  project unit is used for inputs and shown in summaries, sheets, tables,
  fabric layout and exports.
- **Notches** at a fraction of an edge or at a distance in mm, defined in the
  connection or added with `result.add_notch(edge=..., at=..., label=...)`;
  drawn as ticks across stitch and cut lines with optional labels.
- **Edge labels and length table**: optional letters `A, B, C, ...` along the
  stitch line and a table of stitch edge lengths, seam allowances and types
  below each piece.
- **Symmetry and transforms**: build an open half piece and call
  `mirror_join(axis=..., at=...)` to get the full closed piece (cut line and
  notches included); `translated`, `rotated`, `mirrored` and `renamed` return
  independent transformed copies.
- **Metadata**: `qty`, `on_fold`, `material`, `note`, `grainline`, and fold
  edges (`fold=True`) rendered on the sheet (dash-dot fold line + "cut on fold").
- **SVG sheet**: grid layout, cut line, dashed stitch line, metadata block,
  notches, edge labels, length table, grainline arrow, optional point labels
  and a calibration square.
- **Units**: project-wide `set_units("mm" | "cm" | "inch")` / `using_units(...)`;
  inputs are interpreted in the project unit and all drawings, reports and
  exports display that unit.
- **Tiled printing and PDF**: `Sheet.save_tiled(directory, page="A4", ...)`
  splits the sheet into pages of a chosen format (A0-A6, Letter, Legal,
  Tabloid, ...) at 1:1 with registration marks, a "Print at 100 %" instruction
  and a 50 mm check bar; writes SVG pages and a multipage PDF.
  `Sheet.save_pdf(path)` writes the whole sheet as a single PDF.
- **DXF export**: `Sheet.save_dxf(path)` / `export_dxf(...)` writes an ASCII
  DXF R12 with layers CUT, STITCH, NOTCH, FOLD, DART and LABEL, in project
  units with CAD y-up coordinates.
- **Fabric layout**: `layout_fabric(pieces, fabric_width, spacing=..., allow_rotation=True)`
  places pieces in a strip of the given width (simple shelf packing, optional
  90 degree rotation) and estimates fabric length, area and utilization;
  `FabricLayout.save_svg(path)` renders the strip.
- **Overview + CSV/JSON**: `sheet.overview(fabric_width=...)` lists pieces with
  dimensions, areas, perimeters, edge lengths, holes, darts, totals and fabric
  consumption; `save_csv(path)` and `save_json(path)` export it.
- **Validation** with clear `ValueError` messages and `result.warnings` for
  soft issues (cut line self-intersection, dropped notches, ...).

## Installation

The project uses [uv](https://docs.astral.sh/uv/) and Python 3.14.

```bash
uv sync                              # create the environment and install dev tools
uv run python examples/demo.py       # writes examples/output/demo.svg
uv run pytest                        # run the test suite
uv run mkdocs serve                  # browse the documentation locally
```

Versioning: during early development versions are `0.0.x` and increase with
each batch of changes (tagged `v0.0.1`, `v0.0.2`, ...). `0.1.0` is reserved for
the first finished prototype; from then on regular semantic versioning applies.

Use it in another uv project (replace the URL with your fork if needed):

```bash
uv add "myog-patterns @ git+https://github.com/B1azA/myog-patterns.git"
# or pin a commit / tag
uv add "myog-patterns @ git+https://github.com/B1azA/myog-patterns.git@<commit-or-tag>"
# or install a local editable checkout
uv add --editable ../myog-patterns
```

## Documentation

Full documentation with examples for every feature lives in [`docs/`](docs/index.md)
and can be served with `uv run mkdocs serve`:

- [Connections](docs/connections.md) - all connection methods and geometry conventions.
- [Corners and allowances](docs/corners-and-allowances.md) - corner rounding, cut line offset and joins.
- [Notches](docs/notches.md) - sewing notches and labels.
- [Holes, windows and darts](docs/holes-and-darts.md) - inner cut-outs offset inward and shaping darts.
- [Seam matching](docs/seam-matching.md) - compare seam lengths and suggest matching notches.
- [Symmetry and transforms](docs/symmetry-and-transforms.md) - `mirror_join`, `translated`, `rotated`, `mirrored`, `renamed`.
- [Metadata and results](docs/metadata.md) - piece metadata, fold edges, `BuildResult`, `EdgeInfo`, `JointInfo`.
- [SVG sheets](docs/sheets.md) - all `Sheet` options and what is rendered.
- [Units](docs/units.md) - project units mm / cm / inch, formatting and conversions.
- [Tiled printing and export](docs/printing-and-export.md) - tiled A4-A0/Letter pages, PDF and DXF export.
- [Fabric layout and overview](docs/fabric-and-overview.md) - fabric strip packing, consumption estimate, overview CSV/JSON.
- [Low-level curves](docs/low-level-curves.md) - direct use of `Line`, `Parabola`, `Catenary`, `CircularArc`, `TangentArc`, `Biarc`.
- [Examples](docs/examples.md) - overview of the scripts in `examples/`.

## Examples

`examples/` contains short focused scripts; each writes its SVG into
`examples/output/`:

| Script | What it shows |
| --- | --- |
| `demo.py` | Overview: bag panel, biarc flap, rounded pouch, tangent-arc arch |
| `01_bag_panel_notches.py` | Parabola, rounded corner, notches in connections and via `add_notch` |
| `02_join_styles.py` | Miter / bevel / round joins and an allowance step at a corner |
| `03_rounded_corners.py` | Convex pouch corners and a concave notch corner rounded by radius |
| `04_open_strip.py` | Open piece, `offset_side` left/right, round join, notches |
| `05_tarp_catenary.py` | Cat-cut tarp with catenary edges, edge labels and length table |
| `06_smooth_transitions.py` | Single tangent arc vs. biarc |
| `07_mirror_half_piece.py` | `mirror_join` and `rotated` / `mirrored` / `translated` / `renamed` |
| `08_metadata_on_fold.py` | Metadata, fold edge, grainline, edge labels and length table |
| `09_curve_corner_rounding.py` | Rounded corners between lines, parabolas and catenaries |
| `10_window_hole.py` | Vinyl window (Piece contour) and handle hole (point polygon) offset inward |
| `11_darts.py` | Darts by fraction, distance and explicit apex |
| `12_seam_matching.py` | Seam matching, mismatch report and suggested matching notches |
| `13_units_cm.py` | Project units `cm`: inputs, summary, SVG labels, table and calibration square |
| `14_print_tiled.py` | Tiled A4 pages with registration marks and PDF (`save_tiled`, `save_pdf`) |
| `15_dxf_export.py` | DXF export with layers (`save_dxf`) |
| `16_fabric_layout.py` | Fabric strip layout on a 150 cm roll with consumption estimate |
| `17_overview_csv_json.py` | Overview table, fabric consumption, CSV and JSON export |

## Conventions

- Coordinates are `(x, y)` in millimetres in SVG coordinates (y grows downwards).
- Edges are reported as `e0`, `e1`, ... and get letters `A`, `B`, `C`, ...; pass
  `label="top"` to any connection for a readable name in the report and table.
- Positive `sag` (parabola, catenary) bulges to the visual left of the travel
  direction (outward on a clockwise closed outline); negative to the right.
- Closed pieces are offset outward regardless of point order; open pieces use
  `Piece(..., offset_side="left"|"right")`.

## Project layout

```
src/myog_patterns/
  geometry.py   # vector helpers, arc sampling, self-intersection check
  curves.py     # Line, Parabola, Catenary, CircularArc, TangentArc, Biarc, SampledCurve, trim_curve
  fillets.py    # numerical tangent-arc fillets for line-curve and curve-curve corners
  offset.py     # per-edge offsets and corner joins (cut line)
  piece.py      # Piece builder, corner rounding, notches, holes, darts, metadata, transforms, BuildResult
  seams.py      # seam length matching and notch suggestions
  units.py      # project units (mm / cm / inch) and formatting helpers
  svg.py        # Sheet layout and SVG rendering
  tiling.py     # tiled printing pages, registration marks, multipage PDF (reportlab + svglib)
  dxf.py        # ASCII DXF R12 export
  fabric.py     # fabric strip layout and utilization
  overview.py   # overview table and CSV/JSON export
examples/       # short focused example scripts
tests/          # pytest test suite
docs/           # MkDocs documentation
```

## Current limitations

- Curve corners are solved numerically; the fillet radius must fit on both
  adjacent curves near the corner, otherwise `build()` raises `ValueError`.
- Holes are only supported on closed pieces and cannot contain other holes;
  `mirror_join` does not combine with holes.
- Curves are exported as polylines sampled to `tolerance` mm (default 0.02 mm).
- Transformed copies keep their name; use `renamed()` before adding several
  copies of the same piece to one sheet.
