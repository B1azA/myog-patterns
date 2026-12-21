# myog-patterns

Python library for drafting sewing patterns for MYOG (Make Your Own Gear) projects
such as tents, tarps, bags and pouches.

A pattern piece is described as a chain of points: each connection has a type
(line, parabola, catenary, tangent arc, biarc) and its own seam allowance. The
library builds the stitch line, offsets the cut line, validates the geometry and
renders one or more pieces to an SVG sheet in millimetres at 1:1 scale.

```python
from myog_patterns import Piece, Sheet

panel = (
    Piece("bag_panel", label="Bag panel")
    .start((30, 0))
    .line_to((180, 0), allowance=0)
    .parabola_to((180, 110), sag=10, allowance=10)
    .line_to((30, 110), allowance=0, corner_radius=30, corner_allowance=10)
    .close(allowance=10)
)

sheet = Sheet(columns=2, margin=15, gap=22, title="My pattern")
sheet.add(panel)
sheet.save("pattern.svg")
```

## Features

- **Connections**: `line_to`, `parabola_to`, `catenary_to`, `tangent_arc_to`,
  `biarc_to`, `arc_to`, `polyline_to`, `spline_to`, `arc3_to`, `close` - with
  smooth tangent handling, automatic radius solving, multi-point curves and
  radius-controlled circular arcs
  and seam allowance per edge.
- **Rounded corners**: `corner_radius` on a connection (or on `start`) rounds a
  sharp corner by radius only - between two lines, a line and a curve, or two
  curves (parabola, catenary, arc, biarc), with automatic trimming of the
  neighbouring edges.
- **Cut line**: per-edge seam allowance offset (outward for closed pieces,
  chosen side for open pieces) with miter / bevel / round joins and miter limit.
- **Holes and windows**: closed inner contours via `Piece.add_hole(...)` (a
  closed `Piece` or a point polygon); the hole cut line is offset inward into
  the hole.
- **Darts**: wedge-shaped tucks marked from an edge to an apex inside the piece
  with `result.add_dart(edge=..., at/distance=..., width=..., depth/apex=...)`.
- **Annotations**: free single-line notes via
  `result.add_annotation(text, at=(x, y), size=..., rotation=..., anchor=...,
  color=...)`; they move with the piece, stay readable when mirrored, expand
  the piece bounds and render on sheets, tiled pages and DXF `LABEL` text.
- **Seam matching**: compare stitch lengths of edges or edge parts with
  `match_seams(...)` / `result.match_seam(...)`, get warnings on mismatch and
  suggest or add matching notches on both seams.
- **Notches**: marks at a fraction of an edge or at a distance in the current
  project unit, defined in the connection or added later with
  `result.add_notch(...)`; drawn as ticks across the stitch and cut lines,
  with optional labels.
- **Edge labels and length table**: optional letters `A, B, C, ...` along the
  stitch line and a table of stitch edge lengths, allowances and types below
  each piece.
- **Symmetry and transforms**: build only one half of a symmetric piece and use
  `mirror_join(axis=..., at=...)` to get the full piece (including the cut line
  and notches); `translated`, `rotated`, `mirrored`, and `renamed` return
  independent transformed copies.
- **Metadata**: structured `quantity` (int, default `1`), display text `qty`,
  `on_fold`, `material`, `note`, `grainline`, and fold edges (`fold=True`)
  rendered on the sheet.
- **Units**: project-wide `set_units("mm" | "cm" | "inch")` / `using_units(...)`;
  inputs are interpreted in the project unit and all drawings, reports and
  exports display that unit.
- **SVG sheet and manual placement**: grid layout or explicit
  `sheet.add(piece, position=(x, y), rotation=..., mirror=...)` placements
  (negative X/Y allowed; the sheet grows in all directions around the logical
  origin), cut line, dashed stitch line, labels, metadata, notches, annotations, fold
  lines, grainline arrow, length table, point labels and a calibration square.
- **Piece spec**: versioned JSON serialization with `Piece.to_spec()` /
  `Piece.from_spec()` and `build_from_spec()`; canonical millimetre values,
  holes, operations and annotations.
- **In-memory exports**: `Sheet.to_svg()`, `Sheet.render_tiled_pages(...)`,
  `Sheet.to_dxf(...)`, `Overview.to_csv_string()` / `to_json_string()` and
  `FabricLayout.to_svg_string(...)` return strings without file access for
  browser / Pyodide use; each `save_*` method writes the same content.
- **Tiled printing + PDF**: `Sheet.save_tiled(...)` splits the sheet into pages
  of a chosen paper format (A0-A6, Letter, Legal, ...) at 1:1 with registration
  marks, a "Print at 100 %" instruction and a unit-aware scale-check bar
  (`50 mm check`, `5 cm check`, `2 in check`); writes SVG pages and (with the
  optional `pdf` extra) a multipage PDF. `Sheet.save_pdf(...)` writes the whole
  sheet as one PDF from in-memory SVG strings (no temporary files).
  `Sheet.render_tiled_pages(...)` / `render_tiled_pages(sheet, ...)` returns
  the pages as SVG strings with page dimensions without files or PDF deps.
- **DXF export**: `Sheet.to_dxf(...)` / `Sheet.save_dxf(...)` / `export_dxf(...)`
  writes an ASCII DXF R12 with layers CUT, STITCH, NOTCH, FOLD, DART and LABEL,
  in project units.
- **Fabric layout**: `layout_fabric(pieces, fabric_width, ...,
  lock_grainline=True, use_quantity=True)` places pieces in a strip (roll) of
  the given width, optionally rotated by 90 degrees (grainline pieces stay
  unrotated by default), repeats pieces according to structured quantity and
  estimates fabric length and utilization; manual layouts use
  `FabricPlacement(...)` / `FabricLayout.from_placements(...)` with arbitrary
  rotation/mirror. `FabricLayout.to_svg_string(...)` renders the strip as an
  SVG string and `save_svg(...)` writes it.
- **Overview + CSV/JSON**: `sheet.overview(..., lock_grainline=True,
  use_quantity=True)` lists pieces with dimensions, quantities, areas (and
  total copy areas), perimeters, edge lengths, holes, darts and total/fabric
  consumption; `to_csv_string()` / `to_json_string()` return the documents and
  `save_csv()` / `save_json()` write them.
- **Parametric expressions**: `evaluate_expression(...)` and
  `evaluate_variables(...)` safely resolve named parameters and dependencies
  (including piece-local overrides via `base=...`) with arithmetic,
  degree-based trigonometry, `min`/`max`/`abs`/`sqrt` and `pi`.
- **Validation**: clear `ValueError` messages for invalid allowances, radii
  that do not fit, impossible tangent arcs, cyclic tangent dependencies,
  allowances larger than a reflex arc radius, notches outside an edge, and more.

## Installation and development

The project uses [uv](https://docs.astral.sh/uv/) and requires Python 3.12 or
newer (tested on Python 3.12 and 3.14). Runtime dependencies are `numpy` and
`svgwrite`; PDF export is an optional `pdf` extra (`reportlab`, `svglib`,
`lxml`).

```bash
uv sync                              # dev environment (includes PDF dependencies)
uv run python examples/demo.py       # writes examples/output/demo.svg
uv run pytest                        # run the test suite
uv run mkdocs serve                  # browse the documentation locally
```

For development, the PDF packages are part of the `dev` dependency group, so
every `uv sync` / `uv run` command in this checkout has them. The base install
(`pip install myog-patterns`) contains only the core dependencies and is enough
for browser / Pyodide use and all SVG, DXF, CSV and JSON string exports. For
PDF output install the extra:

```bash
pip install "myog-patterns[pdf]"
```

PDF methods raise `RuntimeError` with an install hint when the extra is missing.

To use the library in another project, add it from git or as a local editable copy:

```bash
uv add "myog-patterns @ git+https://github.com/B1azA/myog-patterns.git"
uv add "myog-patterns[pdf] @ git+https://github.com/B1azA/myog-patterns.git"
uv add --editable ../myog-patterns
```

## Documentation map

- [Connections](connections.md) - all connection methods, geometry conventions and parameters.
- [Corners and allowances](corners-and-allowances.md) - rounded corners (lines and curves), cut line offsetting, joins, validation.
- [Notches](notches.md) - sewing notches and labels.
- [Holes, windows and darts](holes-and-darts.md) - inner cut-outs offset inward and shaping darts.
- [Seam matching](seam-matching.md) - compare seam lengths and suggest matching notches.
- [Symmetry and transforms](symmetry-and-transforms.md) - `mirror_join`, `translated`, `rotated`, `mirrored`, `renamed`.
- [Metadata and results](metadata.md) - piece metadata, fold edges, `BuildResult`, `EdgeInfo`, `JointInfo`, `NotchMark`.
- [SVG sheets](sheets.md) - `Sheet` options, everything that is rendered and in-memory SVG strings.
- [Units](units.md) - project units mm / cm / inch, formatting and conversions.
- [Tiled printing and export](printing-and-export.md) - in-memory tiled pages, A4-A0/Letter tiled printing, PDF and DXF export.
- [Fabric layout and overview](fabric-and-overview.md) - fabric strip packing, manual placements, grainline lock, quantities, consumption estimate, overview CSV/JSON and SVG strings.
- [Annotations](annotations.md) - free text on built pieces, bounds, transforms and rendering.
- [Piece spec](piece-spec.md) - versioned JSON serialization, holes, operations and rebuild pipeline.
- [Parametric expressions](parameters.md) - safe arithmetic expressions, variables, functions and error handling.
- [Low-level curves](low-level-curves.md) - direct use of `Line`, `Parabola`, `Catenary`, `CircularArc`, `TangentArc`, `Biarc`.
- [Examples](examples.md) - the runnable scripts in `examples/`.

## Project layout

```
src/myog_patterns/
  geometry.py   # vector helpers, arc sampling, self-intersection check
  curves.py     # Line, Parabola, Catenary, CircularArc, TangentArc, Biarc, SampledCurve, trim_curve
  fillets.py    # numerical tangent-arc fillets for line-curve and curve-curve corners
  offset.py     # per-edge offsets and corner joins (cut line)
  piece.py      # Piece builder, corner rounding, notches, holes, darts, annotations, metadata, transforms, BuildResult
  seams.py      # seam length matching and notch suggestions
  units.py      # project units (mm / cm / inch) and formatting helpers
  svg.py        # Sheet grid/manual layout, SVG rendering and in-memory string exports
  tiling.py     # tiled printing pages, in-memory SVG strings, registration marks, multipage PDF (optional pdf extra)
  dxf.py        # ASCII DXF R12 export (string and file)
  fabric.py     # fabric strip layout, manual placements, utilization and SVG string/file rendering
  overview.py   # overview table and in-memory CSV/JSON strings or files
  spec.py       # versioned piece spec serialization and rebuild pipeline
  parameters.py # safe parametric expression evaluator (variables, functions, AST allowlist)
examples/       # short focused example scripts
tests/          # pytest test suite
docs/           # this documentation (MkDocs)
```
