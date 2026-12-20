# Notches

Notches (balance marks) are short ticks crossing the stitch line and the cut
line at a chosen position along an edge. They make it easy to match two edges
when sewing. They can be defined directly in a connection, or added later on a
built piece.

```python
from myog_patterns import Notch, Piece, Sheet

panel = (
    Piece("bag_panel", label="Bag panel")
    .start((30, 0))
    .line_to((180, 0), allowance=0, notches=[0.5, Notch(distance=30, label="strap")])
    .parabola_to((180, 110), sag=10, allowance=10)
    .line_to((30, 110), allowance=0, corner_radius=30, corner_allowance=10)
    .close(allowance=10)
).build()

panel.add_notch(edge=1, at=0.5, label="mid-bulge")   # edge 1 = parabola
panel.add_notch(edge=2, distance=20, label="bottom") # edge 2 = bottom line
```

## Specifying a notch

`Notch(at=..., distance=..., label=...)` takes exactly one of:

- `at` - fraction of the edge's stitch length, between `0` and `1`
  (`0.5` = the middle of the edge),
- `distance` - distance from the **start** of the edge (the start is the point
  where the previous connection ended), given in the **current project unit**
  at call time and stored internally in millimetres. With `set_units("cm")`,
  `distance=3` means 3 cm (30 mm).

`label` is an optional text drawn next to the notch on the sheet.

For convenience, plain numbers in `notches=[...]` are treated as fractions:

```python
.line_to(B, allowance=10, notches=[0.25, 0.5, 0.75])
```

Multiple marks can be given at once; a single number or `Notch` is accepted too.

## On a connection

Every connection (`line_to`, `parabola_to`, `catenary_to`, `tangent_arc_to`,
`biarc_to`, `close`) accepts `notches=[...]`. Positions refer to the final
edge geometry - for example on a line shortened by `corner_radius`, fractions
and distances are measured along the shortened stitch edge.

```python
tarp_line = (
    Piece("tarp")
    .start((0, 0))
    .catenary_to((300, 0), sag=-12, allowance=10, notches=[0.5, Notch(distance=50, label="tie-out")])
    .catenary_to((300, 200), sag=-12, allowance=10, notches=[0.5])
    .catenary_to((0, 200), sag=-12, allowance=10)
    .catenary_to((0, 0), sag=-12, allowance=10)
)
```

If corner rounding consumes a line completely, notches defined on that line are
dropped and a warning is added to `result.warnings`.

## On a built piece

`result.add_notch(edge, at=..., distance=..., label=...)` adds a notch to an
existing `BuildResult` and returns the created `NotchMark`:

```python
result = panel_piece.build()          # BuildResult
mark = result.add_notch(edge=2, at=0.5, label="middle")
print(mark.edge_letter, mark.point, mark.normal, mark.distance)
```

- `edge` is the zero-based edge index (`result.edges[edge]`).
- Use exactly one of `at` (fraction `0..1`) or `distance` (current project
  unit at call time; converted and stored in mm).
- `distance` greater than the edge length raises `ValueError`.

Notches added after `sheet.add(result)` are rendered too, because the sheet
reads the notches when it is saved.

## How notches are evaluated and drawn

Each notch is stored as a `NotchMark` on `result.notches` with:

| Field | Meaning |
| --- | --- |
| `edge` | Edge index. |
| `edge_letter` | Display letter of the edge (`A`, `B`, ...). |
| `at` | Fraction along the edge (0..1). |
| `distance` | Distance from the edge start, stored internally in mm. |
| `point` | Point on the stitch line. |
| `tangent` | Unit travel direction of the edge at the notch. |
| `normal` | Unit outward normal (towards the cut line) at the notch. |
| `allowance` | Seam allowance of that edge. |
| `label` | Optional label. |

The tick is drawn perpendicular to the edge from
`point - normal * notch_overhang` (inside the stitch line) to
`point + normal * (allowance + notch_overhang)` (just beyond the cut line), so
it crosses both lines. With `allowance=0` it still sticks out on both sides.

```python
sheet = Sheet(show_notches=True, notch_color="#1565c0", notch_overhang=2.0)
```

- `show_notches=False` disables all notch marks.
- `notch_overhang` (default `2.0` mm) controls how far the tick extends beyond
  the stitch and cut lines.
- If a notch has a `label`, the text is placed at the outer end of the tick.

Notches are transformed together with the piece by `translated`, `rotated` and
`mirrored`, and `mirror_join` adds the mirrored twin of every notch (see
[Symmetry and transforms](symmetry-and-transforms.md)).

## Validation

- `Notch()` with both or neither of `at`/`distance` raises `ValueError`.
- `at` outside `0..1`, negative `distance`, or a non-string `label` raise
  `ValueError`.
- `notches` containing anything other than numbers or `Notch` objects raises
  `ValueError`.
- A notch `distance` longer than its edge raises `ValueError` during
  `build()` (or in `add_notch`).
- `add_notch` with an invalid edge index raises `ValueError`.

In a [piece spec](piece-spec.md), notch distances are always canonical
millimetres; `Piece.to_spec()` converts stored values from the project unit to
millimetres.
