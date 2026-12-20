"""Laying pieces out on a fabric roll of a given width and estimating consumption.

Run: uv run python examples/16_fabric_layout.py
"""

from pathlib import Path

from myog_patterns import Piece, layout_fabric, using_units

OUTPUT = Path(__file__).with_name("output") / "16_fabric_layout.svg"

if __name__ == "__main__":
    with using_units("cm"):
        panel = (
            Piece("panel", label="Panel")
            .start((0, 0))
            .line_to((28, 0), allowance=1)
            .line_to((28, 20), allowance=1, corner_radius=4)
            .line_to((0, 20), allowance=1, corner_radius=4)
            .close(allowance=1)
        )
        pocket = (
            Piece("pocket", label="Pocket")
            .start((0, 0))
            .line_to((18, 0), allowance=1)
            .line_to((18, 14), allowance=1)
            .line_to((0, 14), allowance=1)
            .close(allowance=1)
        )
        strap = (
            Piece("strap", label="Strap")
            .start((0, 0))
            .line_to((45, 0), allowance=0.5)
            .line_to((45, 4), allowance=0.5)
            .line_to((0, 4), allowance=0.5)
            .close(allowance=0.5)
        )

        # Fabric roll 150 cm wide, 1 cm clearance, pieces may be rotated by 90 degrees
        fabric = layout_fabric([panel, pocket, strap], 150, spacing=1.0, allow_rotation=True)
        print(fabric.summary())
        print(f"\nSaved: {fabric.save_svg(OUTPUT, title='Fabric 150 cm')}")
