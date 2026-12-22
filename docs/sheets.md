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

## Manual placements

By default pieces are laid out automatically in a grid. For full control pass
an explicit position to `Sheet.add()`:

```python
sheet = Sheet(title="Manual layout", show_length_table=True)
sheet.add(panel, position=(20, 10))                       # top-left at (20, 10)
sheet.add(pocket, position=(140, 40), rotation=90, mirror=True)
print(sheet.manual_layout)                                # True
```

`Sheet.add(piece, position=(x, y), rotation=0, mirror=False)` (all keyword
arguments after `piece`):

- `position` (`x`, `y`) is in the **project unit** at call time, converted to
  millimetres internally. It gives the top-left corner of the transformed
  piece's bounding box relative to a fixed logical content origin. Both values
  must be finite; negative values are allowed and make the sheet grow to the
  left/up while the content is shifted inside the margins.
- `rotation` is clockwise in degrees around the piece's bounding-box centre.
- `mirror=True` flips the piece horizontally about that centre **before**
  rotating.
- `rotation` and `mirror` require an explicit `position`; passing them without
  `position` raises `ValueError`.
- Automatic and explicit placements cannot be mixed on one sheet: adding an
  explicit placement to an automatic sheet (or vice versa) raises
  `ValueError`.
- `sheet.manual_layout` is `True` when all pieces were added with explicit
  positions.

Manual sheets grow in all directions as needed: logical content bounds start at
the origin `(0, 0)`, take the minimum and maximum of every placement's
`position` and extent (the length table width/height is included when
`show_length_table=True`), and content is then shifted inside `margin`. A
negative `x` or `y` therefore enlarges the sheet to the left/up instead of
moving other pieces, while positive-only layouts keep the original origin and
dimensions. The outer margin, footer gap and calibration footer are unchanged,
and all exports (`to_svg`, `save`, `render_tiled_pages`, `save_tiled`,
`to_dxf`, `save_dxf`) respect the same layout, including piece rotation,
mirroring, annotations, holes, notches and darts. Duplicate names are still
rejected.

More sheet-level output methods:

- `to_svg()` - whole sheet as an SVG string without writing any file;
  `save(path)` writes this exact string.
- `save_pdf(path)` - whole sheet as a single-page PDF (requires the optional
  `pdf` extra; raises `RuntimeError` with an install hint when missing).
- `render_tiled_pages(page="A4", orientation="portrait", overlap=None,
  printable_margin=None)` - tiled print pages as SVG strings with page
  dimensions, without file writes or PDF dependencies (see
  [Tiled printing and export](printing-and-export.md)).
- `save_tiled(directory, page=..., orientation=..., ...)` - printable pages of
  the chosen paper size plus a multipage PDF; uses the same renderer as
  `render_tiled_pages`.
- `to_dxf(include_text=True, units=None)` - ASCII DXF R12 string;
  `save_dxf(path, ...)` writes this exact content.
- `save_csv(path, fabric_width=None, ...)` / `save_json(...)` - overview table
  export (see [Fabric layout and overview](fabric-and-overview.md)).
- `fabric_layout(fabric_width, spacing=0.0, allow_rotation=True,
  lock_grainline=True, use_quantity=True)` - place the pieces in a fabric
  strip.
- `overview(fabric_width=None, fabric_spacing=0.0, allow_rotation=True,
  lock_grainline=True, use_quantity=True)` - build the overview table.
- `results` - list of the `BuildResult` objects added to the sheet.

All dimensions on sheets, tables and exports are shown in the project unit (see
[Units](units.md)).

## In-memory export strings

For browser / Pyodide use, every sheet output can be obtained as a string
without touching the filesystem:

```python
svg = sheet.to_svg()                         # same as sheet.save("pattern.svg")
pages = sheet.render_tiled_pages(page="A4")  # list[TiledPage], no files, no PDF deps
dxf = sheet.to_dxf(units="mm")               # same as sheet.save_dxf("pattern.dxf", units="mm")
```

`save(path)` writes `to_svg()`, `save_tiled(...)` uses the same renderer as
`render_tiled_pages` (and fills `page.svg` and `page.svg_path` when files are
written), and `save_dxf(path, ...)` writes `to_dxf(...)`. With
`save_tiled(..., svg=False, pdf=False)` nothing is written.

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
- **Annotations** - free text added with `result.add_annotation(...)` as
  `<text class="annotation">` at the annotation point, with its anchor, size,
  colour and rotation (see [Annotations](annotations.md)).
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
  In a manual layout the table still starts at the placed piece's left edge and
  its width and height are included in the sheet extents. Piece `bounds` (and
  therefore the metadata size label and table placement) include conservative
  extents of any annotations.

## Layout and footer

- In automatic layout, pieces are placed row by row into `columns` columns;
  each column is as wide as its widest piece/table and each row as tall as its
  tallest piece/table. In manual layout, positions come from
  `Sheet.add(..., position=(x, y))` around a fixed logical origin and the sheet
  grows in every direction to fit the placed bboxes (including negative
  positions), rotated/mirrored extents and length tables.
- The footer (when `calibration_square=True`) is 50 mm high (50.8 mm in inch
  mode) and contains:
  - the calibration square with the text "50 x 50 mm" (or "5 x 5 cm" in cm mode
    and "2 x 2 in" in inch mode, class `calibration`),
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

See `examples/05_tarp_catenary.py`, `examples/08_metadata_on_fold.py` and
`examples/21_manual_layouts.py`.


## Fixed sheet size

Pass explicit `width` and `height` to `Sheet(...)` to lock the page size instead
of growing around the placed pieces. Coordinates passed to `sheet.add(...,
position=(x, y))` then position the piece from the paper's top-left corner and
content outside the sheet is clipped in SVG, PDF and DXF exports.

```python
sheet = Sheet(width=210, height=297)  # A4 in millimetres (project unit)
sheet.add(panel, position=(10, 10))
sheet.save("a4_sheet.svg")
```

`sheet._layout()` still returns the fixed dimensions, so tiled printing and
exports use the same page bounds.

## Notes and checklists

Use `sheet.add_note(...)` to add a wrapped bullet or checklist block at an
explicit sheet position in project units. Notes are included in automatic
sheet bounds and clipped on fixed sheets, and they render in SVG, PDF and
tiled print output.

```python
sheet.add_note(
    "Packing list",
    ["Tent", "Stakes", ("Stove", True)],
    position=(10, 10),
    checklist=True,
    font_size=4,
    width=80,
)
```
