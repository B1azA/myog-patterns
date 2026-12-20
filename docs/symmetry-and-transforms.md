# Symmetry and transforms

Symmetric pieces (pouches, panels, tarps, straps) are usually easiest to design
as one half: start on the mirror line, trace the outline to the other point on
the mirror line, and let the library build the other half. The result objects
can also be moved, rotated and mirrored as independent copies.

## Half piece + `mirror_join`

Build the half outline as an **open** piece (no `close()`) whose first and last
points lie on the mirror line:

```python
from myog_patterns import Piece, Sheet

A = (0, 0)      # top centre, on the mirror line x = 0
B = (60, 0)     # top-right corner
C = (60, 80)    # bottom-right corner
D = (0, 80)     # bottom centre, on the mirror line

half = (
    Piece("pouch_half", label="Half pouch", offset_side="left")
    .start(A)
    .line_to(B, allowance=10, corner_radius=15, notches=[0.5])
    .line_to(C, allowance=10, corner_radius=15)
    .line_to(D, allowance=10)
    # no .close() here
)

full = half.mirror_join(axis="x", at=0)
# or directly on the Piece: full = half.mirror_join(axis="x", at=0)
```

`axis="x", at=0` means reflection across the vertical line `x = at`
(x coordinate becomes `2*at - x`). `axis="y", at=0` reflects across the
horizontal line `y = at`.

What `mirror_join` does:

- checks that the half piece is open and both of its ends lie on the mirror
  line (within 1e-5 mm). Otherwise it raises `ValueError`;
- mirrors the half outline and joins the two copies into one **closed** piece
  (`closed=True`, 2x the edges, 2x the area);
- mirrors the cut line as well, so the seam allowance stays on the outside;
- mirrors every notch: the twin lands on the mirrored edge with the opposite
  fraction (`1 - at`), the same label and the mirrored normal;
- recomputes the joints: at the mirror line the joints are smooth when the
  outline meets the line at a right angle, otherwise the kink angle is reported
  as usual;
- mirrors darts: every dart on the half piece gets a twin on the mirrored edge
  (opening endpoints swapped, apex mirrored);
- copies all metadata (`qty`, `quantity`, `material`, `note`, `grainline`,
  `on_fold`).

Existing annotations are copied unchanged by `mirror_join()` at their original
coordinates (not mirrored or duplicated); add annotations to the joined result
afterwards if needed.

`mirror_join` cannot be combined with holes: holes are only supported on
closed pieces, and a half piece for `mirror_join` must be open.

The half piece should use `offset_side="left"` for the contour direction shown
above (start on the axis, travel around the outside with the interior on your
right). Use `"right"` if your half outline goes the other way around; the cut
line and notches follow the chosen side.

Example with rounded corners and a cut line 10 mm outside the stitch line:

```python
half = (
    Piece("half_round", offset_side="left")
    .start((0, 0))
    .line_to((60, 0), allowance=10, corner_radius=15, notches=[0.5])
    .line_to((60, 80), allowance=10, corner_radius=15)
    .line_to((0, 80), allowance=10)
)
full = half.mirror_join(axis="x", at=0)
# full.edges: 10 edges (5 per side), full.notches: 2, all joints smooth
```

To make a symmetric piece with a fold line instead of a joined seam, build a
closed half piece and use `fold=True` on the edge lying on the fold - see
[Metadata](metadata.md).

## Transforms on `BuildResult`

`translated`, `rotated` and `mirrored` return a **new independent**
`BuildResult`; the original is not modified. Stitch line, cut line, edges,
edge metadata (`info["center"]` etc.), joints, notches, holes, darts,
annotations, tangents, normals and piece metadata are all transformed.
Arrays, edges, joints, notches, darts, holes and annotations are deep-copied
for every transform and for `renamed()`, so editing one copy never changes the
original or another copy. Annotations move and rotate with the piece, but under
a mirror their rotation is left unchanged so the text stays readable (see
[Annotations](annotations.md)).

```python
result = piece.build()

moved = result.translated(dx=25, dy=-10)          # shift by 25 mm right, 10 mm up
spun = result.rotated(45, origin=(0, 0))           # rotate 45 degrees (clockwise on screen)
flipped = result.mirrored("x", at=0)               # mirror across the vertical line x = 0
also = result.mirrored("y", at=40)                 # mirror across the horizontal line y = 40
```

- `rotated(angle_deg, origin=(0, 0))`: positive angles rotate clockwise as seen
  on the SVG sheet (x right, y down).
- `mirrored(axis="x"|"y", at=0.0)`: `"x"` flips the x coordinate around
  `x = at`, `"y"` flips the y coordinate around `y = at`. A mirror reverses the
  outline orientation, so `outward_sign` is negated and notch normals point the
  other way; the cut line stays on the outside.
- `translated(dx, dy)`: pure shift.

Transforms preserve the piece name, so adding several copies of the same piece
to one sheet would clash. Use `renamed()`:

```python
sheet = Sheet(columns=3)
sheet.add(result)
sheet.add(result.rotated(20, origin=(0, 40)).renamed("pouch_rotated", "Rotated 20 deg"))
sheet.add(result.mirrored("y", at=0).translated(15, 0).renamed("pouch_flipped", "Mirrored + moved"))
```

`renamed(name, label=None)` returns a copy with a new `name` (the SVG group id)
and optionally a new `label` shown on the sheet. The default keeps the old
label. Structured `quantity` and all other metadata are preserved.

Notes:

- `rotated` and `translated` keep `outward_sign`; `mirrored` flips it.
- Transformations do not re-offset the cut line: they transform the existing
  stitch and cut polylines together. This is exact for translations and
  rotations, and valid for mirroring (an offset outward stays outward under
  reflection).
- Mirroring twice (or rotating by 360 degrees) returns the original geometry
  within floating point precision.
- Calling `mirror_join` on a closed piece raises `ValueError` ("needs an open
  half piece"); invalid axis strings are rejected as well.
