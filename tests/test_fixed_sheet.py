"""Tests for fixed-size Sheets with clipped overflow."""

import numpy as np
import pytest

from myog_patterns import Piece, Sheet, using_units


def _rect(name: str = "panel", width: float = 100.0, height: float = 50.0) -> Piece:
    return (
        Piece(name, label="Panel")
        .start((0, 0))
        .line_to((width, 0), allowance=0)
        .line_to((width, height), allowance=0)
        .line_to((0, height), allowance=0)
        .close(allowance=0)
    )


def test_fixed_sheet_uses_requested_size_and_pins_origin() -> None:
    sheet = Sheet(width=210, height=297, title="A4")
    sheet.add(_rect(), position=(180, 270))
    placed, sheet_w, sheet_h, _cw, _ch = sheet._layout()
    assert (sheet_w, sheet_h) == (pytest.approx(210.0), pytest.approx(297.0))
    item = placed[0]
    # Fixed sheet origin is the paper top-left, so a piece near the edge is not
    # shifted into margins; it starts at the requested coordinates and overflows.
    assert np.allclose(item.low + item.shift, [180.0, 270.0])
    assert np.allclose(item.high + item.shift, [280.0, 320.0])

    svg = sheet.to_svg()
    assert 'width="210.00mm"' in svg
    assert 'height="297.00mm"' in svg
    assert 'viewBox="0 0 210.00 297.00"' in svg
    assert 'overflow="hidden"' in svg
    assert 'clip-path="url(#sheet-clip)"' in svg
    assert 'id="sheet-clip"' in svg


def test_fixed_sheet_clips_negative_placements_instead_of_growing() -> None:
    sheet = Sheet(width=100, height=80)
    sheet.add(_rect("partial"), position=(-20, -10))
    placed, sheet_w, sheet_h, _cw, _ch = sheet._layout()
    assert (sheet_w, sheet_h) == (pytest.approx(100.0), pytest.approx(80.0))
    item = placed[0]
    assert np.allclose(item.low + item.shift, [-20.0, -10.0])
    assert np.allclose(item.high + item.shift, [80.0, 40.0])


def test_fixed_empty_sheet_renders_blank_page() -> None:
    sheet = Sheet(width=210, height=297, title="Empty A4")
    placed, sheet_w, sheet_h, cw, ch = sheet._layout()
    assert placed == []
    assert (sheet_w, sheet_h, cw, ch) == (210.0, 297.0, 0.0, 0.0)
    svg = sheet.to_svg()
    assert svg.startswith("<svg")
    assert 'width="210.00mm"' in svg
    assert "calibration" not in svg


def test_fixed_sheet_dimensions_use_project_units_at_add_time() -> None:
    with using_units("cm"):
        sheet = Sheet(width=21, height=29.7)
        sheet.add(_rect("cm"), position=(2, 3))
        placed, sheet_w, sheet_h, *_ = sheet._layout()
        # Sheet is 210 x 297 mm; placement (2, 3) cm is (20, 30) mm from the corner.
        assert (sheet_w, sheet_h) == (pytest.approx(210.0), pytest.approx(297.0))
        assert np.allclose(placed[0].low + placed[0].shift, [20.0, 30.0])


def test_fixed_sheet_requires_both_dimensions_and_positive_values() -> None:
    with pytest.raises(ValueError, match="both"):
        Sheet(width=210)
    with pytest.raises(ValueError, match="width"):
        Sheet(width=0, height=297)
    with pytest.raises(ValueError, match="height"):
        Sheet(width=210, height=-1)


def test_fixed_sheet_clips_dxf_entities_to_sheet_bounds() -> None:
    inside = Sheet(width=100, height=80, title="Fixed")
    inside.add(_rect("inside", width=40, height=30), position=(10, 10))
    inside_dxf = inside.to_dxf()
    assert "POLYLINE" in inside_dxf and "CUT" in inside_dxf

    outside = Sheet(width=100, height=80, title="Fixed")
    outside.add(_rect("outside", width=40, height=30), position=(200, 200))
    outside_dxf = outside.to_dxf(include_text=False)
    assert "POLYLINE" not in outside_dxf
    assert outside_dxf.endswith("0\nEOF\n")
