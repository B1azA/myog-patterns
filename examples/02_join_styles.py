"""The same square with three cut-line corner styles: miter, bevel and round.

Run: uv run python examples/02_join_styles.py
"""

from pathlib import Path

from myog_patterns import Piece, Sheet

OUTPUT = Path(__file__).with_name("output") / "02_join_styles.svg"

A = (0, 0)
B = (100, 0)
C = (100, 100)
D = (0, 100)
SEAM = 10


def square(name: str, style: str) -> Piece:
    return (
        Piece(name, label=f"Square: {style}", join_style=style)
        .start(A)
        .line_to(B, allowance=SEAM)
        .line_to(C, allowance=SEAM)
        .line_to(D, allowance=SEAM)
        .close(allowance=SEAM)
    )


def step_example() -> Piece:
    # Different allowances on neighbouring edges (0 mm and 10 mm) create
    # a straight step between the two offset ends at the corner.
    P = (0, 0)
    Q = (80, 0)
    R = (80, 60)
    S = (0, 60)
    return (
        Piece("allowance_step", label="Allowance step 0 -> 10 mm")
        .start(P)
        .line_to(Q, allowance=0)
        .line_to(R, allowance=10)
        .line_to(S, allowance=10)
        .close(allowance=10)
    )


def main() -> None:
    sheet = Sheet(columns=2, gap=20, title="Cut-line join styles")
    sheet.add(square("square_miter", "miter"))   # sharp offset corner, limited by miter_limit
    sheet.add(square("square_bevel", "bevel"))   # corner cut off by a straight segment
    sheet.add(square("square_round", "round"))   # convex corners rounded with radius = allowance
    sheet.add(step_example())
    print(f"Saved: {sheet.save(OUTPUT)}")


if __name__ == "__main__":
    main()
