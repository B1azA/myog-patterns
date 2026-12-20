"""Smooth transitions: a single tangent arc and a two-arc biarc.

Run: uv run python examples/06_smooth_transitions.py
"""

from pathlib import Path

from myog_patterns import Piece, Sheet

OUTPUT = Path(__file__).with_name("output") / "06_smooth_transitions.svg"

# --- Arch: one circular arc tangent to the incoming line -------------------
A1 = (0, 0)
B1 = (100, 0)      # arc starts here, tangent to the horizontal line
C1 = (130, 30)     # arc ends here (solved radius is 30 mm)
D1 = (130, 70)

arch = (
    Piece("arch", label="Tangent arc")
    .start(A1)
    .line_to(B1, allowance=0)
    # leaves B1 horizontally and arrives at C1 heading straight down
    .tangent_arc_to(C1, allowance=10)
    .line_to(D1, allowance=10)
    .close(allowance=10)
)

# --- Flap: two arcs that stay tangent to both neighbouring lines -----------
A2 = (0, 60)
B2 = (90, 60)      # biarc starts here, continuing the horizontal line
C2 = (130, 30)     # biarc ends here, continuing the vertical line up to D2
D2 = (130, 0)

flap = (
    Piece("flap", label="Biarc flap")
    .start(A2)
    .line_to(B2, allowance=10)
    # continues the tangent of the horizontal line and arrives tangent to the vertical line;
    # split (0..1) shifts the joint between the two arcs
    .biarc_to(C2, allowance=10, split=0.5)
    .line_to(D2, allowance=10)
    .close(allowance=10)
)

if __name__ == "__main__":
    sheet = Sheet(columns=2, gap=22, title="Tangent arc and biarc")
    for piece in (arch, flap):
        result = sheet.add(piece)
        print(result.summary())
        print()
    print(f"Saved: {sheet.save(OUTPUT)}")
