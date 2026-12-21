# Corners and allowances

## Rounded corners (`corner_radius`)

Passing `corner_radius=R` to a connection rounds the sharp corner at the
**target point** of that connection. The library computes the tangent points on
both adjacent lines, trims the lines and inserts a circular arc of radius `R`.
Only the radius is needed - no centres or tangent points.

```python
A, B, C, D = (0, 0), (120, 0), (120, 80), (0, 80)

pouch = (
    Piece("pouch", label="Rounded pouch")
    .start(A, corner_radius=20, corner_allowance=10)   # corner at start
    .line_to(B, allowance=10, corner_radius=20)        # corner at B
    .line_to(C, allowance=10, corner_radius=20)        # corner at C
    .line_to(D, allowance=10, corner_radius=20)        # corner at D
    .close(allowance=10)
)
```

The rounded corners become `fillet_arc` edges (with `info["radius"]`,
`info["center"]`, `info["sweep_deg"]`) and their joints with the neighbouring
lines are tangent-continuous (kink 0 deg in `result.joints`).

### Allowance of the fillet arc

Use `corner_allowance=...` to set the seam allowance of the inserted arc. When
it is omitted, the arc inherits the allowance of the **incoming** edge.

```python
# Incoming edge has allowance 5 -> the fillet arc also uses 5
.line_to((10, 10), allowance=5, corner_radius=8)
```

At the start point there is no previously declared edge, so the start corner
has its own `corner_allowance` (default `0`):

```python
.start(A, corner_radius=20, corner_allowance=10)
```

### Concave (reflex) corners

`corner_radius` also works on reflex corners (a notch). The arc is centred on
the outside of the notch, so its cut line lies *inside* the arc and the cut
radius is `R - allowance`:

```python
# Notch at S = (20, 20) rounded with R=8; the cut arc radius is 8 - 5 = 3 mm
Piece("notched")
    .start((0, 0))
    .line_to((40, 0), allowance=5)
    .line_to((40, 20), allowance=5)
    .line_to((20, 20), allowance=5, corner_radius=8)
    .line_to((20, 40), allowance=5)
    .line_to((0, 40), allowance=5)
    .close(allowance=5)
```

If the seam allowance of a reflex arc is greater than or equal to its radius,
the cut line would collapse through the arc centre; `build()` raises
`ValueError: seam allowance ... is too large for an arc with radius ...`.

### Corners involving curves

`corner_radius` also works when one or both adjacent edges are curves:
parabolas, catenaries, circular arcs / tangent arcs and biarcs. For
line-line corners the exact closed-form fillet is used; for line-curve and
curve-curve corners the library solves numerically for the circle of radius
`R` tangent to both curves near the corner, trims both curves at the tangent
points and inserts the fillet arc. Trimmed parabolas and catenaries keep their
original kind and `sag` (with `info["trimmed"] = True`); trimmed arcs are
shortened concentric arcs.

```python
# line -> parabola corner at (180, 0) and parabola -> line corner at (180, 110)
Piece("panel")
    .start((30, 0))
    .line_to((180, 0), allowance=10, corner_radius=20)                 # line -> parabola
    .parabola_to((180, 110), sag=10, allowance=10, corner_radius=20)   # parabola -> line
    .line_to((30, 110), allowance=10)
    .close(allowance=10)
```

- The radius must fit on both curves near the corner. If no tangent circle of
  radius `R` exists on the two edges, `build()` raises
  `ValueError: corner_radius at vertex pN between eI (kind) and eJ (kind):
  cannot fit a fillet of radius ... mm between these curves; reduce the corner
  radius`.
- If the trimming would consume an entire edge, the same "corner_radius too
  large" validation and consumed-edge handling as for lines applies.
- If the two edges already meet tangentially (for example a line followed by a
  `tangent_arc_to` that starts tangent to it), the corner is straight and the
  radius is ignored with a warning.
- The fillet arc allowance follows the same rules as for lines:
  `corner_allowance` if given, otherwise the allowance of the incoming edge.

### Limits and edge cases

- If the radius does not fit into the adjacent edges, `build()` raises
  `ValueError: corner_radius too large: edge eN is ... mm long but corner
  rounding needs ... mm in total`.
- If the trimming consumes an entire line **exactly**, that line is dropped and
  the two neighbouring fillet arcs meet directly (they are tangent-continuous).
  Notches on a consumed edge are dropped with a warning in `result.warnings`.
- A corner between collinear edges is ignored with a warning.
- Corner rounding at the start point of a closed piece is set on `start(...)`.
  On an open piece `start(..., corner_radius=...)` is an error, and so is
  `corner_radius` on the last connection (there is no outgoing edge to trim).
- Putting `corner_radius` on a connection that returns to the start point is an
  error; set the start corner on `start(...)` instead.
- `corner_allowance` without `corner_radius` is an error.

## Seam allowance and the cut line

Every edge has its own `allowance` in millimetres. The library offsets each
edge independently and joins the offset pieces at the vertices.

### Direction of the offset

- **Closed pieces** are always offset **outward**, no matter whether the points
  were entered clockwise or counter-clockwise. The orientation is detected from
  the signed area of the stitch line.
- **Open pieces** need an explicit side: `Piece(..., offset_side="left")`
  (default, offset along the visual left of travel) or `"right"`.

```python
strip = (
    Piece("strip", offset_side="right")
    .start((0, 0))
    .line_to((100, 0), allowance=5)   # offset below the line
    .line_to((100, 50), allowance=5)
)
```

### How each curve is offset

- **Lines**: shifted parallel line.
- **Circular arcs** (tangent arcs, biarc arcs, fillet arcs): concentric arc with
  radius `R + allowance` for convex arcs and `R - allowance` for concave arcs.
  An allowance that would make the radius zero or negative raises
  `ValueError`.
- **Parabolas and catenaries**: sampled offset polyline using the curve normal.
- **Biarcs**: both component arcs are offset as concentric arcs.

### Joining offsets at corners

| Situation | Behaviour |
| --- | --- |
| Smooth joint (tangent continuous), equal allowances | Offsets merge into one continuous curve. |
| Smooth joint, different allowances | Straight step connects the two offset ends. |
| Sharp corner, equal allowances | Miter join (default), limited by `miter_limit`. |
| Sharp corner, miter longer than `miter_limit * allowance` | Falls back to a bevel. |
| Sharp corner, different allowances | Bevel: a straight segment between the two offset ends. |

`join_style` on the piece selects the style for equal-allowance sharp corners:

- `"miter"` (default): sharp offset corner at the intersection of the two
  offset edges. `miter_limit` (default `4.0`) caps how long the miter may be
  relative to the allowance; acute corners fall back to a bevel instead of
  producing long spikes.
- `"bevel"`: the corner is cut off by a straight segment between the two offset
  ends (the behaviour of the original prototype script).
- `"round"`: convex corners are joined by a circular arc of the allowance radius
  around the stitch corner. Concave corners use the miter intersection (a round
  arc there would come closer to the stitch line than the allowance).

```python
square = (
    Piece("square", join_style="round")
    .start((0, 0))
    .line_to((100, 0), allowance=10)
    .line_to((100, 100), allowance=10)
    .line_to((0, 100), allowance=10)
    .close(allowance=10)
)
```

### Zero allowance

`allowance=0` means the cut line coincides with the stitch line on that edge
(for example a fold line, or an edge joined to another piece without a seam).
At a corner where one edge has allowance 0 and the next has 10 mm, a straight
step of 10 mm connects the two offset ends.

## Validation, warnings and report

`piece.build()` raises `ValueError` for invalid geometry, including:

- negative allowance, non-finite values, zero-length edges (a point repeated),
- unknown join style / offset side, `miter_limit <= 1`, `tolerance <= 0`,
- `corner_allowance` without `corner_radius`, non-positive `corner_radius`,
  radius that does not fit into the adjacent edges, rounding next to a curve,
  corner at an open start/end,
- tangent arc target on the start tangent line, cyclic tangent dependencies,
  biarc as first/last edge of an open piece, invalid biarc `split`,
- seam allowance larger than the radius of a concave arc.

Soft issues are reported in `result.warnings` and shown by `result.summary()`:

- cut line self-intersection ("cut line self-intersects; check seam allowances
  at concave corners"),
- notches dropped because their edge was consumed by corner rounding,
- ignored `corner_radius` on a straight (collinear) corner.

`result.joints` contains a `JointInfo` for every joint with the kink angle in
degrees and a `smooth` flag (kink below 0.05 deg). `result.summary()` lists
non-smooth joints, so an intentional sharp corner is easy to distinguish from
an accidental one.

### Unequal allowances at a corner

When two adjacent edges have different allowances, the default `build_cut_polyline`
joins their offset ends with a straight bevel step. Create the piece with
`Piece(name, miter_unequal_allowances=True)` to instead extend both offset lines
to their intersection (a miter join, still limited by `miter_limit`). Fold-line
offsets are unchanged because they use one constant distance per run.
