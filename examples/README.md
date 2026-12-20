# Examples

Each script is self-contained and writes its SVG into `examples/output/`.
Run any of them with `uv run python examples/<script>.py` from the repository root.

| Script | What it shows |
| --- | --- |
| `demo.py` | Overview: bag panel, biarc flap, rounded pouch, tangent-arc arch |
| `01_bag_panel_notches.py` | Line, parabola, rounded corner, notches (in connections and with `add_notch`) |
| `02_join_styles.py` | Cut-line corner styles: miter, bevel, round; allowance step 0 -> 10 mm |
| `03_rounded_corners.py` | Rounding all corners of a pouch and a concave notch corner by radius |
| `04_open_strip.py` | Open piece (no `close()`), `offset_side="left"` vs `"right"`, round join |
| `05_tarp_catenary.py` | Cat-cut tarp with catenary edges, edge labels and the length table |
| `06_smooth_transitions.py` | Single tangent arc vs biarc between straight sections |
| `07_mirror_half_piece.py` | Half pattern + `mirror_join`, `rotated`, `mirrored`, `translated`, `renamed` |
| `08_metadata_on_fold.py` | Metadata (`qty`, `on_fold`, `material`, `note`, `grainline`), fold edges, labels and table |
| `09_curve_corner_rounding.py` | Rounded corners between lines, parabolas and catenaries |
| `10_window_hole.py` | Holes/windows via `Piece.add_hole` (Piece contour and point polygon), cut offset inward |
| `11_darts.py` | Darts via `BuildResult.add_dart` (fraction, distance + explicit apex) |
| `12_seam_matching.py` | Seam matching, mismatch report and suggested matching notches |
| `13_units_cm.py` | Project units `cm` (inputs, summary, SVG labels, table, calibration square) |
| `14_print_tiled.py` | Tiled A4 printing with registration marks and PDF (`save_tiled`, `save_pdf`) |
| `15_dxf_export.py` | DXF export with layers (`save_dxf`) |
| `16_fabric_layout.py` | Fabric strip layout on a 150 cm roll with consumption estimate |
| `17_overview_csv_json.py` | Overview table, fabric consumption, CSV and JSON export |
| `18_parameters.py` | Global and piece-local variables (`evaluate_variables(..., base=...)`), evaluated expressions, parametric panel |
| `19_in_memory_exports.py` | In-memory SVG / tiled page / DXF / overview CSV-JSON / fabric SVG strings (`to_svg`, `render_tiled_pages`, `to_dxf`, `to_csv_string`, `to_json_string`, `to_svg_string`) |
| `20_piece_spec.py` | JSON piece spec round trip across units, operations and annotations (`to_spec`, `Piece.from_spec`, `build_from_spec`) |
| `21_manual_layouts.py` | Manual `Sheet` placements (rotation/mirror, tiled pages), manual `FabricPlacement` / `from_placements`, and quantity / grainline lock options |
