"""Overview demo: four pieces showing the basic connection types.

Run with:  uv run python examples/demo.py

Writes examples/output/demo.svg and prints a short report for each piece.
"""

from pathlib import Path

from myog_patterns import Piece, Sheet

OUTPUT_SVG = Path(__file__).with_name("output") / "demo.svg"


def build_panel() -> Piece:
    # A(30,0) -> B(180,0): line, allowance 0
    # B -> C(180,110): parabola bulging outward by 10 mm, allowance 10
    # C -> corner (30,110): line, allowance 0, corner rounded with R=30
    # corner -> A: closing line, allowance 10
    A = (30, 0)
    B = (180, 0)
    C = (180, 110)
    D = (30, 110)
    return (
        Piece("bag_panel", label="Bag panel")
        .start(A)
        .line_to(B, allowance=0)
        .parabola_to(C, sag=10, allowance=10)
        .line_to(D, allowance=0, corner_radius=30, corner_allowance=10)
        .close(allowance=10)
    )


def build_flap() -> Piece:
    # Biarc joins (90,60) and (130,30): it continues the incoming horizontal line
    # and arrives tangent to the outgoing vertical line at (130,30).
    A = (0, 60)
    B = (90, 60)
    C = (130, 30)
    D = (130, 0)
    return (
        Piece("flap", label="Flap with biarc")
        .start(A)
        .line_to(B, allowance=10)
        .biarc_to(C, allowance=10)
        .line_to(D, allowance=10)
        .close(allowance=10)
    )


def build_pouch() -> Piece:
    # All four corners are sharp vertices rounded with radius 20 mm.
    A = (0, 0)
    B = (120, 0)
    C = (120, 80)
    D = (0, 80)
    return (
        Piece("pouch", label="Rounded pouch")
        .start(A, corner_radius=20, corner_allowance=10)
        .line_to(B, allowance=10, corner_radius=20)
        .line_to(C, allowance=10, corner_radius=20)
        .line_to(D, allowance=10, corner_radius=20)
        .close(allowance=10)
    )


def build_arch() -> Piece:
    # One circular arc tangent to the incoming line (radius solved automatically = 30 mm).
    A = (0, 0)
    B = (100, 0)
    C = (130, 30)
    D = (130, 70)
    return (
        Piece("arch", label="Arch with tangent arc")
        .start(A)
        .line_to(B, allowance=0)
        .tangent_arc_to(C, allowance=10)
        .line_to(D, allowance=10)
        .close(allowance=10)
    )


def main() -> None:
    sheet = Sheet(margin=15, gap=22, columns=2, title="myog-patterns demo sheet - units mm")
    for piece in (build_panel(), build_flap(), build_pouch(), build_arch()):
        result = sheet.add(piece)
        print(result.summary())
        print()
    print(f"Saved SVG sheet: {sheet.save(OUTPUT_SVG)}")


if __name__ == "__main__":
    main()
