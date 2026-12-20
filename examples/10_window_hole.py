"""Holes and windows: a vinyl window and a handle opening in a panel.

Run: uv run python examples/10_window_hole.py
"""

from pathlib import Path

from myog_patterns import Piece, Sheet

OUTPUT = Path(__file__).with_name("output") / "10_window_hole.svg"

# --- Outer panel ------------------------------------------------------------
A = (0, 0)
B = (200, 0)
C = (200, 120)
D = (0, 120)

panel = (
    Piece("panel_hole", label="Panel with window and handle")
    .start(A)
    .line_to(B, allowance=10, corner_radius=15)
    .line_to(C, allowance=10, corner_radius=15)
    .line_to(D, allowance=10, corner_radius=15)
    .close(allowance=10)
)

# --- Window: a closed Piece used as hole contour (supports radii, notches) ----
W1 = (60, 35)
W2 = (140, 35)
W3 = (140, 85)
W4 = (60, 85)

window = (
    Piece("window", label="Vinyl window")
    .start(W1)
    .line_to(W2, allowance=6, notches=[0.25, 0.5, 0.75])
    .line_to(W3, allowance=6, corner_radius=12)
    .line_to(W4, allowance=6, corner_radius=12)
    .close(allowance=6)
)
# the cut line of a hole is offset INWARD (into the hole): 6 mm allowance
# makes the cut opening smaller than the stitch line
panel.add_hole(window, label="window")

# --- Handle: a simple point-list polygon (allowance override = 3 mm) ----------
H1 = (18, 92)
H2 = (38, 92)
H3 = (38, 106)
H4 = (18, 106)
panel.add_hole([H1, H2, H3, H4], allowance=3, label="handle")

if __name__ == "__main__":
    sheet = Sheet(
        columns=1,
        title="Holes and windows (cut offset inward)",
        show_edge_labels=True,
        show_length_table=True,
    )
    result = sheet.add(panel)
    print(result.summary())
    print(f"\nSaved: {sheet.save(OUTPUT)}")
