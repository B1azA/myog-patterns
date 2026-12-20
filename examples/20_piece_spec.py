"""Piece spec: JSON round trip across units and full rebuild with operations/annotations.

Run: uv run python examples/20_piece_spec.py
"""

import json
from pathlib import Path

from myog_patterns import Notch, Piece, Sheet, build_from_spec, using_units

OUTPUT = Path(__file__).with_name("output") / "20_piece_spec.svg"

if __name__ == "__main__":
    with using_units("cm"):
        panel = (
            Piece(
                "panel",
                label="Spec panel",
                qty="Two panels",
                quantity=2,
                material="silnylon",
                grainline="vertical",
            )
            .start((0, 0))
            .line_to((30, 0), allowance=1, notches=[0.5, Notch(distance=5, label="strap")])
            .line_to((30, 20), allowance=1, corner_radius=3)
            .line_to((0, 20), allowance=1, corner_radius=3)
            .close(allowance=1)
        )
        panel.add_hole([(4, 4), (8, 4), (8, 8), (4, 8)], allowance=0.3, label="window")
        spec = panel.to_spec()

    # All lengths in the spec are canonical millimetres, independent of units.
    assert spec["units"] == "mm"
    assert spec["points"]["B"] == [300.0, 0.0]
    assert spec["connections"][0]["allowance"] == 10.0
    assert spec["connections"][0]["notches"][1]["distance"] == 50.0
    assert spec["metadata"]["quantity"] == 2 and spec["metadata"]["qty"] == "Two panels"

    text = json.dumps(spec, indent=2)
    loaded = json.loads(text)
    print(f"Spec JSON: {len(text)} chars, format {loaded['format']} v{loaded['version']}")

    # Rebuild the builder under a different unit; values stay canonical mm.
    with using_units("inch"):
        rebuilt = Piece.from_spec(loaded)
        result = rebuilt.build()
        assert rebuilt.to_spec() == loaded
    print(f"Rebuilt panel: {result.label}, {result.quantity} copies, {len(result.holes)} hole")

    # Full spec: post-build operations (canonical mm / degrees) and annotations.
    full = json.loads(text)
    full["operations"] = [
        {"type": "add_notch", "edge": 0, "distance": 60, "label": "top"},
        {"type": "add_dart", "edge": 1, "at": 0.5, "width": 20, "depth": 30, "label": "side dart"},
        {"type": "rotate", "angle": 90, "origin": [0, 0]},
        {"type": "translate", "dx": 120, "dy": 40},
        {"type": "rename", "name": "panel_rotated", "label": "Spec panel (rebuilt)"},
    ]
    full["annotations"] = [
        {
            "text": "Lining cut 2x",
            "point": [20, 180],
            "size": 6,
            "rotation": 15,
            "anchor": "middle",
            "color": "#6a1b9a",
        },
        {"text": "Grain", "point": [-30, 80]},
    ]
    built = build_from_spec(full)
    print(
        f"Rebuilt full: {built.name}, {len(built.notches)} notch, "
        f"{len(built.darts)} dart, {len(built.annotations)} annotations"
    )

    with using_units("cm"):
        sheet = Sheet(title="Piece spec rebuild", show_edge_labels=True)
        sheet.add(built)
        print(f"\nSaved: {sheet.save(OUTPUT)}")
