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


def _triangle(name: str = "tri") -> Piece:
    return (
        Piece(name, label="Triangle")
        .start((0, 0))
        .line_to((100, 0), allowance=0)
        .line_to((0, 50), allowance=0)
        .close(allowance=0)
    )


def test_manual_placement_translation_and_rotation() -> None:
    sheet = Sheet()
    sheet.add(_rect(), position=(20, 30), rotation=90)
    assert sheet.manual_layout is True
    placed, sheet_width, sheet_height, content_w, content_h = sheet._layout()
    item = placed[0]
    assert np.allclose(item.high - item.low, [50.0, 100.0])
    assert np.allclose(item.low + item.shift, [35.0, 45.0])
    assert np.allclose(item.high + item.shift, [85.0, 145.0])
    assert content_w == pytest.approx(70.0)
    assert content_h == pytest.approx(130.0)
    assert sheet_width == pytest.approx(30.0 + 70.0)
    assert sheet_height == pytest.approx(15.0 + 130.0 + 20.0 + 50.0 + 15.0)


def test_mirror_flips_before_rotation_and_keeps_bounds() -> None:
    result = _triangle().build()
    oriented, low, high = Sheet._oriented_result(result, 0.0, True)
    assert np.allclose(low, result.bounds[0])
    assert np.allclose(high, result.bounds[1])
    original = result.cut
    mirrored = oriented.cut
    assert np.allclose(mirrored[:, 0], 100.0 - original[:, 0])
    assert np.allclose(mirrored[:, 1], original[:, 1])


def test_manual_positions_use_project_units_at_add_time() -> None:
    with using_units("cm"):
        sheet = Sheet()
        sheet.add(_rect(width=10.0, height=5.0), position=(2, 3), rotation=0)
        placed, *_ = sheet._layout()
    item = placed[0]
    assert np.allclose(item.low + item.shift, [35.0, 45.0])
    assert np.allclose(item.high - item.low, [100.0, 50.0])


def test_mixing_automatic_and_manual_placements_is_rejected() -> None:
    sheet = Sheet()
    sheet.add(_rect("auto"))
    with pytest.raises(ValueError, match="cannot mix automatic and explicit"):
        sheet.add(_rect("manual"), position=(0, 0))
    manual = Sheet()
    manual.add(_rect("manual"), position=(0, 0))
    with pytest.raises(ValueError, match="cannot mix automatic and explicit"):
        manual.add(_rect("auto"))


def test_manual_placement_validation() -> None:
    sheet = Sheet()
    with pytest.raises(ValueError, match="rotation and mirror require"):
        sheet.add(_rect("a"), rotation=90)
    with pytest.raises(ValueError, match="rotation and mirror require"):
        sheet.add(_rect("a"), mirror=True)
    for position in [
        (0, float("nan")),
        (float("inf"), 0),
        (1, 2, 3),
        ("1", 2),
        (True, 2),
    ]:
        with pytest.raises(ValueError):
            sheet.add(_rect("bad"), position=position)
    with pytest.raises(ValueError, match="rotation"):
        sheet.add(_rect("bad"), position=(0, 0), rotation=float("inf"))
    with pytest.raises(ValueError, match="mirror"):
        sheet.add(_rect("bad"), position=(0, 0), mirror="yes")  # type: ignore[arg-type]


def test_negative_manual_positions_grow_sheet_in_all_directions() -> None:
    sheet = Sheet()
    sheet.add(_rect("negative"), position=(-20, -30))
    placed, sheet_w, sheet_h, content_w, content_h = sheet._layout()
    item = placed[0]
    # Logical content bounds: x in [-20, 80], y in [-30, 20].
    assert content_w == pytest.approx(100.0)
    assert content_h == pytest.approx(50.0)
    assert sheet_w == pytest.approx(2 * 15.0 + 100.0)
    assert sheet_h == pytest.approx(15.0 + 50.0 + 20.0 + 50.0 + 15.0)
    # Content is shifted inside the margins: low = margin + (x - min_x).
    assert np.allclose(item.low + item.shift, [15.0, 15.0])
    assert np.allclose(item.high + item.shift, [115.0, 65.0])
    # Positive-only layouts keep the old origin and dimensions.
    positive = Sheet()
    positive.add(_rect("positive"), position=(20, 30))
    p_placed, p_w, p_h, p_cw, p_ch = positive._layout()
    assert (p_cw, p_ch) == (pytest.approx(120.0), pytest.approx(80.0))
    assert np.allclose(p_placed[0].low + p_placed[0].shift, [35.0, 45.0])


def test_negative_and_positive_placements_share_logical_origin() -> None:
    sheet = Sheet(show_length_table=True)
    sheet.add(_rect("right"), position=(20, 0))
    sheet.add(_rect("left"), position=(-30, 10))
    placed, sheet_w, sheet_h, content_w, content_h = sheet._layout()
    right_item, left_item = placed
    # Right piece low = margin + (20 - (-30)) = 65, left piece low = margin.
    assert np.allclose(left_item.low + left_item.shift, [15.0, 25.0])
    assert np.allclose(right_item.low + right_item.shift, [65.0, 15.0])
    assert content_w > 100.0  # table extents are included
    assert sheet_w == pytest.approx(30.0 + content_w)
    assert sheet_h >= 15.0 + content_h + 15.0
    # All sheet exports consume the same layout without errors.
    assert sheet.to_svg().startswith("<svg")
    assert sheet.to_dxf().endswith("0\nEOF\n")
    assert sheet.render_tiled_pages(page="A6")[0].svg


def test_manual_sheet_exports_and_tiling(tmp_path) -> None:
    sheet = Sheet(title="Manual", show_edge_labels=True, show_length_table=True)
    sheet.add(_rect("panel"), position=(20, 30), rotation=15, mirror=True)
    text = sheet.to_svg()
    assert text.startswith("<svg")
    assert sheet.to_svg() == sheet.to_svg()
    dxf = sheet.to_dxf()
    assert "POLYLINE" in dxf and "Panel" in dxf
    pages = sheet.render_tiled_pages(page="A6")
    assert len(pages) >= 1 and all(page.svg for page in pages)
    output = sheet.save_tiled(tmp_path, page="A6", pdf=False)
    assert output.page_count == len(pages)
    names = {p.name for p in tmp_path.iterdir()}
    assert names == {p.svg_path.name for p in output.pages}


def test_manual_empty_sheet_error_and_single_unrotated_fast_path() -> None:
    with pytest.raises(ValueError, match="no pieces"):
        Sheet()._layout()
    sheet = Sheet()
    result = _rect().build()
    oriented, low, high = Sheet._oriented_result(result, 0.0, False)
    assert oriented is result
