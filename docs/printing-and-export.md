# Tiled printing, PDF and DXF export

## In-memory rendering (`Sheet.to_svg`, `Sheet.render_tiled_pages`)

For browser / Pyodide use, the sheet and its tiled pages can be rendered to
strings without any filesystem access:

```python
svg = sheet.to_svg()                         # same string as save(path)
pages = sheet.render_tiled_pages(page="A4")  # list[TiledPage], no PDF deps
for page in pages:
    print(page.index, page.page_width, page.page_height, len(page.svg))
```

`sheet.render_tiled_pages(...)` (also exported as
`render_tiled_pages(sheet, ...)`) returns one `TiledPage` per tile with:

- `svg` - the complete page SVG string,
- `page_width` / `page_height` - paper dimensions in millimetres,
- `index`, `column`, `row`, `x0`, `y0` - tile position,
- `svg_path` - `None` when rendered in memory.

No files are written and `reportlab` / `svglib` are not imported, so browser
printing only needs the SVG strings and dimensions. `sheet.save(path)` writes
`sheet.to_svg()`. `save_tiled(...)` uses the same renderer and fills `.svg` (and
`.svg_path` for written files) on every returned page; `save_tiled(...,
svg=False, pdf=False)` writes nothing.

## Tiled printing for home printers (`Sheet.save_tiled`)

A full sheet is one large SVG - great for a plotter, but too big for a home
printer. `Sheet.save_tiled(directory, ...)` splits the sheet into pages of a
chosen paper format at 1:1 scale:

```python
sheet = Sheet(columns=1, gap=20, title="Tiled print example")
# ... add pieces ...

tiled = sheet.save_tiled(
    "print/",
    page="A4",              # A0..A6, Letter, Legal, Tabloid, Ledger, Executive
    orientation="portrait", # or "landscape"
    overlap=None,           # None = 5 mm physical; or a value in the project unit
    printable_margin=None,  # None = 10 mm physical; or a value in the project unit
    pdf=True,               # also write a multipage PDF
    svg=True,               # write one SVG per page
    filename_prefix="page",
)
print(tiled.summary())
print(tiled.page_count, tiled.columns, tiled.rows, tiled.pdf_path)
```

What you get in `directory`:

- `page_001.svg`, `page_002.svg`, ... - one printable page per tile, unless
  `svg=False`;
- `page_tiled.pdf` - all pages in one multipage PDF, unless `pdf=False`
  (PDF conversion uses the optional `pdf` extra: `reportlab`, `svglib` and
  `lxml`; PDFs are rendered from the in-memory SVG page strings without
  temporary files). With `svg=True, pdf=False` no PDF extra is needed.

How the pages are built:

- Paper size: `A0` 841 x 1189 mm, `A1` 594 x 841, `A2` 420 x 594, `A3`
  297 x 420, `A4` 210 x 297, `A5` 148 x 210, `A6` 105 x 148, `Letter`
  215.9 x 279.4, `Legal` 215.9 x 355.6, `Tabloid` 279.4 x 431.8, `Ledger`
  431.8 x 279.4, `Executive` 184.15 x 266.7 (portrait; `landscape` swaps
  width and height). Names are case-insensitive; `PAPER_SIZES_MM` lists all
  formats and `resolve_paper("a4")` returns `("A4", 210.0, 297.0)`.
- Each page has a printable tile area of `page - 2 * printable_margin`. Adjacent
  tiles overlap by `overlap` millimetres so you can align and tape them.
- Content is clipped to the tile area (lines are clipped at the page boundary
  without drawing artificial border lines); text labels and free annotations
  are drawn on the tile where their anchor lies.
- **Registration marks**: crosses at the four corners of the tile area plus
  centre marks at the top and bottom tile edges (class `reg-mark`).
- **Instruction** in the top margin:
  `Print at 100% (actual size) / Tisknout 100 %  -  page N/M (column c/C, row r/R)`.
- A **scale check bar** in the top right margin to verify the print scale. Its
  length and label follow the project unit:
  - `mm`: 50 mm bar, label `50 mm check`
  - `cm`: 50 mm (5 cm) bar, label `5 cm check`
  - `in`: 50.8 mm (2 in) bar, label `2 in check`
- Bottom margin info: sheet title, tile column/row, overlap and a reminder to
  align the registration marks and tape overlapping pages.
- Page counts and tile starts are in the returned `TiledOutput`:
  `directory`, `page_name`, `page_width`, `page_height`, `columns`, `rows`,
  `overlap`, `printable_margin`, `pages` (`TiledPage` with `index`, `column`,
  `row`, `x0`, `y0`, `svg_path`, `svg`, `page_width`, `page_height`),
  `svg_paths`, `pdf_path`, `page_count`, `summary()`.

Print the pages at **100 % / actual size** (disable "fit to page" scaling) and
check the scale-check bar (50 mm / 5 cm / 2 in depending on the project unit).
`overlap` and `printable_margin`, when given explicitly, are in the project
unit; when omitted they default to 5 mm and 10 mm physical. Manual sheet
placements, rotation/mirror and annotations are respected by the tile renderer.

PDF only (no SVG files left behind):

```python
sheet.save_tiled("print/", page="A4", pdf=True, svg=False)
```

PDF output requires the optional `pdf` extra:

```bash
pip install "myog-patterns[pdf]"
# or in the source checkout:
uv sync --extra pdf
```

When the extra is missing, `save_tiled(..., pdf=True)` and `save_pdf(...)`
raise `RuntimeError` with this install hint.

## Whole sheet as PDF (`Sheet.save_pdf`)

For plotters or digital sharing the whole untiled sheet can be written as a
single-page PDF:

```python
sheet.save_pdf("sheet.pdf")
```

The in-memory SVG sheet string is converted directly to PDF with the optional
`pdf` extra (`reportlab` + `svglib`), without temporary files. If the extra is
not installed, a `RuntimeError` with an install hint is raised. The base
install and browser / Pyodide builds only need the core dependencies; use
`sheet.to_svg()` for SVG strings without the extra.

## DXF export (`Sheet.to_dxf`, `Sheet.save_dxf`, `export_dxf`)

`Sheet.to_dxf(include_text=True, units=None)` returns the ASCII DXF R12 sheet
layout as a string; `Sheet.save_dxf(path, ...)` writes that exact content:

```python
dxf = sheet.to_dxf()                             # string, no file write
sheet.save_dxf("pattern.dxf")                    # project unit, with text labels
sheet.save_dxf("pattern_mm.dxf", units="mm")     # explicit unit override
sheet.save_dxf("cut_only.dxf", include_text=False)
```

`export_dxf(path)` writes the same content as `Sheet.to_dxf()`.

- **Layers**: `CUT` (outer cut line and hole cut lines), `STITCH` (stitch line
  and hole stitch lines), `NOTCH` (notch ticks), `FOLD` (fold edges), `DART`
  (dart legs and centre lines) and `LABEL` (piece labels and annotations).
- Closed outlines are exported as closed `POLYLINE` entities, open pieces as
  open polylines; notches and darts are `LINE` entities; labels and free
  annotations are `TEXT` entities. Annotation text is written on `LABEL` with
  its rotation angle in DXF group code `50`, and is gated by
  `include_text=True` like all other text.
- Manual sheet placements (position, rotation, mirror) are respected, as are
  annotations, holes, notches and darts on transformed pieces.
- **Units**: coordinates and layer geometry are written in the project unit
  (or `units="mm"|"cm"|"inch"`); the header sets `$INSUNITS` (mm = 4, cm = 5,
  inch = 1) and `$MEASUREMENT` (1 metric, 0 imperial).
- **Y axis** is converted from SVG y-down to the CAD y-up convention
  (`y_dxf = sheet_height - y_svg`), so the shapes keep their orientation as seen
  on the sheet.
- Notches and darts follow the sheet display settings (`show_notches`,
  `show_darts`).
- `export_dxf(source, path, ...)` also accepts a `Piece`, a `BuildResult` or a
  list of them (placed into a temporary row layout) instead of a `Sheet`.
- Unsupported units raise `ValueError`.

The DXF intentionally contains no dimensions, table or metadata block; it is
meant for laser cutters, plotters and CAM.

### Trim guides when taping pages

Every tiled page that has a neighbour on its right or bottom edge includes a
dashed trim guide connecting the registration crosses on that edge, with a
small scissors symbol. Cut along that line on the page before overlapping it
with the next page's left/top registration crosses; each shared seam has one
guide, so only one of the two paper margins needs to be removed.
