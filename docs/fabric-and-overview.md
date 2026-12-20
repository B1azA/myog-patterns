# Fabric layout and overview table

## Laying pieces out on fabric (`layout_fabric`)

`layout_fabric(pieces, fabric_width, spacing=0.0, allow_rotation=True)` places
pattern pieces side by side in a fabric strip (roll) of the given width and
estimates the fabric length consumed:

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

    fabric = layout_fabric([panel, pocket], 150, spacing=1.0, allow_rotation=True)
    print(fabric.summary())
    fabric.save_svg("fabric.svg")
```

`fabric_width` and `spacing` are in the project unit. The layout uses the
axis-aligned **bounding boxes of the cut line** of each piece:

- pieces are sorted by their largest bounding-box dimension (descending) and
  placed left to right across the fabric width in shelves;
- when a piece does not fit into the remaining width of the current shelf, a
  new shelf is started; the fabric length is the sum of shelf heights
  (including `spacing` between pieces and shelves);
- with `allow_rotation=True` a piece may be rotated by 90 degrees when that
  helps it fit (or gives a smaller shelf height); with `False` rotation is not
  allowed;
- a piece that does not fit into the fabric width in any allowed orientation
  raises `ValueError: piece '...' (...) is wider than the fabric (...)`.

This is a basic strip packing, not a full nesting optimizer; it is meant for a
quick estimate and simple manual cutting layouts.

## `FabricLayout`

`layout_fabric` returns a `FabricLayout` (also available as
`sheet.fabric_layout(fabric_width, ...)`):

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
| `to_dict()` | Dictionary with values in the project unit (`units`, `fabric_width`, `length`, `spacing`, `fabric_area`, `material_area`, `utilization`, `placements`). |
| `save_svg(path, margin=None, title=None)` | Renders the fabric strip with pieces (cut/stitch, holes, labels, sizes) to an SVG and returns the path. |

Each `FabricPlacement` has `index`, `result` (oriented piece geometry before
translation), `original` (the original `BuildResult`), `rotated`, `row`,
`shift` (translation in mm), `low` / `high` (placed bounding box in fabric
coordinates, mm) and properties `size`, `width`, `height`.

## Overview table (`build_overview`, `Sheet.overview`)

`sheet.overview(fabric_width=None, fabric_spacing=0.0, allow_rotation=True)`
(or `build_overview(pieces, ...)`) builds an `Overview` for all pieces:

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

- **Per piece**: name, label, quantity, material, note, closed flag, width and
  height of the piece bounds (stitch + cut, outer), net stitch area (outer
  stitch area minus hole areas), cut area (material area inside the cut line,
  holes subtracted), stitch perimeter (sum of edge lengths), cut perimeter,
  edge count, hole count, dart count, all outer edge lengths and allowances,
  hole edges, dart details.
- **Totals**: piece count, net area, cut area, stitch and cut perimeters, hole
  count, dart count.
- **Fabric** (when `fabric_width` is given): width, length consumed, fabric
  area (consumption), material area, utilization and placements - computed by
  `layout_fabric`.

`overview.summary()` prints an aligned text table followed by a totals line and
(when present) a fabric consumption line. All values are in the project unit
and square project units.

### CSV export (`Overview.save_csv`)

One header row, one row per piece and a final `TOTAL` row. Columns:

`name, label, qty, material, closed, width, height, area, cut_area,
stitch_perimeter, cut_perimeter, edge_count, hole_count, dart_count,
edge_lengths, fabric_width, fabric_length, fabric_area, fabric_utilization,
units`

- `edge_lengths` is a `"; "`-separated list like `A=15.00 cm; B=11.24 cm; ...`
  and includes hole edges prefixed with the hole index (`H1.A=8.00 cm; ...`).
- The fabric columns are filled when a fabric layout was computed (repeated in
  the TOTAL row) and empty otherwise.
- Numbers in CSV are plain numbers in the project unit; the `units` column
  records which unit is used.

### JSON export (`Overview.save_json`)

```json
{
  "units": "cm",
  "pieces": [
    {
      "name": "panel",
      "label": "Panel",
      "qty": "Cut 2x",
      "material": "silnylon",
      "note": null,
      "closed": true,
      "width": 31.0,
      "height": 24.0,
      "area": 532.0,
      "outer_area": 600.0,
      "cut_area": 700.0,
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
    "piece_count": 1, "area": 532.0, "cut_area": 700.0,
    "stitch_perimeter": 100.0, "cut_perimeter": 110.0,
    "hole_count": 1, "dart_count": 1
  },
  "fabric": {
    "width": 150.0, "length": 24.0, "spacing": 1.0,
    "consumption": 3600.0, "material_area": 700.0, "utilization": 0.194,
    "placements": [
      {"name": "panel", "label": "Panel", "x": 0.0, "y": 0.0,
       "width": 31.0, "height": 24.0, "rotated": false, "row": 0}
    ]
  }
}
```

When no fabric width is given, `"fabric"` is `null`.

Invalid input (empty list, unknown object types, a piece wider than the fabric
with rotation disabled) raises `ValueError` / `TypeError`.
