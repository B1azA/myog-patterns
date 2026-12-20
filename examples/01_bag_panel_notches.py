"""Bag panel: line, parabola, rounded corner and notch marks.

Run: uv run python examples/01_bag_panel_notches.py
"""

from pathlib import Path

from myog_patterns import Notch, Piece, Sheet

OUTPUT = Path(__file__).with_name("output") / "01_bag_panel_notches.svg"

# Outline points (mm)
A = (30, 0)
B = (180, 0)
C = (180, 110)
D = (30, 110)

panel_piece = (
    Piece("bag_panel", label="Bag panel")
    .start(A)
    # Notches right in the connection: half of the edge, and 30 mm from its start
    .line_to(B, allowance=0, notches=[0.5, Notch(distance=30, label="strap")])
    # Parabolic bulge 10 mm outward, seam allowance 10 mm
    .parabola_to(C, sag=10, allowance=10)
    # Sharp corner at D rounded with R=30; the fillet arc gets allowance 10 mm
    .line_to(D, allowance=0, corner_radius=30, corner_allowance=10)
    # Straight line back to A (closes the piece), allowance 10 mm
    .close(allowance=10)
)

panel = panel_piece.build()

# Notches can also be added later on the built piece:
# edge 1 is the parabola, edge 2 the bottom line, edge 3 the fillet arc.
panel.add_notch(edge=1, at=0.5, label="mid-bulge")
panel.add_notch(edge=2, distance=20, label="bottom")

sheet = Sheet(title="Bag panel with notches")
sheet.add(panel)

print(panel.summary())
print(f"\nSaved: {sheet.save(OUTPUT)}")
