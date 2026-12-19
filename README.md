# myog-patterns

Python library for drafting sewing patterns for MYOG (Make Your Own Gear) projects
such as tents, tarps, bags and pouches.

A pattern piece is described as a simple chain of points: each connection has a
type (line, parabola, tangent arc, biarc) and its own seam allowance. The library
computes the stitch line, offsets the cut line (seam allowance), validates the
geometry and renders one or more pieces to an SVG sheet in millimetres at 1:1
scale, ready for printing or plotting.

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

- Points and connections instead of hand-written geometry: `line_to`,
  `parabola_to`, `tangent_arc_to`, `biarc_to`, `close`.
- Per-edge seam allowance with an offset cut line (analytic for lines and arcs,
  tolerance-sampled for parabolas and biarcs).
- Rounded corners with a single `corner_radius` parameter (tangent points and
  arc are solved automatically).
- Smooth transitions between straight sections and curves (single tangent arc
  or a biarc when one circle cannot fit).
- Validation with clear `ValueError` messages (invalid allowances, radii that do
  not fit, impossible tangent arcs, cyclic tangent dependencies, allowances
  larger than an inner arc radius, ...).
- Report with edge lengths, allowances, solved radii and joint kink angles.
- SVG sheet layout: cut line (solid black), stitch line (dashed red), labels,
  50 x 50 mm calibration square, optional point labels, grid layout.

## Installation and running the demo

The project uses [uv](https://docs.astral.sh/uv/) and Python 3.14.

```bash
uv sync
uv run python examples/demo.py   # writes demo.svg and prints a report
```

`examples/demo.py` builds four pieces (a bag panel with a parabola and a rounded
corner, a flap with a biarc, a pouch with four rounded corners and an arch with a
tangent arc), checks the key geometric properties and renders `demo.svg`.

## Using the library in another project

From another uv project, add it directly from this git repository (replace
`<your-username>`):

```bash
uv add "myog-patterns @ git+https://github.com/<your-username>/myog-patterns.git"
# or pin a release tag
uv add "myog-patterns @ git+https://github.com/<your-username>/myog-patterns.git@v0.1.0"
```

For local development next to your pattern projects, install an editable copy:

```bash
uv add --editable ../myog-patterns
```

or in `pyproject.toml`:

```toml
[project]
dependencies = ["myog-patterns"]

[tool.uv.sources]
myog-patterns = { path = "../myog-patterns", editable = true }
```

## Conventions

Coordinates are `(x, y)` in millimetres in SVG coordinates (y grows downwards).
Points do not need names; edges are reported as `e0`, `e1`, ... (pass
`label="bottom"` to any connection for a nicer report).

## Connections

| Method | Geometry |
| --- | --- |
| `line_to(point, allowance=0)` | Straight line. |
| `parabola_to(point, sag=0, allowance=0)` | Parabolic bulge between the points. Positive `sag` bulges to the visual left of the travel direction (outward on a clockwise outline), negative to the right. |
| `tangent_arc_to(point, allowance=0)` | Single circular arc, tangent to the previous edge at its start point. Radius is solved automatically. The target must not lie on the start tangent line. |
| `biarc_to(point, allowance=0, split=0.5)` | Two mutually tangent circular arcs. Continues the previous edge's tangent at the start and arrives with the following edge's tangent at the end, so it is smooth at both ends even when one circle cannot do it. `split` in (0, 1) moves the joint between the arcs (0.5 = equal chord lengths). |
| `close(allowance=0)` | Straight line back to the start point (closes the piece). |

A piece is closed automatically when a connection returns to the start point.
`tangent_arc_to` and `biarc_to` take their tangents from neighbouring edges;
in a closed piece this also works across the closing point. Chains made only of
tangent arcs/biarcs (no line or parabola to anchor the tangents) are rejected
with a clear error.

All connection methods also accept `corner_radius`, `corner_allowance` and
`label`.

## Rounded corners (`corner_radius`)

Passing `corner_radius=R` rounds the sharp corner at the **target point** of
that connection. The library computes the tangent points, trims both adjacent
straight lines and inserts a circular arc of radius `R`:

```python
Piece("pouch")
    .start((0, 0), corner_radius=20, corner_allowance=10)   # corner at start (closing edge -> first edge)
    .line_to((120, 0), allowance=10, corner_radius=20)
    .line_to((120, 80), allowance=10, corner_radius=20)
    .line_to((0, 80), allowance=10, corner_radius=20)
    .close(allowance=10)
```

- Supported only between two **straight lines** in the current version. For
  transitions involving curves use `tangent_arc_to` or `biarc_to`.
- If the radius does not fit into the adjacent edges, `build()` raises
  `ValueError` explaining which edge is too short.
- The fillet arc uses `corner_allowance`; if omitted it inherits the allowance
  of the incoming edge.
- The corner at the start point of a closed piece is rounded via
  `start(..., corner_radius=...)`.

## Seam allowance and the cut line

Every edge is offset by its own `allowance`:

- Closed pieces are always offset **outward**, regardless of whether the points
  were entered clockwise or counter-clockwise.
- Open pieces use `Piece(..., offset_side="left")` (default) or `"right"`.
- The offset is analytic for lines and circular arcs (concentric arc) and
  sampled with a chord tolerance for parabolas and biarcs.

Joining offset edges at vertices:

- **Smooth joint** (tangent continuous): offsets merge; if the two allowances
  differ, a straight step connects the offset ends (e.g. `0 -> 10 mm`).
- **Sharp corner with equal allowances**: miter join, limited by
  `miter_limit`; if the miter would be too long it falls back to a bevel.
- **Sharp corner with different allowances**: bevel (straight step).
- `join_style="bevel"` or `"round"` changes the behaviour for equal-allowance
  sharp corners; `round` joins convex corners with an arc of the allowance
  radius.

Validation and warnings:

- An allowance larger than the radius of a concave arc raises `ValueError`
  (the cut line would collapse through the arc centre).
- A self-intersecting cut line is reported as a warning in `result.warnings`.
- `result.joints` lists the kink angle at every joint; `result.summary()` shows
  edge lengths, allowances, solved radii and non-smooth joints.

## Piece options

```python
Piece(
    name,                     # required, used as SVG group id
    label=None,               # text shown on the sheet (defaults to name)
    join_style="miter",       # "miter" | "bevel" | "round"
    miter_limit=4.0,          # > 1
    tolerance=0.02,           # curve sampling chord error in mm
    offset_side="left",       # offset side for open pieces only
)
```

## Result and SVG sheet

`piece.build()` returns a `BuildResult` with:

- `stitch`, `cut` - `numpy` arrays of points (closed loops do not repeat the
  first point at the end),
- `edges` - list of `EdgeInfo` (`kind`, `length`, `allowance`, `start`, `end`,
  `points`, `info` such as `radius`, `center`, `sag`, `split`, `radii`),
- `joints` - list of `JointInfo` (`point`, `kink_deg`, `smooth`),
- `warnings`, `bounds`, `size`, `area`, and `summary()`.

`Sheet` options: `margin`, `gap`, `columns` (grid; `None` = single row),
`title`, `show_points`, `calibration_square`, `stitch_color`, `cut_color`.
`sheet.add(piece_or_result)` returns the `BuildResult`; `sheet.save(path)`
writes the SVG (cut line solid black, stitch line dashed red, labels, 50 x 50 mm
calibration square).

## Project layout

```
src/myog_patterns/
  geometry.py   # vector helpers, arc sampling, self-intersection check
  curves.py     # Line, Parabola, CircularArc, TangentArc, Biarc
  offset.py     # per-edge offsets and corner joins (cut line)
  piece.py      # Piece builder, corner rounding, BuildResult
  svg.py        # Sheet layout and SVG rendering
examples/demo.py  # demonstration pieces with self-checks
```

## Current limitations

- Corner rounding only supports corners between two straight lines.
- Curves are exported as polylines sampled to `tolerance` mm.
- `biarc_to` with tangents equal and parallel to the chord degenerates to a
  straight line; just use `line_to` in that case.
