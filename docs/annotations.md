# Free text annotations

`BuildResult.add_annotation(...)` adds free single-line text to a built piece -
for example a note about lining, a strap position or a cutting instruction.
Annotations live in piece coordinates and are rendered on SVG sheets, tiled
pages and in DXF exports.

```python
from myog_patterns import Piece, Sheet

panel = (
    Piece("panel", label="Panel")
    .start((0, 0))
    .line_to((200, 0), allowance=10)
    .line_to((200, 120), allowance=10)
    .line_to((0, 120), allowance=10)
    .close(allowance=10)
).build()

note = panel.add_annotation(
    "Cut lining to match",
    at=(100, 60),          # project unit at call time
    size=5,                # project unit; None -> 4 mm physical
    rotation=-10,          # degrees
    anchor="middle",       # "start" | "middle" | "end"
    color="#6a1b9a",
)
print(note.text, note.anchor, note.point)

sheet = Sheet(title="Annotated panel")
sheet.add(panel)
sheet.save("annotated.svg")
```

## API

`result.add_annotation(text, at, *, size=None, rotation=0.0, anchor="start", color="#222222") -> Annotation`

| Argument | Meaning |
| --- | --- |
| `text` | Single-line, non-empty text. Surrounding whitespace is stripped; empty text or embedded newlines raise `ValueError`. |
| `at` | Insertion point `(x, y)` in the **project unit** at call time (stored internally in millimetres). |
| `size` | Font size. `None` (default) uses the physical default 4 mm; an explicit value is in the project unit at call time. Must be finite and positive. |
| `rotation` | Rotation in degrees around the insertion point (SVG convention, clockwise on screen). |
| `anchor` | SVG text anchor: `"start"`, `"middle"` or `"end"`. |
| `color` | Non-empty CSS colour string, default `"#222222"`. |

The call returns a frozen `Annotation` dataclass and also appends it to
`result.annotations`. `Annotation` is exported from `myog_patterns` and has the
fields:

| Field | Meaning |
| --- | --- |
| `text` | Cleaned single-line text. |
| `point` | Insertion point as a numpy array in millimetres. |
| `size` | Font size in millimetres. |
| `rotation` | Rotation in degrees. |
| `anchor` | `"start"`, `"middle"` or `"end"`. |
| `color` | CSS colour string. |

`annotation.describe()` returns a short one-line description.

Validation: empty/whitespace-only text, multi-line text, non-numeric or
non-finite `at`/`size`/`rotation`, non-positive `size`, unsupported `anchor` or
empty `color` raise `ValueError`.

## Bounds and transforms

Annotations are included in `result.bounds` (and therefore `result.size` and
the sheet cell size) using a conservative text bounding box derived from the
character count, font size, anchor and rotation. This keeps annotations from
being clipped at the sheet edge or overlapping the next cell; the actual
rendered font may be narrower than the conservative box.

```python
moved = result.translated(10, 5)       # annotation point moves
rotated = result.rotated(30)           # annotation moves and rotation += 30
mirrored = result.mirrored("x")        # point mirrors, rotation stays readable
renamed = result.renamed("copy")       # annotations are deep-copied
```

- Under rotation and translation an annotation moves with the piece and its
  rotation is adjusted by the transform angle.
- Under a mirror (`mirrored`, manual placement `mirror=True`, fabric placement
  `mirror=True`) the insertion point moves with the piece, but the text is not
  flipped and its rotation is left unchanged so it stays readable.
- `renamed()` and the transforms copy `annotations` deeply, so the original and
  the copies are independent.
- `mirror_join()` copies existing annotations unchanged at their original
  coordinates (it does not mirror or duplicate them); add annotations after
  calling `mirror_join()` if you need them in the final full-piece coordinates.

## Rendering and exports

- **SVG sheets** (`Sheet.to_svg()`, `save()`, manual and automatic layouts):
  drawn inside the piece group as `<text class="annotation">` with
  `text-anchor`, `font-size`, `fill` and a `rotate(angle x y)` transform when
  rotated. Manual placement rotation/mirror is applied through the transformed
  piece, so annotations follow it.
- **Tiled pages** (`render_tiled_pages`, `save_tiled`): an annotation is drawn
  on the page whose tile contains its anchor point (with a small padding
  margin).
- **DXF** (`Sheet.to_dxf`, `save_dxf`, `export_dxf`): exported as `TEXT`
  entities on the `LABEL` layer with the rotation angle in DXF group code `50`.
  Like all text in DXF, annotations are only written when
  `include_text=True`.
- **Fabric layout SVG**: `FabricLayout.to_svg_string()` / `save_svg()` draws
  cut/stitch outlines, holes and piece labels; it does not draw annotations.
- **Piece specs**: annotations can be stored in the `annotations` array of a
  [piece spec](piece-spec.md) and are added by `build_from_spec()` in final
  piece coordinates. A builder spec from `Piece.to_spec()` has an empty
  `annotations` list.

See also [Metadata and results](metadata.md) and
[SVG sheets](sheets.md).
