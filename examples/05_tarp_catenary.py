"""Cat-cut tarp: catenary edges (physically accurate hanging-chain curve).

Run: uv run python examples/05_tarp_catenary.py
"""

from pathlib import Path

from myog_patterns import Notch, Piece, Sheet

OUTPUT = Path(__file__).with_name("output") / "05_tarp_catenary.svg"

A = (0, 0)        # top-left corner
B = (300, 0)      # top-right corner
C = (300, 200)    # bottom-right corner
D = (0, 200)      # bottom-left corner

TARP_SAG = -12    # negative = curve bends inward (towards the centre), a classic cat cut
SEAM = 10

tarp = (
    Piece("cat_tarp", label="Cat-cut tarp 300 x 200", qty=1, material="silnylon")
    .start(A)
    # each 300 mm edge is 12 mm shorter in the middle than a straight line
    .catenary_to(B, sag=TARP_SAG, allowance=SEAM, label="top", notches=[0.5])
    .catenary_to(C, sag=TARP_SAG, allowance=SEAM, label="right", notches=[0.5, Notch(distance=50, label="tie-out")])
    .catenary_to(D, sag=TARP_SAG, allowance=SEAM, label="bottom", notches=[0.5])
    .catenary_to(A, sag=TARP_SAG, allowance=SEAM, label="left", notches=[0.5])
)

sheet = Sheet(
    title="Cat-cut tarp (catenary edges, sag 12 mm inward)",
    columns=1,
    show_edge_labels=True,
    show_length_table=True,
)

if __name__ == "__main__":
    result = sheet.add(tarp)
    print(result.summary())
    print(f"\nSaved: {sheet.save(OUTPUT)}")
