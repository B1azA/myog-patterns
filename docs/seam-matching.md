# Seam matching and notch suggestions

When two pieces are sewn together along their edges, their stitch lengths
should agree. The seam tools compare two edges (or parts of edges), warn about
a mismatch, and suggest matching notch positions so the notches line up when
sewing.

```python
from myog_patterns import Piece, SeamMismatchWarning, SeamPart, match_seams

body = (
    Piece("body").start((0, 0)).line_to((140, 0), allowance=10)
    .line_to((140, 100), allowance=10).line_to((0, 100), allowance=10)
    .close(allowance=10)
).build()

flap = (
    Piece("flap").start((0, 0)).line_to((139.6, 0), allowance=10)
    .line_to((139.6, 70), allowance=10).line_to((0, 70), allowance=10)
    .close(allowance=10)
).build()

match = body.match_seam(0, flap, 0, tolerance=0.5)   # body edge A vs flap edge A
print(match.message)       # Seam match: 'body:A' 140.00 mm vs 'flap:A' 139.60 mm ...
print(match.matched)       # True
```

## `SeamPart`

A seam part is a whole edge or a fraction range of an edge of a built piece:

```python
SeamPart(result, edge, start=0.0, end=1.0, label=None)
```

- `result` - a `BuildResult`.
- `edge` - edge index.
- `start`, `end` - fractions of the edge's stitch length with
  `0 <= start < end <= 1` (defaults: whole edge).
- `label` - optional readable name used in messages; defaults to
  `"<piece name>:<edge letter>"`.

Properties: `length` (stitch length of the part in mm), `edge_info`, `name`.
Convenience methods on `BuildResult`:

```python
body.edge_length(0)                 # whole edge length
body.edge_length(0, 0.25, 0.75)     # middle half
part = body.seam_part(0, 0.0, 0.5, label="front half")
match = body.match_seam(0, flap, 0, tolerance=0.5)   # same as match_seams(SeamPart(...), SeamPart(...))
```

Invalid results, edge indices, ranges or labels raise `ValueError`.

## `match_seams`

```python
match_seams(part_a, part_b, *, tolerance=0.0, warn=True, strict=False) -> SeamMatch
```

- `tolerance` - allowed absolute length difference, given in the **current
  project unit** at call time (default `0`) and converted internally to mm.
- If `|length_b - length_a| <= tolerance`, the seam matches.
- Otherwise the function emits a `SeamMismatchWarning` (subclass of
  `UserWarning`) with the message when `warn=True` (default), and raises
  `ValueError` with the message when `strict=True`. With `warn=False` it only
  returns the mismatch information.

The returned `SeamMatch` has:

| Attribute | Meaning |
| --- | --- |
| `part_a`, `part_b` | The compared `SeamPart` objects. |
| `length_a`, `length_b` | Stitch lengths stored in mm. |
| `difference` | `length_b - length_a` stored in mm (signed). |
| `tolerance` | Tolerance used, stored in mm. |
| `matched` | `True` / `False`; `bool(match)` is the same. |
| `message` | Human-readable match or mismatch message. |
| `suggest_notches(...)` | Suggest matching notch placements (see below). |
| `add_notches(...)` | Add the suggested notches to both results. |

Example messages:

```text
Seam match: 'body:A' 140.00 mm vs 'flap:A' 139.60 mm (difference -0.40 mm within tolerance 0.5 mm)
Seam mismatch: 'body:B' 100.00 mm vs 'flap:B' 70.00 mm (difference -30.00 mm exceeds tolerance 0.5 mm)
```

## Matching notches

To sew two edges together evenly, put notches at the same fractions of both
seam parts (for example 25 %, 50 %, 75 % of the seam). The suggested notch
placements use the same list of fractions on each side, measured along that
side's part:

```python
suggestion = match.suggest_notches(
    fractions=(0.25, 0.5, 0.75),
    labels=("quarter", "middle", "three-quarter"),
)
print(suggestion.describe())

# Or apply them directly to both pieces:
body_marks, flap_marks = match.add_notches(
    fractions=(0.25, 0.5, 0.75),
    labels=("quarter", "middle", "three-quarter"),
)
```

- `fractions` - one fraction or a sequence of fractions strictly between 0 and
  1 (default `(0.5,)` = one notch in the middle of the seam). A fraction `f`
  is measured along each matched part separately, so the notches line up when
  the parts are sewn.
- `labels` - `None`, a single string (for a single fraction) or a sequence of
  strings/`None` with the same length as `fractions`.

`SeamNotchSuggestion` has two lists `a` and `b` of `NotchPlacement` objects,
one per fraction:

| Field | Meaning |
| --- | --- |
| `side` | `"a"` or `"b"`. |
| `result` | The `BuildResult` to add the notch to. |
| `edge` | Edge index. |
| `at` | Fraction of the **whole edge** - ready for `result.add_notch(edge, at=at)`. |
| `offset` | Distance in mm from the start of the matched part (`fraction * part.length`). |
| `label` | Optional label for the notch. |

When matching a part of an edge (`start`/`end` different from `0`/`1`), the
notch `at` is mapped back to the full edge: for example the middle of the part
`0.2..0.6` of an edge is placed at `at = 0.4` of that edge.

`add_notches(fractions, labels)` adds the notches with `result.add_notch(...)`
to both pieces and returns `(marks_a, marks_b)` - lists of created
`NotchMark` objects.
