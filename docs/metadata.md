# Metadata and results

## Piece metadata

`Piece` accepts descriptive metadata that is printed on the sheet and included
in `result.summary()`:

```python
pouch_half = (
    Piece(
        "pouch_half",
        label="Pouch half (fold)",   # text shown on the sheet, defaults to name
        qty=1,                        # int -> "Cut 1x"; a string is used as given
        on_fold=True,                 # adds a "Cut on fold" note
        material="silnylon",
        note="Cut 1x on fold",
        grainline="vertical",         # "vertical" / "v" or "horizontal" / "h"
    )
    .start((0, 0))
    .line_to((55, 0), allowance=10)
    .line_to((55, 75), allowance=10, corner_radius=15)
    .line_to((0, 75), allowance=10)
    .close(allowance=0, fold=True)    # this edge lies on the fold
)
```

| Argument | Type | Meaning / rendering |
| --- | --- | --- |
| `label` | `str` | Name shown in the middle of the piece and in `summary()`. Defaults to `name`. |
| `qty` | `int`, `str` or `None` | Quantity note. An integer `n` becomes `"Cut {n}x"`; a string is used as given (e.g. `"Cut 2x"`). |
| `on_fold` | `bool` | Marks the piece as cut on fold: adds a blue "Cut on fold" line to the metadata block. |
| `material` | `str` | Rendered as `"Material: ..."`. |
| `note` | `str` | Rendered as `"Note: ..."`. |
| `grainline` | `"vertical"`, `"v"`, `"horizontal"`, `"h"` or `None` | Draws a double-headed grainline arrow inside the piece with a small "grain" label. |

Invalid values (for example `qty=0`, `qty=True`, `qty=2.5`, a non-string
`material`, or an unknown `grainline`) raise `ValueError`. Empty strings are
treated as `None`.

### Fold edges

Passing `fold=True` to any connection (including `close`) marks that edge as a
fold edge. `result.edges[i].fold` is `True` for it and the sheet draws:

- the edge as a blue dash-dot line over the stitch line,
- the text "cut on fold" along the edge (inside the piece).

A fold edge usually has `allowance=0` so the cut line stays on the fold line.

### Metadata in `summary()`

```text
Piece 'pouch_half' (Pouch half (fold)) - closed
  size stitch+cut: 65.00 x 95.00 mm
  stitch area: ...
  quantity: Cut 1x
  material: silnylon
  cut on fold
  grainline: vertical
  note: Cut 1x on fold
  ...
  e4 [line], length 75.00 mm, allowance 0 mm, fold
```

## `BuildResult`

`piece.build()` (or `sheet.add(piece)`) returns a `BuildResult`:

| Attribute | Meaning |
| --- | --- |
| `name`, `label` | Piece identifiers. |
| `closed` | `True` for closed pieces, `False` for open polylines. |
| `stitch` | `numpy` array of stitch-line points `(N, 2)`. Closed loops do not repeat the first point at the end. |
| `cut` | `numpy` array of cut-line points `(N, 2)`, same convention. |
| `edges` | List of `EdgeInfo` (one per stitch edge). |
| `joints` | List of `JointInfo` (kink angle at every joint between edges). |
| `warnings` | List of warning strings (for example cut line self-intersection). |
| `join_style`, `miter_limit` | Join settings copied from the piece. |
| `outward_sign` | `+1` or `-1`: outward normal is `outward_sign * left_normal(travel_direction)`. Automatic for closed loops, from `offset_side` for open pieces. |
| `notches` | List of `NotchMark` marks on the stitch line. |
| `qty`, `on_fold`, `material`, `note`, `grainline` | Metadata copied from the piece. |
| `holes` | List of nested `BuildResult` objects for holes/windows (see [Holes and darts](holes-and-darts.md)). |
| `darts` | List of `Dart` objects marked on the piece. |
| `bounds` | `(min_xy, max_xy)` of stitch and cut points together. |
| `size` | `max_xy - min_xy` (width, height including seam allowance). |
| `area` | Enclosed area of the stitch line in mm² (closed pieces only, otherwise 0; holes are not subtracted). |

Methods:

- `summary()` - multi-line human-readable report (size, area, metadata, edges,
  notches, holes, darts, sharp joints, warnings).
- `add_notch(edge, at=..., distance=..., label=...)` - add a notch and return
  its `NotchMark` (see [Notches](notches.md)).
- `add_dart(edge, at=..., distance=..., width=..., depth=..., apex=..., label=...)`
  - add a dart and return its `Dart` (see [Holes and darts](holes-and-darts.md)).
- `edge_length(edge, start=0.0, end=1.0)` - stitch length of an edge or its part.
- `seam_part(edge, start=0.0, end=1.0, label=None)` and
  `match_seam(edge, other, other_edge, ...)` - seam matching helpers (see
  [Seam matching](seam-matching.md)).
- `renamed(name, label=None)` - copy with a new name/label.
- `translated(dx, dy)`, `rotated(angle_deg, origin=(0, 0))`,
  `mirrored(axis="x", at=0.0)`, `mirror_join(axis="x", at=0.0)` - see
  [Symmetry and transforms](symmetry-and-transforms.md).

## `EdgeInfo`

Each element of `result.edges` describes one stitch edge:

| Attribute | Meaning |
| --- | --- |
| `index` | Zero-based index. |
| `kind` | `"line"`, `"parabola"`, `"catenary"`, `"tangent_arc"`, `"biarc"`, `"fillet_arc"` (or `"biarc_arc"` inside a biarc). |
| `letter` | Display letter `A`, `B`, ..., `Z`, `AA`, ... derived from the index. |
| `name` | `label` if given, otherwise `"e{index}"`. |
| `label` | Optional label passed to the connection. |
| `length` | Stitch length of the edge in mm (analytic for lines/arcs, polyline for sampled curves). |
| `allowance` | Seam allowance of the edge in mm. |
| `start`, `end` | Endpoints of the stitch edge. |
| `points` | Sampled polyline of the stitch edge. |
| `start_tangent`, `end_tangent` | Unit travel direction at the start/end. |
| `fold` | `True` when the edge is a fold edge. |
| `info` | Type-specific geometry: `sag` (parabola, catenary), `a` (catenary parameter), `radius`, `center`, `sweep_deg` (arcs, fillet arcs), `split`, `radii`, `sweeps_deg` (biarc). |
| `describe()` | One-line text used by `summary()`. |

## `JointInfo`

Each element of `result.joints`:

| Attribute | Meaning |
| --- | --- |
| `index` | Order of the joint. |
| `point` | Point where the two edges meet. |
| `kink_deg` | Angle between the end tangent of the previous edge and the start tangent of the next edge (0 = smooth). |
| `smooth` | `True` when `kink_deg < 0.05`. |
| `from_edge`, `to_edge` | Indices of the two edges around the joint. |

## `NotchMark`

See [Notches](notches.md#how-notches-are-evaluated-and-drawn) for all fields.

## `Dart`

See [Holes, windows and darts](holes-and-darts.md#darts-buildresultadd_dart) for
all fields (`edge`, `edge_letter`, `at`, `distance`, `width`, `depth`,
`point_a`, `point_b`, `center`, `apex`, `label`, `leg_lengths`).
