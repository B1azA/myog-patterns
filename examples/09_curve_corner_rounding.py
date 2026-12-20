"""Rounded corners between curves (line-curve and curve-curve).

Run: uv run python examples/09_curve_corner_rounding.py
"""

from pathlib import Path

from myog_patterns import Piece, Sheet

OUTPUT = Path(__file__).with_name("output") / "09_curve_corner_rounding.svg"

# --- Panel: line -> parabola and parabola -> line corners rounded -----------
A = (0, 0)
B = (120, 0)
C = (120, 80)
D = (0, 80)

panel = (
    Piece("rounded_panel", label="Panel with curve corners")
    # corner at A (closing line -> first line), R=15
    .start(A, corner_radius=15, corner_allowance=10)
    # corner at B between line and parabola, R=20
    .line_to(B, allowance=10, corner_radius=20)
    # corner at C between parabola and line, R=25
    .parabola_to(C, sag=10, allowance=10, corner_radius=25)
    # corner at D between two lines, R=15
    .line_to(D, allowance=10, corner_radius=15)
    .close(allowance=10)
)

# --- Parabola + catenary: two curved edges with rounded corners ---------------
P = (0, 0)
Q = (100, 0)
R = (100, 60)
S = (0, 60)

curved = (
    Piece("curve_to_curve", label="Parabola + catenary corners")
    .start(P, corner_radius=12, corner_allowance=8)
    .line_to(Q, allowance=8, corner_radius=14)
    # corner at R is parabola -> catenary
    .parabola_to(R, sag=8, allowance=8, corner_radius=12)
    .catenary_to(S, sag=8, allowance=8, corner_radius=14)
    .close(allowance=8)
)

if __name__ == "__main__":
    sheet = Sheet(columns=2, gap=22, title="Corner rounding on curves")
    for piece in (panel, curved):
        result = sheet.add(piece)
        print(result.summary())
        print()
    print(f"Saved: {sheet.save(OUTPUT)}")
