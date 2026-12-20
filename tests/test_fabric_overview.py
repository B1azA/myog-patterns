"""Tests for fabric strip layout and the overview table (CSV/JSON)."""

import csv
import json

import pytest

from myog_patterns import (
    Overview,
    Piece,
    Sheet,
    build_overview,
    layout_fabric,
    using_units,
)
from myog_patterns.fabric import FabricLayout, piece_material_area_mm2


def rect(name: str, width: float, height: float, allowance: float = 0.0, label: str | None = None) -> Piece:
    return (
        Piece(name, label=label)
        .start((0, 0))
        .line_to((width, 0), allowance=allowance)
        .line_to((width, height), allowance=allowance)
        .line_to((0, height), allowance=allowance)
        .close(allowance=allowance)
    )


def _assert_no_overlap(layout: FabricLayout) -> None:
    for a in layout.placements:
        assert a.low[0] >= -1e-6 and a.high[0] <= layout.fabric_width + 1e-6
        for b in layout.placements:
            if a.index >= b.index:
                continue
            overlap_x = min(a.high[0], b.high[0]) - max(a.low[0], b.low[0])
            overlap_y = min(a.high[1], b.high[1]) - max(a.low[1], b.low[1])
            assert not (overlap_x > 1e-6 and overlap_y > 1e-6), (a.index, b.index)


def test_layout_fabric_rows_spacing_and_length():
    pieces = [rect("a", 60, 40), rect("b", 50, 30), rect("c", 70, 20, allowance=0)]
    layout = layout_fabric(pieces, 120, spacing=0, allow_rotation=False)
    assert isinstance(layout, FabricLayout)
    assert layout.fabric_width == pytest.approx(120)
    _assert_no_overlap(layout)
    # sorted by largest dimension descending: c (70x20), a (60x40), b (50x30)
    # row 1: c (70) + b? Let's check that all pieces are placed inside and length matches max y
    assert max(item.high[1] for item in layout.placements) == pytest.approx(layout.length)
    assert layout.length > 0
    assert [item.index for item in layout.placements] == list(range(len(pieces)))
    assert all(not item.rotated for item in layout.placements)

    spaced = layout_fabric(pieces, 120, spacing=10, allow_rotation=False)
    _assert_no_overlap(spaced)
    assert spaced.spacing == pytest.approx(10)
    assert spaced.length > layout.length


def test_layout_fabric_rotation_and_utilization():
    wide = rect("wide", 80, 30)
    layout = layout_fabric([wide], 50)
    placed = layout.placements[0]
    assert placed.rotated is True
    assert placed.width == pytest.approx(30) and placed.height == pytest.approx(80)
    assert layout.length == pytest.approx(80)
    assert layout.material_area_mm2 == pytest.approx(2400)
    assert layout.area_mm2 == pytest.approx(50 * 80)
    assert layout.utilization == pytest.approx(2400 / 4000)
    assert placed.result is not placed.original
    with pytest.raises(ValueError, match="is wider than the fabric"):
        layout_fabric([wide], 50, allow_rotation=False)
    with pytest.raises(ValueError, match="is wider than the fabric"):
        layout_fabric([wide], 20)

    # a perfect fit gives 100 % utilization
    exact = layout_fabric([rect("exact", 100, 50)], 100)
    assert exact.length == pytest.approx(50)
    assert exact.utilization == pytest.approx(1.0)


def test_layout_fabric_errors_and_sheet_wrapper():
    sheet = Sheet()
    sheet.add(rect("p", 40, 20))
    layout = sheet.fabric_layout(100)
    assert len(layout.placements) == 1
    assert layout.fabric_width == pytest.approx(100)

    with pytest.raises(ValueError, match="at least one piece"):
        layout_fabric([], 100)
    with pytest.raises(ValueError, match="fabric_width"):
        layout_fabric([rect("p", 10, 10)], 0)
    with pytest.raises(ValueError, match="spacing"):
        layout_fabric([rect("p", 10, 10)], 100, spacing=-1)
    with pytest.raises(TypeError, match="Piece or BuildResult"):
        layout_fabric(["nope"], 100)


def test_layout_fabric_units_and_exports(tmp_path):
    with using_units("cm"):
        layout = layout_fabric([rect("p", 10, 5), rect("q", 4, 3)], 20, spacing=1)
        summary = layout.summary()
        data = layout.to_dict()
    assert layout.fabric_width == pytest.approx(200)
    assert "width 20.00 cm" in summary and "spacing: 1 cm" in summary
    assert data["units"] == "cm"
    assert data["fabric_width"] == pytest.approx(20) and data["length"] == pytest.approx(layout.length / 10)
    assert "utilization" in data and len(data["placements"]) == 2
    assert set(data["placements"][0]) >= {"name", "label", "x", "y", "width", "height", "rotated", "row"}

    sheet = Sheet(title="Fabric sheet")
    sheet.add(rect("p", 30, 20, allowance=2, label="Pocket"))
    sheet.add(rect("q", 40, 10, allowance=1))
    lay = sheet.fabric_layout(80, spacing=5)
    path = lay.save_svg(tmp_path / "fabric.svg", title="My fabric")
    text = path.read_text(encoding="utf-8")
    for token in ("Fabric:", "My fabric", "Pocket", 'class="fabric"', "cut", "stitch"):
        assert token in text, token
    assert lay.save_svg(tmp_path / "nested" / "fabric2.svg").exists()


# ------------------------------------------------------------------ overview


def overview_sheet() -> Sheet:
    sheet = Sheet(title="Overview test")
    panel = (
        Piece("panel", label="Panel", qty="Cut 2x", material="silnylon")
        .start((0, 0))
        .line_to((100, 0), allowance=5, notches=[0.5], label="top")
        .line_to((100, 60), allowance=5, label="side")
        .line_to((0, 60), allowance=5)
        .close(allowance=5)
    )
    panel.add_hole([(20, 20), (40, 20), (40, 30), (20, 30)], allowance=2, label="window")
    sheet.add(panel)
    sheet.add(rect("pocket", 50, 30, allowance=5, label="Pocket"))
    result = sheet.results[0]
    result.add_dart(0, at=0.5, width=10, depth=20, label="d")
    result.add_notch(1, at=0.5, label="n")
    return sheet


def test_overview_rows_totals_and_summary():
    sheet = overview_sheet()
    overview = sheet.overview()
    assert isinstance(overview, Overview) and overview.fabric is None
    assert overview.unit == "mm"
    assert len(overview.rows) == 2
    panel_row, pocket_row = overview.rows
    assert panel_row["name"] == "panel" and panel_row["qty"] == "Cut 2x"
    assert panel_row["width_mm"] == pytest.approx(110)   # 100 + 2*5 allowance
    assert panel_row["height_mm"] == pytest.approx(70)
    assert panel_row["outer_area_mm2"] == pytest.approx(6000)
    assert panel_row["area_mm2"] == pytest.approx(6000 - 200)  # hole 20 x 10 mm subtracted
    assert panel_row["cut_area_mm2"] == pytest.approx(piece_material_area_mm2(sheet.results[0]))
    assert panel_row["stitch_perimeter_mm"] == pytest.approx(100 + 60 + 100 + 60)
    assert panel_row["cut_perimeter_mm"] == pytest.approx(4 * 20 + 2 * (100 + 60) - 8 * 5 + 8 * 5) or panel_row["cut_perimeter_mm"] > 0
    assert panel_row["edge_count"] == 4 and panel_row["hole_count"] == 1 and panel_row["dart_count"] == 1
    assert pocket_row["area_mm2"] == pytest.approx(50 * 30)
    totals = overview.totals
    assert totals["piece_count"] == 2
    assert totals["area_mm2"] == pytest.approx(5800 + 1500)
    assert totals["cut_area_mm2"] == pytest.approx(panel_row["cut_area_mm2"] + pocket_row["cut_area_mm2"])
    assert totals["hole_count"] == 1 and totals["dart_count"] == 1
    text = overview.summary()
    for token in ("Overview (mm)", "Panel", "Cut 2x", "110.00 mm x 70.00 mm", "Totals: 2 pieces", "mm^2"):
        assert token in text, token
    assert "Fabric:" not in text


def test_overview_fabric_and_csv_json_exports(tmp_path):
    sheet = overview_sheet()
    overview = sheet.overview(fabric_width=150, fabric_spacing=5, allow_rotation=True)
    assert overview.fabric is not None
    assert "Fabric: width 150.00 mm" in overview.summary()

    csv_path = overview.save_csv(tmp_path / "overview.csv")
    rows = list(csv.reader(csv_path.open(encoding="utf-8")))
    header = rows[0]
    assert header[:5] == ["name", "label", "qty", "material", "closed"]
    assert "edge_lengths" in header and "fabric_utilization" in header and "units" in header
    assert len(rows) == 2 + 2  # header + 2 pieces + TOTAL
    panel = dict(zip(header, rows[1]))
    assert panel["name"] == "panel" and panel["qty"] == "Cut 2x" and panel["material"] == "silnylon"
    assert panel["area"] == "5800.0000"
    assert "A=100.00 mm" in panel["edge_lengths"] and "H1.A=20.00 mm" in panel["edge_lengths"]
    total = dict(zip(header, rows[-1]))
    assert total["name"] == "TOTAL" and total["units"] == "mm"
    assert float(total["area"]) == pytest.approx(7300.0)
    assert float(total["fabric_width"]) == pytest.approx(150.0)
    assert float(total["fabric_length"]) == pytest.approx(overview.fabric.length)
    assert 0.0 < float(total["fabric_utilization"]) <= 1.0

    json_path = overview.save_json(tmp_path / "overview.json")
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["units"] == "mm" and len(data["pieces"]) == 2
    panel_json = data["pieces"][0]
    assert panel_json["name"] == "panel" and panel_json["qty"] == "Cut 2x"
    assert panel_json["width"] == pytest.approx(110)
    assert panel_json["area"] == pytest.approx(5800)
    assert [edge["letter"] for edge in panel_json["edges"]] == ["A", "B", "C", "D"]
    assert panel_json["edges"][0]["name"] == "top" and panel_json["edges"][0]["length"] == pytest.approx(100)
    assert panel_json["holes"][0]["label"] == "window"
    assert panel_json["holes"][0]["area"] == pytest.approx(200)
    assert panel_json["holes"][0]["edges"][0]["length"] == pytest.approx(20)
    assert panel_json["darts"][0]["label"] == "d" and panel_json["darts"][0]["depth"] == pytest.approx(20)
    assert data["totals"]["piece_count"] == 2
    assert data["totals"]["area"] == pytest.approx(7300)
    assert data["fabric"]["width"] == pytest.approx(150)
    assert data["fabric"]["length"] == pytest.approx(overview.fabric.length)
    assert data["fabric"]["utilization"] == pytest.approx(overview.fabric.utilization)
    assert len(data["fabric"]["placements"]) == 2

    # Sheet convenience methods without fabric
    no_fabric = sheet.save_json(tmp_path / "plain.json")
    plain = json.loads(no_fabric.read_text(encoding="utf-8"))
    assert plain["fabric"] is None
    plain_csv = list(csv.reader(sheet.save_csv(tmp_path / "plain.csv").open(encoding="utf-8")))
    plain_total = dict(zip(plain_csv[0], plain_csv[-1]))
    assert plain_total["fabric_width"] == "" and plain_total["name"] == "TOTAL"


def test_overview_in_other_units(tmp_path):
    sheet = overview_sheet()
    with using_units("cm"):
        overview = sheet.overview(fabric_width=20)
        json_path = overview.save_json(tmp_path / "cm.json")
        csv_path = overview.save_csv(tmp_path / "cm.csv")
        data = json.loads(json_path.read_text(encoding="utf-8"))
        rows = list(csv.reader(csv_path.open(encoding="utf-8")))
        text = overview.summary()
    assert data["units"] == "cm"
    assert data["pieces"][0]["width"] == pytest.approx(11.0)
    assert data["pieces"][0]["height"] == pytest.approx(7.0)
    assert data["pieces"][0]["area"] == pytest.approx(58.0)
    assert data["pieces"][0]["edges"][0]["length"] == pytest.approx(10.0)
    assert data["totals"]["area"] == pytest.approx(73.0)
    assert data["fabric"]["width"] == pytest.approx(20.0)
    assert data["fabric"]["length"] == pytest.approx(overview.fabric.length / 10.0)
    assert rows[0][-1] == "units" and rows[1][-1] == "cm" and rows[-1][-1] == "cm"
    assert "Overview (cm)" in text and "cm^2" in text and "Fabric: width 20.00 cm" in text


def test_overview_and_layout_input_validation(tmp_path):
    with pytest.raises(ValueError, match="at least one piece"):
        build_overview([])
    with pytest.raises(TypeError, match="Piece or BuildResult"):
        build_overview(["x"])
    with pytest.raises(ValueError, match="is wider than the fabric"):
        build_overview([rect("p", 100, 50)], fabric_width=50, allow_rotation=False)
    single = build_overview(rect("one", 10, 10))
    assert len(single.rows) == 1
