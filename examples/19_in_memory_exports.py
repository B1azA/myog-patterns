"""In-memory export strings: render SVG, tiled pages, DXF, overview and fabric without files.

Run: uv run python examples/19_in_memory_exports.py
"""

from pathlib import Path

from myog_patterns import Piece, Sheet, using_units

OUTPUT_DIR = Path(__file__).with_name("output")
SHEET_SVG = OUTPUT_DIR / "19_in_memory_sheet.svg"
TILED_SVG = OUTPUT_DIR / "19_in_memory_page_001.svg"
DXF_PATH = OUTPUT_DIR / "19_in_memory.dxf"
CSV_PATH = OUTPUT_DIR / "19_in_memory_overview.csv"
JSON_PATH = OUTPUT_DIR / "19_in_memory_overview.json"
FABRIC_SVG = OUTPUT_DIR / "19_in_memory_fabric.svg"

if __name__ == "__main__":
    with using_units("cm"):
        sheet = Sheet(columns=2, title="In-memory exports", show_edge_labels=True)

        panel = (
            Piece("panel", label="Panel", qty=1, material="silnylon")
            .start((0, 0))
            .line_to((22, 0), allowance=1, notches=[0.5])
            .line_to((22, 16), allowance=1, corner_radius=3)
            .line_to((0, 16), allowance=1, corner_radius=3)
            .close(allowance=1)
        )
        pocket = (
            Piece("pocket", label="Pocket", qty=2, material="silnylon")
            .start((0, 0))
            .line_to((12, 0), allowance=1)
            .line_to((12, 9), allowance=1)
            .line_to((0, 9), allowance=1)
            .close(allowance=1)
        )
        result = sheet.add(panel)
        sheet.add(pocket)
        print(result.summary())

        # Whole sheet SVG string; sheet.save(path) writes the same content
        svg = sheet.to_svg()
        assert "<svg" in svg
        SHEET_SVG.parent.mkdir(parents=True, exist_ok=True)
        SHEET_SVG.write_text(svg, encoding="utf-8")
        print(f"\nSheet SVG: {len(svg)} chars")

        # Tiled A4 pages as SVG strings with page dimensions (no files, no PDF deps)
        pages = sheet.render_tiled_pages(page="A4")
        assert pages and all(page.svg for page in pages)
        first = pages[0]
        TILED_SVG.write_text(first.svg, encoding="utf-8")
        print(f"Tiled pages: {len(pages)} x {first.page_width:.1f} x {first.page_height:.1f} mm, "
              f"first SVG {len(first.svg)} chars")

        # DXF R12 string in millimetres; sheet.save_dxf(path, ...) writes the same content
        dxf = sheet.to_dxf(units="mm")
        assert "SECTION" in dxf and "CUT" in dxf
        DXF_PATH.write_text(dxf, encoding="utf-8")
        print(f"DXF: {len(dxf)} chars")

        # Overview CSV / JSON strings with fabric consumption
        overview = sheet.overview(fabric_width=150, fabric_spacing=1.0)
        csv_text = overview.to_csv_string()
        json_text = overview.to_json_string()
        assert "\r\n" in csv_text and json_text.lstrip().startswith("{")
        CSV_PATH.write_text(csv_text, encoding="utf-8", newline="")
        JSON_PATH.write_text(json_text, encoding="utf-8")
        print(f"Overview CSV: {len(csv_text)} chars, JSON: {len(json_text)} chars")

        # Fabric layout SVG string (save_svg writes the same content with the same title)
        fabric = sheet.fabric_layout(150, spacing=1.0)
        fabric_svg = fabric.to_svg_string(title="Fabric 150 cm")
        assert "<svg" in fabric_svg
        FABRIC_SVG.write_text(fabric_svg, encoding="utf-8")
        print(f"Fabric SVG: {len(fabric_svg)} chars")

        print(f"\nWrote outputs to: {OUTPUT_DIR}")
