"""Seam matching: compare edge lengths and suggest matching notches.

Run: uv run python examples/12_seam_matching.py
"""

from pathlib import Path

from myog_patterns import Piece, Sheet

OUTPUT = Path(__file__).with_name("output") / "12_seam_matching.svg"

# --- Two pieces whose top edges should be sewn together ----------------------
A = (0, 0)
B = (140, 0)
C = (140, 100)
D = (0, 100)

body = (
    Piece("body", label="Body")
    .start(A)
    .line_to(B, allowance=10, label="top")
    .line_to(C, allowance=10, label="side")
    .line_to(D, allowance=10, label="bottom")
    .close(allowance=10)
).build()

# The flap is 0.4 mm narrower -> still a matching seam within a 0.5 mm tolerance
P = (0, 0)
Q = (139.6, 0)
R = (139.6, 70)
S = (0, 70)

flap = (
    Piece("flap", label="Flap")
    .start(P)
    .line_to(Q, allowance=10, label="top")
    .line_to(R, allowance=10, label="side")
    .line_to(S, allowance=10, label="bottom")
    .close(allowance=10)
).build()

if __name__ == "__main__":
    # 1) Compare the whole top edges of both pieces (body edge 0 vs flap edge 0)
    match = body.match_seam(0, flap, 0, tolerance=0.5)
    print(match.message)
    print(f"matched: {match.matched}, difference: {match.difference:+.2f} mm")

    # 2) Ask where to put notches so they line up when the seam is sewn;
    #    the suggested notches are placed at equal fractions of both seam parts
    suggestion = match.suggest_notches(fractions=(0.25, 0.5, 0.75), labels=("quarter", "middle", "three-quarter"))
    print(suggestion.describe())

    # 3) Add those notches to both pieces in one call
    body_marks, flap_marks = match.add_notches(
        fractions=(0.25, 0.5, 0.75), labels=("quarter", "middle", "three-quarter")
    )
    print(f"added {len(body_marks)} notches to body, {len(flap_marks)} to flap")

    # 4) A mismatching comparison: body side (100 mm) vs only 70% of the flap side (70 mm).
    #    By default match_seams() emits a SeamMismatchWarning; warn=False silences it here.
    mismatch = body.match_seam(1, flap, 1, other_start=0.0, other_end=0.7, tolerance=0.5, warn=False)
    print(mismatch.message)

    # 5) Compare parts of edges as well (fractions of each edge's stitch length)
    part_match = body.match_seam(0, flap, 0, start=0.0, end=0.5, other_start=0.0, other_end=0.5, tolerance=0.5)
    print(part_match.message)

    sheet = Sheet(columns=2, gap=22, title="Seam matching with suggested notches")
    sheet.add(body)
    sheet.add(flap)
    print(f"\nSaved: {sheet.save(OUTPUT)}")
