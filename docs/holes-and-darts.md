# Holes, windows and darts

## Holes and windows (`Piece.add_hole`)

A hole is a closed inner contour inside a closed pattern piece - a vinyl
window in a tent, a handle opening in a bag panel, and so on. Add it with
`Piece.add_hole(contour, ...)`:

```python
from myog_patterns import Piece, Sheet

panel = (
    Piece("panel", label="Panel with window and handle")
    .start((0, 0))
    .line_to((200, 0), allowance=10, corner_radius=15)
    .line_to((200, 120), allowance=10, corner_radius=15)
    .line_to((0, 120), allowance=10, corner_radius=15)
    .close(allowance=10)
)

# A closed Piece as the hole contour (supports corner_radius, curves, notches,
# and its own per-edge allowances)
window = (
    Piece("window", label="Vinyl window")
    .start((60, 35))
    .line_to((140, 35), allowance=6, notches=[0.25, 0.5, 0.75])
    .line_to((140, 85), allowance=6, corner_radius=12)
    .line_to((60, 85), allowance=6, corner_radius=12)
    .close(allowance=6)
)
panel.add_hole(window, label="window")

# A sequence of (x, y) points as a simple straight-sided polygon hole
panel.add_hole([(18, 92), (38, 92), (38, 106), (18, 106)], allowance=3, label="handle")

result = panel.build()
```

`add_hole` accepts:

| Argument | Meaning |
| --- | --- |
| `contour` | A **closed** `Piece` (any connection types, corner radii, notches, fold flags, per-edge allowances) or a sequence of at least three `(x, y)` points for a straight polygon. A repeated closing point in the point list is accepted and ignored. |
| `allowance` | Optional override applied to **all** edges of the hole (including fillet arcs), given in the current project unit at call time and stored internally in mm. When omitted, a contour `Piece` uses its own edge allowances; a point polygon uses `0`. |
| `label` | Name of the hole shown in the summary. For a contour `Piece` the label defaults to the piece label. |
| `join_style` | Optional override (`"miter"`, `"bevel"`, `"round"`) for the hole cut line. |
| `miter_limit` | Optional override for the hole cut line miter limit. |

`add_hole` returns the piece, so it can be chained after `close()` or before it.
Holes are only allowed on **closed** pieces (`build()` raises `ValueError` for
open pieces).

### Cut line is offset inward

For a hole the material is outside the hole contour, so the cut line is
offset **into the hole**: the cut opening is smaller than the stitch line by
the hole's seam allowance. This works the same for clockwise and
counter-clockwise hole contours.

```python
# window stitch 80 x 50 mm at (60..140, 35..85), allowance 6 mm
# -> cut line 68 x 38 mm at (66..134, 41..79), corner cut arcs R = 12 - 6 = 6 mm
```

For a rounded hole corner the cut arc radius is `R - allowance`; if the
allowance is at least the radius, the cut line would collapse and `build()`
raises `ValueError: seam allowance ... is too large for an arc with radius ...`.

### Validation

- `add_hole()` rejects a contour `Piece` that is not closed, a point list with
  fewer than three points, non-numeric labels, unknown join styles or
  `miter_limit <= 1`, and negative allowances.
- Holes cannot contain other holes (`add_hole()` raises when the contour is a
  `Piece` that already has holes).
- During `build()` every hole must lie strictly inside the piece: a hole that
  crosses or touches the piece outline raises
  `ValueError: hole '...' crosses or touches the piece outline`; a hole
  completely outside raises `ValueError: hole '...' is not inside the piece`.
- Holes must not overlap or be nested inside each other
  (`ValueError: holes '...' and '...' overlap or are nested`).

### Result and sheet

`result.holes` is a list of nested `BuildResult` objects (one per hole). Each
hole result has its own `stitch`, `cut`, `edges`, `joints`, `notches`,
`warnings`, `area`, `bounds` and `summary()`-compatible fields. Its
`outward_sign` points toward the cut line (into the hole), so its notches point
inward. Hole edges and notches can be inspected and hole notches added later
with `hole.add_notch(edge, at=..., label=...)`; the local edge letters of a hole
start at `A` again.

On the sheet:

- hole cut and stitch lines are drawn as polygons (classes `hole-cut` and
  `hole-stitch`), along with hole notches (`hole-notch`) and optional edge
  labels (placed in the material outside the hole stitch line);
- with `show_length_table=True` the hole edges are appended to the piece table
  with a hole prefix in the Edge column, e.g. `H1.A`, `H1.B`, ... ;
- the piece summary lists every hole with its size and edges.

Transforms (`translated`, `rotated`, `mirrored`, `renamed`) transform holes
together with the outer piece and deep-copy hole arrays and edges so the copies
are fully independent. `mirror_join` is not supported for pieces with holes
(holes can only be built on closed pieces). In a
[piece spec](piece-spec.md), hole allowances and coordinates are canonical
millimetres.

## Darts (`BuildResult.add_dart`)

A dart is a wedge-shaped tuck marked from an edge to an apex inside the piece,
used to shape fabric (bags, covers, hoods). Add it to a built piece:

```python
cover = (
    Piece("cover", label="Cover with darts")
    .start((0, 0))
    .line_to((160, 0), allowance=10, corner_radius=12)
    .line_to((160, 120), allowance=10, corner_radius=12)
    .line_to((0, 120), allowance=10, corner_radius=12)
    .close(allowance=10)
).build()

cover.add_dart(edge=0, at=0.5, width=24, depth=45, label="top dart")
cover.add_dart(edge=2, at=0.5, width=16, depth=28, label="side dart")
cover.add_dart(edge=4, distance=40, width=14, apex=(96, 78), label="apex dart")
```

`add_dart(edge, *, at=None, distance=None, width, depth=None, apex=None, label=None)`:

| Argument | Meaning |
| --- | --- |
| `edge` | Zero-based index of the edge whose stitch line holds the dart opening. |
| `at` / `distance` | Centre of the opening: a fraction `0..1` of the edge length, or a distance from the edge start in the **current project unit** at call time (stored internally in mm). Give exactly one. |
| `width` | Width of the opening along the stitch edge, in the current project unit at call time (stored internally in mm), centred on `at`/`distance` (half on each side). Must fit inside the edge. |
| `depth` | Perpendicular depth of the apex inside the piece from the edge centre, in the current project unit at call time (stored internally in mm). Give exactly one of `depth` or `apex`. |
| `apex` | Explicit `(x, y)` apex point in the current project unit at call time (stored internally in mm). It must lie on the inner side of the edge and, for closed pieces, inside the piece. |
| `label` | Optional text drawn near the dart and shown in the summary. |

With `set_units("cm")`, `width=2`, `depth=3` and `apex=(9.6, 7.8)` are all
interpreted in centimetres for that call.

The opening endpoints lie on the stitch curve at `centre - width/2` and
`centre + width/2` along the edge (arc length), so darts also work on curves.
The "inner side" is opposite to the cut line: for closed pieces that is toward
the piece interior, for open pieces it follows `offset_side`.

The returned `Dart` (also stored in `result.darts`) has:

| Field | Meaning |
| --- | --- |
| `edge`, `edge_letter` | Edge index and its letter. |
| `at`, `distance` | Centre of the opening (fraction; distance stored in mm). |
| `width`, `depth` | Opening width and perpendicular depth stored in mm. |
| `point_a`, `point_b` | Opening endpoints on the stitch line (`point_a` toward the edge start). |
| `center` | Point on the stitch line at the opening centre. |
| `apex` | Apex point inside the piece. |
| `label` | Optional label. |
| `leg_lengths` | Property: stitch lengths of the two dart legs (opening ends to apex). |
| `describe()` | One-line text used in `summary()`. |

Validation: invalid edge index, both/neither of `at`/`distance`, both/neither of
`depth`/`apex`, non-positive width or depth, opening that does not fit inside
the edge, apex not on the inner side, or (for closed pieces) apex outside the
piece all raise `ValueError`.

Darts are transformed together with the piece by `translated`, `rotated` and
`mirrored` (deep-copied, so transformed copies are independent).
`mirror_join` mirrors darts as well: every dart on the half piece gets a twin
on the mirrored edge with the opening endpoints swapped and the apex mirrored.
In a [piece spec](piece-spec.md), dart distances, widths, depths and apex
coordinates are canonical millimetres.

On the sheet darts are drawn as two solid lines from the opening ends to the
apex (class `dart`), a dashed centre line (class `dart-center`) and an optional
label (class `dart-label`). They use `dart_color` (default purple `#6a1b9a`)
and can be turned off with `Sheet(show_darts=False)`.
