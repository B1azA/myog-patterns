"""Manual sheet and fabric layouts, tiled pages, quantity and grainline lock.

Run: uv run python examples/21_manual_layouts.py
"""

from pathlib import Path

from myog_patterns import (
    FabricLayout,
    FabricPlacement,
    Piece,
    Sheet,
    layout_fabric,
    using_units,
)

OUTPUT_DIR = Path(__file__).with_name("output")
SHEET_SVG = OUTPUT_DIR / "21_manual_sheet.svg"
TILED_SVG = OUTPUT_DIR / "21_manual_tiled_page_001.svg"
MANUAL_FABRIC_SVG = OUTPUT_DIR / "21_manual_fabric.svg"
AUTO_FABRIC_SVG = OUTPUT_DIR / "21_fabric_auto.svg"

if __name__ == "__main__":
    with using_units("cm"):
        # --- Manual sheet placements with rotation and mirroring + tiling ---
        panel = (
            Piece("panel", label="Panel", qty=1, material="silnylon")
            .start((0, 0))
            .line_to((24, 0), allowance=1, notches=[0.5])
            .line_to((24, 16), allowance=1, corner_radius=3)
            .line_to((0, 16), allowance=1, corner_radius=3)
            .close(allowance=1)
        )
        pocket = (
            Piece("pocket", label="Pocket", quantity=2, material="silnylon")
            .start((0, 0))
            .line_to((14, 0), allowance=1)
            .line_to((14, 9), allowance=1, corner_radius=2)
            .line_to((0, 9), allowance=1, corner_radius=2)
            .close(allowance=1)
        )

        sheet = Sheet(title="Manual layout", show_edge_labels=True, show_length_table=True)
        sheet.add(panel, position=(2, 1))
        sheet.add(pocket, position=(30, 4), rotation=90, mirror=True)
        print(f"Manual sheet layout: {sheet.manual_layout}, {len(sheet.results)} pieces")
        print(f"Saved sheet: {sheet.save(SHEET_SVG)}")

        pages = sheet.render_tiled_pages(page="A4")
        first = pages[0]
        TILED_SVG.parent.mkdir(parents=True, exist_ok=True)
        TILED_SVG.write_text(first.svg, encoding="utf-8")
        print(
            f"Tiled pages: {len(pages)} x {first.page_width:.1f} x {first.page_height:.1f} mm, "
            f"first saved: {TILED_SVG}"
        )

        # --- Manual fabric placements: arbitrary rotation/mirror ---
        placements = [
            FabricPlacement(panel, x=2, y=3),
            FabricPlacement(pocket, x=30, y=5, rotation=180, mirror=True),
            FabricPlacement(panel, x=2, y=26, rotation=15, mirror=False),
        ]
        manual = FabricLayout.from_placements(100, placements, spacing=1.0)
        print("\n" + manual.summary())
        print(f"Saved manual fabric: {manual.save_svg(MANUAL_FABRIC_SVG, title='Manual fabric 100 cm')}")

        # --- Automatic fabric layout: quantity and grainline lock ---
        grain_panel = (
            Piece(
                "grain_panel",
                label="Grain panel",
                quantity=2,
                material="silnylon",
                grainline="vertical",
            )
            .start((0, 0))
            .line_to((60, 0), allowance=0)
            .line_to((60, 30), allowance=0)
            .line_to((0, 30), allowance=0)
            .close(allowance=0)
        )
        pocket_auto = (
            Piece("pocket_auto", label="Pocket", quantity=2, material="silnylon")
            .start((0, 0))
            .line_to((18, 0), allowance=0)
            .line_to((18, 12), allowance=0)
            .line_to((0, 12), allowance=0)
            .close(allowance=0)
        )

        try:
            layout_fabric([grain_panel, pocket_auto], 55)
        except ValueError as exc:
            print(f"\nGrainline lock: {exc}")

        auto = layout_fabric(
            [grain_panel, pocket_auto],
            55,
            spacing=1.0,
            lock_grainline=False,
            use_quantity=True,
        )
        single = layout_fabric(
            [grain_panel, pocket_auto],
            55,
            spacing=1.0,
            lock_grainline=False,
            use_quantity=False,
        )
        print(
            f"Auto layout: {len(auto.placements)} placements with quantity, "
            f"{len(single.placements)} without"
        )
        print(auto.summary())
        print(f"Saved auto fabric: {auto.save_svg(AUTO_FABRIC_SVG, title='Auto fabric 55 cm')}")
