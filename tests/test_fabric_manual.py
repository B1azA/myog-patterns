import numpy as np
import pytest

from myog_patterns import FabricLayout, FabricPlacement, Piece, Sheet, layout_fabric, using_units


def _rect(name: str = "panel", width: float = 60.0, height: float = 40.0, *, grainline=None) -> Piece:
    return (
        Piece(name, label="Panel", grainline=grainline)
        .start((0, 0))
        .line_to((width, 0), allowance=0)
        .line_to((width, height), allowance=0)
        .line_to((0, height), allowance=0)
        .close(allowance=0)
    )


def _triangle(name: str = "tri") -> Piece:
    return (
        Piece(name, label="Triangle")
        .start((0, 0))
        .line_to((60, 0), allowance=0)
        .line_to((0, 30), allowance=0)
        .close(allowance=0)
    )


def test_manual_fabric_placement_and_layout_metrics() -> None:
    first = FabricPlacement(_rect("a"), x=10, y=20)
    second = FabricPlacement(_rect("b", 30, 20), x=75, y=5, rotation=90)
    layout = FabricLayout.from_placements(150, [first, second])
    assert layout.fabric_width == pytest.approx(150)
    assert [item.index for item in layout.placements] == [0, 1]
    assert np.allclose(first.low, [10, 20])
    assert np.allclose(first.high, [70, 60])
    assert np.allclose(second.low, [75, 5])
    assert np.allclose(second.high, [95, 35])
    assert second.rotated is True and first.rotated is False
    assert layout.length == pytest.approx(60)
    assert layout.area_mm2 == pytest.approx(150 * 60)
    assert layout.material_area_mm2 == pytest.approx(60 * 40 + 30 * 20)
    assert layout.utilization == pytest.approx((2400 + 600) / (150 * 60))
    data = layout.to_dict()
    assert data["placements"][1]["rotation"] == 90.0
    assert data["placements"][1]["mirror"] is False


def test_manual_fabric_mirror_moves_geometry_but_keeps_bounds() -> None:
    placement = FabricPlacement(_triangle(), x=5, y=7, mirror=True)
    original = _triangle().build()
    assert np.allclose(placement.low, [5, 7])
    assert np.allclose(placement.high, [65, 37])
    assert np.allclose(placement.result.cut[:, 0], 60.0 - original.cut[:, 0])
    assert np.allclose(placement.result.cut[:, 1], original.cut[:, 1])


def test_manual_fabric_units_and_piece_input() -> None:
    with using_units("cm"):
        placement = FabricPlacement(_rect("a", 10, 5), x=2, y=3)
        layout = FabricLayout.from_placements(20, [placement], spacing=1)
        summary = layout.summary()
    assert np.allclose(placement.low, [20, 30])
    assert np.allclose(placement.high, [120, 80])
    assert layout.fabric_width == pytest.approx(200)
    assert layout.spacing == pytest.approx(10)
    assert layout.length == pytest.approx(80)
    assert "cm" in summary


def test_from_placements_validation() -> None:
    with pytest.raises(ValueError, match="at least one placement"):
        FabricLayout.from_placements(100, [])
    with pytest.raises(TypeError, match="FabricPlacement"):
        FabricLayout.from_placements(100, [_rect()])
    with pytest.raises(ValueError, match="fabric_width"):
        FabricLayout.from_placements(0, [FabricPlacement(_rect(), x=0, y=0)])
    with pytest.raises(ValueError, match="spacing"):
        FabricLayout.from_placements(100, [FabricPlacement(_rect(), x=0, y=0)], spacing=-1)
    too_wide = FabricPlacement(_rect("wide", 100, 20), x=30, y=0)
    with pytest.raises(ValueError, match=r"piece 'wide'.*does not fit in the fabric width"):
        FabricLayout.from_placements(120, [too_wide])

    for kwargs in [
        {"x": -1},
        {"y": -1},
        {"x": float("nan")},
        {"rotation": float("inf")},
        {"mirror": "yes"},
    ]:
        with pytest.raises(ValueError):
            FabricPlacement(_rect("bad"), **kwargs)  # type: ignore[arg-type]


def test_overlap_is_not_rejected() -> None:
    layout = FabricLayout.from_placements(
        100,
        [FabricPlacement(_rect("a", 50, 30), x=0, y=0), FabricPlacement(_rect("b", 50, 30), x=10, y=10)],
    )
    assert len(layout.placements) == 2
    assert layout.length == pytest.approx(40)


def test_grainline_lock_prevents_automatic_rotation() -> None:
    piece = _rect("grain", 80, 30, grainline="vertical")
    with pytest.raises(ValueError, match=r"is wider than the fabric.*grainline") as info:
        layout_fabric([piece], 50, allow_rotation=True, lock_grainline=True)
    assert "grainline" in str(info.value)
    rotated = layout_fabric([piece.build()], 50, allow_rotation=True, lock_grainline=False)
    assert rotated.placements[0].rotated is True
    assert rotated.placements[0].rotation == 90.0
    # A plain piece without grainline still rotates by default.
    plain = layout_fabric([_rect("plain", 80, 30)], 50)
    assert plain.placements[0].rotated is True
    # Explicit manual orientation is always accepted by from_placements.
    manual = FabricLayout.from_placements(50, [FabricPlacement(piece, x=0, y=0, rotation=90)])
    assert manual.placements[0].rotation == 90.0


def test_grainline_lock_through_sheet_and_overview() -> None:
    sheet = Sheet()
    sheet.add(_rect("grain", 80, 30, grainline="vertical"))
    with pytest.raises(ValueError, match="grainline"):
        sheet.fabric_layout(50)
    with pytest.raises(ValueError, match="grainline"):
        sheet.overview(fabric_width=50)


def test_auto_layout_uses_editable_fabric_placements() -> None:
    layout = layout_fabric([_rect("a", 60, 40), _rect("b", 50, 30)], 120, spacing=5)
    assert all(isinstance(item, FabricPlacement) for item in layout.placements)
    assert all(item.mirror is False for item in layout.placements)
    assert all(np.allclose(item.low, [item.x, item.y]) for item in layout.placements)
    # The automatic result can be rebuilt from its placements after units switch.
    with using_units("cm"):
        rebuilt = FabricLayout.from_placements(12, layout.placements, spacing=0.5)
    assert rebuilt.length == pytest.approx(layout.length)
    assert rebuilt.material_area_mm2 == pytest.approx(layout.material_area_mm2)
    svg = rebuilt.to_svg_string(title="Rebuilt")
    assert svg.startswith("<svg") and "Rebuilt" in svg
