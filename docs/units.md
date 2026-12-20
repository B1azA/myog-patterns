# Units

The library stores and computes all geometry in millimetres internally, but the
**project unit** can be set to millimetres, centimetres or inches. The project
unit controls:

- how coordinates, lengths, allowances, radii, sags, notch distances, dart
  dimensions, annotation positions/sizes, manual sheet and fabric placement
  positions, sheet margins, fabric width, spacings and seam matching tolerances
  are **interpreted on input**;
- how all lengths, sizes and areas are **formatted on output**: `summary()`,
  SVG sheets (sizes, length table, calibration square), tiled scale-check bar,
  seam matching messages, fabric layout, overview tables, CSV/JSON and DXF
  header `$INSUNITS`.

Exceptions that are always in millimetres or not converted: `Piece.tolerance`
(and low-level curve sampling tolerance) is always in mm; `rotation` values
are always in degrees; piece specs are always canonical millimetres (see
[Piece spec](piece-spec.md)).

```python
from myog_patterns import Piece, Sheet, set_units, using_units, get_units

set_units("cm")            # project-wide setting for the rest of the program
# ... build pieces in centimetres ...

with using_units("inch"):  # temporary setting (restores the previous unit afterwards)
    ...

get_units()                # "mm", "cm" or "in"
set_units("mm")            # back to millimetres
```

Accepted unit names are `"mm"` (also `millimeter`, `millimetre`, ...), `"cm"`
(`centimeter`, ...) and `"in"` / `"inch"` / `"inches"` / `'"'`. Anything else
raises `ValueError: Unsupported unit ...; use 'mm', 'cm' or 'inch'`.
`get_units()` returns the short name `"mm"`, `"cm"` or `"in"`; `unit_label()`
returns the same label used in formatted text.

The default unit is `"mm"`, so existing millimetre code behaves exactly as
before.

## What is interpreted in the project unit

With `set_units("cm")` the whole example is written in centimetres:

```python
from myog_patterns import Notch, Piece, Sheet, set_units

set_units("cm")

panel = (
    Piece("panel", label="Bag panel", qty=2, material="silnylon")
    .start((3, 0))
    .line_to((18, 0), allowance=0, notches=[0.5, Notch(distance=3, label="strap")])
    .parabola_to((18, 11), sag=1, allowance=1)
    .line_to((3, 11), allowance=0, corner_radius=3, corner_allowance=1)
    .close(allowance=1)
)
result = panel.build()
print(result.summary())      # lengths and sizes in cm, area in cm^2

panel.add_hole([(8, 4), (13, 4), (13, 7), (8, 7)], allowance=0.5, label="window")
result.add_notch(0, distance=5, label="mid")       # 5 cm from the edge start
result.add_dart(1, at=0.5, width=2, depth=3)       # 2 cm wide, 3 cm deep
result = result.translated(2, 3)                   # shift by 2 cm, 3 cm
result.add_annotation("lining", (5, 5), size=0.5)  # point in cm; 0.5 cm font

sheet = Sheet(margin=1.5, gap=2, show_length_table=True)
sheet.add(result)
sheet.save("cm_sheet.svg")
```

Converted inputs include:

- **Piece geometry**: every point, `allowance`, `corner_radius`,
  `corner_allowance`, `sag` of `parabola_to`/`catenary_to`, `Notch(distance=...)`,
  hole overrides and point-list holes with their `allowance`
  (`Piece.add_hole`).
- **Built piece editing**: `result.add_notch(distance=...)`,
  `result.add_dart(distance=..., width=..., depth=..., apex=...)`,
  `result.add_annotation(at=..., size=...)` (rotation is always degrees),
  `result.translated(dx, dy)`, `result.rotated(..., origin=...)`,
  `result.mirrored(at=...)`, `result.mirror_join(at=...)`.
- **Seams**: `match_seams(..., tolerance=...)` / `result.match_seam(...,
  tolerance=...)` (project unit, converted for the comparison; messages are
  formatted in the active unit).
- **Sheets**: `Sheet(margin=..., gap=..., notch_overhang=...)`,
  `Sheet.add(..., position=(x, y), rotation=...)` (position in the project
  unit at call time, rotation in degrees).
- **Tiled printing**: explicit `overlap` and `printable_margin` values in
  `save_tiled` (when omitted, the defaults 5 mm and 10 mm are physical).
- **Fabric layout and overview**: `layout_fabric(..., fabric_width=...,
  spacing=...)`, `FabricPlacement(..., x=..., y=..., rotation=...)`,
  `FabricLayout.from_placements(fabric_width, ..., spacing=...)`,
  `sheet.fabric_layout(...)`, `sheet.overview(fabric_width=...,
  fabric_spacing=...)` (`rotation` in degrees).

Geometry arrays on `BuildResult` / `EdgeInfo` / `NotchMark` / `Dart` /
`Annotation` and the low-level curve classes (`Line`, `Parabola`, `Catenary`,
`CircularArc`, `TangentArc`, `Biarc`, `SampledCurve`) always remain in
**millimetres**. `Notch.distance`, dart distances/widths/depths, annotation
points/sizes, `FabricPlacement.low`/`high`/`shift` and manual sheet positions
are converted to millimetres when the object is created or added.

`Piece.tolerance` is always a sampling tolerance in millimetres, independent of
the project unit (the spec `settings.tolerance` value is likewise canonical
mm). A [piece spec](piece-spec.md) is always stored in canonical millimetres
and `Piece.from_spec()` / `build_from_spec()` do not use the active project
unit internally; display and later builder calls still use the active unit.

## Display in drawings and reports

- `summary()` prints sizes and edge lengths in the project unit
  (`length 12.00 cm, allowance 1 cm`, `size stitch+cut: 14.00 cm x 10.00 cm`)
  and areas in square project units (`cm^2`, `in^2`, `mm^2`).
- SVG sheets show the piece size label in the project unit
  (`14.0 x 10.0 cm`), the length table values (`12.00 cm`, `1 cm`) and the
  calibration square label matching the physical square:
  - `mm`: 50 x 50 mm square, label `50 x 50 mm`
  - `cm`: 50 x 50 mm square, label `5 x 5 cm`
  - `in`: 50.8 x 50.8 mm square (2 in), label `2 x 2 in`
- Tiled pages draw a physical scale-check bar with a unit-aware label:
  - `mm`: 50 mm bar, `50 mm check`
  - `cm`: 50 mm (5 cm) bar, `5 cm check`
  - `in`: 50.8 mm (2 in) bar, `2 in check`
- Seam messages format lengths, differences and tolerances in the active unit
  at the time `match_seams()` is called; the input `tolerance` is in the
  project unit at that call time.
- DXF export writes coordinates in the project unit (or an explicit
  `units=` override) and sets `$INSUNITS` accordingly (mm = 4, cm = 5, in = 1).
- Fabric layout and overview summaries, CSV and JSON exports contain values in
  the project unit and record the unit name (`units` field/column).

## Formatting helpers

`myog_patterns.units` provides the conversion and formatting helpers used
throughout the library:

```python
from myog_patterns import format_area, format_length, from_mm, to_mm
from myog_patterns.units import format_length_signed

to_mm(2.5)                        # 25.0 (current unit -> mm)
from_mm(25.0)                     # 2.5 (mm -> current unit)
format_length(150.0)              # "150.00 mm" style length in current unit
format_length(150.0, 2, "cm")     # "15.00 cm"
format_length(10.0, None, "cm")   # "1 cm" (compact, trailing zeros stripped)
format_length_signed(-4.0)        # "-4.00 mm"
format_area(100.0, 2, "cm")       # "1.00 cm^2"
```

## Notes

- The unit is global process state; use `using_units(...)` in tests or when
  mixing projects to restore the previous value. Units are read when the piece
  is built, when the sheet/fabric/overview is created or saved, and when
  messages are produced.
- Low-level curve constructors and the `BuildResult` geometry arrays are raw
  millimetres; convert explicitly with `to_mm()` / `from_mm()` if you mix them
  with project-unit input.
- `tolerance` on `Piece` (and low-level curve sampling tolerance) is always a
  sampling quality parameter in millimetres and is not converted. Seam
  matching `tolerance` is different: it is interpreted in the project unit at
  call time.
- Piece spec values are always canonical millimetres regardless of the current
  unit; see [Piece spec](piece-spec.md).
