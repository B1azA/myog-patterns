"""Open piece (no close): cut line offset on the chosen side.

Run: uv run python examples/04_open_strip.py
"""

from pathlib import Path

from myog_patterns import Notch, Piece, Sheet

OUTPUT = Path(__file__).with_name("output") / "04_open_strip.svg"

A = (0, 0)
B = (70, 0)     # end of the straight line
C = (150, 0)    # end of the parabola (it bulges 8 mm to the right of travel)
D = (175, 25)   # end of the last straight line

strip_right = (
    Piece("strip_right", label="Open strip (offset right)", offset_side="right", join_style="round")
    .start(A)
    .line_to(B, allowance=5, notches=[0.5])
    .parabola_to(C, sag=-8, allowance=5, notches=[Notch(distance=25, label="pocket")])
    .line_to(D, allowance=2)
    # no .close(): the piece stays open
)

# The same geometry offset to the other side of the stitch line
strip_left = (
    Piece("strip_left", label="Open strip (offset left)", offset_side="left")
    .start(A)
    .line_to(B, allowance=5)
    .parabola_to(C, sag=-8, allowance=5)
    .line_to(D, allowance=2)
)

if __name__ == "__main__":
    sheet = Sheet(columns=1, gap=18, title="Open pieces: offset_side left / right")
    sheet.add(strip_right)
    sheet.add(strip_left)
    print(f"Saved: {sheet.save(OUTPUT)}")
