"""Piece metadata, fold edge, grainline, edge labels and the length table.

Run: uv run python examples/08_metadata_on_fold.py
"""

from pathlib import Path

from myog_patterns import Piece, Sheet

OUTPUT = Path(__file__).with_name("output") / "08_metadata_on_fold.svg"

# --- Half pouch cut on the fold --------------------------------------------
# The closing edge lies on the fold line and is flagged with fold=True.
A = (0, 0)        # top of the fold
B = (55, 0)       # top-right corner (rounded)
C = (55, 75)      # bottom-right corner (rounded)
D = (0, 75)       # bottom of the fold

pouch_half = (
    Piece(
        "pouch_half",
        label="Pouch half (fold)",
        qty=1,
        on_fold=True,
        material="silnylon",
        note="Cut 1x on fold",
        grainline="vertical",
    )
    .start(A)
    .line_to(B, allowance=10, notches=[0.5])
    .line_to(C, allowance=10, corner_radius=15)
    .line_to(D, allowance=10)
    # fold edge: no seam allowance, drawn as a dash-dot line on the sheet
    .close(allowance=0, fold=True)
)

# --- Simple strap, cut twice -----------------------------------------------
P = (0, 0)
Q = (90, 0)
R = (90, 22)
S = (0, 22)

strap = (
    Piece("strap", label="Strap", qty=2, material="webbing", note="Bar tack both ends", grainline="horizontal")
    .start(P)
    .line_to(Q, allowance=8, notches=[0.25, 0.75])
    .line_to(R, allowance=8)
    .line_to(S, allowance=8)
    .close(allowance=8)
)

if __name__ == "__main__":
    sheet = Sheet(
        columns=2,
        gap=24,
        title="Metadata, fold edge and grainline",
        show_edge_labels=True,
        show_length_table=True,
    )
    for piece in (pouch_half, strap):
        result = sheet.add(piece)
        print(result.summary())
        print()
    print(f"Saved: {sheet.save(OUTPUT)}")
