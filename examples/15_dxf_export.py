"""DXF export for laser cutting / plotters / CAM.

Run: uv run python examples/15_dxf_export.py

The sheet layout is exported to an ASCII DXF R12 file with layers:
CUT, STITCH, NOTCH, FOLD, DART and LABEL. Coordinates are converted to the
project unit (mm/cm/inch) and to the CAD y-up convention.
"""

from pathlib import Path

from myog_patterns import Piece, Sheet

OUTPUT = Path(__file__).with_name("output") / "15_export.dxf"

if __name__ == "__main__":
    sheet = Sheet(title="DXF export example")

    panel = (
        Piece("panel", label="Panel with hole and dart")
        .start((30, 0))
        .line_to((180, 0), allowance=10, notches=[0.5])
        .line_to((180, 110), allowance=10, corner_radius=15)
        .line_to((30, 110), allowance=10, corner_radius=15)
        .close(allowance=10)
    )
    panel.add_hole([(80, 35), (130, 35), (130, 70), (80, 70)], allowance=5, label="window")
    result = sheet.add(panel)
    result.add_dart(0, at=0.5, width=20, depth=35, label="top dart")

    sheet.add(
        Piece("strap", label="Strap", grainline="horizontal")
        .start((0, 0))
        .line_to((90, 0), allowance=5, notches=[0.25, 0.75])
        .line_to((90, 20), allowance=5)
        .line_to((0, 20), allowance=5)
        .close(allowance=5)
    )

    path = sheet.save_dxf(OUTPUT)
    print(f"Saved DXF: {path}")
    print("Layers: CUT, STITCH, NOTCH, FOLD, DART, LABEL")
