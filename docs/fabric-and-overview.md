# Fabric layout and overview table

## Laying pieces out on fabric (`layout_fabric`)

`layout_fabric(pieces, fabric_width, *, spacing=0.0, allow_rotation=True,
lock_grainline=True, use_quantity=True)` places pattern pieces side by side in
a fabric strip (roll) of the given width and estimates the fabric length
consumed:

```python
from myog_patterns import Piece, layout_fabric, using_units

with using_units("cm"):
    panel = (Piece("panel", label="Panel")
        .start((0, 0)).line_to((28, 0), allowance=1)
        .line_to((28, 20), allowance=1, corner_radius=4)
        .line_to((0, 20), allowance=1, corner_radius=4).close(allowance=1))
    pocket = (Piece("pocket", label="Pocket")
        .start((0, 0)).line_to((18, 0), allowance=1).line_to((18, 14), allowance=1)
        .line_to((0, 14), allowance=1).close(allowance=1))

    fabric = layout_fabric(
        [panel, pocket], 150, spacing=1.0, allow_rotation=True,
        lock_grainline=True, use_quantity=True,
    )
    print(fabric.summary())
    fabric.save_svg("fabric.svg")
```

`fabric_width` and `spacing` are in the project unit. The layout uses the
axis-aligned **bounding boxes of the cut line** of each piece:

- with `use_quantity=True` (default), each piece/result is repeated according
  to its structured `quantity` field (so `Piece(..., quantity=2)` yields two
  placements); with `use_quantity=False` there is one placement per input
  item;
- pieces are sorted by their largest bounding-box dimension (descending) and
  placed left to right across the fabric width in shelves;
- when a piece does not fit into the remaining width of the current shelf, a
  new shelf is started; the fabric length is the sum of shelf heights
  (including `spacing` between pieces and shelves);
- with `allow_rotation=True` a piece may be rotated by 90 degrees when that
  helps it fit (or gives a smaller shelf height); with `False` rotation is not
  allowed;
- with `lock_grainline=True` (default) pieces that have `grainline` set are
  never rotated automatically. If such a piece cannot fit unrotated, the
  `ValueError` message mentions the grainline lock. With
  `lock_grainline=False` automatic 90 degree rotation is allowed again;
- `allow_rotation=False` disables automatic rotation for all pieces;
- a piece that does not fit into the fabric width in any allowed orientation
  raises `ValueError: piece '...' (...) is wider than the fabric (...)`.

This is a basic strip packing, not a full nesting optimizer; it is meant for a
quick estimate and simple manual cutting layouts. Only a single roll is
modelled; managing multiple rolls is editor-level functionality, not part of
the library.

## `FabricLayout`

`layout_fabric` returns a `FabricLayout` (also available as
`sheet.fabric_layout(fabric_width, ...)` with `spacing`, `allow_rotation`,
`lock_grainline` and `use_quantity` keyword options):

| Attribute / method | Meaning |
| --- | --- |
| `fabric_width` | Fabric width in mm (converted from the project unit). |
| `length` | Fabric length consumed in mm. |
| `spacing` | Clearance between pieces/shelves in mm. |
| `placements` | List of `FabricPlacement` objects. |
| `area_mm2` | `fabric_width * length` (fabric strip area). |
| `material_area_mm2` | Sum of piece material areas (area inside the cut line of closed pieces, holes subtracted; open pieces count as 0). |
| `utilization` | `material_area_mm2 / area_mm2` (0..1). |
| `summary()` | Multi-line report in project units (width, length used, material area, fabric area, utilization, each placement). |
| `to_dict()` | Dictionary with values in the project unit (`units`, `fabric_width`, `length`, `spacing`, `fabric_area`, `material_area`, `utilization`, `placements`; each placement also includes `rotation` and `mirror`). |
| `to_svg_string(margin=None, title=None, show_info=True)` | Renders the fabric strip with pieces (cut/stitch, holes, labels, sizes) to an SVG string without writing a file. Annotations are not drawn in the fabric SVG. Set `margin=0` and `show_info=False` for a page matching the roll rectangle exactly (no margins or footer text). |
| `save_svg(path, margin=None, title=None, show_info=True)` | Writes the `to_svg_string(...)` output to an SVG file and returns the path. Pass the same `title` when comparing both. |

Each `FabricPlacement` has `index`, `result` (oriented piece geometry before
translation), `original` (the original `BuildResult`; a `Piece` input is built
and stored as a `BuildResult`), `rotated` (`True` for any non-zero rotation),
`rotation`, `mirror`, `row`, `shift` (translation in mm), `low` / `high`
(placed bounding box in fabric coordinates, mm) and properties `size`, `width`,
`height`.

## Manual fabric placements (`FabricPlacement`, `FabricLayout.from_placements`)

For interactive editors or hand-tuned cutting plans, place pieces explicitly
with `FabricPlacement` and collect them into a `FabricLayout`:

```python
from myog_patterns import FabricLayout, FabricPlacement

items = [
    FabricPlacement(panel, x=2, y=3),                          # cm if units are cm
    FabricPlacement(pocket, x=34, y=5, rotation=180, mirror=True),
]
layout = FabricLayout.from_placements(100, items, spacing=1.0)
print(layout.summary())
layout.save_svg("fabric_manual.svg")
```

`FabricPlacement(original, x=0, y=0, rotation=0, mirror=False, index=0, row=0)`:

- `original` is a `Piece` (built automatically) or a `BuildResult`.
- `x` runs across the roll width and `y` runs along the roll length, in the
  **project unit** at construction time; both must be finite and non-negative.
  They give the top-left corner of the placed bounding box in fabric
  coordinates.
- `rotation` is clockwise in degrees around the piece's bounding-box centre
  (any angle is accepted, not only 90 degree multiples).
- `mirror=True` flips horizontally about the bounding-box centre **before**
  rotating.
- The oriented geometry is available as `result`, the original result as
  `original`; `rotated`, `shift`, `low`/`high` (placed bounds in mm),
  `width`/`height`/`size` and `rotation`/`mirror` describe the placement.

`FabricLayout.from_placements(fabric_width, placements, *, spacing=0.0)`:

- `fabric_width` and `spacing` are in the project unit.
- accepts a non-empty list of `FabricPlacement` objects;
- checks every placement against the roll width (`low.x >= 0` and
  `high.x <= fabric_width`) and rejects negative `y` (`low.y >= 0`);
- reassigns sequential placement indexes `0, 1, 2, ...`;
- computes `length` as the maximum placed `high.y` (farthest extent along the
  roll), along with `area_mm2`, `material_area_mm2`, `utilization`, `summary()`,
  `to_dict()` and the SVG string/file methods;
- does **not** reject overlapping placements - overlap warnings are left to
  the editor side.

Manual orientation is always allowed, including for pieces with a grainline
(the grainline lock only applies to `layout_fabric`'s automatic rotation).

## Overview table (`build_overview`, `Sheet.overview`)

`sheet.overview(fabric_width=None, fabric_spacing=0.0, allow_rotation=True,
lock_grainline=True, use_quantity=True)` (or `build_overview(pieces, ...)` with
the same keyword options) builds an `Overview` for all pieces:

```python
overview = sheet.overview(fabric_width=150, fabric_spacing=1.0)
print(overview.summary())
overview.save_csv("overview.csv")
overview.save_json("overview.json")
# same via Sheet helpers:
sheet.save_csv("overview.csv", fabric_width=150)
sheet.save_json("overview.json", fabric_width=150)
```

The overview contains:

- **Per piece**: name, label, display `qty` text, structured `quantity`,
  material, note, closed flag, width and height of the piece bounds (stitch +
  cut, outer; annotations included via bounds), net stitch area (outer stitch
  area minus hole areas), `total_area` (net area times quantity), cut area
  (material area inside the cut line, holes subtracted), `total_cut_area`
  (cut area times quantity), stitch perimeter (sum of edge lengths), cut
  perimeter, edge count, hole count, dart count, all outer edge lengths and
  allowances, hole edges, dart details.
- **Totals**: total `piece_count` (sum of structured quantities, i.e. total
  copies when `use_quantity=True`), `row_count` (number of piece rows), net
  area, cut area, stitch and cut perimeters, hole count and dart count. When
  `use_quantity=True` (default), totals areas, perimeters and hole/dart counts
  are multiplied by each row's quantity; with `use_quantity=False` every input
  item counts as one copy. Per-row width, height, area, cut area and
  perimeters in the table/summary are for one copy.
- **Fabric** (when `fabric_width` is given): width, length consumed, fabric
  area (consumption), material area, utilization and placements - computed by
  `layout_fabric` with the same `allow_rotation`, `lock_grainline` and
  `use_quantity` options.

`Overview` stores `use_quantity` as an attribute (and in JSON top-level
`"use_quantity"`), so exported documents identify whether quantities were
applied.

`overview.summary()` prints an aligned text table followed by a totals line and
(when present) a fabric consumption line. All values are in the project unit
and square project units.

### In-memory strings (`to_csv_string`, `to_json_string`)

`overview.to_csv_string()` and `overview.to_json_string()` return the complete
CSV / JSON documents without file I/O (useful in the browser / Pyodide):

```python
csv_text = overview.to_csv_string()    # CRLF line endings, same as save_csv
json_text = overview.to_json_string()  # same as save_json
```

`save_csv(path)` writes `to_csv_string()` with `newline=""` so the CRLF line
endings are preserved; `save_json(path)` writes `to_json_string()`.

### CSV export (`Overview.save_csv`)

One header row, one row per piece and a final `TOTAL` row. Columns:

`name, label, qty, material, closed, width, height, area, cut_area,
stitch_perimeter, cut_perimeter, edge_count, hole_count, dart_count,
quantity, total_area, total_cut_area, edge_lengths, fabric_width,
fabric_length, fabric_area, fabric_utilization, units`

- `quantity`, `total_area` and `total_cut_area` appear right after
  `dart_count`.
- `edge_lengths` is a `"; "`-separated list like `A=15.00 cm; B=11.24 cm; ...`
  and includes hole edges prefixed with the hole index (`H1.A=8.00 cm; ...`).
- The fabric columns are filled when a fabric layout was computed (repeated in
  the TOTAL row) and empty otherwise.
- The `TOTAL` row repeats total areas/perimeters (already multiplied by
  quantity when `use_quantity=True`), sets `quantity` to the total copy count
  (`piece_count`) and `total_area`/`total_cut_area` to the same totals.
- Numbers in CSV are plain numbers in the project unit; the `units` column
  records which unit is used.

### JSON export (`Overview.save_json`)

```json
{
  "units": "cm",
  "use_quantity": true,
  "pieces": [
    {
      "name": "panel",
      "label": "Panel",
      "qty": "Cut 2x",
      "quantity": 2,
      "material": "silnylon",
      "note": null,
      "closed": true,
      "width": 31.0,
      "height": 24.0,
      "area": 532.0,
      "total_area": 1064.0,
      "outer_area": 600.0,
      "cut_area": 700.0,
      "total_cut_area": 1400.0,
      "stitch_perimeter": 100.0,
      "cut_perimeter": 110.0,
      "edges": [
        {"letter": "A", "name": "top", "kind": "line", "length": 30.0, "allowance": 1.0, "fold": false}
      ],
      "holes": [
        {"label": "window", "width": 10.0, "height": 8.0, "area": 80.0,
         "edges": [{"letter": "A", "name": "line", "kind": "line", "length": 10.0, "allowance": 0.5, "fold": false}]}
      ],
      "darts": [
        {"edge": "A", "at": 0.5, "distance": 15.0, "width": 2.0, "depth": 4.0, "label": "top dart"}
      ]
    }
  ],
  "totals": {
    "piece_count": 2, "row_count": 1, "area": 1064.0, "cut_area": 1400.0,
    "stitch_perimeter": 200.0, "cut_perimeter": 220.0,
    "hole_count": 2, "dart_count": 2
  },
  "fabric": {
    "width": 150.0, "length": 24.0, "spacing": 1.0,
    "consumption": 3600.0, "material_area": 1400.0, "utilization": 0.389,
    "placements": [
      {"name": "panel", "label": "Panel", "x": 0.0, "y": 0.0,
       "width": 31.0, "height": 24.0, "rotated": false, "rotation": 0.0,
       "mirror": false, "row": 0},
      {"name": "panel", "label": "Panel", "x": 32.0, "y": 0.0,
       "width": 31.0, "height": 24.0, "rotated": false, "rotation": 0.0,
       "mirror": false, "row": 0}
    ]
  }
}
```

When no fabric width is given, `"fabric"` is `null`. When `use_quantity=False`
the totals apply one copy per input row, row quantities remain reported, and
top-level `"use_quantity"` is `false`.

Invalid input (empty list, unknown object types, empty placements in
`from_placements`, placements outside the roll width, a piece wider than the
fabric with rotation disabled or locked by grainline) raises `ValueError` /
`TypeError`.
