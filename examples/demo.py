"""Demo script for the myog_patterns pattern library.

Run with:  uv run python examples/demo.py

Builds four example pieces and writes them to demo.svg:
  1. bag panel   - line, parabola, line, rounded corner, closing line
  2. flap        - smooth biarc between two straight sections
  3. pouch       - rectangle with all four corners rounded by radius
  4. arch        - single circular arc tangent to the incoming line
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from myog_patterns import Piece, Sheet

OUTPUT_SVG = Path(__file__).resolve().parents[1] / "demo.svg"


def build_panel() -> Piece:
    # A(30,0) -> B(180,0): line, allowance 0
    # B -> C(180,110): parabola bulging outward by 10 mm, allowance 10
    # C -> corner (30,110): line, allowance 0, corner rounded with R=30
    # corner -> A: closing line, allowance 10
    return (
        Piece("bag_panel", label="Bag panel")
        .start((30, 0))
        .line_to((180, 0), allowance=0)
        .parabola_to((180, 110), sag=10, allowance=10)
        .line_to((30, 110), allowance=0, corner_radius=30, corner_allowance=10)
        .close(allowance=10)
    )


def build_flap() -> Piece:
    # Biarc joins (90,60) and (130,30): it continues the incoming horizontal line
    # (start tangent to the right) and arrives tangent to the outgoing vertical
    # line at (130,30) (end tangent pointing up).
    return (
        Piece("flap", label="Flap with biarc")
        .start((0, 60))
        .line_to((90, 60), allowance=10)
        .biarc_to((130, 30), allowance=10)
        .line_to((130, 0), allowance=10)
        .close(allowance=10)
    )


def build_pouch() -> Piece:
    # All four corners are sharp vertices that get rounded with radius 20 mm.
    # The corner at the start point is rounded via start(corner_radius=...).
    return (
        Piece("pouch", label="Rounded pouch")
        .start((0, 0), corner_radius=20, corner_allowance=10)
        .line_to((120, 0), allowance=10, corner_radius=20)
        .line_to((120, 80), allowance=10, corner_radius=20)
        .line_to((0, 80), allowance=10, corner_radius=20)
        .close(allowance=10)
    )


def build_arch() -> Piece:
    # One circular arc tangent to the incoming line (R solved automatically = 30 mm).
    return (
        Piece("arch", label="Arch with tangent arc")
        .start((0, 0))
        .line_to((100, 0), allowance=0)
        .tangent_arc_to((130, 30), allowance=10)
        .line_to((130, 70), allowance=10)
        .close(allowance=10)
    )


def main() -> None:
    panel = build_panel()
    flap = build_flap()
    pouch = build_pouch()
    arch = build_arch()

    # ---- self checks -------------------------------------------------------
    panel_result = panel.build()
    fillet = next(edge for edge in panel_result.edges if edge.kind == "fillet_arc")
    assert abs(fillet.info["radius"] - 30.0) < 1e-6
    assert np.allclose(fillet.info["center"], (60.0, 80.0), atol=1e-6)
    assert abs(fillet.info["sweep_deg"] - 90.0) < 1e-6
    # line -> fillet arc and fillet arc -> closing line must be smooth
    assert panel_result.joints[2].smooth and panel_result.joints[3].smooth

    flap_result = flap.build()
    biarc = next(edge for edge in flap_result.edges if edge.kind == "biarc")
    assert flap_result.joints[0].smooth, "line -> biarc must be smooth"
    assert flap_result.joints[1].smooth, "biarc -> line must be smooth"
    assert abs(biarc.length - (biarc.info["radii"][0] * np.deg2rad(abs(biarc.info["sweeps_deg"][0]))
                               + biarc.info["radii"][1] * np.deg2rad(abs(biarc.info["sweeps_deg"][1])))) < 1e-6

    pouch_result = pouch.build()
    assert all(joint.smooth for joint in pouch_result.joints)
    low, high = pouch_result.bounds
    assert np.allclose(high - low, (140.0, 100.0), atol=1e-6), "rounded pouch cut size"

    arch_result = arch.build()
    tangent = next(edge for edge in arch_result.edges if edge.kind == "tangent_arc")
    assert abs(tangent.info["radius"] - 30.0) < 1e-6
    assert arch_result.joints[0].smooth and arch_result.joints[1].smooth

    # ---- report and render -------------------------------------------------
    sheet = Sheet(margin=15, gap=22, columns=2, title="myog-patterns demo sheet - units mm")
    for piece in (panel, flap, pouch, arch):
        result = sheet.add(piece)
        print(result.summary())
        print()

    path = sheet.save(OUTPUT_SVG)
    print(f"Saved SVG sheet: {path}")


if __name__ == "__main__":
    main()
