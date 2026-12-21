# Internal seams

Internal seams are sewing or attachment guide curves drawn inside a piece (for
example a strap line halfway across a panel). They carry no cut allowance or
offset, transform with the piece and can be compared to edges or other internal
seams in seam matching.

```python
panel = (
    Piece("panel")
    .start((0, 0))
    .line_to((100, 0), allowance=10)
    .line_to((100, 60), allowance=10)
    .line_to((0, 60), allowance=10)
    .close(allowance=10)
)
panel.add_internal_seam(
    [(30, 20), (50, 25), (70, 20)],
    kind="spline",
    label="Strap line",
    notches=[0.5],
)
result = panel.build()
seam = result.internal_seams[0]
print(seam.label, seam.length, len(seam.notches))

# Compare the internal seam with an outline edge of another piece
strap = (
    Piece("strap")
    .start((0, 0))
    .line_to((3, 0), allowance=0)
    .line_to((3, 10), allowance=0)
    .line_to((0, 10), allowance=0)
    .close(allowance=0)
).build()
match = match_seams(
    result.internal_seam_part(0),
    strap.seam_part(1),
    tolerance=0.1,
)
print(match.matched, match.message)
match.add_notches(0.5, labels="center")
```

Supported kinds: `line`, `polyline` (optional `bend_radius`), `spline`
(`tension`), `arc` (`radius`, `side`, `large_arc`), `arc3` (3 nodes),
`parabola` and `catenary` (`sag`). Paths are open; nodes are in project units.
Notches can be added in `add_internal_seam(..., notches=...)` or later with
`result.add_internal_seam_notch(index, at=..., label=...)`.

Rendering: teal dash-dot line with label and notch ticks (`internal-seam`,
`internal-seam-label`, `internal-seam-notch` classes) on sheet SVG, tiled pages,
fabric preview and DXF layer `SEAM`. `Sheet(show_internal_seams=True/False,
internal_seam_color="#0f766e")` controls it.
