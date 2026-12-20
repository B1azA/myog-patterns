"""Overview table of pieces and total fabric consumption, exported to CSV and JSON.

Run: uv run python examples/17_overview_csv_json.py
"""

import json
from pathlib import Path

from myog_patterns import Piece, Sheet, using_units

OUTPUT_DIR = Path(__file__).with_name("output")
CSV_PATH = OUTPUT_DIR / "17_overview.csv"
JSON_PATH = OUTPUT_DIR / "17_overview.json"

if __name__ == "__main__":
    with using_units("cm"):
        sheet = Sheet(title="Overview example")

        panel = (
            Piece("panel", label="Panel", qty=1, material="silnylon")
            .start((0, 0))
            .line_to((30, 0), allowance=1)
            .line_to((30, 22), allowance=1, corner_radius=4)
            .line_to((0, 22), allowance=1, corner_radius=4)
            .close(allowance=1)
        )
        panel.add_hole([(10, 7), (20, 7), (20, 15), (10, 15)], allowance=0.5, label="window")
        result = sheet.add(panel)
        result.add_dart(0, at=0.5, width=2, depth=4, label="top dart")

        sheet.add(
            Piece("pocket", label="Pocket", qty=2, material="silnylon")
            .start((0, 0))
            .line_to((18, 0), allowance=1)
            .line_to((18, 14), allowance=1)
            .line_to((0, 14), allowance=1)
            .close(allowance=1)
        )
        sheet.add(
            Piece("strap", label="Strap", qty=2, material="webbing")
            .start((0, 0))
            .line_to((45, 0), allowance=0.5)
            .line_to((45, 4), allowance=0.5)
            .line_to((0, 4), allowance=0.5)
            .close(allowance=0.5)
        )

        # Fabric roll 150 cm wide, 1 cm spacing; adds consumption and utilization
        overview = sheet.overview(fabric_width=150, fabric_spacing=1.0)
        print(overview.summary())
        print(f"\nSaved CSV:  {overview.save_csv(CSV_PATH)}")
        json_path = overview.save_json(JSON_PATH)
        print(f"Saved JSON: {json_path}")

        data = json.loads(json_path.read_text(encoding="utf-8"))
        print("JSON fabric:", data["fabric"]["width"], "x", data["fabric"]["length"], data["units"],
              f"utilization {data['fabric']['utilization'] * 100:.1f} %")
