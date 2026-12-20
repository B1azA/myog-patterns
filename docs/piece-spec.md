# Piece spec (versioned JSON serialization)

A **piece spec** is a plain JSON-compatible dictionary that describes a pattern
piece in a versioned, unit-independent format. All lengths in a spec are
canonical **millimetres**, regardless of the active project unit. Named points,
formulas and other editor data are not part of the library spec: a spec stores
evaluated coordinates and explicit build operations.

```python
import json

from myog_patterns import Piece, PieceSpecError, build_from_spec, using_units

with using_units("cm"):
    panel = (
        Piece("panel", label="Panel", quantity=2, grainline="vertical")
        .start((0, 0))
        .line_to((30, 0), allowance=1, notches=[0.5])
        .line_to((30, 20), allowance=1, corner_radius=3)
        .line_to((0, 20), allowance=1, corner_radius=3)
        .close(allowance=1)
    )
    spec = panel.to_spec()

text = json.dumps(spec)                 # all lengths stored in mm
loaded = json.loads(text)

with using_units("inch"):
    rebuilt = Piece.from_spec(loaded)   # builder in canonical mm
    result = rebuilt.build()            # independent of the active unit

full = dict(loaded)
full["operations"] = [
    {"type": "add_notch", "edge": 0, "distance": 90, "label": "middle"},
    {"type": "rotate", "angle": 90, "origin": [0, 0]},
    {"type": "rename", "name": "panel_rotated", "label": "Rotated panel"},
]
full["annotations"] = [
    {"text": "Final note", "point": [50, 100], "size": 4, "rotation": 30,
     "anchor": "middle", "color": "#123456"},
]
result = build_from_spec(full)          # build, operations, then annotations
```

## API

| Name / call | Description |
| --- | --- |
| `PIECE_SPEC_FORMAT` | `"myog-piece"`. |
| `PIECE_SPEC_VERSION` | `1`. |
| `PieceSpecError(ValueError)` | Raised for invalid specs; carries `.path` pointing to the offending element (for example `"connections[0].to"`, `"operations[0]"`, `"build"`). Its message starts with the path when a path is known. |
| `piece_to_spec(piece)` / `piece.to_spec()` | Serialize a `Piece` builder to a spec dictionary. Raises `PieceSpecError` with `path="start"` if the piece has no start point. |
| `piece_from_spec(spec)` / `Piece.from_spec(spec)` | Rebuild a `Piece` builder in canonical millimetres. Rejects non-empty `operations` or `annotations`. |
| `build_from_spec(spec)` | Build the base piece, apply `operations` in order, add `annotations` in final coordinates, and return the `BuildResult`. |

All are exported from `myog_patterns`. The spec functions switch to canonical
millimetres internally, so the result does not depend on `set_units()` or
`using_units()`.

## Spec structure

A spec is a mapping with the following top-level fields. Unknown fields are
rejected wherever they appear.

| Key | Required | Meaning |
| --- | --- | --- |
| `format` | yes | Must be `"myog-piece"`. |
| `version` | yes | Must be the integer `1`. |
| `units` | no | Defaults to `"mm"`; any other value is rejected because spec lengths are always canonical millimetres. |
| `name` | yes | Non-empty piece name. |
| `label` | no | Display label string or `null`. |
| `settings` | no | Piece build settings (see below); omitted keys use defaults. |
| `metadata` | no | Piece metadata; omitted keys use defaults. |
| `points` | yes | Mapping of point name to `[x, y]` in millimetres; must contain at least the start point. |
| `start` | yes | Start point and start-corner settings. |
| `connections` | yes | Ordered list of connection objects. |
| `holes` | no | List of holes, default `[]`. |
| `operations` | no | Ordered list of post-build operations, default `[]`. |
| `annotations` | no | List of free annotations, default `[]`. |

### `settings`

| Key | Default | Meaning |
| --- | --- | --- |
| `join_style` | `"miter"` | Cut-line join style: `"miter"`, `"bevel"` or `"round"`. |
| `miter_limit` | `4.0` | Finite number greater than 1 (unitless). |
| `tolerance` | `0.02` | Curve sampling tolerance in **millimetres** (always mm); positive. |
| `offset_side` | `"left"` | `"left"` or `"right"` for open pieces. |

### `metadata`

| Key | Default | Meaning |
| --- | --- | --- |
| `qty` | `null` | Display quantity text (any string) or `null`. |
| `quantity` | `null` | Structured quantity as an integer `>= 1`, or `null` (defaults to 1 / derived from `qty` as in `Piece`). |
| `on_fold` | `false` | Boolean cut-on-fold flag. |
| `material` | `null` | String or `null`. |
| `note` | `null` | String or `null`. |
| `grainline` | `null` | `"vertical"`, `"horizontal"` (or short forms accepted by `Piece`) or `null`. |

### `start`

An object with keys:

| Key | Required | Meaning |
| --- | --- | --- |
| `point` | yes | Name of a point defined in `points`. |
| `corner_radius` | no | Positive length in mm or `null`. |
| `corner_allowance` | no | Non-negative length in mm or `null`; requires `corner_radius`. |

### `connections`

Each connection object accepts the keys `type`, `to`, `params`, `allowance`,
`corner_radius`, `corner_allowance`, `notches`, `fold` and `label`.

| Key | Meaning |
| --- | --- |
| `type` | One of `"line"`, `"parabola"`, `"catenary"`, `"tangent_arc"`, `"biarc"`, `"close"`. |
| `to` | Target point name from `points`. For `"close"` it must be `null` or the start point name. |
| `params` | `{}` for `line`, `tangent_arc` and `close`; `{"sag": mm}` for `parabola` and `catenary`; `{"split": f}` for `biarc` (`split` optional, default `0.5`, strictly between 0 and 1). Other keys are rejected. |
| `allowance` | Seam allowance in mm; optional, default `0`. |
| `corner_radius` | Optional positive radius in mm. |
| `corner_allowance` | Optional non-negative allowance in mm; requires `corner_radius`. |
| `notches` | Optional list of notches (or a single notch / fraction). A notch is a fraction number (e.g. `0.5`) or an object with exactly one of `at` (fraction) or `distance` (mm from edge start), plus optional `label`. |
| `fold` | Optional boolean, default `false`. |
| `label` | Optional string or `null`. |

A `close` connection cannot have `corner_radius` or `corner_allowance` (put
the start corner in `start`).

### `holes`

Each hole object accepts `contour`, `allowance`, `label`, `join_style` and
`miter_limit`.

- `contour` is either `{"kind": "polygon", "points": [[x, y], ...]}` with at
  least three points in mm, or `{"kind": "piece", "spec": <nested piece spec>}`.
- A nested hole piece spec has the same structure and **cannot** contain
  `operations` or `annotations`.
- `allowance` (mm, optional), `label` (optional), `join_style` (optional) and
  `miter_limit` (optional, greater than 1) override the hole contour settings.

### `operations`

Operations are applied to the built piece **in order** before annotations.
Every operation has a `type` and its specific keys; unknown types or keys are
rejected.

| `type` | Keys | Effect |
| --- | --- | --- |
| `add_notch` | `edge`, `at` or `distance` (mm), optional `label` | Calls `result.add_notch(...)`. |
| `add_dart` | `edge`, `at` or `distance` (mm), `width` (mm), `depth` (mm) or `apex` `[x, y]`, optional `label` | Calls `result.add_dart(...)`. |
| `mirror_join` | `axis` (`"x"` default / `"y"`), `at` (mm, default `0`) | Calls `result.mirror_join(...)`. |
| `mirror` | `axis` (`"x"` default / `"y"`), `at` (mm, default `0`) | Calls `result.mirrored(...)`. |
| `rotate` | `angle` (degrees, required), `origin` `[x, y]` (mm, default `[0, 0]`) | Calls `result.rotated(...)`. |
| `translate` | `dx`, `dy` (mm, both required) | Calls `result.translated(...)`. |
| `rename` | `name` (non-empty string), optional `label` | Calls `result.renamed(...)`. |

### `annotations`

Each annotation object accepts `text`, `point`, `size`, `rotation`, `anchor`
and `color`.

- `text` (required, non-empty) and `point` `[x, y]` (required, mm) are the
  essential fields.
- `size` is in mm (optional, default `4.0`).
- `rotation` is degrees (optional, default `0.0`).
- `anchor` is `"start"` (default), `"middle"` or `"end"`.
- `color` is a non-empty string (default `"#222222"`).

Annotations are added after operations, so their coordinates refer to the
final piece coordinates. See [Free text annotations](annotations.md).

## Serialization and rebuilding rules

- `Piece.to_spec()` emits **evaluated** point coordinates in millimetres, with
  automatic point names `A`, `B`, `C`, ... (and `AA`, ... beyond `Z`) assigned
  to distinct points; identical coordinates share a point name. A closing
  straight edge is emitted as a connection with `"type": "close"`. The
  `operations` and `annotations` lists are always empty on a builder spec.
- `Piece.from_spec(spec)` / `piece_from_spec(spec)` rebuild only the `Piece`
  builder and reject non-empty `operations` (path `"operations"`) or
  `annotations` (path `"annotations"`). Use `build_from_spec()` for specs with
  post-build steps.
- `build_from_spec(spec)` builds the base piece, applies `operations` in list
  order, then adds `annotations` in the final coordinate system. All of this
  runs under canonical millimetres.
- Geometry and validation errors are wrapped in `PieceSpecError` with a path
  such as `"build"`, `"operations[0]"`, `"connections[2].params.sag"` or
  `"holes[0].contour.points"`.

## Relationship to parametric definitions

Named points, expressions and variables are editor-level features and are not
stored in a piece spec. Resolve them first with
[`evaluate_variables` / `evaluate_expression`](parameters.md), build or
describe the piece, and serialize the resulting numbers with `to_spec()`.

See also [Metadata and results](metadata.md), [Units](units.md) and
[Free text annotations](annotations.md).
