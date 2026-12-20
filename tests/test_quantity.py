import csv
import io
import json

import pytest

from myog_patterns import Piece, Sheet, build_overview, layout_fabric


def _rect(name: str, width: float = 40.0, height: float = 20.0, **kwargs) -> Piece:
    return (
        Piece(name, label="Rect", **kwargs)
        .start((0, 0))
        .line_to((width, 0), allowance=0)
        .line_to((width, height), allowance=0)
        .line_to((0, height), allowance=0)
        .close(allowance=0)
    )


def test_structured_quantity_and_legacy_qty_derivation() -> None:
    default = _rect("a").build()
    assert default.quantity == 1 and default.qty is None
    legacy = _rect("a", qty=2).build()
    assert legacy.quantity == 2 and legacy.qty == "Cut 2x"
    structured = _rect("a", quantity=3).build()
    assert structured.quantity == 3 and structured.qty == "Cut 3x"
    both = _rect("a", qty="lots", quantity=4).build()
    assert both.quantity == 4 and both.qty == "lots"
    text_only = _rect("a", qty="Cut 9x").build()
    assert text_only.quantity == 1 and text_only.qty == "Cut 9x"
    for value in (0, -1, 1.5, True, "2", None, [2]):
        if value is None:
            continue
        with pytest.raises(ValueError, match="quantity"):
            _rect("bad", quantity=value)


def test_quantity_survives_build_and_transforms() -> None:
    result = _rect("a", quantity=2).build()
    for copy in (
        result.renamed("b"),
        result.translated(10, 5),
        result.rotated(30),
        result.mirrored("x"),
    ):
        assert copy.quantity == 2


def test_layout_fabric_respects_quantity() -> None:
    pieces = [_rect("a", quantity=2), _rect("b", 30, 20)]
    layout = layout_fabric(pieces, 200, spacing=5)
    assert len(layout.placements) == 3
    assert [item.original.name for item in layout.placements].count("a") == 2
    assert layout.material_area_mm2 == pytest.approx(2 * 800 + 600)
    single = layout_fabric(pieces, 200, spacing=5, use_quantity=False)
    assert len(single.placements) == 2
    assert single.material_area_mm2 == pytest.approx(800 + 600)
    via_sheet = Sheet()
    via_sheet.add(_rect("a", quantity=2))
    assert len(via_sheet.results) == 1
    assert len(via_sheet.fabric_layout(200).placements) == 2
    assert len(via_sheet.fabric_layout(200, use_quantity=False).placements) == 1


def test_overview_multiplies_totals_and_exports_quantity() -> None:
    sheet = Sheet()
    sheet.add(_rect("a", quantity=2, qty="Cut 2x"))
    sheet.add(_rect("b", 50, 10, quantity=3))
    overview = sheet.overview(fabric_width=300)
    rows = overview.rows
    assert len(rows) == 2
    assert rows[0]["quantity"] == 2 and rows[0]["total_area_mm2"] == pytest.approx(1600)
    assert rows[1]["quantity"] == 3 and rows[1]["total_area_mm2"] == pytest.approx(1500)
    assert overview.totals["piece_count"] == 5
    assert overview.totals["row_count"] == 2
    assert overview.totals["area_mm2"] == pytest.approx(3100)
    assert overview.totals["hole_count"] == 0
    assert len(overview.fabric.placements) == 5
    assert "Totals: 5 pieces" in overview.summary()

    data = overview.to_dict()
    assert data["use_quantity"] is True
    assert data["totals"]["piece_count"] == 5 and data["totals"]["row_count"] == 2
    assert data["totals"]["area"] == pytest.approx(3100)
    assert data["pieces"][0]["quantity"] == 2 and data["pieces"][0]["total_area"] == pytest.approx(1600)
    assert len(data["fabric"]["placements"]) == 5
    parsed = json.loads(overview.to_json_string())
    assert parsed["totals"]["area"] == pytest.approx(3100)

    csv_rows = list(csv.DictReader(io.StringIO(overview.to_csv_string())))
    body, total = csv_rows[0], csv_rows[-1]
    assert body["quantity"] == "2" and float(body["total_area"]) == pytest.approx(1600)
    assert total["name"] == "TOTAL" and float(total["area"]) == pytest.approx(3100)
    assert total["label"] == "5 pieces"

    plain = sheet.overview(use_quantity=False, fabric_width=300)
    assert plain.totals["piece_count"] == 2
    assert plain.totals["area_mm2"] == pytest.approx(800 + 500)
    assert plain.rows[0]["total_area_mm2"] == pytest.approx(800)
    assert len(plain.fabric.placements) == 2
    assert sheet.overview(use_quantity=False).to_dict()["use_quantity"] is False

    direct = build_overview([_rect("c", quantity=4)])
    assert direct.totals["piece_count"] == 4
    assert direct.totals["area_mm2"] == pytest.approx(4 * 800)
