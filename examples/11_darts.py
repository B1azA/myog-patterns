"""Darts: wedge-shaped tucks marked from an edge to an apex inside the piece.

Run: uv run python examples/11_darts.py
"""

from pathlib import Path

from myog_patterns import Piece, Sheet

OUTPUT = Path(__file__).with_name("output") / "11_darts.svg"

A = (0, 0)
B = (160, 0)
C = (160, 120)
D = (0, 120)

cover = (
    Piece("cover", label="Cover with darts", grainline="vertical")
    .start(A, corner_radius=12, corner_allowance=10)
    .line_to(B, allowance=10, corner_radius=12)
    .line_to(C, allowance=10, corner_radius=12)
    .line_to(D, allowance=10, corner_radius=12)
    .close(allowance=10)
)

if __name__ == "__main__":
    result = cover.build()

    # Dart on the top edge (edge 0): opening 24 mm wide, 45 mm deep
    result.add_dart(edge=0, at=0.5, width=24, depth=45, label="top dart")

    # Dart on the right edge (edge 2): opening 16 mm wide, 28 mm deep
    result.add_dart(edge=2, at=0.5, width=16, depth=28, label="side dart")

    # Dart on the bottom edge (edge 4), placed by distance and explicit apex point
    result.add_dart(edge=4, distance=40, width=14, apex=(96, 78), label="apex dart")

    print(result.summary())

    sheet = Sheet(columns=1, title="Darts", show_edge_labels=True)
    sheet.add(result)
    print(f"\nSaved: {sheet.save(OUTPUT)}")
