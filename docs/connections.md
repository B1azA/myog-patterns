# Connections

A piece is built as a chain of points. Every connection method adds the next
point and says how it is joined to the previous point, together with the seam
allowance of that edge.

```python
from myog_patterns import Piece

piece = (
    Piece("example")
    .start((0, 0))
    .line_to((100, 0), allowance=10)
    .parabola_to((100, 60), sag=8, allowance=10)
    .close(allowance=10)
)
```

## Conventions

- Coordinates are `(x, y)` in millimetres in SVG coordinates (y grows downwards).
- Edges do not need names. They are reported as `e0`, `e1`, ... and get display
  letters `A`, `B`, `C`, ... (also used by the edge labels and the length table).
  Use `label="top"` on any connection to give the edge a readable name in the
  report and the length table.
- `sag` sign: **positive sag bulges to the visual left of the travel direction**
  (outward on a clockwise closed outline), negative sag bulges to the right.
- `allowance` is a non-negative number of millimetres (default `0`).
- `folds=[...]` marks a folded hem on that edge: values are fold widths measured
  from the cut edge inward. The allowance becomes their sum (omit `allowance` or
  pass the same total) and internal creases are drawn as dotted fold lines
  (`BuildResult.fold_lines`). For example a double-fold 1 cm hem is
  `folds=[1, 1]` (2 cm cut allowance with one internal fold line 1 cm from the
  stitch line); a single fold `folds=[1]` has no internal line because its fold
  coincides with the hem edge.
- Every connection also accepts `notches=[...]`, `fold=True` and `label="..."`:
  see [Notches](notches.md) and [Metadata](metadata.md).

## Overview

| Method | Geometry | Extra parameters |
| --- | --- | --- |
| `line_to(point, ...)` | Straight line. | - |
| `parabola_to(point, sag=..., ...)` | Parabolic bulge with the given sag at the midpoint. | `sag` (required, signed) |
| `catenary_to(point, sag=..., ...)` | Catenary (hanging chain) bulge with the given sag at the midpoint. | `sag` (required, signed) |
| `tangent_arc_to(point, ...)` | Single circular arc tangent to the previous edge at its start point. | - |
| `biarc_to(point, ...)` | Two mutually tangent circular arcs joining the points. | `split` in (0, 1), default `0.5` |
| `arc_to(point, ...)` | Circular arc between two points; auto radius = half chord (semicircle). | `radius` (optional, >= half chord), `side` (`left`/`right`), `large_arc` |
| `polyline_to(points, ...)` | Multi-point chain of straight segments; one edge with optional rounded bends. | `bend_radius` (default `0` = sharp) |
| `spline_to(points, tension=0.5, ...)` | Smooth Catmull-Rom spline passing through all points. | `tension` in `[0, 1]`, default `0.5` |
| `arc3_to(middle, end, ...)` | Circular arc passing through start, middle and end. | - |
| `close(...)` | Straight line back to the start point; closes the piece. | - |

All methods return the piece so calls can be chained.

## `line_to`

```python
Piece("rect")
    .start((0, 0))
    .line_to((120, 0), allowance=10)
    .line_to((120, 80), allowance=10)
    .line_to((0, 80), allowance=10)
    .close(allowance=10)
```

## `parabola_to`

A parabolic bulge between two points. It does not look at the direction of the
neighbouring edges, which is exactly what you want for a gentle bulge along a
mostly straight side (for example a bag panel or a pocket).

```python
# Right side bulging 10 mm outward from (180, 0) to (180, 110)
Piece("panel")
    .start((30, 0))
    .line_to((180, 0), allowance=0)
    .parabola_to((180, 110), sag=10, allowance=10)
    .line_to((30, 110), allowance=0)
    .close(allowance=10)
```

## `catenary_to`

A true catenary (hanging chain curve) with the same sign convention as
`parabola_to`. It is the physically accurate curve for tensioned cat-cut tarp
edges: `sag` is how far the middle of the edge is pulled in from the straight
chord.

```python
A, B, C, D = (0, 0), (300, 0), (300, 200), (0, 200)
TARP_SAG = -12   # negative = edges curve inward (classic cat cut)

tarp = (
    Piece("cat_tarp", label="Cat-cut tarp 300 x 200")
    .start(A)
    .catenary_to(B, sag=TARP_SAG, allowance=10, label="top")
    .catenary_to(C, sag=TARP_SAG, allowance=10, label="right")
    .catenary_to(D, sag=TARP_SAG, allowance=10, label="bottom")
    .catenary_to(A, sag=TARP_SAG, allowance=10, label="left")
)
```

The curve parameter is solved numerically from chord length and sag, so the
endpoints and the requested midpoint sag are always met. `edge.info` contains
`sag` and the solved parameter `a`.

## `tangent_arc_to`

Fits a single circular arc that starts at the current point tangent to the
previous edge and passes through the target point. The radius, centre and sweep
are solved automatically and reported in `edge.info["radius"]`,
`edge.info["center"]` and `edge.info["sweep_deg"]`.

```python
Piece("arch")
    .start((0, 0))
    .line_to((100, 0), allowance=0)        # horizontal line
    .tangent_arc_to((130, 30), allowance=10)  # R = 30 mm, arrives heading down
    .line_to((130, 70), allowance=10)
    .close(allowance=10)
```

Notes:

- Tangency is guaranteed at the **start** of the arc. The tangent at the end is
  determined by the geometry; if the following edge does not continue in that
  direction, the joint is sharp (reported in `result.joints`).
- The target must not lie on the start tangent line (no finite circle exists) -
  use `line_to` or `biarc_to` in that case.
- A tangent arc needs a previous edge: it cannot be the first connection of an
  open piece.

## `biarc_to`

Joins the current point and the target point with **two** circular arcs that
are tangent to each other and to the neighbouring edges: the first arc continues
the tangent of the previous edge, the second arc arrives with the tangent of the
following edge. The connection is smooth at both ends even when one circle
cannot fit. `split` (0..1) moves the joint between the arcs; `0.5` gives equal
chord lengths.

```python
Piece("flap")
    .start((0, 60))
    .line_to((90, 60), allowance=10)             # arrives heading right
    .biarc_to((130, 30), allowance=10, split=0.5)  # smooth S-shaped transition
    .line_to((130, 0), allowance=10)             # leaves heading up
    .close(allowance=10)
```

Resulting arc radii and sweeps are reported in `edge.info["radii"]` and
`edge.info["sweeps_deg"]`.

Notes:

- `biarc_to` needs both a previous and a following edge to take the tangents
  from (in a closed piece the closing edge counts). It cannot be the first
  connection (start tangent missing) or the last connection of an open piece
  (end tangent missing).
- A chain made only of tangent arcs/biarcs has no edge to anchor the tangents
  and raises a "cyclic dependency" `ValueError`; precede them with a line,
  parabola or catenary.
- If consecutive straight sections are nearly parallel and pointing in opposite
  directions (a U-turn), a biarc wraps around in large arcs. For a gentle bulge
  along a side use `parabola_to` or `catenary_to` instead.
- When the two tangents are equal and parallel to the chord, the biarc
  degenerates to a straight `Line`.

## `close` and auto-closing

`close(allowance=10)` adds a straight line from the last point back to the
start point and marks the piece as closed. It is equivalent to calling
`line_to(start_point, allowance=10)`.

```python
# Explicit close
Piece("a").start((0, 0)).line_to((100, 0)).line_to((100, 50)).close(allowance=10)

# Automatic close: any connection returning to the start point closes the piece
Piece("b").start((0, 0)).line_to((100, 0)).line_to((100, 50)).line_to((0, 0), allowance=10)
```

- The closing edge is a normal edge: it has its own allowance, length, label,
  notches and `fold` flag.
- Rounding the corner at the last point is specified on the connection that
  leads to it (`line_to(..., corner_radius=...)`). Rounding the corner at the
  **start** point is specified on `start(..., corner_radius=...)`.
- A piece is open when no connection returns to the start point. Open pieces
  are fully supported; their cut line uses `Piece(..., offset_side="left"|"right")`.

## Labels and fold edges

```python
Piece("panel")
    .start((0, 0))
    .line_to((100, 0), allowance=10, label="top")
    .line_to((100, 60), allowance=10, label="side")
    .line_to((0, 60), allowance=0, label="fold", fold=True)
    .close(allowance=10, label="bottom")
```

Passing `fold=True` marks an edge as a fold edge: it is drawn as a dash-dot
line with a "cut on fold" label on the sheet (see [Metadata](metadata.md)).


## Multi-point and radius-controlled curves

These four connection types make it possible to build straps, handles, curved
edges and rounded paths while keeping exact point control.

```python
# Polyline with rounded internal bends (one edge, one allowance/notch set)
strap = (
    Piece("strap")
    .start((0, 0))
    .polyline_to([(120, 0), (120, 40), (180, 40)], bend_radius=8, allowance=5)
    .line_to((180, 60))
    .line_to((0, 60))
    .close(allowance=5)
)

# Smooth spline through waypoints
panel = (
    Piece("panel")
    .start((0, 0))
    .spline_to([(60, 20), (120, 0), (180, 25)], tension=0.5, allowance=10)
    .line_to((180, 120))
    .line_to((0, 120))
    .close(allowance=10)
)

# Circular arc: empty radius = half chord (semicircle), explicit radius >= half chord
hook = (
    Piece("hook")
    .start((0, 0))
    .arc_to((80, 0), radius=55, side="left", allowance=4)
    .line_to((80, 30))
    .close(allowance=4)
)

# Arc through three points (start + middle + end)
rounded = (
    Piece("rounded")
    .start((0, 0))
    .arc3_to((30, -30), (60, 0), allowance=4)
    .line_to((60, 60))
    .close(allowance=4)
)
```

- `polyline_to`, `spline_to` and `arc3_to` add **one edge** (one display letter,
  allowance, notch coordinate range and label) even though they pass through
  several points. `edge.kind` is `"polyline"`, `"spline"` or `"arc3"`.
- `polyline_to(points, bend_radius=...)` rounds each internal waypoint with the
  same radius; `0` keeps sharp corners controlled by the piece `join_style`.
  The radius must fit within the adjacent straight segments.
- `spline_to` uses centripetal Catmull-Rom interpolation through all points:
  `tension=0` is looser/rounder, `0.5` is natural Catmull-Rom and `1` is
  tighter.
- `arc_to(point, radius=None, side="left", large_arc=False)`: `radius=None`
  uses half the chord length (a semicircle); an explicit value must be at least
  half the chord. `side` selects the bulge side and `large_arc=True` selects
  the major arc when `radius > half chord`.
- In the piece spec, multi-point connections store `"to": ["name1", "name2", ...]`
  and `arc` stores `params.radius` (`null` for auto), `params.side` and
  `params.large_arc`. Existing single-target specs remain valid.
