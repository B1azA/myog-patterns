"""Half pattern + mirror_join, plus translated / rotated / mirrored copies.

Run: uv run python examples/07_mirror_half_piece.py
"""

from pathlib import Path

from myog_patterns import Piece, Sheet

OUTPUT = Path(__file__).with_name("output") / "07_mirror_half_piece.svg"

# --- Half of a symmetric pouch ---------------------------------------------
# The outline starts and ends on the mirror line x = 0 and is NOT closed.
A = (0, 0)        # top centre, on the mirror line
B = (60, 0)       # top-right corner (rounded)
C = (60, 80)      # bottom-right corner (rounded)
D = (0, 80)       # bottom centre, on the mirror line

half = (
    Piece("pouch_half", label="Half pouch", offset_side="left")
    .start(A)
    .line_to(B, allowance=10, corner_radius=15, notches=[0.5])
    .line_to(C, allowance=10, corner_radius=15)
    .line_to(D, allowance=10)
    # no .close(): mirror_join() will close the full piece
)

# Mirror across x = 0 and join both halves into one closed piece.
full = half.mirror_join(axis="x", at=0).renamed("pouch_full", "Pouch (mirror_join)")

# Transforms return new independent BuildResult objects.
rotated = full.rotated(20, origin=(0, 40)).renamed("pouch_rotated", "Rotated 20 deg")
flipped = full.mirrored("y", at=0).translated(15, 0).renamed("pouch_flipped", "Mirrored + translated")

if __name__ == "__main__":
    sheet = Sheet(columns=3, gap=22, title="Symmetry: mirror_join and transforms", show_notches=True)
    for result in (full, rotated, flipped):
        sheet.add(result)
    print(full.summary())
    print(f"\nSaved: {sheet.save(OUTPUT)}")
