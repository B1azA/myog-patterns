"""Rounded corners by radius only: convex pouch and a concave notch.

Run: uv run python examples/03_rounded_corners.py
"""

from pathlib import Path

from myog_patterns import Piece, Sheet

OUTPUT = Path(__file__).with_name("output") / "03_rounded_corners.svg"

# --- Pouch: all four convex corners rounded with R=20 ----------------------
A = (0, 0)
B = (120, 0)
C = (120, 80)
D = (0, 80)

pouch = (
    Piece("pouch", label="Rounded pouch")
    # corner at the start point: needs its own allowance
    .start(A, corner_radius=20, corner_allowance=10)
    # corners at B, C, D inherit corner_allowance from the incoming edge (10 mm)
    .line_to(B, allowance=10, corner_radius=20)
    .line_to(C, allowance=10, corner_radius=20)
    .line_to(D, allowance=10, corner_radius=20)
    .close(allowance=10)
)

# --- L-shape: concave (reflex) corner rounded with R=8 ---------------------
P = (0, 0)
Q = (40, 0)
R = (40, 20)
S = (20, 20)    # the notch corner at S is rounded
T = (20, 40)
U = (0, 40)

notched = (
    Piece("notched", label="Notched corner")
    .start(P)
    .line_to(Q, allowance=5)
    .line_to(R, allowance=5)
    # corner_allowance not given -> inherits 5 mm from the incoming edge;
    # the cut arc of this concave corner then has radius 8 - 5 = 3 mm
    .line_to(S, allowance=5, corner_radius=8)
    .line_to(T, allowance=5)
    .line_to(U, allowance=5)
    .close(allowance=5)
)

if __name__ == "__main__":
    sheet = Sheet(columns=2, gap=24, title="Rounded corners by radius")
    sheet.add(pouch)
    sheet.add(notched)
    print(f"Saved: {sheet.save(OUTPUT)}")
