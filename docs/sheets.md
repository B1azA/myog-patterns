# SVG sheets

`Sheet` places pattern pieces in a grid and writes an SVG file in millimetres
at 1:1 scale. The sheet can be printed or plotted directly.

```python
from myog_patterns import Piece, Sheet

sheet = Sheet(
    columns=2,
    margin=15,
    gap=22,
    title="My pattern sheet",
    show_edge_labels=True,
    show_length_table=True,
)
sheet.add(panel)              # Piece -> built automatically, returns BuildResult
sheet.add(built_result)       # BuildResult -> used as-is (notches added later are included)
path = sheet.save("pattern.svg")
```

`Sheet.add()` returns the `BuildResult` that was added. Adding two pieces with
the same `name` raises `ValueError`; use `renamed()` for transformed copies.
`save(path)` creates missing parent directories and returns the written `Path`.

More sheet-level output methods:

- `save_pdf(path)` - whole sheet as a single-page PDF.
- `save_tiled(directory, page=..., orientation=..., ...)` - printable pages of
  the chosen paper size plus a multipage PDF (see
  [Tiled printing and export](printing-and-export.md)).
- `save_dxf(path, units=None, include_text=True)` - ASCII DXF R12 export.
- `save_csv(path, fabric_width=None, ...)` / `save_json(...)` - overview table
  export (see [Fabric layout and overview](fabric-and-overview.md)).
- `fabric_layout(fabric_width, spacing=0.0, allow_rotation=True)` - place the
  pieces in a fabric strip.
- `overview(fabric_width=None, ...)` - build the overview table.
- `results` - list of the `BuildResult` objects added to the sheet.

All dimensions on sheets, tables and exports are shown in the project unit (see
[Units](units.md)).

## Options

| Option | Default | Meaning |
| --- | --- | --- |
| `margin` | `None` -> 15 mm | Outer margin around the sheet content. `None` uses the physical default 15 mm; explicit values are in the project unit. |
| `gap` | `None` -> 20 mm | Gap between piece cells and between content and footer. `None` uses the physical default 20 mm; explicit values are in the project unit. |
| `columns` | `None` | Number of grid columns. `None` places all pieces in one row. |
| `title` | `None` | Text shown in the footer (bold) and stored as the SVG description. |
| `show_points` | `False` | Draw a small circle and `p0`, `p1`, ... at every joint. |
| `show_notches` | `True` | Draw notch marks. |
| `notch_color` | `"#1565c0"` | Colour of notch ticks and labels. |
| `notch_overhang` | `None` -> 2 mm | How far a notch tick extends beyond the stitch and cut lines. `None` uses the physical default 2 mm; explicit values are in the project unit. |
| `show_edge_labels` | `False` | Draw the edge letter (`A`, `B`, `C`, ...) inside each edge next to the stitch line. |
| `edge_label_color` | `"#0d47a1"` | Colour of edge letters. |
| `show_length_table` | `False` | Draw a length table below every piece. |
| `show_darts` | `True` | Draw dart legs, centre lines and labels. |
| `dart_color` | `"#6a1b9a"` | Colour of dart lines and labels. |
| `calibration_square` | `True` | Draw the 50 x 50 mm calibration square with the legend in the footer. |
| `stitch_color` | `"#d32f2f"` | Colour of the dashed stitch line. |
| `cut_color` | `"#000000"` | Colour of the solid cut line. |
| `fold_color` | `"#1565c0"` | Colour of fold edges and the "Cut on fold" metadata text. |

Invalid values (negative margin/gap/overhang, `columns < 1`, ...) raise
`ValueError`; saving a sheet without pieces raises `ValueError`; adding
anything other than `Piece` or `BuildResult` raises `TypeError`.

## What is drawn for each piece

Every piece is rendered inside an SVG group with `id` equal to the piece name:

- **Cut line** - solid black polygon (closed pieces) or polyline (open pieces),
  class `cut`.
- **Stitch line** - dashed red polygon or polyline, class `stitch`.
- **Fold edges** - for `edge.fold == True`: blue dash-dot line over the stitch
  line (class `fold`) and the rotated text "cut on fold" parallel to the edge
  (class `fold-label`).
- **Holes / windows** - for every hole in `result.holes`: the cut polygon
  (classes `cut hole-cut`), the dashed stitch polygon (`stitch hole-stitch`),
  hole notches (`notch hole-notch`) and optional edge labels placed in the
  material outside the hole stitch line. Hole cut lines are offset inward.
- **Notches** - blue tick through stitch and cut line (class `notch`) and its
  optional label (class `notch-label`). The tick starts `notch_overhang`
  before the stitch line and ends `notch_overhang` beyond the cut line, so it
  always crosses both. Turn off with `show_notches=False`.
- **Darts** - two solid lines from the opening ends to the apex (class `dart`),
  a dashed centre line (class `dart-center`) and the optional dart label
  (class `dart-label`), in `dart_color`. Turn off with `show_darts=False`.
- **Edge labels** - with `show_edge_labels=True`, bold letters `A`, `B`, `C`, ...
  (class `edge-label`) placed 3.4 mm inside the stitch line at the middle of
  each edge. The same letters are used in the length table.
- **Grainline** - when `Piece(..., grainline=...)` is set: a double-headed arrow
  with a small "grain" text (class `grainline`), vertical or horizontal.
- **Metadata block** - centered in the piece: label (4 mm font), size
  `W x H mm` including allowances, quantity, `Material: ...`, `Cut on fold`
  (when `on_fold=True`), and `Note: ...`.
- **Point markers** - with `show_points=True`: small circles and `p0`, `p1`, ...
  labels at the joints.
- **Length table** - with `show_length_table=True`: a monospaced table below
  the piece with columns `Edge`, `Name`, `Length`, `Seam`, `Type`:

```text
Edge   Name          Length   Seam  Type
A      top          150.00 mm   0 mm  line
B      parabola     112.37 mm  10 mm  parabola
C      bottom       120.00 mm   0 mm  line
D      fillet_arc    47.12 mm  10 mm  fillet_arc
E      closing edge  80.00 mm  10 mm  line
```

  `Name` is the connection `label` if given, otherwise the edge kind. Edges of
  holes are appended to the same table with a hole prefix in the Edge column
  (`H1.A`, `H1.B`, ... for the first hole). The table width and height are
  included in the grid layout: pieces are centered horizontally when their
  table is wider than the piece itself, and rows are tall enough for the table.

## Layout and footer

- Pieces are placed row by row into `columns` columns; each column is as wide
  as its widest piece/table and each row as tall as its tallest piece/table.
- The footer (when `calibration_square=True`) is 50 mm high and contains:
  - the 50 x 50 mm calibration square with the text "50 x 50 mm" (class
    `calibration`),
  - the legend "Cut line (solid black) - cut along this line", "Stitch line
    (dashed red) - sewing line", and the sheet `title` in bold.

## Printing

The SVG uses `mm` for its width/height and a viewBox in millimetres, so
printing at 100 % scale (or "actual size") produces a 1:1 pattern. Use the
50 x 50 mm square to verify the print scale.

## Example

```python
sheet = Sheet(
    title="Cat-cut tarp",
    columns=1,
    show_edge_labels=True,
    show_length_table=True,
)
result = sheet.add(tarp)
print(result.summary())
sheet.save("tarp.svg")
```

See `examples/05_tarp_catenary.py` and `examples/08_metadata_on_fold.py`.
