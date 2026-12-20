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
  `biarc_to`, `close` - with smooth tangent handling, automatic radius solving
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
- **Seam matching**: compare stitch lengths of edges or edge parts with
  `match_seams(...)` / `result.match_seam(...)`, get warnings on mismatch and
  suggest or add matching notches on both seams.
- **Notches**: marks at a fraction of an edge or at a distance in millimetres,
  defined in the connection or added later with `result.add_notch(...)`; drawn
  as ticks across the stitch and cut lines, with optional labels.
- **Edge labels and length table**: optional letters `A, B, C, ...` along the
  stitch line and a table of stitch edge lengths, allowances and types below
  each piece.
- **Symmetry and transforms**: build only one half of a symmetric piece and use
  `mirror_join(axis=..., at=...)` to get the full piece (including the cut line
  and notches); `translated`, `rotated`, `mirrored`, and `renamed` return
  independent transformed copies.
- **Metadata**: `qty`, `on_fold`, `material`, `note`, `grainline`, and fold
  edges (`fold=True`) rendered on the sheet.
- **SVG sheet**: grid layout, cut line, dashed stitch line, labels, metadata,
  notches, fold lines, grainline arrow, length table, point labels and a
  50 x 50 mm calibration square.
- **Validation**: clear `ValueError` messages for invalid allowances, radii
  that do not fit, impossible tangent arcs, cyclic tangent dependencies,
  allowances larger than a reflex arc radius, notches outside an edge, and more.

## Installation and development

The project uses [uv](https://docs.astral.sh/uv/) and Python 3.14.

```bash
uv sync                              # create the environment and install dev tools
uv run python examples/demo.py       # writes examples/output/demo.svg
uv run pytest                        # run the test suite
uv run mkdocs serve                  # browse this documentation locally
```

To use the library in another project, add it from git or as a local editable copy:

```bash
uv add "myog-patterns @ git+https://github.com/B1azA/myog-patterns.git"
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
- [SVG sheets](sheets.md) - `Sheet` options and everything that is rendered.
- [Low-level curves](low-level-curves.md) - direct use of `Line`, `Parabola`, `Catenary`, `CircularArc`, `TangentArc`, `Biarc`.
- [Examples](examples.md) - the runnable scripts in `examples/`.

## Project layout

```
src/myog_patterns/
  geometry.py   # vector helpers, arc sampling, self-intersection check
  curves.py     # Line, Parabola, Catenary, CircularArc, TangentArc, Biarc, SampledCurve, trim_curve
  fillets.py    # numerical tangent-arc fillets for line-curve and curve-curve corners
  offset.py     # per-edge offsets and corner joins (cut line)
  piece.py      # Piece builder, corner rounding, notches, holes, darts, metadata, transforms, BuildResult
  seams.py      # seam length matching and notch suggestions
  svg.py        # Sheet layout and SVG rendering
examples/       # short focused example scripts
tests/          # pytest test suite
docs/           # this documentation (MkDocs)
```
