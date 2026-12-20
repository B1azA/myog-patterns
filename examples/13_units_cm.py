"""Project units: the same kind of panel written and displayed in centimetres.

Run: uv run python examples/13_units_cm.py

`using_units("cm")` temporarily sets the project unit (use set_units("cm") for a
permanent project-wide setting). Coordinates, allowances, sag, radii and notch
distances are then entered in centimetres and all text output (summary, SVG
labels, length table, calibration square) is shown in centimetres.
"""

from pathlib import Path

from myog_patterns import Notch, Piece, Sheet, using_units

OUTPUT = Path(__file__).with_name("output") / "13_units_cm.svg"

if __name__ == "__main__":
    with using_units("cm"):
        A = (3, 0)
        B = (18, 0)
        C = (18, 11)
        D = (3, 11)

        panel = (
            Piece("bag_panel", label="Bag panel (cm)", qty=2, material="silnylon")
            .start(A)
            .line_to(B, allowance=0, notches=[0.5, Notch(distance=3, label="strap")])
            .parabola_to(C, sag=1, allowance=1)
            .line_to(D, allowance=0, corner_radius=3, corner_allowance=1)
            .close(allowance=1)
        )

        sheet = Sheet(title="Units: centimetres", show_edge_labels=True, show_length_table=True)
        result = sheet.add(panel)
        print(result.summary())
        print(f"\nSaved: {sheet.save(OUTPUT)}")
